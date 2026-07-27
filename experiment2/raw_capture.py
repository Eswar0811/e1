"""Parses experiment2's real per-node hardware capture files.

``experiment2/results/node{1,2,3}_{idle,puf,ascon,ecdh}.csv`` are raw
serial captures of ``experiment2_sender.ino``'s
``Serial.printf("CSV,seq,timestamp,primitive,iteration,voltage,current,
power,energy_uJ,duration_us")`` lines from real board runs -- each line
carries some leading serial-framing junk bytes before the ``CSV,`` tag
(baud-rate glitches / partial frames), and the files predate
:class:`experiment2.analyzer.PrimitiveAnalyzer`'s clean ``{primitive}.csv``
naming convention (that class expects one file per primitive, not one per
node), so they can't be fed to it directly.

This module is the single place that bridges that gap: :func:`load_raw_captures`
regex-extracts the ``CSV,...`` payload from every line (ignoring any prefix),
converts units to match :data:`experiment2.models.FIELDS` exactly (µJ -> J,
µs -> s) so the result plugs straight into
:func:`experiment2.analyzer.describe` and every other Experiment 2
statistics/plotting function unchanged, and keeps a ``node`` column so
per-board provenance isn't lost.

Both :mod:`experiment2.analysis` (this package's own real-hardware analysis
pipeline) and :mod:`experiment4.crypto.experiment2_energy` (Experiment 4's
real-measured-timing model) call this -- neither re-implements the parsing.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

RAW_PRIMITIVES: tuple[str, ...] = ("idle", "puf", "ascon", "ecdh")

_CSV_LINE = re.compile(
    r"CSV,(-?\d+),(-?\d+),(\w+),(-?\d+),([\d.]+),([\d.]+),([\d.]+),([\d.]+),([\d.]+)"
)
_RAW_COLUMNS = ("seq", "timestamp", "primitive", "iteration", "voltage", "current", "power", "energy_uJ", "duration_us")


class NoCaptureDataError(FileNotFoundError):
    """Raised when no parsable rows exist for a requested primitive."""


def _parse_files(paths: list[Path]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for path in paths:
        # Real serial captures aren't guaranteed valid UTF-8 (baud glitches,
        # truncated frames) -- replace, don't fail, then let the regex
        # simply not match whatever garbage that produces.
        text = path.read_bytes().decode("utf-8", errors="replace")
        node = path.stem.split("_", 1)[0]  # "node1_ascon" -> "node1"
        for line in text.splitlines():
            match = _CSV_LINE.search(line)
            if not match:
                continue
            values = match.groups()
            row = dict(zip(_RAW_COLUMNS, values, strict=True))
            row["node"] = node
            rows.append(row)
    return pd.DataFrame(rows)


def load_raw_captures(results_dir: Path | str, primitive: str) -> pd.DataFrame:
    """Real hardware capture rows for ``primitive`` ("idle"/"puf"/"ascon"/"ecdh"),
    aggregated across every ``node*_<primitive>.csv`` file under ``results_dir``.

    Returns a DataFrame with :data:`experiment2.models.FIELDS`'s exact column
    names (SI units: ``energy`` in J, ``duration`` in s) plus a ``node``
    column -- interoperable with :class:`experiment2.analyzer.PrimitiveAnalyzer`
    and every ``experiment2.plots`` function unchanged.
    """
    results_dir = Path(results_dir)
    paths = sorted(results_dir.glob(f"node*_{primitive}.csv"))
    raw = _parse_files(paths)
    if raw.empty:
        raise NoCaptureDataError(f"no parsable {primitive!r} rows under {results_dir}/node*_{primitive}.csv")

    df = pd.DataFrame(
        {
            "timestamp": raw["timestamp"].astype(float),
            "primitive": raw["primitive"].astype(str),
            "iteration": raw["iteration"].astype(int),
            "voltage": raw["voltage"].astype(float),
            "current": raw["current"].astype(float),
            "power": raw["power"].astype(float),
            "energy": raw["energy_uJ"].astype(float) / 1e6,
            "duration": raw["duration_us"].astype(float) / 1e6,
            "node": raw["node"],
        }
    )
    return df


def load_all_raw_captures(
    results_dir: Path | str, primitives: tuple[str, ...] = RAW_PRIMITIVES
) -> dict[str, pd.DataFrame]:
    """``{primitive: DataFrame}`` for every primitive in ``primitives`` that
    has at least one parsable capture file; primitives with none are omitted
    (not raised) so a partial dataset (e.g. no ``node3_ecdh.csv``) still works.
    """
    result: dict[str, pd.DataFrame] = {}
    for primitive in primitives:
        try:
            result[primitive] = load_raw_captures(results_dir, primitive)
        except NoCaptureDataError:
            continue
    return result
