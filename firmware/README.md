# Firmware inventory

This repository tracks reproducible source builds and separately labels hardware validation. A successful GitHub Actions run confirms compilation/package creation only; it does not prove that a firmware image works on a physical tag or AP.

## Current permanent packages

The current consolidated-repository packages are published in the GitHub Release **Current firmware packages – 2026-12-26**.

| Target | Build | Actions run | Source commit | Validation |
|---|---:|---:|---|---|
| Newton M3 BLE tag | #5 (rebuild with MBR included) | created by this commit | current main | CI build; hardware validation pending |
| ESP32-S3FH4R2 BLE-only AP | #6 | 51994777833 | 0f8343680d9ec503b30e880251fefba2cf25cfe0 | CI success; end-to-end image delivery not confirmed |
| ESP32-S3 SWD flasher | #23 | 51994702650 | 2d9d2797c18c29e36dd3a93949cfd23a33087eea | CI success; UART/SWD hardware operation not newly verified |

The release contains ready-to-flash archives and SHA-256 checksums. The M3 package contains the Nordic S112 image (which already includes the MBR region) plus the application, starting at address 0x00000; UICR is excluded. The build verifies the separate MBR HEX matches the MBR bytes embedded in S112.

## M3 tag firmware

- Target: nRF52811, Nordic S112 7.2.0, application linked at 0x19000.
- nrf52811-m3-ble-full.bin and .hex: S112 (including its MBR region) + application; flash at 0x00000 using the SWD flasher's **Erase code flash only (UICR preserved)** option.
- nrf52811-m3-ble-app.bin and .hex: application only; not the recommended image for a blank/recovered target.
- Separate MBR and S112 HEX files are included for inspection.
- Build #75 from the original development repository is the last M3 firmware explicitly confirmed by the user to draw an image on physical hardware. Build #84 was a CI candidate, not hardware-confirmed. The current consolidated build is newer but must not be described as hardware-confirmed.

## ESP32-S3FH4R2 BLE-only AP

The AP package contains bootloader.bin, partitions.bin, firmware.bin, littlefs.bin, manifest.json, flash_args.txt and flash_command.txt. Flash using the offsets in docs/hardware-and-flashing.md. Build #6 passed CI; that is not proof of reliable M3 image delivery.

## ESP32-S3 SWD flasher

The SWD package contains bootloader.bin, partitions.bin, firmware.bin and spiffs.bin. It is built for the ESP32-S3 FH4R2 4 MB flash configuration despite the historical PlatformIO environment name. Flash offsets are documented in docs/hardware-and-flashing.md.

## Known hardware issue under investigation

A red-containing image can currently cause the M3 to perform no visible refresh, while the AP reports no transfer error. This is not yet diagnosed. The BLE link can complete without the M3 successfully drawing the image, so AP success alone is not proof of display success. Treat the current M3 package as a diagnostic candidate; keep the known-good Build #75 package available for recovery/comparison.

## Rebuilding

Use Actions → Build nRF52811 BLE prototype, BLE-only AP FH4R2 build, or Build ESP32-S3 SWD flasher. Actions artifacts expire; the tagged GitHub Release is the permanent binary archive. Source dependencies are pinned in .gitmodules.
