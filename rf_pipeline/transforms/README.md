# rf_pipeline/transforms

Phase F4. `stft.py` computes a two-sided (centered) complex STFT via
`scipy.signal.ShortTimeFFT` — two-sided because the input is complex
baseband, not a real passband signal. `spectrogram.py` turns that into a
real-valued magnitude/power/log-magnitude/phase array per
`transforms.yaml`'s `spectrogram_mode`. `mel.py` is an optional,
dependency-free triangular mel filterbank (frequencies folded by `abs()`
before mapping to the mel scale, since there's no single-sided spectrum for
complex baseband).

## Example

```python
from rf_pipeline.transforms import compute_spectrogram

spec = compute_spectrogram(recording.samples, cfg.transforms)  # (n_fft, num_frames) float32
```

All parameters (FFT size, hop, window, overlap via `win_length`/`hop_length`)
come from `transforms.yaml` — no hardcoded values.
