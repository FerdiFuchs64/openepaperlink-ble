# Hardware, wiring and safe flashing

## Hardware

- Tag: SOLUM Newton M3, nRF52811, 2.9-inch B/W/R display, 384 × 168.
- AP: ESP32-S3FH4R2 (4 MB in-package QSPI flash, 2 MB in-package QSPI PSRAM).
- Programmer: ESP32-S3 running the included SWD flasher.
- Debug terminal: USB serial on the ESP32-S3; M3 UART at 115200 baud.

## Get the files

Download the current permanent release archive from **Current firmware packages – 2026-12-26**. Extract the relevant ZIP into its own folder. The release includes SHA256SUMS.txt; verify with:

~~~bash
sha256sum -c SHA256SUMS.txt
~~~

Do not use a temporary Actions artifact as the long-term source if a permanent release asset is available.

## SWD wiring: ESP32-S3 flasher to M3

| ESP32-S3 flasher | M3 / target | Purpose |
|---|---|---|
| GPIO6 | SWDCLK | SWD clock |
| GPIO7 | SWDIO | SWD data |
| GND | GND | Common reference |
| GPIO3 (RX) | P0.25 (TX) | M3 diagnostic UART, 115200 baud |
| UART TX | not connected | UART transmit is disabled (-1) |

The M3 is powered separately from the bench supply. **Connect GND between the two systems. Do not connect the ESP32-S3 3.3 V rail to the separately powered M3.** Check target supply and ground before attaching SWD.

## Flashing the M3 BLE firmware

1. Use m3/nrf52811-m3-ble-full.bin from the current release package. This is the combined S112 + application image, starting at address 0x00000. Nordic's S112 HEX already contains the MBR region; the build verifies it against the separately distributed MBR HEX. UICR is excluded.
2. Connect SWDCLK, SWDIO and common GND; connect M3 UART TX P0.25 to ESP32-S3 GPIO3 RX if you want logs.
3. Keep the M3 on its separate supply.
4. Open the SWD flasher web UI.
5. Select **Erase code flash only (UICR preserved)**.
6. Upload nrf52811-m3-ble-full.bin at offset 0x00000.
7. Reset the M3 and inspect its UART log at 115200 baud.
8. Queue a simple black/white test image first. Then test red separately and compare the tag log and physical panel response.

**Never select “Full erase (incl. UICR)”.** UICR contains device-specific configuration. The combined BIN excludes UICR and the intended erase path preserves it. This BLE prototype replaces the existing bootloader and disables the original OTA update mechanism; recovery is via SWD.

Keep the known-good historical M3 Build #75 package as a fallback. Newer CI builds are not automatically hardware-confirmed. In particular, the currently observed symptom—red-containing images causing no visible refresh while the AP reports no transfer error—is still under investigation.

## Flashing the ESP32-S3FH4R2 BLE-only AP

Use the four firmware files from ap-fh4r2/ in the release package:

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

Use these separate images at these offsets, not a padded full-flash image. This layout preserves NVS. The firmware and filesystem replace the AP application and web assets.

## Flashing the ESP32-S3 SWD flasher

Use the files in swd-flasher/ from the release package:

| File | Offset |
|---|---:|
| bootloader.bin | 0x0000 |
| partitions.bin | 0x8000 |
| firmware.bin | 0x10000 |
| spiffs.bin | 0x140000 |

Example:

~~~bash
python3 -m esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write_flash \
  0x0000 bootloader.bin \
  0x8000 partitions.bin \
  0x10000 firmware.bin \
  0x140000 spiffs.bin
~~~

The SWD flasher partition table is partition_noOTA.csv: NVS at 0x9000, app at 0x10000, SPIFFS at 0x140000. The firmware archive contains the exact images from the successful #23 build.

## UART monitoring

~~~bash
picocom -b 115200 /dev/ttyACM0
~~~

Device names may change after reset; check dmesg -w or /dev/serial/by-id/. The M3 UART line is one-way into ESP32-S3 GPIO3 RX. The flasher forwards M3 bytes to USB Serial.

## Building the SWD flasher from source

Open flasher/ESP32_nRF52_SWD in VS Code with PlatformIO, or run:

~~~bash
pio run -e ESP32-S3_16MB_8R_nRF52_SWD
pio run -e ESP32-S3_16MB_8R_nRF52_SWD -t buildfs
~~~

The environment name is historical. platformio.ini currently selects 4 MB flash, GPIO6/7 for SWD, GPIO4 for glitcher, GPIO5 for OSCI and GPIO8 for NRF power control. UART RX is GPIO3 at 115200; TX is unused.
