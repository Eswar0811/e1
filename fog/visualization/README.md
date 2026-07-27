# fog/visualization

matplotlib chart helpers built on `fog.analytics.StatisticsEngine`. Every
function returns a `Figure` and never calls `plt.show()` — callers decide
whether to display it (Streamlit's `st.pyplot`), save it, or embed it.

- `plot_auth_result_breakdown` — pie chart of accept/reject reasons
- `plot_packet_rate` — packets/sec time series
- `plot_rssi_snr_scatter` — RSSI vs. SNR, colored by node
- `plot_node_activity` — packet count per node
- `plot_latency_distribution` — processing-latency histogram
- `plot_energy_timeline` — per-node energy over time
- `save_all(stats, out_dir)` — renders every chart above to PNG

## Example

```python
from pathlib import Path
from fog.visualization import save_all

save_all(stats, Path("fog/data/plots"))
```

## Tests

Covered via the `fog stats`/`fog plots` CLI smoke path; pure-plotting code
is intentionally thin and directly delegates to `StatisticsEngine`, whose
own tests (`fog/tests/test_statistics.py`) cover the data it renders.
