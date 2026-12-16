# irRemote

Turn a Raspberry Pi Pico W into a Bluetooth Low Energy (BLE) to infrared (IR) bridge for your entertainment system. A remote client sends a short text command over BLE, and the Pico W looks up the matching signal in [`keys.ir`](keys.ir) and transmits it through an IR emitter. A single write can run a sequence, such as powering on a device, pausing, and selecting an input.

The diagram shows a Cheap Yellow Display (CYD) as the handheld remote and a Flipper Zero as one way to capture IR signals. This repository contains the Pico W firmware and a sample IR library. You can try it with any BLE client that can write to a GATT characteristic.

![Architecture: a CYD sends BLE commands to a Pico W, which replays stored infrared signals](irRemoteDiagram.jpg)

## Set up the Pico W

1. Install [MicroPython for the Raspberry Pi Pico W](https://micropython.org/download/RPI_PICO_W/) with Bluetooth support.
2. Connect an active-high IR transmitter circuit to **GP17** and share ground with the Pico W. Position the emitter so it points toward the equipment's IR receiver.
3. Use Thonny or another MicroPython file transfer tool to copy these files to the Pico W, preserving the directory layout:

   ```text
   /
   ├── main.py
   ├── bt_ir.py
   ├── keys.ir
   ├── ir_tx/
   │   ├── __init__.py
   │   └── rp2_rmt.py
   └── lib/
       └── keys.py
   ```

4. Restart the Pico W. It starts the server automatically and advertises as **`PicoW-String`**. To skip auto-start for maintenance, hold **GP15** low during startup, for example with a button wired between GP15 and ground. Then run `import bt_ir` at the MicroPython REPL to start the server manually.

## Connect and send a command

Scan by device name, connect to `PicoW-String`, and discover its GATT services. Write plain UTF-8 text using **Write with response**:

| GATT item | UUID |
| --- | --- |
| Service | `4f7b2c81-9d5a-4e2b-b8f3-6c7d1e0a2930` |
| Command characteristic | `4f7b2c81-9d5a-4e2b-b8f3-6c7d1e0a2931` |

| Write this text | What it does |
| --- | --- |
| `T 1` | Replays the bundled `T 1` infrared signal. |
| `Y hdmi1` | Replays the bundled `Y hdmi1` infrared signal. |
| `R Pwr, U P, Y hdmi1` | Replays `R Pwr`, pauses, then replays `Y hdmi1`. |

The prefixes `T`, `D`, `Y`, and `R` select stored signals. Use the name from `keys.ir` and match the case of the part after the prefix. Separate commands with commas to run them in order. The server waits 100 ms between commands; `U P` adds a 250 ms pause. A sequence stops at its first invalid command or failed transmission. Keep each write at or below 100 UTF-8 bytes, and use shorter writes if your BLE client limits the payload size.

After **10 minutes without a write** to the command characteristic, the Pico W closes the connection and releases its resources. It resumes advertising so the client can reconnect.

## Use your own IR signals

The bundled [`keys.ir`](keys.ir) contains captures for specific equipment. To control your own devices, capture the buttons from their original remotes with a Flipper Zero or another IR recorder that can export raw timings. Add each capture to `keys.ir`:

- Set the `name:` to a supported prefix and a single key name, such as `T Power`.
- Use a `data:` line with space-separated pulse and gap durations in microseconds. Follow the bundled file's format and keep each entry together, with a blank line or `#` between entries.
- The transmitter uses a fixed **38 kHz** carrier at **33% duty cycle**. The `frequency:` and `duty_cycle:` entries in the file do not change playback settings.

Upload the updated `keys.ir` and restart the Pico W to load it. The USB serial console prints the available key names at startup.

## Troubleshooting

- **`PicoW-String` does not appear:** Check the USB serial console for `Advertising as: PicoW-String`. Verify that GP15 is not held low and that the Pico W is running BLE-capable MicroPython.
- **The onboard LED blinks but the equipment does not respond:** The blink means the Pico W is processing a write. Check the console for an invalid command or an unknown key, then verify the capture, GP17 wiring, and emitter alignment.
- **Need to see what the Pico W received?** Check the serial console and `log.txt` on the board for commands and attempted IR transmissions. Startup exceptions caught by `main.py` are written to `exception.txt`.
