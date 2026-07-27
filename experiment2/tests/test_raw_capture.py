from __future__ import annotations

from pathlib import Path

import pytest

from experiment2.raw_capture import NoCaptureDataError, load_all_raw_captures, load_raw_captures


def _write_synthetic_capture(path: Path, rows: list[tuple[int, int, str, int, float, float, float, float, float]]) -> None:
    lines = ["\x00\x01garbage-serial-framing-bytes\x02"]  # junk prefix, like a real capture
    lines += [
        f"junk{'CSV,' + ','.join(str(v) for v in row)}" for row in rows
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def test_parses_real_ascon_captures():
    df = load_raw_captures("experiment2/results", "ascon")
    assert len(df) > 0
    assert set(df.columns) >= {"timestamp", "primitive", "iteration", "voltage", "current", "power", "energy", "duration", "node"}
    assert (df["primitive"] == "ascon").all()


def test_unit_conversion_from_microjoules_and_microseconds(tmp_path: Path):
    node_file = tmp_path / "node1_ascon.csv"
    _write_synthetic_capture(node_file, [(0, 1000, "ascon", 0, 4.5, 0.01, 0.045, 10.0, 100.0)])

    df = load_raw_captures(tmp_path, "ascon")

    assert len(df) == 1
    row = df.iloc[0]
    assert row["energy"] == pytest.approx(10.0 / 1e6)
    assert row["duration"] == pytest.approx(100.0 / 1e6)
    assert row["voltage"] == pytest.approx(4.5)
    assert row["node"] == "node1"


def test_missing_primitive_raises(tmp_path: Path):
    with pytest.raises(NoCaptureDataError):
        load_raw_captures(tmp_path, "nonexistent")


def test_load_all_raw_captures_skips_missing_primitives_without_raising():
    captures = load_all_raw_captures("experiment2/results")
    assert set(captures.keys()) <= {"idle", "puf", "ascon", "ecdh"}
    assert len(captures) > 0
    for df in captures.values():
        assert len(df) > 0
