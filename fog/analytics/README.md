# fog/analytics

pandas-based aggregation over the packet database.

- `statistics.py` — `StatisticsEngine`:
  - `summary()` — totals, per-`auth_result` counts, success rate, average
    RSSI/SNR/latency/energy
  - `per_node()` — the same, grouped by node
  - `packet_rate(freq="1s")` — a resampled time series
  - `detection_metrics()` — `DetectionMetrics` (precision/recall/F1/accuracy)
    computed against the simulator's `ground_truth_attack` labels

## Example

```python
from fog.analytics import StatisticsEngine

stats = StatisticsEngine(repo)
print(stats.summary())
print(stats.per_node())
print(stats.detection_metrics())   # only meaningful with simulated ground truth
```

## Tests

`fog/tests/test_statistics.py`
