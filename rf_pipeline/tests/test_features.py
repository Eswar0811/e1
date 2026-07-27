from __future__ import annotations

import numpy as np
import pytest

from rf_pipeline.config.schema import FeatureConfig, FeatureKind
from rf_pipeline.features.base import pad_or_truncate, pad_or_truncate_time_axis
from rf_pipeline.features.factory import create_feature_extractor
from rf_pipeline.features.raw_iq import RawIQFeatureExtractor
from rf_pipeline.features.statistical import StatisticalFeatureExtractor


def test_pad_or_truncate_pads_short_and_crops_long():
    short = np.arange(5, dtype=np.complex64)
    assert pad_or_truncate(short, 10).shape == (10,)
    assert np.array_equal(pad_or_truncate(short, 10)[:5], short)

    long = np.arange(10, dtype=np.complex64)
    assert pad_or_truncate(long, 4).shape == (4,)


def test_pad_or_truncate_exact_length_is_noop():
    x = np.arange(8, dtype=np.complex64)
    assert pad_or_truncate(x, 8) is x


def test_pad_or_truncate_time_axis():
    spec = np.ones((4, 3))
    assert pad_or_truncate_time_axis(spec, 5).shape == (4, 5)
    assert pad_or_truncate_time_axis(spec, 2).shape == (4, 2)


@pytest.mark.parametrize("kind", list(FeatureKind))
def test_every_feature_kind_matches_declared_output_shape(kind, transform_config, one_recording):
    config = FeatureConfig(kind=kind, fixed_length_samples=2048)
    extractor = create_feature_extractor(config, transform_config)
    x = extractor.extract(one_recording)
    assert x.shape == extractor.output_shape
    assert x.dtype == np.float32


def test_raw_iq_extractor_channel_order(feature_config):
    extractor = RawIQFeatureExtractor(FeatureConfig(fixed_length_samples=16, normalize=False))
    from rf_pipeline.io.base import IQRecording

    samples = (np.arange(16) + 1j * np.arange(16, 32)).astype(np.complex64)
    rec = IQRecording(samples=samples, sample_rate_hz=1.0)
    x = extractor.extract(rec)
    assert np.allclose(x[0, 0, :], samples.real)
    assert np.allclose(x[1, 0, :], samples.imag)


def test_statistical_extractor_moment_count():
    config = FeatureConfig(kind=FeatureKind.STATISTICAL, fixed_length_samples=64)
    config.statistical.max_moment_order = 3
    extractor = StatisticalFeatureExtractor(config)
    assert extractor.output_shape == (4 * 3,)


def test_factory_raises_on_unknown_kind(transform_config):
    config = FeatureConfig(fixed_length_samples=64)
    object.__setattr__(config, "kind", "not-a-kind")
    with pytest.raises(ValueError):
        create_feature_extractor(config, transform_config)
