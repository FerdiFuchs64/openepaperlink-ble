# SOLUM Newton M3 – BLE-only OpenEPaperLink prototype

> Historical porting notes consolidated from the original e-ink repository. The active, consolidated project branch is `main` in `FerdiFuchs64/openepaperlink-ble`; references to `ble-port-prototype` describe the original development branch.

Branch: `ble-port-prototype`

These notes describe the original nRF52811 BLE port and the safer ESP32-S3 SWD flashing path. The consolidated repository pins the tag source as a submodule. Device-specific flash/UICR backups were deliberately not copied into this repository; retain any personal recovery dumps offline.

## Build status

- nRF52811 application build: **successful** (GitHub Actions run [51943523057](https://github.com/FerdiFuchs64/e-ink/actions/runs/51943523057)).
- ESP32-S3 SWD flasher build: **successful** (GitHub Actions run [51938634577](https://github.com/FerdiFuchs64/e-ink/actions/runs/51938634577)).
- The nRF52811 ELF contains a strong `SWI2_EGU2_IRQHandler` symbol; the SoftDevice event handler is not left at the weak startup default.
- Application is linked at `0x19000`; MBR + S112 occupy the lower region. The linker reserves RAM from `0x20002000` for the configured S112 stack/MTU. Application image is 47,440 bytes; the combined raw image is 149,840 bytes. The linked vector table points to the strong `SWI2_EGU2_IRQHandler` handler.
- Combined raw image SHA-256: `e3455813f8cb0b37e3fbfd5da26476f762ab2ac112ebf5089af124217ca9f5b2` (UICR excluded).
- This early build record was CI-only. A later Build #75 was flashed to the physical M3 and the user confirmed that an image was drawn. The newer Build #84 / consolidated-repo Build #4 are candidates, not a production release.

## BLE transport

- Tag: BLE Peripheral using Nordic S112 7.2.0.
- AP: BLE Central using OpenEPaperLink `ATC_BLE_OEPL`.
- Manufacturer/company ID: `0x1337`.
- Service UUID and characteristic UUID: `0x1337`.
- Manufacturer data format version: 2.
- BLE-family OEPL identity suffix: `0x1337` (the tag's internal 64-bit address is adjusted to match the AP's manufacturer-data identity).
- M3 BWR 2.9-inch hardware type: `0x0033`.

The BLE-family suffix changes the tag's OEPL identity compared with its original 802.15.4 address (whose final two bytes are zero). The AP/server will therefore see the BLE tag as a new identity; this is intentional and required by the current `ATC_BLE_OEPL` filter.
- ATT MTU: 247; OEPL block payloads are transferred in 230-byte packets, with the existing 4 KiB block/checksum logic retained. The BLE block receive timeout is extended to 8 seconds (the original 802.15.4 timeout was only 280 ms).
- Display drivers, SPI flash storage, and the existing power-management code are retained. The 802.15.4 radio implementation is replaced by BLE transport stubs.
- Firmware-over-the-air updates are deliberately disabled in this first prototype. Image/data transfer is the target.

The BLE app writes UART diagnostics at 115200 baud. Expected messages include:

- `S112 BLE stack enabled; event IRQ active`
- `OEPL BLE advertising started`
- `OEPL BLE AP connected`
- `OEPL BLE: AvailDataInfo received`
- `OEPL BLE: request block N`
- `OEPL BLE: block received N`
- `OEPL BLE: transfer ACK`

The AP normally connects only when an image/data update is pending. An advertisement without a connection is therefore not, by itself, a failure.

## Artifacts

Download the build artifacts from the linked Actions runs:

- [nRF52811 BLE firmware package](https://github.com/FerdiFuchs64/e-ink/actions/runs/51943523057) – includes `nrf52811-m3-ble-full.bin`, `nrf52811-m3-ble-full.hex`, the application ELF/HEX/BIN, and source/build metadata.
- [ESP32-S3 SWD flasher + SPIFFS UI](https://github.com/FerdiFuchs64/e-ink/actions/runs/51938634577) – includes `firmware.bin`, `bootloader.bin`, `partitions.bin`, and `spiffs.bin`.

### Flash the updated ESP32-S3 SWD flasher

The SWD flasher build uses the repository's 4 MiB partition layout (the board may physically have more flash). With the artifact files in one directory, flash them at these offsets:

| File | Offset |
|---|---:|
| `bootloader.bin` | `0x0000` |
| `partitions.bin` | `0x8000` |
| `firmware.bin` | `0x10000` |
| `spiffs.bin` | `0x140000` |

Example:

```bash
esptool.py --chip esp32s3 --port <ESP32-S3-port> --baud 921600 write_flash \
  0x0000 bootloader.bin \
  0x8000 partitions.bin \
  0x10000 firmware.bin \
  0x140000 spiffs.bin
```

### Flash the M3 BLE image with the ESP32-S3 SWD flasher

1. Connect the M3 through SWD and establish/unlock the target as usual.
2. In the updated web UI, use **“Erase code flash only (UICR preserved)”**.
3. Upload `nrf52811-m3-ble-full.bin` using offset `0x00000`.
4. Reset the M3.
5. Keep M3 TX connected to the ESP32-S3 UART RX (GPIO3) with common ground and inspect the 115200-baud diagnostics.
6. Queue a test image in OpenEPaperLink on the BLE-only AP. The first useful milestone is seeing the AP connect and `AvailDataInfo received`; then confirm block requests/receives and the display refresh.

**Do not use either button labelled “Full erase (incl. UICR)”.** The M3's UICR contains device-specific configuration. The new code-flash erase iterates only over the nRF52811 code-flash pages and leaves UICR untouched. The combined M3 image also contains no UICR records.

The combined image includes the MBR/S112 image and the application. The S112 HEX supplied by Nordic already contains its matching MBR v2.4.1; it is merged only once. The existing M3 bootloader is replaced, so firmware OTA is unavailable in this prototype. The original development repository contained `full_flash.bin` and `full_uicr.bin` recovery dumps. They were intentionally excluded from this public-facing project repository; keep your own device-specific backups in a secure offline location.

## Hardware validation and flashing caution

Build #75 is the last explicitly hardware-confirmed M3 baseline and successfully drew an image. The newer deferred-ACK/retry candidate must still be validated on the physical M3/AP pair. Flashing any BLE image replaces the existing bootloader and disables the original OTA update route. Use SWD and **Erase code flash only (UICR preserved)**; never use Full erase (incl. UICR). The remaining validation is repeatable image delivery across multiple check-in cycles, including block transfer, display refresh and deferred ACK.


## Later hardware/build status (2026-12-26)

- Build #75 (`afdf04d35cbfb99bb69d9d0fc0f61a6fb19995f7`, Actions run `51978880436`) was flashed to the physical Newton M3; the user confirmed that it drew an image. This is the last explicitly hardware-confirmed M3 build.
- Build #84 (`73f787400829ad8fdff9f67ba0310c34cfd542b1`, Actions run `51987562873`) adds deferred image acknowledgement and fixed recurring retries. CI succeeded; hardware validation is pending.
- The deferred-ACK change addresses a failure signature where the AP received an immediate transfer ACK after AvailDataInfo without a block request. The candidate now delays ACK until after display refresh and acknowledges the already-drawn version at a later check-in. Treat it as unverified until tested on the physical pair.

## Native OpenEPaperLink BLE commands

The M3 BLE peripheral accepts the command frames emitted by the official AP
implementation. The tag translates supported BLE command IDs into the existing
OEPL `DATATYPE_COMMAND_DATA` handler; command semantics stay in the upstream
`executeCommand()` and `setled()` implementations.

| BLE command | AP operation | M3 handling |
|---:|---|---|
| 10 | Reset settings (requires payload `12 34`) | `CMD_DO_RESET_SETTINGS` |
| 20 | Deep sleep | `CMD_DO_DEEPSLEEP` |
| 21 | LED pattern (original 12-byte `struct ledFlash`) | `setled()` |
| 23 | Reboot | `CMD_DO_REBOOT` |
| 100 | Original `AvailDataInfo` frame | Shared OEPL data/command handler |

The tag replies through the BLE transfer-ACK frame (command 199). Custom-MAC command 9 is deliberately not mapped: the pinned upstream M3 `executeCommand()` has no implementation for argument `0x23`, so acknowledging it as if it were supported would be misleading. The AP's
command state accepts the notification as command delivery confirmation. For
LED patterns, the original M3 driver runs the three color groups, repeat and
duration rules, and button-cancel behavior during normal sleep intervals
(`sleepForMs() -> ledSleep()`); no always-on CPU loop is added.

The BLE build also reduces the decompressed line cache from 1024 to 256 bytes.
That is sufficient for the M3's 48-byte image scanlines and leaves more SRAM for
the two simultaneous BWR decompression contexts required by the red plane.

CI success is not hardware validation. Test LED patterns and the native
commands on the physical M3 before treating them as confirmed.
