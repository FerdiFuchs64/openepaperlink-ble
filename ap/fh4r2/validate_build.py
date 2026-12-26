#!/usr/bin/env python3
"""Validate and stage the ESP32-S3FH4R2 BLE-only AP flash images."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "OpenEPaperLink_AP" / "ESP32_AP-Flasher" / ".pio" / "build" / "BLE_ONLY_AP_FH4R2"
PARTITIONS = ROOT / "ble_ap" / "fh4r2" / "partitions_4mb.csv"
OUT = ROOT / "ble_ap" / "fh4r2" / "build-output"


def parse_int(value: str) -> int:
    return int(value.strip(), 0)


def main() -> None:
    if not BUILD.is_dir():
        raise SystemExit(f"Build directory not found: {BUILD}")

    parts: dict[str, tuple[int, int]] = {}
    with PARTITIONS.open(newline="", encoding="utf-8") as handle:
        for row in csv.reader(line for line in handle if not line.lstrip().startswith("#")):
            if not row or len(row) < 5:
                continue
            name, _ptype, _subtype, offset, size = (item.strip() for item in row[:5])
            parts[name] = (parse_int(offset), parse_int(size))

    if not {"nvs", "phy_init", "factory", "spiffs", "coredump"}.issubset(parts):
        raise SystemExit("Partition table is missing one or more required FH4R2 partitions")

    files = {
        "bootloader": BUILD / "bootloader.bin",
        "partitions": BUILD / "partitions.bin",
        "firmware": BUILD / "firmware.bin",
        "littlefs": BUILD / "littlefs.bin",
    }
    for path in files.values():
        if not path.is_file():
            raise SystemExit(f"Required build output missing: {path}")

    app_offset, app_capacity = parts["factory"]
    fs_offset, fs_capacity = parts["spiffs"]
    app_size = files["firmware"].stat().st_size
    fs_size = files["littlefs"].stat().st_size
    if app_size > app_capacity:
        raise SystemExit(f"Firmware too large: {app_size} > {app_capacity} bytes")
    if fs_size > fs_capacity:
        raise SystemExit(f"LittleFS image too large: {fs_size} > {fs_capacity} bytes")
    if fs_size != fs_capacity:
        raise SystemExit(
            f"LittleFS image size ({fs_size}) does not match partition size ({fs_capacity}); "
            "refusing to package an ambiguous image."
        )

    flash_size = 4 * 1024 * 1024
    ranges = sorted((offset, offset + capacity, name) for name, (offset, capacity) in parts.items())
    for offset, end, name in ranges:
        if offset < 0 or end > flash_size or end <= offset:
            raise SystemExit(f"Partition {name} has an invalid range: 0x{offset:x}-0x{end:x}")
    for previous, current in zip(ranges, ranges[1:]):
        if previous[1] > current[0]:
            raise SystemExit(f"Partitions overlap: {previous[2]} and {current[2]}")

    OUT.mkdir(parents=True, exist_ok=True)
    for stale in OUT.iterdir():
        if stale.is_file():
            stale.unlink()

    for path in files.values():
        shutil.copy2(path, OUT / path.name)

    manifest = {
        "target": "ESP32-S3FH4R2",
        "flash_bytes": flash_size,
        "psram_bytes": 2 * 1024 * 1024,
        "layout": {
            "bootloader": {"offset": 0, "image_bytes": files["bootloader"].stat().st_size},
            "partitions": {"offset": 0x8000, "image_bytes": files["partitions"].stat().st_size},
            "factory": {"offset": app_offset, "partition_bytes": app_capacity, "image_bytes": app_size},
            "spiffs_littlefs": {
                "offset": fs_offset,
                "partition_bytes": fs_capacity,
                "image_bytes": fs_size,
                "image_fills_partition": fs_size == fs_capacity,
            },
        },
        "free_factory_bytes": app_capacity - app_size,
        "note": "The LittleFS binary is a full-size partition image. Flash the four images at their listed offsets to preserve NVS.",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (OUT / "flash_args.txt").write_text(
        "0x0000 bootloader.bin\n"
        "0x8000 partitions.bin\n"
        f"0x{app_offset:06x} firmware.bin\n"
        f"0x{fs_offset:06x} littlefs.bin\n",
        encoding="utf-8",
    )
    (OUT / "flash_command.txt").write_text(
        "python3 -m esptool --chip esp32s3 --port PORT --baud 460800 write_flash \\\n"
        "  0x0000 bootloader.bin \\\n"
        "  0x8000 partitions.bin \\\n"
        f"  0x{app_offset:06x} firmware.bin \\\n"
        f"  0x{fs_offset:06x} littlefs.bin\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest, indent=2))
    print(f"Staged flat flash package: {OUT}")


if __name__ == "__main__":
    main()
