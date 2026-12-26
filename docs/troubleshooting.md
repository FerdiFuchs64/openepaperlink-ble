# Troubleshooting

Capture the AP USB serial log and the M3 UART log together. The M3 UART is 115200 baud and is forwarded through ESP32-S3 GPIO3 RX.

## M3 does not find the AP

- Confirm the AP is powered, booted and BLE scanning.
- Confirm the M3 is running the BLE build, not the original 802.15.4 firmware.
- Confirm periodic advertising is occurring. The M3 is a BLE Peripheral; the AP is Central.
- Confirm company ID/manufacturer data and address identity. The BLE family suffix is 0x1337.
- The AP normally connects only when a pending image/command exists. Advertising without a connection is expected while idle.

## AP reports no tag / tag is offline

- Check the AP's tag list and serial log.
- Verify the M3 address/ID in advertisement data matches the AP's BLE-family tag identity.
- Do not expect a continuous connection; the tag sleeps between check-ins.
- Check whether the AP is retrying pending uploads rather than expiring the queue.

## AvailDataInfo received, then immediate transfer ACK, but no block request

This was a known failure signature during development:

~~~text
OEPL BLE AP connected
OEPL BLE: AvailDataInfo received
BLE DIAG: AvailDataInfo type=0x30 size=907 argument=0x01 next=0
OEPL BLE: transfer ACK
~~~

Datatype 0x30 is an image payload type, not a no-update marker. The tag patch in the latest candidate defers the AP transfer acknowledgement until after the image has been stored, validated and drawn. It then acknowledges the already-drawn version on a later check-in. This protects the AP queue if the display refresh is interrupted. Build #84 contains this candidate change; it has not yet been confirmed on hardware in the migration notes.

## Image transfer stops part-way

- Check ATT MTU (247) and the 230-byte chunk size.
- Check block number, partial ACK/error responses and the 4 KiB block/checksum logic.
- The BLE receive timeout is longer than the original 802.15.4 timeout.
- Check AP retry timing against the M3's short advertising/check-in window.
- Do not change multiple retry timers at once; log each test's firmware build IDs.

## Images containing red do not refresh

The Newton M3 uses two framebuffer planes (black/white and red). The upstream SSD controller fast-diff path reads the old red plane back from controller RAM and attempts a partial update only when red pixels are unchanged. A red-plane change must fall back to a complete two-plane refresh.

The BLE build disables this fast-diff optimization, forcing the normal full-frame path. In addition, the BLE patch now checks that the second zlib decoder for the red plane actually opens. Upstream previously ignored this return value; if the decoder failed, drawing could continue with an invalid red-plane stream. A failed red-plane decoder now aborts the draw, which intentionally prevents the deferred AP ACK and leaves the image queued for retry. The normal upstream behavior remains unchanged in non-BLE builds.

The UART log should also contain:

~~~text
BLE DIAG: BWR image decoder ready width=384 height=168 bpp=2
~~~

If it instead reports `red-plane zlib stream open FAILED`, the failure is in opening the second decompression stream, before the panel refresh.

The UART log should contain:

~~~text
BLE DIAG: M3 BWR fast diff disabled; use full two-plane refresh
~~~

This confirms that the BLE build took the full-refresh path; it does not by itself prove the panel completed the refresh. If red images still fail, capture the M3 UART from this line through `new image refresh returned`, plus the AP log.

## Transfer succeeds but the display does not update

- Check that the tag wrote the image to SPI flash and validated it.
- Confirm BLE is stopped before the display refresh and that the display refresh function returns.
- Check the M3 log for the cached/new image refresh messages.
- Verify that the AP does not receive a transfer ACK before the display has refreshed.

## M3 reboots or BLE stack fails to restart

- The Nordic S112 SoftDevice owns reserved interrupt priorities and resources. The current code normalizes enabled IRQ priorities before SoftDevice startup and stops BLE cleanly before image refresh.
- RTC0 is reserved by S112; do not reintroduce a wait that depends on a disabled RTC0 interrupt.
- Keep the MBR/S112/application memory map and RAM origin aligned with the pinned S112 7.2.0 build.

## AP boots but PSRAM / filesystem fails

- Confirm the exact FH4R2 target and 4 MB partition map.
- Do not use the generic 16 MB / 8 MB Octal-SPI BLE_ONLY_AP environment.
- Read the FH4R2 memory diagnostics line at boot.
- The filesystem image is expected to fill the LittleFS partition exactly; the validator checks this.

### M3 LED command is acknowledged but no LED flashes

The AP sends LED patterns as BLE command 21 with the original 12-byte
`struct ledFlash` payload. The M3 should log:

```
OEPL BLE: AvailDataInfo received (DATATYPE_COMMAND_DATA)
```

The shared OEPL handler acknowledges it with BLE command 199. The upstream M3 driver
plays the pattern during normal sleep intervals; a short requested sleep
(under two seconds) is intentionally not used for flashing. Check that the
pattern has `mode = 1`, at least one nonzero flash count, and a nonzero RGB332
color. A button press cancels a repeating pattern by design.

The BLE command path is new and requires physical M3 validation; an AP-side
acknowledgement alone does not prove that the LED emitted light.
