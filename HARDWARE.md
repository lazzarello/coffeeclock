# MagTag front-panel map

Face the MagTag 2025 Edition with the display upright, the NeoPixels above it, and the buttons below it. In this view, left and right are the viewer’s left and right. The 296 × 128 display uses `(0, 0)` at the top left, with `x` increasing to the right and `y` increasing downward.

| Position from left | Top light | Approx. light `x` | Bottom button | CircuitPython alias | Approx. button `x` |
| --- | --- | ---: | --- | --- | ---: |
| Leftmost | NeoPixel `3` | 24 | `D15` (←) | `board.BUTTON_A` | 24 |
| Second | NeoPixel `2` | 97 | `D14` (↑) | `board.BUTTON_B` | 97 |
| Third | NeoPixel `1` | 170 | `D12` (↓) | `board.BUTTON_C` | 170 |
| Rightmost | NeoPixel `0` | 240 | `D11` (→) | `board.BUTTON_D` | 243 |

The `x` values are estimated display columns beneath the light centers or above the button centers. For an on-screen marker nearest a light, use its column at the top edge (`y = 0`). For a button marker, use its column at the bottom edge (`y = 127`). The PCB layout puts the rightmost light about 0.64 mm, or 3 display pixels, to the left of the rightmost button. The estimates combine Adafruit’s Rev D component centers with the display position inferred from its overhead photo. Placement can vary by a few pixels on an assembled unit. [Rev D PCB layout](https://github.com/adafruit/Adafruit_MagTag_PCBs/blob/main/Adafruit%20MagTag%202.9in%20Rev%20D.brd) · [2025 overhead photo](https://cdn-shop.adafruit.com/970x728/4800-12.jpg)

Use the NeoPixel indices as listed with `board.NEOPIXEL`. Drive `board.NEOPIXEL_POWER` low to enable the lights. The front buttons are active low and use internal pull-ups. [Adafruit pinouts](https://learn.adafruit.com/adafruit-magtag/pinouts) · [CircuitPython pin aliases](https://github.com/adafruit/circuitpython/blob/11.0.0/ports/espressif/boards/adafruit_magtag_2.9_grayscale/pins.c)
