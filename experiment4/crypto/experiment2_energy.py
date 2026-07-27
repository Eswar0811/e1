"""Real per-primitive energy/timing figures from experiment2's actual
measured benchmark logs -- not hand-typed estimates.

Parsing ``experiment2/results/node{1,2,3}_{ascon,ecdh,puf,idle}.csv``
(raw serial captures -- see :mod:`experiment2.raw_capture`'s docstring for
the exact format and why they need a dedicated parser) is entirely
delegated to :func:`experiment2.raw_capture.load_raw_captures`, which
Experiment 2's own real-hardware analysis package
(:mod:`experiment2.analysis`) also uses -- this module does not
re-implement that parsing. What's specific to Experiment 4 here is just
:func:`load_mode_timing`, which combines the real per-primitive means into
the FULL/NORMAL/LIGHT per-packet duration ``experiment4.config.TimingConfig``
needs, using each mode's own operations list from the brief (FULL: SRAM
PUF + ECDH + ASCON; NORMAL: SRAM PUF + ASCON; LIGHT: no crypto op, so the
``idle`` baseline stands in for its CRC/sequence-check-only overhead) --
real measured per-operation costs summed per mode, not a single blended guess.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from experiment2.analyzer import describe
from experiment2.models import DescriptiveStats
from experiment2.raw_capture import NoCaptureDataError, load_raw_captures

NoPrimitiveDataError = NoCaptureDataError  # backwards-compatible alias


@dataclass(slots=True)
class PrimitiveEnergyStats:
    """One primitive's real measured energy/duration statistics (µJ/µs)."""

    primitive: str
    n: int
    energy_uj: DescriptiveStats
    duration_us: DescriptiveStats


def load_primitive_stats(results_dir: Path | str, primitive: str, confidence: float = 0.95) -> PrimitiveEnergyStats:
    """Real energy/duration statistics for ``primitive`` ("ascon"/"ecdh"/"puf"/"idle"),
    aggregated across every ``node*_<primitive>.csv`` file under ``results_dir``.
    """
    df = load_raw_captures(results_dir, primitive)  # SI units: energy in J, duration in s
    energy_uj = df["energy"] * 1e6
    duration_us = df["duration"] * 1e6
    return PrimitiveEnergyStats(
        primitive=primitive,
        n=len(df),
        energy_uj=describe(energy_uj, confidence),
        duration_us=describe(duration_us, confidence),
    )


def load_mode_timing(results_dir: Path | str) -> dict[str, float]:
    """``{"full_s": ..., "normal_s": ..., "light_s": ...}`` -- real
    per-packet authentication duration per mode, in seconds, summing each
    mode's real measured per-operation means per its operations list.
    """
    ascon = load_primitive_stats(results_dir, "ascon")
    ecdh = load_primitive_stats(results_dir, "ecdh")
    puf = load_primitive_stats(results_dir, "puf")
    idle = load_primitive_stats(results_dir, "idle")

    us_to_s = 1e-6
    return {
        "full_s": (puf.duration_us.mean + ecdh.duration_us.mean + ascon.duration_us.mean) * us_to_s,
        "normal_s": (puf.duration_us.mean + ascon.duration_us.mean) * us_to_s,
        "light_s": idle.duration_us.mean * us_to_s,
    }


def load_mode_energy(results_dir: Path | str) -> dict[str, float]:
    """``{"full_uj": ..., "normal_uj": ..., "light_uj": ...}`` -- real
    per-packet authentication energy per mode, in microjoules, summing each
    mode's real measured per-operation means per its operations list --
    the exact same operations grouping as :func:`load_mode_timing`, just for
    energy instead of duration. Used by ``experiment4.sim24h`` so per-packet
    battery draw in the 24h simulation is real-measured, never estimated.
    """
    ascon = load_primitive_stats(results_dir, "ascon")
    ecdh = load_primitive_stats(results_dir, "ecdh")
    puf = load_primitive_stats(results_dir, "puf")
    idle = load_primitive_stats(results_dir, "idle")

    return {
        "full_uj": puf.energy_uj.mean + ecdh.energy_uj.mean + ascon.energy_uj.mean,
        "normal_uj": puf.energy_uj.mean + ascon.energy_uj.mean,
        "light_uj": idle.energy_uj.mean,
    }
