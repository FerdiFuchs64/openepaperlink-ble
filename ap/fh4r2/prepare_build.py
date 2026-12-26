#!/usr/bin/env python3
"""Prepare the upstream OpenEPaperLink checkout for an ESP32-S3FH4R2 build.

Repository note: the AP source is pinned by the root OpenEPaperLink_AP submodule.

This edits only the checked-out submodule worktree; it does not modify upstream
or commit changes inside the submodule.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "OpenEPaperLink_AP" / "ESP32_AP-Flasher"
INI = PROJECT / "platformio.ini"
MAIN = PROJECT / "src" / "main.cpp"
ENV_NAME = "[env:BLE_ONLY_AP_FH4R2]"
MEMORY_MARKER = "FH4R2 memory diagnostics"
BLE_WRITER = PROJECT / "src" / "ble_writer.cpp"
BLE_FILTER = PROJECT / "src" / "ble_filter.cpp"
BLE_HANDSHAKE_MARKER = "M3 BLE handshake timing"


if not INI.is_file() or not MAIN.is_file():
    raise SystemExit(
        f"OpenEPaperLink source not found at {PROJECT}. "
        "Run: git submodule update --init --recursive"
    )

text = INI.read_text(encoding="utf-8")
if ENV_NAME in text:
    print("FH4R2 PlatformIO environment already present.")
else:
    text += (
        "\n\n; SOLUM M3 BLE-only AP target: ESP32-S3FH4R2 (4 MB QSPI flash + 2 MB QSPI PSRAM).\n"
        "; Inherits the complete upstream BLE-only AP feature set; only memory layout differs.\n"
        f"{ENV_NAME}\n"
        "extends = env:BLE_ONLY_AP\n"
        "board_build.partitions = ../../ble_ap/fh4r2/partitions_4mb.csv\n"
        "board_build.arduino.memory_type = qio_qspi\n"
        "board_build.psram_type = qio\n"
        "board_upload.maximum_size = 2097152\n"
        "board_upload.maximum_ram_size = 327680\n"
        "board_upload.flash_size = 4MB\n"
        "build_flags = ${env:BLE_ONLY_AP.build_flags}\n"
        "    -D ARDUINO_USB_CDC_ON_BOOT=1\n"
        "    -D ARDUINO_USB_MODE=1\n"
    )
    INI.write_text(text, encoding="utf-8")
    print("Added FH4R2 environment with native USB CDC serial enabled.")

main_text = MAIN.read_text(encoding="utf-8")
if MEMORY_MARKER not in main_text:
    needle = "    heap_caps_malloc_extmem_enable(64);"
    if main_text.count(needle) != 1:
        raise SystemExit("Could not locate the unique PSRAM initialization point in upstream main.cpp")
    diagnostic = (
        needle
        + "\n"
        + "    // FH4R2 memory diagnostics: verify the in-package QSPI devices at boot.\n"
        + '    Serial.printf("FH4R2 memory diagnostics: flash=%u psram=%u free_psram=%u free_internal=%u\\r\\n",\n'
        + "                  ESP.getFlashChipSize(), ESP.getPsramSize(), ESP.getFreePsram(), ESP.getFreeHeap());"
    )
    main_text = main_text.replace(needle, diagnostic, 1)
    MAIN.write_text(main_text, encoding="utf-8")
    print("Added FH4R2 runtime memory diagnostics.")
else:
    print("FH4R2 runtime memory diagnostics already present.")

print(f"PlatformIO project: {PROJECT}")
print("Build: pio run -e BLE_ONLY_AP_FH4R2")
print("Filesystem: pio run -e BLE_ONLY_AP_FH4R2 -t buildfs")

# The M3 advertises only during a short check-in window. Do not let a stale
# pending upload trigger a long blind connection attempt that misses that
# window. Retry promptly and keep the GATT setup bounded.
if not BLE_HANDSHAKE_MARKER in BLE_WRITER.read_text(encoding="utf-8"):
    writer_text = BLE_WRITER.read_text(encoding="utf-8")
    replacements = [
        ("#define BLE_CONNECT_TIMEOUT_MS 45000", "#define BLE_CONNECT_TIMEOUT_MS 12000"),
        ("if (BLE_get_attempts(BLE_curr_address) >= 5) {  // 5 tries per display (BLE_connect() resets BLE_err_counter)",
         "if (BLE_get_attempts(BLE_curr_address) >= 50) {  // keep an M3 image queued across several missed check-in windows"),
        ("while (millis() - timeStart <= 5000) {  // We wait for a few seconds as otherwise the connection might not be ready!\n        delay(100);\n    }",
         "while (millis() - timeStart <= 500) {  // onConnect fires when the link is established; allow a short GATT settle.\n        delay(25);\n    }"),
    ]
    for old, new in replacements:
        if old not in writer_text:
            raise SystemExit(f"Could not locate BLE handshake setting: {old[:80]}")
        writer_text = writer_text.replace(old, new, 1)
    writer_text = writer_text.replace(
        "#ifdef HAS_BLE_WRITER",
        "#ifdef HAS_BLE_WRITER\n// M3 BLE handshake timing: shorter bounded connect attempts and prompt retries.",
        1,
    )
    # After the M3 deliberately disconnects without XFC so it can refresh
    # the display, do not leave the AP in UPLOAD for 30 seconds. Return to
    # IDLE quickly and retry the still-pending image on the next M3 advert.
    atc_marker = "case BLE_MAIN_STATE_ATC_BLE_OEPL_UPLOAD: {"
    if atc_marker not in writer_text:
        raise SystemExit("Could not locate ATC BLE upload state for deferred-ACK retry")
    writer_before, writer_after = writer_text.split(atc_marker, 1)
    old_disconnect_wait = "if (millis() - BLE_last_notify > 30000) {  // Something odd, better reset connection!"
    if old_disconnect_wait not in writer_after:
        raise SystemExit("Could not locate ATC BLE upload disconnect wait")
    writer_after = writer_after.replace(
        old_disconnect_wait,
        "if (millis() - BLE_last_notify > 5000) {  // M3 deferred image ACK: return to pending retry quickly",
        1,
    )
    writer_text = writer_before + atc_marker + writer_after
    BLE_WRITER.write_text(writer_text, encoding="utf-8")
    filter_text = BLE_FILTER.read_text(encoding="utf-8")
    old_retry = "#define BLE_RETRY_WAIT_MS 30000"
    if old_retry not in filter_text:
        raise SystemExit("Could not locate BLE retry backoff in ble_filter.cpp")
    filter_text = filter_text.replace(old_retry, "#define BLE_RETRY_WAIT_MS 1000", 1)
    BLE_FILTER.write_text(filter_text, encoding="utf-8")
    print("Applied M3 BLE handshake timing: 12 s connect guard, 500 ms GATT settle, 1 s retry, 5 s deferred-ACK reconnect.")
else:
    print("M3 BLE handshake timing already applied.")
