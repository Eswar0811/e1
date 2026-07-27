# puf_simulation/app (Phase D12)

`cli.py` -- the `pufsim` Typer CLI (installed as a console script; also
runnable as `python -m puf_simulation.app.cli`).

| Command | Phase(s) | Does |
|---|---|---|
| `pufsim generate` | D1 | Fabricate a synthetic device, capture N power-up images, export to `datasets/`. |
| `pufsim enroll` | D2-D5 | Enroll a device, publish helper data in all four formats (binary/JSON/C header/NVS) to `datasets/`. |
| `pufsim reconstruct <helper.json\|helper.bin>` | D6/D7 | Recover the secret from a noisy re-capture and print the derived key's fingerprint (or full value with `--export-key`). |
| `pufsim derive-key --secret-hex ...` | D7 | Standalone KDF utility. |
| `pufsim simulate` | D8/D9 | Monte Carlo noise sweep -> CSV/JSON/SQLite in `reports/monte_carlo/`. |
| `pufsim report` | D10/D11 | Full statistics + figure suite -> `reports/plots/`. |
| `pufsim show-config` | -- | Print the fully resolved, merged configuration. |

Every command accepts `--config` (a `config.yaml` path) and the seed
propagates deterministically from `synthetic.yaml`/`reconstruction.yaml`'s
`base_seed` -- no command needs its own separate `--seed` bookkeeping beyond
that.

## Example

```bash
pufsim enroll --config puf_simulation/config/config.yaml
pufsim reconstruct puf_simulation/datasets/seed-42/helper.json --random-flip-prob 0.03
pufsim simulate --noise-levels 0,0.02,0.05,0.1 --trials-per-level 200
pufsim report
```
