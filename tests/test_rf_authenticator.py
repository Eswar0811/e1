from __future__ import annotations

from pathlib import Path

import numpy as np

from authentication.config import AuthenticationConfig
from authentication.rf_authenticator import RFAuthenticator, create_iq_source
from rf_pipeline.io.base import IQRecording, IQSource
from tests.conftest import make_burst_iq, requires_checkpoint

SAMPLE_RATE = 2_000_000.0


class _StaticIQSource(IQSource):
    """Test double: yields one fixed recording, then exhausts."""

    def __init__(self, samples: np.ndarray | None, sample_rate_hz: float = SAMPLE_RATE) -> None:
        super().__init__()
        self._samples = samples
        self._sample_rate_hz = sample_rate_hz
        self._served = False

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def read(self) -> IQRecording | None:
        if self._served or self._samples is None:
            return None
        self._served = True
        return IQRecording(samples=self._samples, sample_rate_hz=self._sample_rate_hz)


@requires_checkpoint
def test_identify_from_iq_happy_path(auth_config: AuthenticationConfig, burst_iq: np.ndarray) -> None:
    authenticator = RFAuthenticator(auth_config.model, auth_config.burst_detection, auth_config.spectrogram)
    result = authenticator.identify_from_iq(burst_iq, SAMPLE_RATE)

    assert result.ok
    assert result.predicted_node in {"node1", "node2", "node3"}
    assert 0.0 <= result.confidence <= 1.0
    assert result.class_probabilities
    assert result.preprocessing_latency_ms > 0
    assert result.inference_latency_ms > 0


@requires_checkpoint
def test_identify_from_iq_no_burst_detected(auth_config: AuthenticationConfig) -> None:
    authenticator = RFAuthenticator(auth_config.model, auth_config.burst_detection, auth_config.spectrogram)
    rng = np.random.default_rng(3)
    n = int(SAMPLE_RATE * 0.1)
    quiet = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64) * 0.001

    result = authenticator.identify_from_iq(quiet, SAMPLE_RATE)

    assert not result.ok
    assert result.predicted_node is None
    assert result.confidence == 0.0
    assert result.error is not None


@requires_checkpoint
def test_identify_from_source_measures_capture_latency(auth_config: AuthenticationConfig, burst_iq: np.ndarray) -> None:
    authenticator = RFAuthenticator(auth_config.model, auth_config.burst_detection, auth_config.spectrogram)
    source = _StaticIQSource(burst_iq)
    source.connect()

    result = authenticator.identify_from_source(source)

    assert result.ok
    assert result.capture_latency_ms >= 0.0
    assert result.total_latency_ms >= result.preprocessing_latency_ms + result.inference_latency_ms


@requires_checkpoint
def test_identify_from_source_when_exhausted(auth_config: AuthenticationConfig) -> None:
    authenticator = RFAuthenticator(auth_config.model, auth_config.burst_detection, auth_config.spectrogram)
    source = _StaticIQSource(None)
    source.connect()

    result = authenticator.identify_from_source(source)

    assert not result.ok
    assert "exhausted" in result.error


@requires_checkpoint
def test_keep_spectrograms_retains_file(
    tmp_path: Path, rf_model_config, auth_config: AuthenticationConfig, burst_iq: np.ndarray
) -> None:
    kept_config = rf_model_config.model_copy(update={"keep_spectrograms": True})
    authenticator = RFAuthenticator(kept_config, auth_config.burst_detection, auth_config.spectrogram)
    authenticator.identify_from_iq(burst_iq, SAMPLE_RATE)

    scratch_files = list(Path(kept_config.scratch_dir).glob("*.png"))
    assert len(scratch_files) == 1


@requires_checkpoint
def test_default_scratch_dir_is_cleaned_up(auth_config: AuthenticationConfig, burst_iq: np.ndarray) -> None:
    authenticator = RFAuthenticator(auth_config.model, auth_config.burst_detection, auth_config.spectrogram)
    authenticator.identify_from_iq(burst_iq, SAMPLE_RATE)

    scratch_files = list(Path(auth_config.model.scratch_dir).glob("*.png"))
    assert scratch_files == []


def test_create_iq_source_synthetic(auth_config: AuthenticationConfig) -> None:
    source = create_iq_source(auth_config.rf_capture, seed=1)
    source.connect()
    recording = source.read()
    assert recording is not None
    assert recording.sample_rate_hz == auth_config.rf_capture.rtl_sdr_sample_rate
    source.disconnect()


def test_create_iq_source_file(tmp_path: Path) -> None:
    from authentication.config import RFCaptureConfig, RFSourceType
    from rf_pipeline.io import formats

    samples = make_burst_iq(sample_rate_hz=SAMPLE_RATE, duration_s=0.05)
    path = tmp_path / "capture.npy"
    formats.write_numpy(path, samples)

    config = RFCaptureConfig(
        source_type=RFSourceType.FILE,
        rtl_sdr_sample_rate=SAMPLE_RATE,
        params={"path": str(path), "encoding": "numpy", "label": "node1"},
    )
    source = create_iq_source(config)
    source.connect()
    recording = source.read()
    assert recording is not None
    assert recording.label == "node1"
    np.testing.assert_allclose(recording.samples, samples.astype(np.complex64))
