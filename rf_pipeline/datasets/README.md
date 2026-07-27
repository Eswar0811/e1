# rf_pipeline/datasets

Phase F1/F6/F11. `synthetic.py` is the "works immediately" data source (see
`rf_pipeline/io/synthetic_source.py`); everything else here is
data-source-agnostic and works the same whether the recordings came from the
synthetic generator, a `DirectoryIQSource` of real files, or eventually the
RTL-SDR.

| Module | Responsibility |
|---|---|
| `synthetic.py` | `SyntheticDeviceGenerator` — fabricates `num_devices` fixed hardware fingerprints, generates labeled noise-embedded bursts from them |
| `splits.py` | `stratified_split()` — seeded train/val/test split, proportional per label |
| `manifest.py` | `DatasetManifest` — labels, split sizes, seed, dataset name/version, JSON save/load |
| `dataset.py` | `RFFingerprintDataset` — turns a list of `IQRecording` + a `FeatureExtractor` into a `torch.utils.data.DataLoader`-compatible dataset (`torch` imported lazily) |

## Example

```python
from rf_pipeline.datasets import SyntheticDeviceGenerator, stratified_split, build_manifest, build_label_index, RFFingerprintDataset
from rf_pipeline.features import create_feature_extractor

generator = SyntheticDeviceGenerator(cfg.dataset.synthetic, seed=cfg.app.seed)
recordings = generator.iter_dataset()
splits = stratified_split(recordings, cfg.dataset.split)
manifest = build_manifest(cfg.dataset.dataset_name, cfg.dataset.dataset_version, cfg.app.seed, splits)

label_to_index = build_label_index(recordings)
extractor = create_feature_extractor(cfg.features, cfg.transforms)
train_ds = RFFingerprintDataset(splits["train"], label_to_index, extractor)
```

Swapping in real captures: build `recordings` from `DirectoryIQSource` (or
`SigMFIQSource`/`RTLSDRIQSource` once available) instead of
`SyntheticDeviceGenerator` — `stratified_split`/`build_manifest`/`RFFingerprintDataset`
don't change.
