from machine import Pin, reset
import time
import sys

led = Pin("LED", Pin.OUT)


def blink_led():
    led.value(1)
    time.sleep_ms(250)
    led.value(0)
    time.sleep_ms(250)


blink_led()

button = Pin(15, Pin.IN, Pin.PULL_UP)

# the app will start when booted if the button on pin 15 is 
# not engaged (default behavior). If the button is depressed
# then app.py is not run and you can work with the python files.
# if button.value() == 0:  
if button.value() == 1:
    print("** Application auto started **")
    blink_led()
    try:
        import bt_ir
    except Exception as e:
        print("Exception: Restarting",e)
        try:
            with open('exception.txt', 'a') as f:
                t = time.localtime()
                readable_time = f"{t[0]}-{t[1]:02d}-{t[2]:02d} {t[3]:02d}:{t[4]:02d}:{t[5]:02d}"
                f.write(f"{readable_time}:\n")
                sys.print_exception(e, f)
        except OSError as log_error:
            print("Could not write exception log:", log_error)
        time.sleep(2)
        reset()
else:
    print("** No auto start of app, manually run app to test **")
