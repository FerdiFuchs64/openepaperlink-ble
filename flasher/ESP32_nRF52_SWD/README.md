# ESP32-S3 SWD Flasher with M3 UART

This folder contains the complete unbuilt source for the ESP32-S3 SWD flasher. It is based on the upstream ATC1441 project; the M3 UART receiver and the project-specific GPIO configuration are added in this repository.

## Project-specific ESP32-S3 wiring

| ESP32-S3 | Target / function |
|---|---|
| GPIO6 | nRF52811 SWDCLK |
| GPIO7 | nRF52811 SWDIO |
| GPIO3 RX | M3 P0.25 TX (115200 baud, receive-only) |
| GPIO4 | Glitcher control |
| GPIO5 | OSCI |
| GPIO8 | NRF power control |
| GND | Common ground |

The M3 is powered separately. Join grounds, but do not connect the ESP32-S3 3.3 V rail to the separately powered M3. UART TX is disabled (GPIO -1); only M3-to-ESP32 serial diagnostics are forwarded to USB Serial.

## Build

Open this folder in VS Code with PlatformIO, or use PlatformIO Core:

~~~bash
pio run -e ESP32-S3_16MB_8R_nRF52_SWD
~~~

The environment name is historical: platformio.ini currently selects a 4 MB flash layout.

The USB serial monitor runs at 115200 baud. M3 UART messages arrive on GPIO3 and are forwarded to USB Serial.

## Safe M3 flashing

Use the SWD web interface and select **Erase code flash only (UICR preserved)**. Never use **Full erase (incl. UICR)**. The combined M3 BLE image is written at offset 0x00000 and does not contain UICR records. See the repository-level docs/hardware-and-flashing.md for the complete sequence.

## Upstream project

Original SWD flasher source: https://github.com/atc1441/ESP32_nRF52_SWD

The upstream license is retained in this folder.
