# CircuitPython Project

This project is scaffolded for developing CircuitPython code on your computer and then copying it to a board that exposes a `CIRCUITPY` drive.

## Target board

This starter is set up for an Espressif ESP32-DevKitC V4.

Use the CircuitPython build for `ESP32-DevKitC-V4-WROOM-32E` when flashing firmware.

The common DevKitC V4 board usually does not expose a user-controllable onboard status LED, so the starter program always prints to the serial console and only blinks if `board.LED` exists on the installed firmware.

## Files

- `code.py`: Main application entry point. CircuitPython reloads this file after save or copy.
- `boot.py`: Optional early startup configuration.
- `settings.toml.example`: Template for secrets or runtime settings.
- `lib/`: Place third-party CircuitPython libraries here before copying them to the board.

## Hardware layout

This version expects:

- one TCA9548A I2C multiplexer on the main I2C bus
- four NAU7802 boards at address `0x2A`
- one NAU7802 connected to each mux channel `0`, `1`, `2`, and `3`
- one 128x64 SSD1308 or SSD1306-compatible I2C OLED on mux channel `4`
- one PCF8574 GPIO expander on mux channel `5` used as 8 digital inputs

The code uses ESP32 pins `GPIO22` for SCL and `GPIO21` for SDA.
The OLED is driven through the `adafruit_ssd1306` library, which is commonly compatible with SSD1308 I2C modules that expose the same command set and address.

## Getting started

1. Flash the `ESP32-DevKitC-V4-WROOM-32E` CircuitPython firmware to the board.
2. Connect the board and confirm the `CIRCUITPY` drive appears.
3. Install the required libraries onto the board: `adafruit_httpserver`, `adafruit_tca9548a`, `cedargrove_nau7802`, `adafruit_ssd1306`, and `adafruit_pcf8574`.
4. Copy `settings.toml.example` to `settings.toml` and fill in your Wi-Fi credentials.
5. Set `DISPLAY_I2C_ADDRESS` if your OLED does not use the default `0x3C` address.
6. Set `PCF8574_I2C_ADDRESS` if your expander does not use the default `0x20` address.
7. Set `NAU7802_1_SCALE` through `NAU7802_4_SCALE` to your calibrated counts-per-unit values. Leave `NAU7802_*_ZERO_OFFSET` as `0` if you want automatic tare at boot with empty scales.
8. Copy `code.py`, optional `boot.py`, optional `settings.toml`, and any required files from `lib/` to the root of the `CIRCUITPY` drive.
9. On Windows, safely eject the `CIRCUITPY` drive after copying if your editor or file manager does not do fully synchronous writes.

If the board does not enter firmware download mode automatically while flashing, hold `Boot`, tap `EN`, and then retry the flash.

## Current behavior

The current `code.py` connects to Wi-Fi using `WIFI_SSID` and `WIFI_PASSWORD` from `settings.toml`, talks to four NAU7802 ADC boards through a TCA9548A multiplexer, and serves the results over HTTP.

After boot, open the serial console to see the assigned IP address, then browse to `http://<device-ip>/` from a machine on the same network.

- `/` returns a simple HTML page showing the four current weights.
- `/api/weights` returns one plain-text line per scale with mux channel, raw reading, computed weight, and unit.
- `/api/tare` captures the current raw reading on all four scales as the new zero offset and returns the updated offsets.
- `/api/inputs` returns the 8 PCF8574 input pin states and full GPIO byte.
- the OLED on mux channel `4` refreshes about once per second and shows the four weights locally.

At startup, each sensor performs internal calibration and offset calibration. If `NAU7802_*_ZERO_OFFSET` is left at `0`, the code also captures the current empty-load raw reading as the tare baseline.

## Pin notes for ESP32-DevKitC V4

- Safe general-purpose starter pins include `GPIO2`, `GPIO4`, `GPIO5`, `GPIO18`, `GPIO19`, `GPIO21`, `GPIO22`, and `GPIO23`.
- Avoid using flash-connected pins `GPIO6` through `GPIO11`.
- `GPIO0` is a boot strap pin, so do not hard-drive it during reset.
- `GPIO16` and `GPIO17` are usable on WROOM-based boards, but may be reserved on WROVER variants.

## Libraries

Most add-on drivers come from the Adafruit CircuitPython library bundle. For this project, install `adafruit_httpserver`, `adafruit_tca9548a`, `cedargrove_nau7802`, `adafruit_ssd1306`, and `adafruit_pcf8574`, then copy only the libraries your project uses into `lib/` on the board.