# Dataset Guide

## The synthetic generator (today's default)

`rf_pipeline/datasets/synthetic.py`'s `SyntheticDeviceGenerator` fabricates
`dataset.synthetic.num_devices` fixed device fingerprints (IQ amplitude/
phase imbalance, DC offset, CFO, phase-noise std, PA nonlinearity gain —
see `config.schema.ImpairmentRanges`), then generates
`bursts_per_device` GFSK-modulated bursts per device, each with an
independent random-bit payload, SNR draw, and phase-noise realization,
embedded in noise-only guard intervals. This is what makes RF fingerprinting
learnable in this dataset: the *fingerprint* is fixed per device across
transmissions, the *payload/noise* is not.

```python
from rf_pipeline.datasets import SyntheticDeviceGenerator
from rf_pipeline.config.loader import load_full_config

cfg = load_full_config()
generator = SyntheticDeviceGenerator(cfg.dataset.synthetic, seed=cfg.app.seed)
recordings = generator.iter_dataset()  # list[IQRecording], device-major order
```

Every generated `IQRecording.metadata` carries `device_id`, `burst_index`,
`snr_db`, and ground-truth `burst_start_sample`/`burst_length_samples` —
useful for scoring `rf_pipeline.synchronization` directly (see
`tests/test_synchronization.py`).

## Splitting and manifests

```python
from rf_pipeline.datasets import stratified_split, build_manifest, build_label_index

splits = stratified_split(recordings, cfg.dataset.split)   # {"train": [...], "val": [...], "test": [...]}
manifest = build_manifest(cfg.dataset.dataset_name, cfg.dataset.dataset_version, cfg.app.seed, splits)
manifest.save(Path("manifest.json"))

label_to_index = build_label_index(recordings)  # sorted, deterministic
```

`stratified_split` preserves each device's proportion in every split (not a
naive random split of the pooled list), so a device with fewer bursts still
appears in train/val/test at roughly the configured ratio.

## Swapping in a real dataset

Nothing above `io/` needs to change — only `config.yaml`'s `source` block:

**A directory of files, one per device subdirectory:**

```yaml
source:
  type: directory
  params:
    root: /path/to/captures       # captures/<device_label>/*.cf32
    sample_rate_hz: 2000000.0
    encoding: cf32                # cf32 | cs16 | numpy | hdf5
```

**SigMF recordings** (`.sigmf-meta`/`.sigmf-data` pairs — sample rate and
center frequency are read from the metadata, no need to specify them):

```yaml
source:
  type: sigmf
  params:
    path: /path/to/captures       # a single pair, or a directory of pairs
```

**A single file:**

```yaml
source:
  type: file
  params:
    path: /path/to/one_capture.cf32
    sample_rate_hz: 2000000.0
    label: device_007              # optional
```

Then `rfpipe preprocess` runs exactly as before — it doesn't know or care
which `IQSource` produced the recordings it's cleaning and splitting.

## Public RF fingerprinting datasets

Common ones to point a `directory`/`sigmf` source at once downloaded:
RadioML (2016.10A/2018.01A), ORACLE, WiSig. None are bundled with this
repo (multi-GB downloads); convert them to the `root/<device_label>/*.cf32`
or SigMF layout above and the rest of the pipeline is unchanged.

## The processed-data layout `rfpipe preprocess` writes

```
processed_dir/
├── manifest.json
├── train/<device_label>/burst_00000.npy, ...
├── val/<device_label>/...
└── test/<device_label>/...
```

`rfpipe train`/`rfpipe evaluate` read this layout via `DirectoryIQSource`
with `encoding: numpy` — re-run `rfpipe preprocess` after changing
`preprocessing.yaml`/`synchronization.yaml` or the dataset source, since
`train`/`evaluate` don't re-run those stages themselves.
