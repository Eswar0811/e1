# rf_pipeline/preprocessing

Phase F2. Each stage is a pure function `samples -> samples` (or takes the
sample rate/center frequency where the math needs it); `pipeline.py` chains
them per `preprocessing.yaml`'s `chain` list, skipping any stage whose own
`enabled` flag is off.

| Module | Stage |
|---|---|
| `dc_offset.py` | Subtract mean I/Q (ADC/receiver DC bias) |
| `iq_imbalance.py` | Blind Gram-Schmidt amplitude/phase imbalance correction |
| `frequency_correction.py` | Coarse CFO estimate (FFT peak search) + de-rotation |
| `windowing.py` | Hann/Hamming/Blackman/rectangular |
| `filtering.py` | Zero-phase Butterworth band-pass |
| `noise_estimation.py` | Welch-PSD-median noise floor + SNR estimate |
| `agc.py` | One-pole envelope-follower AGC |

## Example

```python
from rf_pipeline.config.loader import load_full_config
from rf_pipeline.preprocessing import PreprocessingPipeline

cfg = load_full_config()
pipeline = PreprocessingPipeline(cfg.preprocessing)
cleaned = pipeline.run(recording)  # IQRecording -> IQRecording
print(cleaned.metadata["estimated_noise_floor"])
```

`frequency_correction` and `iq_imbalance` are disabled by default: for RF
*fingerprinting* specifically, CFO and IQ imbalance are part of the signal
you want the CNN to learn from, not artifacts to remove. They're built and
tested so you can enable them for other use cases (e.g. demodulation) via
`preprocessing.yaml` without touching code.
