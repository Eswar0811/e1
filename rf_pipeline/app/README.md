# rf_pipeline/app

Phase F10. `rfpipe` (Typer + Rich), following the same
`load_full_config(config_path)` -> do the thing -> print a Rich
table/summary convention as `fog`'s and `puf_simulation`'s CLIs.

```bash
python -m rf_pipeline.app.cli preprocess
python -m rf_pipeline.app.cli train --run-id demo-run
python -m rf_pipeline.app.cli evaluate demo-run
python -m rf_pipeline.app.cli report demo-run
python -m rf_pipeline.app.cli infer path/to/burst.npy --run-id demo-run
python -m rf_pipeline.app.cli show-config
```

| Command | Reads | Writes |
|---|---|---|
| `preprocess` | Configured `source` (synthetic by default) | `processed_dir/{train,val,test}/<label>/*.npy` + `manifest.json` |
| `train` | `processed_dir/{train,val}` | `models_dir/<run_id>/{best,last}.pt`, `labels.json`, `model_config.json`, `history.json` |
| `evaluate` | `models_dir/<run_id>`, `processed_dir/test` | `reports_dir/<run_id>/metrics.{csv,json}`, a row in the SQLite `evaluation_runs`/`predictions` tables |
| `report` | Same as `evaluate`, plus `history.json` | `reports_dir/<run_id>/report.md` + figures |
| `infer` | `models_dir/<run_id>`, one IQ file | stdout only |

Every command's only required flag is `--config` (defaults to
`rf_pipeline/config/config.yaml`) — `--run-id` ties `train`/`evaluate`/`report`/`infer`
together. `rfpipe` is also registered as a console script
(`pip install -e ".[rf]"`); if that entry point isn't picked up on your
interpreter, `python -m rf_pipeline.app.cli ...` always works (same caveat
noted in the top-level README for `fog`/`pufsim`).
