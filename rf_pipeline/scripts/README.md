# rf_pipeline/scripts

Standalone example scripts using the plain Python API — no CLI, no config
overrides via flags. Good starting points for a custom experiment.

| Script | Does |
|---|---|
| `generate_synthetic_dataset.py` | Generate + preprocess + synchronize + split the synthetic dataset, equivalent to `rfpipe preprocess` |
| `full_pipeline_demo.py` | The complete pipeline end to end (generate through report), with a small/fast dataset+training override so it runs in well under a minute |

```bash
.venv/bin/python -m rf_pipeline.scripts.generate_synthetic_dataset
.venv/bin/python -m rf_pipeline.scripts.full_pipeline_demo
```
