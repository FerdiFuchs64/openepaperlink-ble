# Home Assistant integration

## Architecture

Home Assistant does not speak BLE to the Newton M3. It connects over the local network to the OpenEPaperLink access point; the AP handles BLE scanning, connection scheduling and image delivery:

~~~text
Home Assistant
    | local network / OEPL AP API
    v
ESP32-S3FH4R2 (OpenEPaperLink BLE-only AP)
    | Bluetooth Low Energy
    v
SOLUM Newton M3
~~~

## Setup outline

1. Flash and boot the BLE-only FH4R2 AP firmware.
2. Connect the AP to the same LAN as Home Assistant and note its IP address.
3. Install the OpenEPaperLink Home Assistant integration using its current upstream installation instructions.
4. Add the AP by discovery or manual address, depending on the integration version.
5. Confirm the AP itself is reachable and the M3 appears in the AP tag list before diagnosing Home Assistant.
6. Once the tag is represented in the AP API, test an image update from the OEPL AP UI and then from Home Assistant.

Upstream integration: https://github.com/OpenEPaperLink/Home_Assistant_Integration

## Important project-specific caveat

The integration only works if this custom AP build exposes the same OEPL API and tag records expected by the integration. A successful BLE advertisement or GATT connection alone does not prove that the Home Assistant integration can see or update the M3. First verify tag discovery and image delivery in the AP web interface.

The AP's BLE connection is intentionally opportunistic: the tag advertises during periodic check-in windows and the AP connects when an image or command is pending. A tag may therefore be listed as temporarily offline between check-ins. Do not assume a permanent BLE connection is required.

## Suggested first test

- Add the AP to Home Assistant.
- Confirm the AP device and tag entities are created.
- Trigger one simple text/image update.
- Compare the Home Assistant result with the AP UI and both serial logs.
- Record the tag ID, AP firmware build and M3 firmware build with every test.
