# puf_simulation/visualization (Phase D11)

Publication-quality figures (PNG/SVG/PDF, >= 300 DPI, configured by
`plots.yaml` / `PlotsConfig`).

- `palette.py` -- the color roles used by every figure: a fixed-order,
  colorblind-safe categorical palette, a single-hue sequential blue ramp
  (heatmaps), and a status palette (good/warning/serious/critical) for the
  five-tier `ReliabilityClass`. Values come from the workspace's `dataviz`
  design-system skill's validated defaults; see the module docstring for why
  these figures only target the light/print surface (they're static
  PNG/PDF for a paper, not a themeable web page).
- `plots.py` -- one `plot_*` function per required figure (bit-stability
  histogram, reliability histogram + CDF, spatial reliability heatmap, BER
  vs. noise, FER vs. noise, reliable-bit distribution, key reproducibility,
  confidence intervals, Monte Carlo convergence), plus
  `save_all_enrollment_plots()` / `save_all_monte_carlo_plots()`
  convenience wrappers. Uses `seaborn` for KDE/ECDF estimation layered under
  the workspace's own validated palette.

Every `plot_*` function takes data, an output path *stem* (no extension),
and a `PlotsConfig`, and returns the list of files actually written (one
per `config.formats`).

## Example

```python
from puf_simulation.visualization.plots import plot_ber_vs_noise, save_all_monte_carlo_plots

plot_ber_vs_noise(trials_df, "reports/plots/ber_vs_noise", cfg.plots)   # -> [.../ber_vs_noise.png]
save_all_monte_carlo_plots(trials_df, "reports/plots", cfg.plots)       # every sweep figure at once
```
