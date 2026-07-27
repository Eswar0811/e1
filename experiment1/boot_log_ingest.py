"""Experiment 1 -- ingest a real-hardware serial console dump into raw captures.

The boards were bench-captured by logging the *entire* USB serial console
(boot ROM banner, ``INFO``/``WARN`` firmware chatter, and repeated
``BEGIN_CAPTURE``/``END_CAPTURE`` frames -- one per physical power cycle) to
a single text file per board (``node1_boot.csv``, ``node2_boot.csv``,
``node3_boot.csv``). This is the same wire protocol
:class:`experiment1.capture.SerialSRAMSource` parses live over a serial
port, except the SRAM payload for each frame arrives as a multi-line
``DATA_BEGIN``/hex.../``DATA_END`` block rather than a single ``DATA=<hex>``
line -- so it needs its own file-based parser rather than going through
:class:`~experiment1.capture.SerialSRAMSource`.

The firmware itself never counts captures across power cycles (every frame
reports ``CAPTURE=0`` -- see ``firmware/experiment1_sender.ino``), so this
module assigns the authoritative sequential ``capture_index`` from frame
order in the log, exactly as :class:`experiment1.capture.SRAMCapture` does
for a live serial session.
"""

from __future__ import annotations

import zlib
from pathlib import Path

import numpy as np

from experiment1.models import CaptureMetadata, RawCapture

_BEGIN = "BEGIN_CAPTURE"
_END = "END_CAPTURE"
_DATA_BEGIN = "DATA_BEGIN"
_DATA_END = "DATA_END"
_REQUIRED_FIELDS = ("DEVICE_ID", "TIMESTAMP", "CAPTURE", "FW_VERSION", "GIT_HASH", "BIT_LENGTH", "CRC32")


class BootLogParseError(RuntimeError):
    """Raised when a capture frame in a boot log is malformed."""


def parse_boot_log(path: Path | str, board: str) -> list[RawCapture]:
    """Extract every ``BEGIN_CAPTURE``/``END_CAPTURE`` frame from a raw serial
    console dump, in file order. Non-frame lines (boot ROM banner, ``INFO``
    logging) are skipped while scanning for the next ``BEGIN_CAPTURE``, so
    this is robust to log chatter around each frame -- the same tolerance
    :class:`experiment1.capture.SerialSRAMSource` has for a live port.
    """
    path = Path(path)
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()

    captures: list[RawCapture] = []
    capture_index = 0
    i = 0
    n = len(lines)
    while i < n:
        if lines[i].strip() != _BEGIN:
            i += 1
            continue
        i += 1

        fields: dict[str, str] = {}
        data_chunks: list[str] = []
        in_data = False
        frame_closed = False
        while i < n:
            line = lines[i].strip()
            i += 1
            if line == _DATA_BEGIN:
                in_data = True
                continue
            if line == _DATA_END:
                in_data = False
                continue
            if in_data:
                if line:
                    data_chunks.append(line)
                continue
            if line == _END:
                frame_closed = True
                break
            if not line:
                continue
            if "=" not in line:
                raise BootLogParseError(f"{path}: malformed capture line (expected KEY=VALUE): {line!r}")
            key, _, value = line.partition("=")
            fields[key] = value
        if not frame_closed:
            raise BootLogParseError(f"{path}: frame {capture_index} never reached {_END} before EOF")

        missing = [f for f in _REQUIRED_FIELDS if f not in fields]
        if missing:
            raise BootLogParseError(f"{path}: frame {capture_index} missing required field(s): {missing}")
        if not data_chunks:
            raise BootLogParseError(f"{path}: frame {capture_index} has no {_DATA_BEGIN}/{_DATA_END} payload")

        bit_length = int(fields["BIT_LENGTH"])
        expected_byte_count = bit_length // 8
        raw_bytes = bytes.fromhex("".join(data_chunks))
        if len(raw_bytes) != expected_byte_count:
            raise BootLogParseError(
                f"{path}: frame {capture_index} expected {expected_byte_count} bytes of SRAM data, "
                f"got {len(raw_bytes)}"
            )

        expected_crc = int(fields["CRC32"], 16)
        actual_crc = zlib.crc32(raw_bytes)
        crc_ok = expected_crc == actual_crc

        bits = np.unpackbits(np.frombuffer(raw_bytes, dtype=np.uint8))
        metadata = CaptureMetadata(
            board=board,
            device_id=fields["DEVICE_ID"],
            capture_index=capture_index,
            bit_length=bit_length,
            firmware_version=fields["FW_VERSION"],
            git_hash=fields["GIT_HASH"],
            source="serial-log-replay",
            crc32_ok=crc_ok,
            timestamp=fields["TIMESTAMP"],
        )
        captures.append(RawCapture(bits=bits, metadata=metadata))
        capture_index += 1

    if not captures:
        raise BootLogParseError(f"{path}: no {_BEGIN}/{_END} frames found")
    return captures
