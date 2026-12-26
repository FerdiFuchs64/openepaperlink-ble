# Firmware inventory

All binaries in the original development repository were produced by GitHub Actions. This migration records the exact source commits and run/artifact IDs so the builds can be reproduced. A green CI result is a compile/package result, not a hardware test.

## M3 tag firmware

| Build | Source commit | Actions run | Artifact ID | Status |
|---:|---|---:|---:|---|
| #75 | afdf04d35cbfb99bb69d9d0fc0f61a6fb19995f7 | 51978880436 | 17923064333 | **Hardware-confirmed image draw** |
| #84 | 73f787400829ad8fdff9f67ba0310c34cfd542b1 | 51987562873 | 17927303583 | CI success; newer retry/deferred-ACK candidate, hardware test pending |

Build #75 is the last tag build explicitly confirmed to draw an image on the physical M3. Its combined image SHA-256 was not recorded in the migration data; do not invent one.

Build #84 adds:
- fixed recurring check-in cadence after missed AP windows;
- diagnostics for incoming and already displayed image versions;
- defers the AP transfer ACK until the image has been drawn;
- sends the deferred ACK at the next check-in for the already displayed version.

M3 target: nRF52811, Nordic S112 7.2.0, application linked at 0x19000; combined image includes MBR + S112 + application and excludes UICR. Earlier reference build #57 had application size 47,440 bytes and full raw image 149,840 bytes; the exact size changed in later builds, so use the actual file size from the selected build.

## ESP32-S3FH4R2 BLE-only AP

| Build | Source commit | Actions run | Artifact ID | Status |
|---:|---|---:|---:|---|
| #14 | f0425171c5116df47b85b347e14faf4cdaf916e5 | 51963392088 | 17918011663 | CI success; early validated package |
| #21 | 60e3b1a5962577fd8f51ecc17e7ee648018b7554 | 51987686756 | 17926424703 | Latest CI success; hardware image delivery not confirmed |

Build #21 contains bootloader.bin, partitions.bin, firmware.bin, littlefs.bin, manifest.json, flash_args.txt and flash_command.txt. The AP target is 4 MB QSPI flash + 2 MB QSPI PSRAM. Firmware image and LittleFS fit the checked partition layout. The 5-second deferred-ACK reconnect is included.

## ESP32-S3 SWD flasher

| Build | Source commit | Actions run | Artifact ID | Status |
|---:|---|---:|---:|---|
| #9 | f46a86d047a629b50f56ff2d5f67c0d3bc58144f | 51988961012 | 17928255816 | CI success; UART RX GPIO3, 115200 baud |

The unbuilt SWD source archive was separately exported by run 51988897914, artifact 17927393637. The actual source tree is also committed under flasher/ESP32_nRF52_SWD/.

## Rebuilding from this repository

Use **Actions → Run workflow**:
- **Build nRF52811 BLE prototype** — produces the M3 app and combined MBR + S112 + app images.
- **BLE-only AP FH4R2 build** — produces the AP four-file flash package and manifest.
- **Build ESP32-S3 SWD flasher** — produces the SWD flasher image.

Actions artifacts are temporary and expire according to each workflow's retention policy. The source and build instructions in this repository are the durable record. For long-term preservation of a particular binary, download the artifact and attach it to a GitHub Release with its source commit and hardware-validation status.


## Permanent binary archive

The historical firmware packages are preserved in the GitHub Release [Firmware baseline – 2026-12-26](https://github.com/FerdiFuchs64/openepaperlink-ble/releases/tag/firmware-baseline-2026-12-26). Unlike Actions artifacts, these release assets do not expire automatically.

| Release asset | Contents |
|---|---|
| m3-build-75-hardware-confirmed.zip | Combined MBR + S112 + app BIN/HEX and app-only files for the last M3 build explicitly confirmed to draw an image |
| m3-build-84-ci-candidate.zip | Newer M3 retry/deferred-ACK candidate; CI build only, not hardware-confirmed |
| ap-fh4r2-build-21-ci.zip | FH4R2 AP firmware, bootloader, partition table, LittleFS and manifest |
| swd-flasher-build-9.zip | Built ESP32-S3 SWD flasher firmware |
| swd-flasher-source-unbuilt.zip | Complete unbuilt SWD flasher source archive |

The full unbuilt source for the M3 and AP lives in the pinned source submodules and port scripts; the unbuilt SWD source is committed under flasher/ESP32_nRF52_SWD and mirrored in the release.
