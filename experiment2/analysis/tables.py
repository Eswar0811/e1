"""Publication tables for Experiment 2's real hardware captures.

``table_primitive_statistics.csv`` is a projection of
:mod:`experiment2.analysis.statistics`'s already-computed statistics (no
recomputation). ``table_benchmark_configuration.md`` states only facts
verifiable from this repo (firmware header comments, ``configs/
experiment2.yaml``, and the real captured data itself) -- fields this repo
does not record (e.g. compiler optimization level) are marked "not
recorded" rather than filled with a plausible-sounding invented value.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from experiment2.analysis.statistics import PrimitiveStatistics

_TABLE_FIELDS = ("primitive", "n", "latency_mean", "latency_std", "energy_mean", "energy_std",
                 "voltage_mean", "current_mean", "power_mean")
_TABLE_HEADERS = (
    "Primitive", "Samples", "Mean latency (s)", "Std latency (s)", "Mean energy (J)", "Std energy (J)",
    "Mean voltage (V)", "Mean current (A)", "Mean power (W)",
)


def build_primitive_statistics_table(stats: list[PrimitiveStatistics]) -> pd.DataFrame:
    rows = [
        {
            "primitive": s.primitive,
            "n": s.n,
            "latency_mean": s.fields["latency"].mean,
            "latency_std": s.fields["latency"].std,
            "energy_mean": s.fields["energy"].mean,
            "energy_std": s.fields["energy"].std,
            "voltage_mean": s.fields["voltage"].mean,
            "current_mean": s.fields["current"].mean,
            "power_mean": s.fields["power"].mean,
        }
        for s in stats
    ]
    return pd.DataFrame(rows, columns=_TABLE_FIELDS)


def write_primitive_statistics_table(stats: list[PrimitiveStatistics], out_path: Path | str) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = build_primitive_statistics_table(stats)
    df = df.rename(columns=dict(zip(_TABLE_FIELDS, _TABLE_HEADERS, strict=True)))
    df.to_csv(out_path, index=False)
    return out_path


def render_benchmark_configuration_md(captures: dict[str, pd.DataFrame]) -> str:
    all_voltage = pd.concat([df["voltage"] for df in captures.values()]) if captures else pd.Series(dtype=float)
    sample_counts = ", ".join(f"{primitive}={len(df)}" for primitive, df in captures.items())
    voltage_range = (
        f"{all_voltage.min():.3f}-{all_voltage.max():.3f} V (mean {all_voltage.mean():.3f} V), "
        f"as observed across real captures" if not all_voltage.empty else "not recorded"
    )

    lines = [
        "# Experiment 2 -- Benchmark Configuration",
        "",
        "| Field | Value |",
        "|---|---|",
        "| Board | Heltec WiFi LoRa 32 V3 |",
        "| MCU | ESP32-S3 |",
        "| Firmware core | Heltec ESP32 Core 3.3.8 (ESP-IDF 5.x / mbedTLS 3.x) |",
        "| Power monitor | Adafruit INA219 (I2C), `setCalibration_32V_2A()` |",
        f"| Supply voltage (measured) | {voltage_range} |",
        "| Compiler / optimization level | not recorded (Arduino-ESP32 core default build settings) |",
        "| Configured repetitions / warmup | 1000 / 100 (`experiment2_sender.ino`, one primitive per build) |",
        f"| Real captured sample counts | {sample_counts if sample_counts else 'not recorded'} |",
        "| Batch size per timed window | 100 operations (`BATCH`, amortizes `micros()`/I2C-read overhead) |",
        (
            "| Measurement method | One INA219 bus-voltage/current/power read bracketing each "
            "`BATCH`-operation timed window; per-operation energy = power x (batch duration / BATCH) |"
        ),
        "| ECDH curve | secp256r1 (mbedTLS 3.x opaque `mbedtls_ecdh_context` API) |",
        "| ASCON variant | Ascon-128 (`ascon_ref.cpp`, ported from the public-domain ascon-c reference) |",
        "| SRAM-PUF primitive | `.noinit`-section cold-boot SRAM read (see `puf_simulation.synthetic.generator`) |",
    ]
    return "\n".join(lines) + "\n"


def write_benchmark_configuration_md(captures: dict[str, pd.DataFrame], out_path: Path | str) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_benchmark_configuration_md(captures), encoding="utf-8")
    return out_path
