# OpenEPaperLink BLE

> A research and development port that connects a SOLUM Newton M3 (nRF52811) e-paper tag to an ESP32-S3FH4R2 OpenEPaperLink access point over Bluetooth Low Energy.

This repository consolidates the tag firmware port, BLE-only access-point target, SWD flashing tools, firmware build workflows and hardware notes from the original development repository.

**Project status: experimental.** An earlier M3 BLE build was confirmed to draw images. Newer builds compile and include retry/acknowledgement improvements, but each later combination still requires physical validation. This is not a production-ready firmware release.

## What this project does

The original OpenEPaperLink radio path uses IEEE 802.15.4. This port replaces that radio transport for the SOLUM Newton M3 with BLE while retaining the existing display, SPI flash, image decoding, OEPL data model and power-management code. The ESP32-S3 access point runs the normal OpenEPaperLink AP application in BLE-only mode.

Home Assistant / OpenEPaperLink web UI → Wi-Fi / HTTP → ESP32-S3FH4R2 BLE-only AP → BLE → SOLUM Newton M3 (nRF52811).

Home Assistant talks to the AP over the network. It does not connect directly to the M3 over BLE.

## Hardware covered

| Component | Target |
|---|---|
| E-paper tag | SOLUM Newton M3, nRF52811, 2.9-inch B/W/R panel (384 × 168) |
| Access point | ESP32-S3FH4R2, 4 MB in-package QSPI flash + 2 MB in-package QSPI PSRAM |
| SWD programmer | ESP32-S3 running the included ESP32_nRF52_SWD flasher |
| Debug UART | M3 TX P0.25 → ESP32-S3 GPIO3 RX, 115200 baud |

The FH4R2 is not the N16R8: do not use a 16 MB / 8 MB Octal-SPI configuration or its partition table.

## Repository map

- source/tag/Tag_FW_nRF52811/: pinned upstream nRF52811 tag-firmware source submodule.
- tag/ble_port/: BLE transport implementation and deterministic patch script applied during the M3 build.
- ap/fh4r2/: FH4R2-specific PlatformIO preparation, 4 MB partition layout and build validator.
- OpenEPaperLink_AP/: upstream AP source as a Git submodule, pinned in .gitmodules.
- flasher/ESP32_nRF52_SWD/: complete ESP32-S3 SWD flasher source, including UART diagnostics.
- firmware/: firmware build history, status and flashing notes.
- docs/: architecture, protocol, hardware, Home Assistant and troubleshooting notes.
- .github/workflows/: reproducible CI builds and permanent release packaging.

## Quick start

### Download ready-to-flash firmware

Use the permanent [Current firmware packages – 2026-12-26](https://github.com/FerdiFuchs64/openepaperlink-ble/releases/tag/firmware-current-2026-12-26) release. It contains:
- m3-current.zip: combined S112 + application image (the S112 HEX already contains the MBR region), app-only images and Nordic component HEX files.
- ap-fh4r2-current.zip: bootloader, partition table, AP firmware and LittleFS image.
- swd-flasher-current.zip: bootloader, partition table, SWD flasher firmware and SPIFFS UI.
- SHA256SUMS.txt: checksums for the release packages.

Verify the downloaded release assets with sha256sum -c SHA256SUMS.txt.

### Clone and build from source

Clone with the AP submodule so the exact pinned upstream OpenEPaperLink source is present:

~~~bash
git clone --recurse-submodules https://github.com/FerdiFuchs64/openepaperlink-ble.git
cd openepaperlink-ble
~~~

If you already cloned without submodules:

~~~bash
git submodule update --init --recursive
~~~

### Build the BLE-only AP for FH4R2

Requirements: Python 3.12 and PlatformIO.

~~~bash
python3 -m pip install --upgrade platformio
python3 ap/fh4r2/prepare_build.py
cd OpenEPaperLink_AP/ESP32_AP-Flasher
pio run -e BLE_ONLY_AP_FH4R2
pio run -e BLE_ONLY_AP_FH4R2 -t buildfs
cd ../..
python3 ap/fh4r2/validate_build.py
~~~

The validated flat flash package is written to ap/fh4r2/build-output/.

### Build the M3 BLE firmware

The M3 build checks out the pinned tag source and dependencies, downloads Nordic nRF5 SDK 17.1.1 (S112 7.2.0), applies the BLE port and builds the Newton_M3_BLE PlatformIO environment.

The recommended reproducible route is GitHub Actions → Build nRF52811 BLE prototype → Run workflow. The combined image contains S112 (including its MBR region) + application, starts at 0x00000 and excludes UICR. The build workflow verifies that the combined HEX starts at address zero.

### Build the ESP32-S3 SWD flasher

Open flasher/ESP32_nRF52_SWD/ in VS Code with PlatformIO, or use:

~~~bash
pio run -e ESP32-S3_16MB_8R_nRF52_SWD
pio run -e ESP32-S3_16MB_8R_nRF52_SWD -t buildfs
~~~

Despite the historical environment name, the current platformio.ini sets the ESP32-S3 flash layout to 4 MB. UART receiver is GPIO3 at 115200 baud.

## Flashing and safety

Read [hardware and flashing](docs/hardware-and-flashing.md) before writing any firmware. It contains the M3 SWD wiring, exact erase mode, M3/AP/SWD image offsets, esptool commands and UART monitoring instructions.

**M3 safety:** use SWD and choose **Erase code flash only (UICR preserved)**. Never select **Full erase (incl. UICR)**. The combined M3 image replaces the tag's existing bootloader and disables its original OTA update route. The M3 must be powered separately; connect common ground, SWDCLK and SWDIO, but do not connect the ESP32 3.3 V rail to the separately powered M3.

Keep the historical M3 Build #75 package as a fallback: it is the last build explicitly confirmed to draw an image on physical hardware.

## Current firmware status and known issue

Do not treat “GitHub Actions succeeded” as “hardware works”.

| Component | Current package | CI status | Hardware status |
|---|---|---|---|
| M3 nRF52811 BLE tag | latest consolidated build in current release | successful build required for release | pending; Build #75 remains last explicitly confirmed image draw |
| ESP32-S3FH4R2 BLE AP | build #6 | successful | end-to-end image delivery not confirmed |
| ESP32-S3 SWD flasher + UART | build #23 | successful | build passed; not newly hardware-validated |

**Red-plane workaround candidate:** the BLE build now bypasses the M3 BWR fast-diff optimization and always writes both complete framebuffer planes using a full refresh. This is intentionally slower and uses more energy, but avoids the partial-update path that must fall back when red pixels change. The workaround is CI-buildable but still requires physical M3 validation; a successful BLE transfer or compile is not proof that the panel refreshed. Keep the known-good Build #75 firmware available as a recovery baseline.

See [firmware inventory](firmware/README.md), [troubleshooting](docs/troubleshooting.md) and [BLE protocol and tag port](docs/BLE_PORTING.md).

## Current BLE transport contract

- Tag role: BLE Peripheral; AP role: BLE Central.
- Company/manufacturer ID: 0x1337.
- Service UUID and characteristic UUID: 0x1337.
- Advertisement manufacturer-data format version: 2.
- ATT MTU: 247.
- OEPL data block: 4096 bytes; BLE payload chunks: 230 bytes.
- Relevant command IDs: AvailDataInfo 100, block data 101, part error/ACK 196/197, block request 198, transfer ACK 199.
- The tag advertises periodically; the AP normally initiates a connection only when a command or image is pending. An advertisement without an immediate connection is not, by itself, an error.

## Home Assistant

Home Assistant communicates with the AP, while the AP manages the BLE link to the tag. See [Home Assistant](docs/home-assistant.md) for the architecture and integration caveat: this custom BLE AP port must expose the expected OEPL AP API before the tag will appear and accept image updates.

## Upstream projects and attribution

- [OpenEPaperLink](https://github.com/OpenEPaperLink/OpenEPaperLink) — AP application and shared ecosystem.
- [OpenEPaperLink tag firmware](https://github.com/OpenEPaperLink/Tag_FW_nRF52811) — original tag firmware base.
- [ATC1441 ESP32_nRF52_SWD](https://github.com/atc1441/ESP32_nRF52_SWD) — SWD flasher base.
- Nordic nRF5 SDK 17.1.1 / S112 7.2.0 is fetched from Nordic's official distribution during CI.

This repository is an experimental compatibility port, not an official OpenEPaperLink release. Respect the licenses of each upstream component; the SWD flasher's original license is retained in its project directory.
