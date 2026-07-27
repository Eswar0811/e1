# rf_pipeline/features

Phase F5. Every extractor implements `FeatureExtractor.extract(recording) ->
np.ndarray` with a fixed `output_shape`, so `datasets`/`models` never branch
on which representation is active — `features.yaml`'s `kind` decides that
via `factory.create_feature_extractor()`.

| `kind` | Extractor | Shape |
|---|---|---|
| `raw_iq` | `RawIQFeatureExtractor` | `(2, 1, fixed_length_samples)` — I/Q as two real channels |
| `spectrogram` | `SpectrogramFeatureExtractor` (magnitude) | `(1, n_fft, num_frames)` |
| `log_spectrogram` | `LogSpectrogramFeatureExtractor` | `(1, n_fft, num_frames)`, dB scale |
| `statistical` | `StatisticalFeatureExtractor` | `(4 * max_moment_order,)` — mean/variance/higher moments of I, Q, magnitude, phase |

All extractors first pad/center-crop the recording to
`features.yaml`'s `fixed_length_samples`, so `output_shape` never depends on
the input recording's actual length — required for batching into a CNN.
Every image-shaped extractor (`raw_iq`, `spectrogram`, `log_spectrogram`)
returns a uniform `(channels, H, W)` tensor (raw IQ uses `H=1`), so
`rf_pipeline.models`' Conv2d architectures accept any of them
interchangeably without code changes.

`statistical` produces a 1-D vector, not an image: it's meant for classical
`scikit-learn` classifiers, not `rf_pipeline.models`' CNNs (which expect
`raw_iq`/`spectrogram`/`log_spectrogram`'s 2-D tensors).

## Example

```python
from rf_pipeline.features import create_feature_extractor

extractor = create_feature_extractor(cfg.features, cfg.transforms)
x = extractor.extract(recording)  # matches extractor.output_shape
```
