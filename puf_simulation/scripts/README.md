# puf_simulation/scripts

Standalone example scripts -- no Typer/CLI involved, so you can see the
library used programmatically instead of through `pufsim`.

- `full_pipeline_demo.py` -- the shortest complete walkthrough: enroll a
  device, publish helper data, reconstruct from a noisy re-capture, derive
  and verify a device key, run a small Monte Carlo sweep, and render its
  figures.

## Run

```bash
.venv/bin/python -m puf_simulation.scripts.full_pipeline_demo
```

Run as a module (`-m`), not as a bare file path -- see
`puf_simulation/docs/developer_guide.md` for why (same editable-install
quirk documented in the top-level README for `fog`).
