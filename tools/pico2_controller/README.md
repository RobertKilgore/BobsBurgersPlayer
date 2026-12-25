# Raspberry Pi Pico 2 MPV Controller

This controller presents itself to the Chromebook as a USB keyboard. It uses the MPV shortcuts already configured by the player.

## Button assignments

| Pico GPIO | Physical pin | Button/action | MPV key |
| --- | ---: | --- | --- |
| GP1 | 2 | Pause/resume | Space |
| GP2 | 4 | Next episode | Right arrow |
| GP3 | 5 | Previous episode | Left arrow |
| GP4 | 6 | First episode | Home |
| GP5 | 7 | Shuffle | S |
| GP8 | 11 | Volume up | Shift + = |
| GP9 | 12 | Volume down | - |

Only these seven buttons are used. GP0, GP6, GP7, and GP10 remain unconnected. The buttons work whenever the Pico is powered.

## Wiring

Use the Pico's **GND** pin (physical pin 3 is convenient) as a shared ground. Connect one contact from each button to GND and the other contact to its assigned GPIO. The firmware enables each GPIO's internal pull-up, so no resistors or external power are needed.

```text
Pico GND ------------- one contact on every button
Pico GP1 ------------- other contact of Pause button
Pico GP2 ------------- other contact of Next button
...                    continue using the table above
```

Do **not** connect 5 V or 3.3 V to these GPIO inputs. The buttons only connect a GPIO to ground.

### Four-leg tactile switches

The two legs on one side of a typical four-leg tactile switch are already connected together; the two legs on the opposite side form the other contact. Place the switch across the center gap of a breadboard. Connect one side to GND and the opposite side to its GPIO. Check with a multimeter if the switch's internal leg pairs are unclear. Pressing the button bridges the two sides.

## CircuitPython setup

1. Install the CircuitPython release for **Raspberry Pi Pico 2**.
2. Connect the Pico over USB and wait for its `CIRCUITPY` drive to appear.
3. Copy this folder's `code.py` to the root of `CIRCUITPY`.
4. Copy the `adafruit_hid` folder from the matching Adafruit CircuitPython Library Bundle into `CIRCUITPY/lib/adafruit_hid`.
5. Connect the switches as above and reboot the Pico.

The controller debounces each tactile switch and sends one key event per press. The Chromebook should recognize it as a standard USB keyboard; no receiver or Chromebook package is needed.