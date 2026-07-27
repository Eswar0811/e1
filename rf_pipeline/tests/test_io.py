from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from rf_pipeline.config.schema import DatasetConfig, IQEncoding, IQSourceType, SourceConfig
from rf_pipeline.io import formats
from rf_pipeline.io.base import IQRecording, IQSourceError
from rf_pipeline.io.directory_source import DirectoryIQSource
from rf_pipeline.io.factory import create_iq_source
from rf_pipeline.io.file_source import FileIQSource
from rf_pipeline.io.rtlsdr_source import RTLSDRIQSource
from rf_pipeline.io.sigmf_source import SigMFIQSource
from rf_pipeline.io.synthetic_source import SyntheticIQSource


def _tone(n: int = 256) -> np.ndarray:
    return (np.cos(np.linspace(0, 10, n)) + 1j * np.sin(np.linspace(0, 10, n))).astype(np.complex64)


def test_iq_recording_casts_to_complex64_and_rejects_2d():
    rec = IQRecording(samples=np.array([1, 2, 3], dtype=np.float64), sample_rate_hz=1.0)
    assert rec.samples.dtype == np.complex64
    with pytest.raises(ValueError):
        IQRecording(samples=np.zeros((2, 2)), sample_rate_hz=1.0)


@pytest.mark.parametrize(
    "writer,reader",
    [
        (formats.write_cf32, formats.read_cf32),
        (formats.write_cs16, formats.read_cs16),
        (formats.write_numpy, formats.read_numpy),
    ],
)
def test_format_roundtrip(tmp_path: Path, writer, reader):
    samples = _tone()
    path = tmp_path / "x.bin"
    writer(path, samples)
    back = reader(path)
    assert np.allclose(back, samples, atol=1e-3)


def test_hdf5_roundtrip(tmp_path: Path):
    samples = _tone()
    path = tmp_path / "x.h5"
    formats.write_hdf5(path, samples, attrs={"note": "test"})
    back, attrs = formats.read_hdf5(path)
    assert np.allclose(back, samples)
    assert attrs["note"] == "test"


def test_file_source_reads_once_then_exhausts(tmp_path: Path):
    samples = _tone()
    path = tmp_path / "x.cf32"
    formats.write_cf32(path, samples)
    with FileIQSource(path, sample_rate_hz=1000.0, label="dev-a") as source:
        first = source.read()
        second = source.read()
    assert first is not None and second is None
    assert first.label == "dev-a"
    assert np.allclose(first.samples, samples, atol=1e-3)


def test_file_source_missing_file_raises(tmp_path: Path):
    source = FileIQSource(tmp_path / "missing.cf32", sample_rate_hz=1000.0)
    with pytest.raises(IQSourceError):
        source.connect()


def test_directory_source_infers_label_from_parent(tmp_path: Path):
    for label in ("device_a", "device_b"):
        d = tmp_path / label
        d.mkdir()
        formats.write_cf32(d / "burst_0.cf32", _tone())

    with DirectoryIQSource(tmp_path, sample_rate_hz=1000.0) as source:
        recs = list(source)
    assert {r.label for r in recs} == {"device_a", "device_b"}
    assert source.num_files == 2


def test_directory_source_empty_raises(tmp_path: Path):
    source = DirectoryIQSource(tmp_path, sample_rate_hz=1000.0)
    with pytest.raises(IQSourceError):
        source.connect()


def test_sigmf_roundtrip(tmp_path: Path):
    samples = _tone()
    data_path = tmp_path / "capture.sigmf-data"
    meta_path = tmp_path / "capture.sigmf-meta"
    interleaved = np.empty(samples.size * 2, dtype="<f4")
    interleaved[0::2] = samples.real
    interleaved[1::2] = samples.imag
    interleaved.tofile(data_path)
    meta_path.write_text(
        json.dumps(
            {
                "global": {"core:datatype": "cf32_le", "core:sample_rate": 2_000_000.0},
                "captures": [{"core:frequency": 433_000_000.0}],
            }
        ),
        encoding="utf-8",
    )

    with SigMFIQSource(meta_path) as source:
        rec = source.read()
    assert rec is not None
    assert np.allclose(rec.samples, samples, atol=1e-3)
    assert rec.sample_rate_hz == 2_000_000.0
    assert rec.center_freq_hz == 433_000_000.0


def test_sigmf_unsupported_datatype_raises(tmp_path: Path):
    meta_path = tmp_path / "x.sigmf-meta"
    (tmp_path / "x.sigmf-data").write_bytes(b"\x00" * 16)
    meta_path.write_text(json.dumps({"global": {"core:datatype": "ru8_le"}, "captures": [{}]}), encoding="utf-8")
    with SigMFIQSource(meta_path) as source:
        with pytest.raises(IQSourceError):
            source.read()


def test_rtlsdr_source_is_a_documented_stub():
    source = RTLSDRIQSource()
    with pytest.raises(NotImplementedError):
        source.connect()
    with pytest.raises(NotImplementedError):
        source.read()
    with pytest.raises(NotImplementedError):
        source.disconnect()


def test_synthetic_source_is_deterministic(tmp_path: Path):
    dataset_config = DatasetConfig()
    dataset_config.synthetic.num_devices = 2
    dataset_config.synthetic.bursts_per_device = 2

    with SyntheticIQSource(dataset_config.synthetic, seed=42) as source:
        a = list(source)
    with SyntheticIQSource(dataset_config.synthetic, seed=42) as source:
        b = list(source)
    assert all(np.array_equal(x.samples, y.samples) for x, y in zip(a, b, strict=True))


def test_factory_dispatches_on_source_type(tmp_path: Path):
    dataset_config = DatasetConfig()
    dataset_config.synthetic.num_devices = 2
    dataset_config.synthetic.bursts_per_device = 1
    source = create_iq_source(SourceConfig(type=IQSourceType.SYNTHETIC), dataset_config=dataset_config, seed=1)
    assert isinstance(source, SyntheticIQSource)

    path = tmp_path / "x.cf32"
    formats.write_cf32(path, _tone())
    file_source = create_iq_source(
        SourceConfig(type=IQSourceType.FILE, params={"path": str(path), "sample_rate_hz": 1000.0, "encoding": "cf32"})
    )
    assert isinstance(file_source, FileIQSource)


def test_factory_requires_dataset_config_for_synthetic():
    with pytest.raises(ValueError):
        create_iq_source(SourceConfig(type=IQSourceType.SYNTHETIC))


def test_factory_unknown_encoding_raises():
    with pytest.raises(ValueError):
        IQEncoding("bogus")
