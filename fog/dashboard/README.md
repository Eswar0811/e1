# fog/dashboard

Live Streamlit dashboard over the packet database — doesn't care whether the
rows underneath came from the simulator or real hardware.

- `streamlit_app.py` — headline metrics (packet count, nodes, success rate,
  latency, energy), detection-accuracy metrics (precision/recall/F1/accuracy
  vs. simulator ground truth), the six charts from `fog/visualization/`,
  a per-node table, a recent-packets table, CSV/JSON export buttons, and an
  auto-refresh toggle. Dark mode and refresh interval come from
  `config.yaml`'s `dashboard:` block.

## Run it

```bash
.venv/bin/python -m fog.app.cli dashboard
# or directly:
.venv/bin/streamlit run fog/dashboard/streamlit_app.py
```

## Tests

Headless-launch smoke tested manually (`streamlit run ... --server.headless
true`, confirmed HTTP 200 with no traceback); Streamlit apps aren't
practical to unit test in the traditional sense, so correctness of the data
underneath is covered by `fog/tests/test_statistics.py` and
`fog/tests/test_database.py`.
