# energy_simulation/visualization (Phase E10)

Every publication-quality figure (>=300 DPI, PNG/SVG/PDF), driven by the tidy
trace DataFrame so it renders identically for synthetic and measured data.

- `plots.py` -- `plot_*` functions + `save_all_node_plots` /
  `save_all_fleet_plots`: energy/harvested-power/voltage/SoC vs time,
  authentication-tier timeline, packet transmissions, sleep periods, Lyapunov
  queue, energy-utilization histogram, node-lifetime comparison, multi-node
  SoC overlay, and authentication-reliability-vs-energy.
- `palette.py` -- the validated, colorblind-safe color roles and chart chrome
  (shared with `puf_simulation`). Figures use the Agg backend and never call
  `plt.show()`.

## Example

```python
from energy_simulation.visualization.plots import save_all_node_plots
save_all_node_plots(df, node_id=0, out_dir="reports/plots", config=cfg.plots)
```
