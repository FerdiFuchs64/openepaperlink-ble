# ESP32-S3FH4R2 BLE-only AP target

Dedicated build target for the ESP32-S3FH4R2 (4 MB Quad-SPI flash + 2 MB Quad-SPI PSRAM).

## Prepare and build

From the repository root:

```bash
git submodule update --init --recursive
python3 ble_ap/fh4r2/prepare_build.py
cd OpenEPaperLink_AP/ESP32_AP-Flasher
pio run -e BLE_ONLY_AP_FH4R2
pio run -e BLE_ONLY_AP_FH4R2 -t buildfs
cd ../..
python3 ble_ap/fh4r2/validate_build.py
```

The preparation script appends a local PlatformIO environment to the submodule's working copy and adds a small boot-time memory diagnostic to the local AP source. It does not modify or commit anything to upstream OpenEPaperLink.

The target inherits the complete upstream `BLE_ONLY_AP` environment, including `BLE_ONLY`, `HAS_BLE_WRITER`, the full AP application and its normal web interface. It overrides the memory settings, flash size and partition table.

## Memory configuration

- Flash: 4 MB Quad-SPI
- PSRAM: 2 MB Quad-SPI
- Arduino memory type: `qio_qspi`
- PSRAM type: `qio`
- Flash mode: `qio`

At startup, the FH4R2 build prints a line beginning `FH4R2 memory diagnostics:` with detected flash, total PSRAM, free PSRAM and free internal heap. The upstream firmware already halts at boot if `psramInit()` fails.

## 4 MB partition layout

| Partition | Offset | Size |
|---|---:|---:|
| NVS | 0x9000 | 20 KB |
| PHY init | 0xE000 | 4 KB |
| Factory application | 0x10000 | 2 MB |
| LittleFS (partition label `spiffs`) | 0x210000 | 1.875 MB |
| Core dump | 0x3F0000 | 64 KB |

There is one factory application slot, not dual OTA slots. This preserves the 2 MB firmware budget and leaves the rest for the web filesystem. AP firmware updates initially require serial flashing.

## Successful build results

GitHub Actions build [#2](https://github.com/FerdiFuchs64/e-ink/actions/runs/51962027429) established the initial firmware and filesystem sizes. Build [#14](https://github.com/FerdiFuchs64/e-ink/actions/runs/51963392088) includes the FH4R2 boot-memory diagnostic, overlap/size validation and flat flash package.

| Image (build #14) | Size | Result |
|---|---:|---|
| `firmware.bin` | 1,862,432 bytes | Fits 2,097,152-byte app partition |
| `littlefs.bin` | 1,966,080 bytes | Exactly matches filesystem partition |
| `bootloader.bin` | 15,104 bytes | Built |
| `partitions.bin` | 3,072 bytes | Built |

The manifest reports 234,720 bytes free in the app partition and confirms that the LittleFS image is the expected full-partition image. This proves compilation and image sizing only. It does **not** prove that the FH4R2 PSRAM initializes correctly at runtime or that the M3 can transfer an image.

## Flashing

The GitHub Actions artifact is staged as a **flat package**. Extract it into one directory; it contains the four binary files, `manifest.json`, `flash_args.txt` and `flash_command.txt`.

With the AP in its ESP32 download/bootloader mode, replace `PORT` with the serial port, e.g. `/dev/ttyACM0`, then run:

```bash
~/esptool-env/bin/python -m esptool --chip esp32s3 --port PORT --baud 460800 write_flash \
  0x0000 bootloader.bin \
  0x8000 partitions.bin \
  0x010000 firmware.bin \
  0x210000 littlefs.bin
```

The generated `flash_command.txt` uses `python3 -m esptool`; use the command above if esptool is installed in the existing `~/esptool-env` virtual environment. Use the four separate images and offsets rather than writing a padded full-flash image: this preserves the NVS partition and its settings. The command replaces the bootloader, partition table, application and filesystem.

## Hardware validation sequence

1. Boot and verify 4 MB flash detection.
2. Verify 2 MB PSRAM initialization; record the FH4R2 memory diagnostic line.
3. Confirm Wi-Fi and BLE scanning run together.
4. Confirm M3 advertisement discovery.
5. Confirm GATT connection, AvailDataInfo, block requests, data transfer and ACK.
6. Send a test image and verify the physical display refresh.

## M3 protocol status

See the repository-root `AP_PORTING.md`. Source audit shows that the M3 prototype and upstream BLE writer use the same service/characteristic UUID, command IDs, 4 KB block size and 230-byte payload framing. Upstream documentation still lists M3 as unsupported. Real image delivery therefore remains an explicit hardware-validation milestone.


This target is built from the pinned OpenEPaperLink_AP submodule in the root repository. In a fresh clone, run `git submodule update --init --recursive` before following the commands above.
