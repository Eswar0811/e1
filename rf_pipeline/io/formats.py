"""Low-level IQ file codecs: complex float32, complex int16, NumPy, HDF5.

Kept free of the :class:`~rf_pipeline.io.base.IQSource` abstraction so they
can also be used directly by scripts/tests. ``h5py`` is imported lazily
inside :func:`read_hdf5`/:func:`write_hdf5` so the rest of the package works
without it installed.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def read_cf32(path: Path) -> np.ndarray:
    """Read interleaved little-endian float32 I/Q samples (the GNU Radio ``.cfile`` convention)."""
    raw = np.fromfile(path, dtype="<f4")
    if raw.size % 2 != 0:
        raise ValueError(f"{path}: odd number of float32 values, not a valid interleaved IQ file")
    return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)


def write_cf32(path: Path, samples: np.ndarray) -> None:
    interleaved = np.empty(samples.size * 2, dtype="<f4")
    interleaved[0::2] = samples.real
    interleaved[1::2] = samples.imag
    interleaved.tofile(path)


def read_cs16(path: Path) -> np.ndarray:
    """Read interleaved little-endian int16 I/Q samples, normalized to [-1, 1)."""
    raw = np.fromfile(path, dtype="<i2")
    if raw.size % 2 != 0:
        raise ValueError(f"{path}: odd number of int16 values, not a valid interleaved IQ file")
    scaled = raw.astype(np.float32) / 32768.0
    return (scaled[0::2] + 1j * scaled[1::2]).astype(np.complex64)


def write_cs16(path: Path, samples: np.ndarray) -> None:
    clipped = np.clip(samples, -1.0, 1.0 - 2**-15)
    interleaved = np.empty(samples.size * 2, dtype="<i2")
    interleaved[0::2] = (clipped.real * 32768.0).astype("<i2")
    interleaved[1::2] = (clipped.imag * 32768.0).astype("<i2")
    interleaved.tofile(path)


def read_numpy(path: Path) -> np.ndarray:
    """Read a ``.npy`` file of complex samples."""
    return np.load(path).astype(np.complex64)


def write_numpy(path: Path, samples: np.ndarray) -> None:
    """Write to exactly ``path`` — unlike bare ``np.save``, this never silently appends ``.npy``."""
    with Path(path).open("wb") as fh:
        np.save(fh, samples.astype(np.complex64))


def read_hdf5(path: Path, dataset_key: str = "iq") -> tuple[np.ndarray, dict[str, object]]:
    """Read complex samples plus attributes from an HDF5 file.

    Expects a dataset at ``dataset_key`` storing either a complex dtype
    array or an ``(N, 2)`` float array of interleaved I/Q columns.
    """
    try:
        import h5py
    except ImportError as exc:
        raise ImportError(
            "reading HDF5 IQ recordings requires h5py: pip install -e '.[rf]' (or `pip install h5py`)"
        ) from exc

    with h5py.File(path, "r") as fh:
        dataset = fh[dataset_key]
        raw = np.asarray(dataset[...])
        attrs = dict(dataset.attrs)
    if np.iscomplexobj(raw):
        samples = raw.astype(np.complex64)
    elif raw.ndim == 2 and raw.shape[1] == 2:
        samples = (raw[:, 0] + 1j * raw[:, 1]).astype(np.complex64)
    else:
        raise ValueError(f"{path}:{dataset_key} is neither complex nor an (N, 2) I/Q array, shape={raw.shape}")
    return samples, attrs


def write_hdf5(
    path: Path, samples: np.ndarray, dataset_key: str = "iq", attrs: dict[str, object] | None = None
) -> None:
    try:
        import h5py
    except ImportError as exc:
        raise ImportError(
            "writing HDF5 IQ recordings requires h5py: pip install -e '.[rf]' (or `pip install h5py`)"
        ) from exc

    with h5py.File(path, "w") as fh:
        dataset = fh.create_dataset(dataset_key, data=samples.astype(np.complex64))
        for key, value in (attrs or {}).items():
            dataset.attrs[key] = value
