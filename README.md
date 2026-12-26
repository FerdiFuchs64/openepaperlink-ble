# OpenEPaperLink BLE

> A research and development port that connects a SOLUM Newton M3 (nRF52811) e-paper tag to an ESP32-S3FH4R2 OpenEPaperLink access point over Bluetooth Low Energy.

This repository consolidates the tag firmware port, BLE-only access-point target, SWD flashing tools, firmware build workflows and the hardware notes from the original development repository.

**Project status: experimental.** The M3 has successfully received and displayed images with an earlier BLE build. Newer tag/AP builds compile and contain retry/acknowledgement improvements, but every later combination must be revalidated on the physical hardware. This is not a production-ready firmware release.

## What this project does

The original OpenEPaperLink radio path uses IEEE 802.15.4. This port replaces that radio transport for the SOLUM Newton M3 with BLE while retaining the existing display, SPI flash, image decoding, OEPL data model and power-management code. The ESP32-S3 access point runs the normal OpenEPaperLink AP application in BLE-only mode.

```text
Home Assistant / OpenEPaperLink web UI
                 |
                 | Wi-Fi / HTTP
                 v
       ESP32-S3FH4R2 BLE-only AP
       OpenEPaperLink AP application
                 |
                 | BLE (AP = Central)
                 | (M3 = Peripheral)
                 v
       SOLUM Newton M3 (nRF52811)
       display + SPI flash + OEPL tag FW
```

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

- `source/tag/Tag_FW_nRF52811/`: pinned upstream nRF52811 tag-firmware source submodule (commit `0f2452f90173524b6bb94d4c06f09bc7971e174b`).
- `tag/ble_port/`: BLE transport implementation and deterministic patch script applied during the M3 build.
- `ap/fh4r2/`: FH4R2-specific PlatformIO preparation, 4 MB partition layout and build validator.
- `OpenEPaperLink_AP/`: upstream AP source as a Git submodule, pinned in `.gitmodules`.
- `flasher/ESP32_nRF52_SWD/`: complete ESP32-S3 SWD flasher source, including UART diagnostics.
- `firmware/`: firmware build history, status and flashing notes.
- `docs/`: architecture, protocol, hardware, Home Assistant and troubleshooting notes.
- `.github/workflows/`: reproducible CI builds for the M3, FH4R2 AP and SWD flasher.

## Quick start

### 1. Clone the project

Clone with the AP submodule so the exact pinned upstream OpenEPaperLink source is present:

```bash
git clone --recurse-submodules https://github.com/FerdiFuchs64/openepaperlink-ble.git
cd openepaperlink-ble
```

If you already cloned without submodules:

```bash
git submodule update --init --recursive
```

### 2. Build the BLE-only AP for FH4R2

Requirements: Python 3.12 and PlatformIO.

```bash
python3 -m pip install --upgrade platformio
python3 ap/fh4r2/prepare_build.py
cd OpenEPaperLink_AP/ESP32_AP-Flasher
pio run -e BLE_ONLY_AP_FH4R2
pio run -e BLE_ONLY_AP_FH4R2 -t buildfs
cd ../..
python3 ap/fh4r2/validate_build.py
```

The validated flat flash package is written to `ap/fh4r2/build-output/`. Flash the four images at the offsets listed in `manifest.json` / `flash_args.txt`. The command is documented in [AP build and flashing](docs/AP_PORTING.md).

### 3. Build the M3 BLE firmware

The M3 build checks out the pinned tag source submodule (including its pinned OEPL shared/common submodules), restores the pinned uzlib dependency, downloads the official Nordic nRF5 SDK 17.1.1 (S112 7.2.0), applies the BLE port and builds the `Newton_M3_BLE` PlatformIO environment.

```bash
python3 -m pip install --upgrade platformio intelhex
```

The recommended reproducible route is GitHub Actions: open **Actions → Build nRF52811 BLE prototype → Run workflow**. The build package contains the combined MBR + S112 + application image (`nrf52811-m3-ble-full.bin/.hex`), app-only images and build evidence. The exact build steps are in `.github/workflows/inspect-tag-fw-zip.yml`.

### 4. Build the ESP32-S3 SWD flasher

Requirements: VS Code + PlatformIO, or PlatformIO Core.

Open `flasher/ESP32_nRF52_SWD/` and build environment:

```bash
pio run -e ESP32-S3_16MB_8R_nRF52_SWD
```

Despite the historical environment name, the current `platformio.ini` sets the ESP32-S3 flash layout to 4 MB. The UART receiver is GPIO3 at 115200 baud.

## Important safety warning before flashing the M3

The combined M3 image replaces the tag's existing bootloader and disables the original OTA update route. Use SWD and choose **“Erase code flash only (UICR preserved)”**. Never select **“Full erase (incl. UICR)”**. UICR contains device-specific configuration and must be preserved. The combined M3 image does not contain UICR records.

The M3 must be powered separately. Connect common ground, SWDCLK and SWDIO; do not connect the ESP32 3.3 V pin to the separately powered M3. See [hardware and flashing](docs/hardware-and-flashing.md).

## Current BLE transport contract

- Tag role: BLE Peripheral; AP role: BLE Central.
- Company/manufacturer ID: `0x1337`.
- Service UUID and characteristic UUID: `0x1337`.
- Advertisement manufacturer-data format version: 2.
- ATT MTU: 247.
- OEPL data block: 4096 bytes; BLE payload chunks: 230 bytes.
- Relevant command IDs: AvailDataInfo 100, block data 101, part error/ACK 196/197, block request 198, transfer ACK 199.
- The tag advertises periodically; the AP normally initiates a connection only when a command or image is pending. An advertisement without an immediate connection is not, by itself, an error.

More detail: [BLE protocol and tag port](docs/BLE_PORTING.md).

## Firmware status and known-good baseline

Do not treat “GitHub Actions succeeded” as “hardware works”.

| Component | Build | CI result | Hardware status |
|---|---:|---|---|
| M3 nRF52811 BLE tag | #75 | successful | **Confirmed:** user flashed it and confirmed that the M3 drew an image |
| M3 nRF52811 BLE tag | #84 | successful | Newer candidate with deferred image ACK and fixed recurring retry; hardware confirmation pending |
| ESP32-S3FH4R2 BLE AP | #21 | successful | Build/package validation; latest AP image delivery still needs hardware validation |
| ESP32-S3 SWD flasher + UART | #9 | successful | Firmware built; UART wiring/configuration documented; no claim of end-to-end flashing validation |

The M3 #75 baseline is the last explicitly hardware-confirmed tag build in the development notes. Build #84 is newer but must not silently replace that known-good baseline until tested. The AP build #21 is the latest successful FH4R2 CI build; it is not represented as a proven stable AP release.

See [firmware inventory](firmware/README.md) for run IDs, source commits and artifact IDs. The historical binaries are preserved in the permanent [firmware baseline release](https://github.com/FerdiFuchs64/openepaperlink-ble/releases/tag/firmware-baseline-2026-12-26).

## Home Assistant

Install the OpenEPaperLink Home Assistant integration and connect it to the AP's network endpoint. Home Assistant communicates with the AP, while the AP manages the BLE link to the tag. See [Home Assistant](docs/home-assistant.md) for the architecture and the integration caveat: this custom BLE AP port must expose the expected OEPL AP API before the tag will appear and accept image updates.

## Troubleshooting

Start with [troubleshooting](docs/troubleshooting.md). Capture both AP serial output and M3 UART output when diagnosing missed connections or image transfers. In particular, distinguish:
1. no advertisement / AP discovery issue;
2. BLE connect or GATT subscription failure;
3. AvailDataInfo accepted but no block request;
4. block transfer failure;
5. successful transfer but display refresh / acknowledgement problem.

## Upstream projects and attribution

- [OpenEPaperLink](https://github.com/OpenEPaperLink/OpenEPaperLink) — AP application and shared ecosystem.
- [OpenEPaperLink tag firmware](https://github.com/OpenEPaperLink/Tag_FW_nRF52811) — original tag firmware base.
- [ATC1441 ESP32_nRF52_SWD](https://github.com/atc1441/ESP32_nRF52_SWD) — SWD flasher base.
- Nordic nRF5 SDK 17.1.1 / S112 7.2.0 is fetched from Nordic's official distribution during CI.

This repository is an experimental compatibility port, not an official OpenEPaperLink release. Respect the licenses of each upstream component; the SWD flasher's original license is retained in its project directory.
