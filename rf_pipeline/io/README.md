# rf_pipeline/io

`IQSource` (`base.py`) is the one abstraction every later stage depends on —
mirrors `fog.io.base.PacketSource`. Nothing above this layer knows or cares
which concrete source is active.

| Source | Use case |
|---|---|
| `SyntheticIQSource` | Multi-device synthetic generator (`rf_pipeline/datasets/synthetic.py`) — the default, works with zero external data |
| `FileIQSource` | One `.cf32`/`.cs16`/`.npy`/HDF5 file → one recording |
| `DirectoryIQSource` | A tree of files, one recording per file, label inferred from parent directory name |
| `SigMFIQSource` | `.sigmf-meta`/`.sigmf-data` pairs (single pair or a directory of them) |
| `RTLSDRIQSource` | **Stub.** Constructor/interface are final; `connect`/`read`/`disconnect` raise `NotImplementedError` with the implementation plan in the module docstring |

`factory.create_iq_source(source_config, dataset_config=..., seed=...)` is
the single choke point that turns `config.yaml`'s `source.type` into a
concrete instance — see `rf_pipeline/docs/architecture.md` for the hardware
cut-over checklist.

## Example

```python
from rf_pipeline.config.loader import load_full_config
from rf_pipeline.io.factory import create_iq_source

cfg = load_full_config()
with create_iq_source(cfg.app.source, dataset_config=cfg.dataset, seed=cfg.app.seed) as source:
    for recording in source:
        print(recording.label, recording.num_samples, recording.sample_rate_hz)
```

Every `IQRecording` is a 1-D `complex64` array plus `sample_rate_hz`,
`center_freq_hz`, an optional `label`, and a free-form `metadata` dict — the
synthetic source stamps ground-truth `burst_start_sample`/`burst_length_samples`/`snr_db`
into `metadata` so `rf_pipeline/synchronization` can be scored against it.

## Low-level codecs

`formats.py` has plain read/write functions (`read_cf32`, `read_cs16`,
`read_numpy`, `read_hdf5`, ...) usable without the `IQSource` wrapper.
`h5py` is imported lazily inside the HDF5 functions so the rest of the
package works before it's installed.
