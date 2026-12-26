# Hardware, wiring and safe flashing

## Hardware

- Tag: SOLUM Newton M3, nRF52811, 2.9-inch B/W/R display, 384 × 168.
- AP: ESP32-S3FH4R2 (4 MB in-package QSPI flash, 2 MB in-package QSPI PSRAM).
- Programmer: ESP32-S3 running the included SWD flasher.
- Debug terminal: USB serial on the ESP32-S3; M3 UART at 115200 baud.

## SWD wiring: ESP32-S3 to M3

| ESP32-S3 flasher | M3 / target | Purpose |
|---|---|---|
| GPIO6 | SWDCLK | SWD clock |
| GPIO7 | SWDIO | SWD data |
| GND | GND | Common reference |
| GPIO3 (RX) | P0.25 (TX) | M3 diagnostic UART, 115200 baud |
| UART TX | not connected | UART transmit is disabled (-1) |

The M3 is powered separately from the bench supply. **Connect GND between the two systems. Do not connect the ESP32-S3 3.3 V rail to the separately powered M3.** Check the target supply and ground before attaching SWD.

## Flashing the M3 BLE firmware

1. Download nrf52811-m3-ble-full.bin from the M3 Actions artifact.
2. Connect SWDCLK, SWDIO and common GND.
3. Keep the M3 on its separate supply.
4. Open the SWD flasher web UI.
5. Select **Erase code flash only (UICR preserved)**.
6. Upload the combined MBR + S112 + application BIN at offset 0x00000.
7. Reset the M3 and inspect its UART log at 115200 baud.
8. Queue an image on the BLE AP and verify connection, block transfer and physical display refresh.

**Never select “Full erase (incl. UICR)”.** UICR contains device-specific configuration. The combined BIN excludes UICR and the intended erase path preserves it. This BLE prototype replaces the existing bootloader and disables the original OTA update mechanism; recovery is via SWD.

## Flashing the ESP32-S3FH4R2 AP

Use the four files from the AP build package. The 4 MB FH4R2 partition map is:

| File | Offset |
|---|---:|
| bootloader.bin | 0x0000 |
| partitions.bin | 0x8000 |
| firmware.bin | 0x010000 |
| littlefs.bin | 0x210000 |

Example (substitute the actual serial port):

~~~bash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash \
  0x0000 bootloader.bin \
  0x8000 partitions.bin \
  0x010000 firmware.bin \
  0x210000 littlefs.bin
~~~

Flash the separate images at these offsets, not a padded full-flash image. This preserves NVS. The firmware and filesystem replace the AP application and web assets.

## UART monitoring

~~~bash
picocom -b 115200 /dev/ttyACM0
~~~

Device names may change after reset; check dmesg -w or ls -l /dev/serial/by-id/. The M3 UART line is one-way into ESP32-S3 GPIO3 RX. The flasher forwards M3 bytes to USB Serial.

## ESP32-S3 SWD flasher build

Open flasher/ESP32_nRF52_SWD in VS Code / PlatformIO, then:

~~~bash
pio run -e ESP32-S3_16MB_8R_nRF52_SWD
~~~

The environment name is historical. The checked-in configuration currently selects a 4 MB flash layout, GPIO6/7 for SWD, GPIO4 for glitcher, GPIO5 for OSCI and GPIO8 for NRF power control. UART RX is GPIO3 at 115200; TX is unused.
