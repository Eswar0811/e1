# Architecture

## Pipeline

```
IQSource                                    (synthetic today, RTL-SDR later)
        |
        v
PreprocessingPipeline.run()                 -> IQRecording (cleaned)
        |    (DC offset, IQ imbalance, CFO, band-pass filter, normalization, AGC)
        v
SynchronizationPipeline.extract_bursts()    -> list[IQRecording] (trimmed bursts)
        |    (energy detection -> optional preamble correlation -> pad/trim)
        v
FeatureExtractor.extract()                  -> np.ndarray, shape (C, H, W)
        |    (raw_iq / spectrogram / log_spectrogram / statistical; internally
        |     runs compute_stft() + spectrogram_from_stft() for the image kinds)
        v
RFFingerprintDataset -> DataLoader -> Trainer.fit()   -> checkpoint (best.pt/last.pt)
        |
        v
InferenceEngine.predict() / predict_batch() -> PredictionResult (label, confidence, probs, latency)
        |
        v
compute_metrics() -> EvaluationMetrics      -> CSV / JSON / SQLite
        |
        v
generate_run_report() / visualization.plots -> Markdown report + figures
```

Every stage above is independently callable and independently testable —
`rf_pipeline/tests/` exercises each one in isolation, not just end-to-end.

## Data model

- **`IQRecording`** (`io/base.py`) — the one type every stage after ingestion
  operates on: a 1-D `complex64` array plus `sample_rate_hz`,
  `center_freq_hz`, an optional `label` (device/class), and a free-form
  `metadata` dict. The synthetic generator stamps ground-truth
  `burst_start_sample`/`burst_length_samples`/`snr_db` into `metadata` so
  `synchronization` can be scored against it — see
  `tests/test_synchronization.py`.
- **`DeviceFingerprint`** (`datasets/synthetic.py`) — one simulated device's
  fixed hardware impairments (IQ imbalance, DC offset, CFO, phase noise, PA
  nonlinearity). This is the thing an RF fingerprint CNN is meant to learn
  to recognize: stable per-device variation, not per-transmission noise.
- **`PredictionResult`** (`inference/engine.py`) — predicted label,
  confidence, full probability distribution, latency, and (when known) the
  true label for scoring.
- **`EvaluationMetrics`** (`evaluation/metrics.py`) — accuracy, macro
  precision/recall/F1, macro ROC-AUC, confusion matrix, per-device accuracy,
  latency percentiles.

## Why the pipeline is source-agnostic by construction

Every stage from `PreprocessingPipeline` onward is written against
`IQRecording`, never against "how the samples were captured":

- `PreprocessingPipeline.run()` and `SynchronizationPipeline.extract_bursts()`
  take an `IQRecording` and return one/more `IQRecording`s — nothing in
  either module imports `io.synthetic_source` or knows a synthetic generator
  exists.
- `FeatureExtractor.extract()` takes an `IQRecording`; `RFFingerprintDataset`
  takes a `list[IQRecording]` plus a label index. Neither cares whether that
  list came from `SyntheticDeviceGenerator.iter_dataset()` or a
  `DirectoryIQSource` of real captures.
- `InferenceEngine` takes a trained model + a `FeatureExtractor` + a label
  index — again, agnostic to data origin.

This is what makes the RTL-SDR cut-over (see the project README's Phase F
objective) a data-source swap rather than a pipeline rewrite:

1. Replace the stub in `io/rtlsdr_source.py` with a real `pyrtlsdr`-backed
   implementation (the constructor signature and `IQSource` contract are
   already final — see that module's docstring for the exact plan).
2. Set `source.type: rtlsdr` (plus its device/gain/frequency params) in
   `config/config.yaml`.
3. Everything from `preprocess` onward — preprocessing, synchronization,
   transforms, features, models, training, inference, evaluation,
   analytics, reports — runs unmodified.

## Reproducibility discipline

Every random stream is derived from an explicit seed via
`numpy.random.SeedSequence` with a distinct `spawn_key` per purpose,
following the convention documented in
`puf_simulation/docs/architecture.md`'s "Reproducibility discipline"
section:

- `SyntheticDeviceGenerator._device_rng(seed, device_id)` uses
  `spawn_key=(device_id,)` — each device's fixed fingerprint is independent
  of every other device's, for the same global seed.
- `_burst_rng(seed, device_id, burst_index)` uses
  `spawn_key=(device_id, burst_index)` — each burst's modulating bits, SNR
  draw, and phase-noise realization are independent of every other burst
  from the same device.
- `datasets.splits.stratified_split()` uses its own explicit
  `split_config.split_seed`, independent of the dataset generation seed, so
  changing how a dataset splits never changes what data was generated.
- `training.seed.set_seed()` pins Python's `random`, `numpy`, and `torch`
  together for one training run's reproducibility.
