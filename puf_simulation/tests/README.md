# puf_simulation/tests

pytest suite covering every module: synthetic generation (reproducibility,
memory sizes, environment/noise effects), enrollment + reliability
classification, the ECC abstraction (repetition code correctness,
placeholder interfaces), helper-data generation and every export format,
reconstruction (success and failure paths), key derivation, the Monte Carlo
runner, the statistics engine, visualization (figures actually render), and
the CLI (via `typer.testing.CliRunner`).

## Run

```bash
.venv/bin/python -m pytest puf_simulation/tests -q
# with coverage
.venv/bin/python -m pytest puf_simulation/tests -q --cov=puf_simulation --cov-report=term-missing
```

Conventions: one `test_<module>.py` per package (mirroring the source
layout), fixtures for a small/fast `PufConfig` in `conftest.py` so tests
don't depend on the default `boot_count=20, memory_size_bytes=1024`
production config, and `matplotlib`'s `Agg` backend (set at import time in
`puf_simulation.visualization.plots`) so figure tests run headless in CI.
