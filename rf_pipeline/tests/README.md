# rf_pipeline/tests

pytest suite covering every module: config validation, IQ readers/codecs,
preprocessing stages, synchronization (scored against the synthetic
generator's ground-truth burst bounds), transforms, feature extractors,
dataset splitting/manifest, CNN architectures, the training loop
(checkpoint/resume), inference, evaluation metrics + SQLite export,
analytics, visualization (every figure actually renders to a temp file),
report generation, and the full CLI workflow end-to-end
(`preprocess -> train -> evaluate -> report -> infer`) via
`typer.testing.CliRunner`.

`conftest.py` provides small/fast shared fixtures (3 devices, 6 bursts each)
so the suite runs in seconds, not minutes — mirrors
`puf_simulation/tests/conftest.py`'s convention of overriding production
defaults with small, fast ones per fixture.

```bash
.venv/bin/python -m pytest rf_pipeline/tests -q
.venv/bin/python -m pytest rf_pipeline/tests -q --cov=rf_pipeline --cov-report=term-missing
```
