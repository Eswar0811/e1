# rf_pipeline/synchronization

Phase F3. Turns one long `IQRecording` (which may contain noise-only guard
intervals around one or more bursts — exactly what the synthetic generator
and a free-running RTL-SDR capture both produce) into a list of trimmed
burst `IQRecording`s ready for `transforms`.

| Module | Responsibility |
|---|---|
| `energy_detection.py` | Sliding-window power vs. noise-floor threshold -> candidate `(start, end)` regions |
| `preamble.py` | Normalized cross-correlation against a known preamble (off by default — no reference signal for the synthetic dataset) |
| `alignment.py` | Generic cross-correlation alignment of one burst against a reference/template |
| `burst_extraction.py` | Pad/clip/trim regions into final burst windows |
| `pipeline.py` | `SynchronizationPipeline.extract_bursts()` chains all of the above per `synchronization.yaml` |

## Example

```python
from rf_pipeline.synchronization import SynchronizationPipeline

pipeline = SynchronizationPipeline(cfg.synchronization)
bursts = pipeline.extract_bursts(recording)  # IQRecording -> list[IQRecording]
```

The synthetic generator (`rf_pipeline/datasets/synthetic.py`) stamps
`burst_start_sample`/`burst_length_samples` ground truth into each
recording's `metadata`, so synchronization accuracy can be scored directly
against it — see `rf_pipeline/tests/test_synchronization.py`.
