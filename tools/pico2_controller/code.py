import time

import board
import digitalio
import usb_hid
from adafruit_hid.keyboard import Keyboard
from adafruit_hid.keycode import Keycode


DEBOUNCE_SECONDS = 0.03
POLL_SECONDS = 0.005

keyboard = Keyboard(usb_hid.devices)

button_specs = (
    (board.GP1, (Keycode.SPACE,)),
    (board.GP2, (Keycode.RIGHT_ARROW,)),
    (board.GP3, (Keycode.LEFT_ARROW,)),
    (board.GP4, (Keycode.HOME,)),
    (board.GP5, (Keycode.S,)),
    (board.GP8, (Keycode.SHIFT, Keycode.EQUALS)),
    (board.GP9, (Keycode.MINUS,)),
)

buttons = []
now = time.monotonic()
for pin, keycodes in button_specs:
    button = digitalio.DigitalInOut(pin)
    button.direction = digitalio.Direction.INPUT
    button.pull = digitalio.Pull.UP
    initial_value = button.value
    buttons.append(
        {
            "io": button,
            "keycodes": keycodes,
            "raw": initial_value,
            "stable": initial_value,
            "changed_at": now,
        }
    )

while True:
    now = time.monotonic()

    for state in buttons:
        value = state["io"].value
        if value != state["raw"]:
            state["raw"] = value
            state["changed_at"] = now
            continue

        if value == state["stable"] or now - state["changed_at"] < DEBOUNCE_SECONDS:
            continue

        was_released = state["stable"]
        state["stable"] = value
        if was_released and not value:
            keyboard.send(*state["keycodes"])

    time.sleep(POLL_SECONDS)