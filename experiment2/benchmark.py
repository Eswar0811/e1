"""Experiment 2 -- the benchmark orchestrator.

Ties together a :class:`~experiment2.benchmarks.PrimitiveBenchmark`, the
idle-power baseline (:class:`~experiment2.energy.IdleEnergyCalculator`), and
CSV output (:class:`~experiment2.logger.ResultsWriter`) into the single
entry point ``ehclap-energy benchmark`` calls per primitive.
"""

from __future__ import annotations

import logging
from pathlib import Path

from experiment2.benchmarks import BENCHMARK_REGISTRY, IdleBenchmark, PrimitiveBenchmark
from experiment2.config import Experiment2Config, resolve_path
from experiment2.energy import IdleEnergyCalculator
from experiment2.logger import INA219Logger, ResultsWriter
from experiment2.models import IterationRecord

logger = logging.getLogger(__name__)

#: The three benchmarked authentication primitives (excludes "idle", which is
#: the baseline correction, not a primitive being evaluated).
ALL_PRIMITIVES: tuple[str, ...] = ("puf", "ascon", "ecdh")


def _results_dir(config: Experiment2Config) -> Path:
    path = resolve_path(Path(config.output.results_dir))
    path.mkdir(parents=True, exist_ok=True)
    return path


def measure_idle_baseline(config: Experiment2Config) -> tuple[IdleEnergyCalculator, list[IterationRecord]]:
    """Run the idle-loop benchmark and derive the steady-state power baseline."""
    bench = IdleBenchmark(config)
    bench.warmup()
    records = bench.run()
    bench.cleanup()

    with INA219Logger(config, primitive="idle") as ina_logger:
        samples = ina_logger.sample(config.idle.duration_s)
    baseline = IdleEnergyCalculator.from_samples(samples)
    return baseline, records


def run_benchmark(
    primitive: str, config: Experiment2Config, idle_baseline: IdleEnergyCalculator | None = None
) -> list[IterationRecord]:
    """Run one primitive's full warmup + measured repetitions, correcting for idle power."""
    if primitive not in BENCHMARK_REGISTRY:
        raise ValueError(f"unknown primitive {primitive!r} (choose one of {sorted(BENCHMARK_REGISTRY)})")
    bench_cls = BENCHMARK_REGISTRY[primitive]
    bench: PrimitiveBenchmark = bench_cls(config)
    logger.info("warmup: %s x%d", primitive, config.warmup)
    bench.warmup()
    logger.info("measuring: %s x%d", primitive, bench.repetitions)
    records = bench.run()
    bench.cleanup()

    if idle_baseline is None:
        return records
    return [
        IterationRecord(
            timestamp=r.timestamp,
            primitive=r.primitive,
            iteration=r.iteration,
            voltage_v=r.voltage_v,
            current_a=r.current_a,
            power_w=r.power_w,
            energy_j=idle_baseline.corrected_energy_j(r.energy_j, r.duration_s),
            duration_s=r.duration_s,
        )
        for r in records
    ]


def write_records(records: list[IterationRecord], primitive: str, config: Experiment2Config) -> Path:
    """Write one primitive's iteration records to ``results/<primitive>.csv``.

    A fresh file per run (not ``DecisionLogger``'s append-forever
    convention): a benchmark run's CSV should reflect exactly that run's
    repetitions, not accumulate across repeated invocations.
    """
    out_path = _results_dir(config) / f"{primitive}.csv"
    if out_path.exists():
        out_path.unlink()
    with ResultsWriter(out_path) as writer:
        for record in records:
            writer.log(record)
    return out_path


def run_all(config: Experiment2Config, primitives: list[str] | None = None) -> dict[str, Path]:
    """Run the idle baseline plus every requested primitive; return CSV paths."""
    targets = primitives if primitives is not None else list(ALL_PRIMITIVES)
    idle_baseline, idle_records = measure_idle_baseline(config)
    written = {"idle": write_records(idle_records, "idle", config)}
    for primitive in targets:
        records = run_benchmark(primitive, config, idle_baseline)
        written[primitive] = write_records(records, primitive, config)
    return written
