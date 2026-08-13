#!/usr/bin/env python3

import json
import re
import sys
import zlib
from pathlib import Path

if len(sys.argv) != 3:
    print("Usage:")
    print("python3 tools/convert_capture_log.py <capture_log> <output_dir>")
    sys.exit(1)

log_file = Path(sys.argv[1])
out_dir = Path(sys.argv[2])

out_dir.mkdir(parents=True, exist_ok=True)

text = log_file.read_text(errors="ignore")

pattern = re.compile(
    r"BEGIN_CAPTURE\s*"
    r"DEVICE_ID=(.*?)\s*"
    r"TIMESTAMP=(.*?)\s*"
    r"CAPTURE=(.*?)\s*"
    r"FW_VERSION=(.*?)\s*"
    r"GIT_HASH=(.*?)\s*"
    r"BIT_LENGTH=(.*?)\s*"
    r"DATA_BEGIN\s*"
    r"(.*?)"
    r"DATA_END\s*"
    r"CRC32=(.*?)\s*"
    r"END_CAPTURE",
    re.S,
)

matches = list(pattern.finditer(text))

if not matches:
    print("ERROR: No capture blocks found.")
    sys.exit(1)

print(f"Found {len(matches)} captures")

for idx, m in enumerate(matches):

    device_id = m.group(1).strip()
    timestamp = m.group(2).strip()
    device_capture_counter = int(m.group(3).strip())
    fw = m.group(4).strip()
    git = m.group(5).strip()
    bit_length = int(m.group(6).strip())
    crc32_expected = int(m.group(8).strip(), 16)

    hexdata = re.sub(r"\s+", "", m.group(7))

    raw = bytes.fromhex(hexdata)

    expected = bit_length // 8

    if len(raw) != expected:
        raise RuntimeError(
            f"Capture {idx}: "
            f"{len(raw)} bytes != expected {expected}"
        )

    crc32_actual = zlib.crc32(raw)
    if crc32_actual != crc32_expected:
        raise RuntimeError(
            f"Capture {idx}: CRC32 mismatch -- "
            f"log says {crc32_expected:08X}, computed {crc32_actual:08X}"
        )

    # device_capture_counter (the firmware's own CAPTURE= field) is not a
    # sequential index -- the board never persists it across power cycles
    # (see sender_exp4_capture.ino's header), so every block reads CAPTURE=0.
    # idx (this block's position in the log, i.e. boot order) is the real
    # sequential index -- same role experiment1.capture.SRAMCapture plays
    # when driving the board live over serial instead of replaying a log.
    bin_path = out_dir / f"capture_{idx:04d}.bin"

    json_path = out_dir / f"capture_{idx:04d}.json"

    bin_path.write_bytes(raw)

    meta = {
        "board": out_dir.name,
        "device_id": device_id,
        "capture_index": idx,
        "device_capture_counter": device_capture_counter,
        "bit_length": bit_length,
        "firmware_version": fw,
        "git_hash": git,
        "source": "serial-log-replay",
        "crc32_ok": True,
        "timestamp": timestamp,
    }

    json_path.write_text(
        json.dumps(meta, indent=2),
        encoding="utf-8",
    )

print()
print("Done.")
print(f"Wrote {len(matches)} capture files to")
print(out_dir)