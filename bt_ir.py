"""BLE remote control for transmitting stored infrared commands on a Pico W.

Requires MicroPython with bluetooth support, ir_tx.Player, and keys.Keys.
The Keys class must implement get(name) and list().
"""

import bluetooth
import struct
import time
from machine import Pin
from micropython import const

from ir_tx import Player
from keys import Keys

led = Pin("LED", Pin.OUT)


def blink_led():
    led.value(1)
    time.sleep_ms(250)
    led.value(0)


_IRQ_CENTRAL_CONNECT = const(1)
_IRQ_CENTRAL_DISCONNECT = const(2)
_IRQ_GATTS_WRITE = const(3)

SERVICE_UUID = bluetooth.UUID("4f7b2c81-9d5a-4e2b-b8f3-6c7d1e0a2930")
CHAR_UUID = bluetooth.UUID("4f7b2c81-9d5a-4e2b-b8f3-6c7d1e0a2931")
SERVICE = (SERVICE_UUID, ((CHAR_UUID, bluetooth.FLAG_WRITE),))

IR_PIN = const(17)
MAX_COMMAND_BYTES = const(100)
MAX_PENDING_COMMANDS = const(8)
BLE_IDLE_TIMEOUT_MS = const(600_000)
BLE_IDLE_CHECK_MS = const(1_000)
INTER_KEY_DELAY_MS = const(100)
PAUSE_DELAY_MS = const(250)


class BLEStringServer:
    """Accept BLE write commands and transmit matching IR signals."""

    def __init__(self, name="PicoW-String", keys_file="keys.ir"):
        self.name = name
        self.ir_pin = Pin(IR_PIN, Pin.OUT, value=0)
        self.keys = Keys(keys_file)
        print("Available IR keys:", self.keys.list())

        # BLE IRQ only queues commands; IR playback runs in the main loop.
        self.pending_commands = []
        self.last_activity = {}
        self.next_idle_check = time.ticks_ms()
        self.ble = bluetooth.BLE()
        self.ble.active(True)
        ((self.char_handle,),) = self.ble.gatts_register_services((SERVICE,))
        self.ble.gatts_set_buffer(self.char_handle, MAX_COMMAND_BYTES)
        self.ble.irq(self.ble_irq)
        self.advertise()

    def advertise(self):
        """Advertise the writable BLE service under a short device name."""
        name = self.name.encode("utf-8")
        # Legacy BLE advertising data is limited to 31 bytes.
        if len(name) > 26:
            raise ValueError("BLE device name is too long (maximum 26 UTF-8 bytes)")

        payload = b"\x02\x01\x06" + struct.pack("BB", len(name) + 1, 0x09) + name
        self.ble.gap_advertise(100_000, adv_data=payload)
        print("Advertising as:", self.name)

    def ble_irq(self, event, data):
        """Handle BLE events without blocking on IR playback or delays."""
        if event == _IRQ_CENTRAL_CONNECT:
            conn_handle, _, _ = data
            self.last_activity[conn_handle] = time.ticks_ms()
            print("Bluetooth client connected")
        elif event == _IRQ_CENTRAL_DISCONNECT:
            conn_handle, _, _ = data
            self.last_activity.pop(conn_handle, None)
            print("Bluetooth client disconnected")
            self.advertise()
        elif event == _IRQ_GATTS_WRITE:
            conn_handle, value_handle = data
            if value_handle != self.char_handle or conn_handle not in self.last_activity:
                return

            self.last_activity[conn_handle] = time.ticks_ms()
            raw = self.ble.gatts_read(self.char_handle)
            if len(self.pending_commands) >= MAX_PENDING_COMMANDS:
                print("Command queue full; ignoring BLE write")
                return
            try:
                command = raw.decode("utf-8")
            except UnicodeError:
                print("Ignoring BLE write: invalid UTF-8")
                return
            self.pending_commands.append(command)

    def disconnect_idle_clients(self):
        """Close connections that have not written a command in ten minutes."""
        now = time.ticks_ms()
        if time.ticks_diff(now, self.next_idle_check) < 0:
            return
        self.next_idle_check = time.ticks_add(now, BLE_IDLE_CHECK_MS)

        # Disconnect events can change the tracked handles during the scan.
        for conn_handle in tuple(self.last_activity):
            last_activity = self.last_activity.get(conn_handle)
            if last_activity is None:
                continue
            if time.ticks_diff(now, last_activity) < BLE_IDLE_TIMEOUT_MS:
                continue
            try:
                disconnecting = self.ble.gap_disconnect(conn_handle)
            except OSError as exc:
                print("Could not close idle Bluetooth connection:", conn_handle, exc)
                continue
            if disconnecting:
                # Keep tracking the link until its disconnect IRQ.
                print("Closing idle Bluetooth connection:", conn_handle)
            elif self.last_activity.pop(conn_handle, None) is not None:
                # The controller confirms the link is already gone.
                self.advertise()
    
    def logger(self,logstring):
        with open('log.txt', 'a')  as log:
            # Write a log record
            # 1. Get the local time tuple 
            # (year, month, mday, hour, minute, second, weekday, yearday)
            t = time.localtime()
            # 2. Format using an f-string with zero-padding (:02d means 2 digits, padded with 0)
            readable_time = f"{t[0]}-{t[1]:02d}-{t[2]:02d} {t[3]:02d}:{t[4]:02d}:{t[5]:02d}"
            log.write(f"{readable_time} {logstring}" + "\n")

    def transmit_key(self, keyname):
        """Transmit a stored IR key. Return True on success, False otherwise."""
        self.logger(f"transmit_key: {keyname}")
        timings = self.keys.get(keyname)
        if timings is None:
            print("IR key not found:", keyname)
            return False
        if not timings:
            print("IR key has no timing data:", keyname)
            return False

        try:
            # Include the STOP marker. The RP2 driver adds a slot for a trailing space.
            player = Player(self.ir_pin, verbose=True, asize=len(timings) + 1)
            print(f"{keyname} {timings}")
            player.play(timings)
        except (OSError, ValueError) as exc:
            print("IR transmission failed for {}: {}".format(keyname, exc))
            return False
        return True

    
    def handle_command(self, command):
        """Execute one or more comma-separated BLE commands in order.

        T/D/Y/R <key>  Transmit the corresponding stored IR key.
        U P          Pause for PAUSE_DELAY_MS milliseconds.

        Wait INTER_KEY_DELAY_MS between commands (not after the last).
        Return False and stop on the first invalid or failed command.
        """
        if not isinstance(command, str):
            print("Invalid command: expected a string")
            return False

        self.logger(f"handle_command: {command}")
        commands = command.split(",")

        for index, item in enumerate(commands):
            parts = item.strip().split()
            if len(parts) != 2:
                print("Invalid command: expected '<operation> <parameter>'")
                return False

            operation = parts[0].upper()
            parameter = parts[1]

            if operation == "U":
                if parameter.upper() != "P":
                    print("Invalid U command: expected 'U P'")
                    return False
                time.sleep_ms(PAUSE_DELAY_MS)
            elif operation in ("T", "D", "Y", "R"):
                # Preserve the spelling/case of the stored IR key name.
                if not self.transmit_key(operation + " " + parameter):
                    return False
            else:
                print("Invalid operation:", operation)
                return False

            if index < len(commands) - 1:
                time.sleep_ms(INTER_KEY_DELAY_MS)

        return True


    def run(self):
        """Process queued BLE commands until interrupted."""
        print("BLE string server running")
        try:
            while True:
                self.disconnect_idle_clients()
                if self.pending_commands:
                    command = self.pending_commands.pop(0)
                    blink_led()
                    print("Received:", command)
                    self.handle_command(command)
                else:
                    time.sleep_ms(20)
        except KeyboardInterrupt:
            print("Stopping BLE server")
        finally:
            self.stop()

    def stop(self):
        """Stop advertising and disable Bluetooth."""
        self.ble.irq(None)
        self.ble.gap_advertise(None)
        self.ble.active(False)
        self.last_activity.clear()
        self.ir_pin.value(0)


print("bt_ir started")
server = BLEStringServer()
server.run()
