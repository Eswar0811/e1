# energy_simulation/app (Phase E11)

The `energysim` Typer + Rich command-line interface.

- `cli.py` -- commands: `harvest`, `simulate`, `analyze`, `report`,
  `scenario`, `compare`, `show-config`. All accept `--config` and reproducible
  `--seed`; simulation commands accept `--duration-s`, `--timestep-s`,
  `--num-nodes`.

Installed as the `energysim` entry point (see the repo `pyproject.toml`), or
run with `python -m energy_simulation.app.cli`.

## Example

```bash
energysim simulate --duration-s 86400 --num-nodes 10 --name day10
energysim report --name day10
```
