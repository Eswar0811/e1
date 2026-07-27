# puf_simulation/statistics (Phase D10)

`engine.py` -- `StatisticsEngine` (stateless helpers over pandas):

- `describe(series) -> DescriptiveStats` -- n, mean, median, variance, std,
  and a 95% t-distribution confidence interval on the mean.
- `success_probability(series) -> ProportionStats` -- for boolean columns
  (e.g. `reconstruction_success`): n, successes, probability, and a
  Wilson-score 95% CI (`puf_simulation.core.math_utils.wilson_score_interval`).
- `entropy_estimate(p_one) -> float` -- mean per-bit Shannon entropy given
  each cell's P(bit=1).
- `summarize_by_group(df, group_col, value_col) -> DataFrame` -- per-group
  `DescriptiveStats`, the shape every noise-sweep figure in
  `puf_simulation.visualization.plots` consumes.

Plus `export_csv`/`export_json`/`export_sqlite` for any DataFrame (used for
Monte Carlo trial results, but generic).

## Example

```python
from puf_simulation.statistics.engine import StatisticsEngine, export_csv, export_sqlite

print(StatisticsEngine.describe(df["ber"]))
print(StatisticsEngine.success_probability(df["reconstruction_success"]))
export_csv(df, "reports/monte_carlo/trials.csv")
export_sqlite(df, "reports/monte_carlo/trials.sqlite")
```
