# BLE-only AP port for SOLUM Newton M3

> Historical porting notes consolidated from the original e-ink repository. The active, consolidated project branch is `main` in `FerdiFuchs64/openepaperlink-ble`; references to `ble-ap-port` describe the original development branch.

This branch builds the complete upstream OpenEPaperLink AP from source for the ESP32-S3FH4R2, retaining BLE-only radio mode. The upstream BLE-only binary is not patched in-place.

## Pinned upstream source

- Repository: https://github.com/OpenEPaperLink/OpenEPaperLink
- Commit: `fa91c508ff58f546abe30f0d6177b197064523ac`
- Submodule path: `OpenEPaperLink_AP/`

The upstream source is kept separate from the M3 tag firmware so AP updates can be reviewed and rebased deliberately.

## Hardware target and build configuration

ESP32-S3FH4R2:
- 4 MB in-package Quad-SPI flash
- 2 MB in-package Quad-SPI PSRAM
- PlatformIO board profile: `esp32-s3-devkitc-1` with FH4R2 overrides
- Arduino memory type: `qio_qspi`
- PSRAM type: `qio`
- Flash mode: `qio`

These settings match the FH4R2 in-package memory interfaces. The generic PlatformIO board description still prints “N8, No PSRAM” in its banner; that banner is inherited from the generic DevKitC board definition and is not the selected memory configuration. The actual firmware has `BOARD_HAS_PSRAM` enabled, calls `psramInit()`, and halts if initialization fails. A new boot-time diagnostic prints detected flash, total/free PSRAM and free internal heap.

The upstream `BLE_ONLY_AP` environment is explicitly configured for 16 MB flash and 8 MB Octal-SPI PSRAM. Those upstream memory settings and its 16 MB partition table must not be used on FH4R2.

## First successful build

GitHub Actions build [#2](https://github.com/FerdiFuchs64/e-ink/actions/runs/51962027429) completed successfully on 2026-12-26.

| Image | Size | Result |
|---|---:|---|
| `firmware.bin` | 1,862,304 bytes | Fits 2,097,152-byte factory app partition |
| `littlefs.bin` | 1,966,080 bytes | Exactly matches filesystem partition |
| `bootloader.bin` | 15,104 bytes | Built |
| `partitions.bin` | 3,072 bytes | Built |

Compiler report: 85,008 bytes static RAM (25.9% of 327,680 bytes) and 1,861,881 bytes app flash (88.8% of the 2 MB app limit). The actual firmware image is 1,862,304 bytes. This leaves 234,848 bytes of factory-app headroom.

The LittleFS image exactly fills its partition. This is expected for a fixed-size filesystem image and is checked by the build validator. A subsequent CI step validates app and filesystem sizes against the partition CSV and publishes a manifest plus exact flash offsets.

**Build success is not hardware success.** The FH4R2 AP was flashed and used during development; serial logs showed BLE connections and AvailDataInfo exchanges with the M3. However, reliable end-to-end image delivery over repeated check-in cycles and the runtime PSRAM margin have not yet been validated for the latest build #21.

## Protocol compatibility audit

The current M3 prototype and upstream BLE writer share the same wire-level contract:

| Item | M3 tag | Upstream AP |
|---|---|---|
| BLE company ID | `0x1337` | parses manufacturer ID `0x1337` |
| Advertisement version | 2 | parses version 2 |
| Service UUID | `0x1337` | `0x1337` |
| Characteristic UUID | `0x1337` | `0x1337` |
| AvailDataInfo | command 100 | sends command 100 |
| Block data | command 101 | sends command 101 |
| Block request | command 198 | handles command 198 |
| Part ACK / error | 197 / 196 | handles 197 / 196 |
| Transfer ACK | 199 | handles 199 |
| Block size / payload | 4096 / 230 bytes | 4096 / 230 bytes |

The M3 manufacturer data is 13 bytes including the two-byte company identifier. That meets the upstream parser's version-2 structure length check. The tag advertises hardware type `0x0033`; upstream `tag_types.h` defines `SOLUM_M3_BWR_29` as `0x33` (standard SSD1619 variant). The AP parser keeps the low hardware-type byte.

The manufacturer ID suffix `0x1337` makes the current AP's `bleFamily()` classify the tag as `BLE_FAMILY_ATC`. Its BLE pending-image selector already accepts `BLE_FAMILY_ATC`, and the existing `ATC_BLE_OEPL` writer path uses the same service/characteristic UUID, command framing, 4 KB blocks and 230-byte packets. This is strong source-level evidence that the AP BLE transport can be reused.

**A connection is not proof of a reliable upload.** The development logs show that the AP can connect and receive AvailDataInfo. Still to verify systematically on the current AP/tag pair:
1. tag record identity remains stable across reboot and advertising windows;
2. repeated GATT connection and notification subscription without manual resets;
3. AvailDataInfo checksum and struct layout across both cached and new images;
4. block request layout, checksum, packet order and partial final block;
5. image datatype, M3 panel metadata and successful physical refresh over repeated cycles.

### Known command gap for the future full-feature port

The AP maps OEPL commands to BLE command IDs for reboot, deep sleep, LED pattern, reset settings and custom MAC. The current M3 BLE receive handler only processes AvailDataInfo (100) and block data (101); it ignores those other command IDs. These controls must be implemented and acknowledged in the M3 tag firmware before claiming full OEPL feature parity. Commands tied specifically to the 802.15.4 radio also need an explicit BLE equivalent or a documented unsupported result.

## Memory and partition layout

The FH4R2 4 MB layout is:

| Partition | Offset | Size |
|---|---:|---:|
| NVS | 0x9000 | 20 KB |
| PHY init | 0xE000 | 4 KB |
| Factory application | 0x10000 | 2 MB |
| LittleFS (partition label `spiffs`) | 0x210000 | 1.875 MB |
| Core dump | 0x3F0000 | 64 KB |

There is one factory application slot, not dual OTA slots. AP firmware updates initially require serial flashing. The four images are flashed at their respective offsets; this preserves NVS settings.

The upstream BLE writer allocates large transfer buffers from PSRAM and intentionally leaves a 512 KiB PSRAM reserve. With 2 MB PSRAM, a typical image transfer appears plausible, but this must be measured after boot and during Wi-Fi/BLE operation. Do not lower the safety reserve blindly.

## Next implementation stages

1. **Build validation:** ensure the latest CI run passes the new partition validator and publishes `manifest.json` and `flash_args.txt`.
2. **Boot validation:** flash the four segments, capture the FH4R2 memory diagnostic, confirm LittleFS mounts, Wi-Fi starts and the web UI is reachable.
3. **BLE AP validation:** confirm BLE scan runs with Wi-Fi and reports advertisements.
4. **M3 discovery:** confirm the AP registers the tag as `SOLUM_M3_BWR_29` (0x33), with the expected MAC and battery metadata.
5. **Protocol validation:** connect, subscribe to notifications and complete AvailDataInfo exchange.
6. **Image transfer:** send a small known image, verify all block requests/packets/ACKs and confirm the physical display refreshes.
7. **Full OEPL functions:** retain the upstream AP's web UI, image rendering/queue, templates, storage, networking and other normal AP features. Add M3-specific metadata, display behavior and BLE command support where hardware tests reveal gaps.

## Safety

- Never flash an N16R8 binary or a 16 MB partition table to the FH4R2.
- Do not interpret a successful compile as proof of runtime memory sufficiency or M3 compatibility.
- Keep upstream source pinned until a deliberate update is tested.
- Keep the currently working M3 BLE firmware unchanged while the AP is brought up.


## Latest CI snapshot (2026-12-26)

The latest successful FH4R2 AP build at migration time is #21, source commit `60e3b1a5962577fd8f51ecc17e7ee648018b7554`, Actions run `51987686756`, artifact `17926424703`. It includes a shorter 12-second connect guard, 500 ms GATT settle, 1-second BLE retry, 50 pending attempts and a 5-second retry after a deferred-ACK disconnect. It is a successful CI build, not a claim of fully validated image delivery on hardware.
