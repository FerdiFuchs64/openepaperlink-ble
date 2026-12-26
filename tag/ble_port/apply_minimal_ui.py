#!/usr/bin/env python3
"""Replace optional full-screen illustrations with no-op hooks for the BLE prototype.

The M3 tag's display driver, image decoder, SPI flash, overlays and normal image
rendering remain unchanged. Only the startup/help illustrations are removed.
"""
from pathlib import Path
import re
import sys

source = Path(sys.argv[1])
text = source.read_text(encoding="utf-8")
functions = (
    "showSplashScreen",
    "showApplyUpdate",
    "showScanningWindow",
    "showAPFound",
    "showNoAP",
    "showLongTermSleep",
)

for name in functions:
    pattern = re.compile(r"(?m)^void\s+" + re.escape(name) + r"\s*\([^)]*\)\s*\{")
    match = pattern.search(text)
    if not match:
        raise SystemExit(f"Could not find function {name} in {source}")
    start = match.start()
    brace = text.find("{", match.start(), match.end())
    depth = 0
    end = None
    for pos in range(brace, len(text)):
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                end = pos + 1
                break
    if end is None:
        raise SystemExit(f"Unbalanced function body for {name}")
    replacement = f"void {name}() {{\n    // Optional illustration omitted in the BLE-only memory profile.\n}}"
    text = text[:start] + replacement + text[end:]

source.write_text(text, encoding="utf-8")
print("Minimal UI profile applied:", ", ".join(functions))
