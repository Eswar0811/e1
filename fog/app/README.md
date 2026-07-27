# fog/app

Typer + Rich command-line entry point tying the whole pipeline together.

```bash
python -m fog.app.cli run                                   # drive whatever source config.yaml selects
python -m fog.app.cli simulate --duration-s 30               # force the simulation source
python -m fog.app.cli stats                                   # summary + per-node table + detection accuracy
python -m fog.app.cli plots                                    # render all charts to PNG
python -m fog.app.cli export --format csv                       # dump the database
python -m fog.app.cli dashboard                                  # launch Streamlit
python -m fog.app.cli show-config                                 # print the fully resolved config
```

All commands accept `--config PATH` to point at an alternate `config.yaml`
(e.g. for a different experiment).

> `pip install -e .` also registers a `fog` console script
> (`[project.scripts]` in `pyproject.toml`); on some very new Python builds
> its editable-install `.pth` hook doesn't get picked up (a `site.py`
> quirk, not specific to this project) — `python -m fog.app.cli` always
> works and is what's used throughout this repo's docs.

## Tests

Exercised via manual CLI smoke runs during development (`simulate`, `stats`,
`export`, `plots`, `show-config`); the logic each command calls
(`fog.core.bootstrap`, `fog.analytics`, `fog.database`) has its own unit
tests under `fog/tests/`.
