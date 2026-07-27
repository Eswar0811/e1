from __future__ import annotations

import numpy as np
import pytest

from experiment1.models import CaptureMetadata, DescriptiveStats, RawCapture


def _metadata(bit_length: int = 8) -> CaptureMetadata:
    return CaptureMetadata(board="node01", device_id="ABC123", capture_index=0, bit_length=bit_length)


def test_raw_capture_rejects_bit_length_mismatch() -> None:
    with pytest.raises(ValueError, match="expected 8 bits"):
        RawCapture(bits=np.zeros(4, dtype=np.uint8), metadata=_metadata(bit_length=8))


def test_raw_capture_num_bits_and_to_bytes() -> None:
    capture = RawCapture(bits=np.array([1, 0, 0, 0, 0, 0, 0, 0], dtype=np.uint8), metadata=_metadata())
    assert capture.num_bits == 8
    assert capture.to_bytes() == bytes([0b10000000])


def test_capture_metadata_to_dict_has_expected_keys() -> None:
    meta = _metadata()
    d = meta.to_dict()
    assert d["board"] == "node01"
    assert d["device_id"] == "ABC123"
    assert set(d) == {
        "board",
        "device_id",
        "capture_index",
        "bit_length",
        "firmware_version",
        "git_hash",
        "source",
        "crc32_ok",
        "timestamp",
    }


def test_descriptive_stats_is_a_plain_dataclass() -> None:
    stats = DescriptiveStats(n=1, mean=0.1, median=0.1, std=0.0, minimum=0.1, maximum=0.1, ci_low=0.1, ci_high=0.1)
    assert stats.n == 1
