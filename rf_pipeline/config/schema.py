"""Pydantic schemas for every configuration file used by ``rf_pipeline``.

Nothing else in the package should hardcode a tunable value — it should come
from one of these models, loaded by :mod:`rf_pipeline.config.loader`. Mirrors
the convention used by ``fog/config/schema.py`` and
``puf_simulation/config/schema.py``.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# --------------------------------------------------------------------------
# Shared enums
# --------------------------------------------------------------------------
class IQSourceType(StrEnum):
    SYNTHETIC = "synthetic"
    FILE = "file"
    DIRECTORY = "directory"
    SIGMF = "sigmf"
    RTLSDR = "rtlsdr"


class IQEncoding(StrEnum):
    CF32 = "cf32"
    CS16 = "cs16"
    NUMPY = "numpy"
    HDF5 = "hdf5"


class NormalizationMethod(StrEnum):
    NONE = "none"
    MINMAX = "minmax"
    ZSCORE = "zscore"
    UNIT_ENERGY = "unit_energy"


class WindowFunction(StrEnum):
    RECTANGULAR = "rectangular"
    HANN = "hann"
    HAMMING = "hamming"
    BLACKMAN = "blackman"


class SpectrogramMode(StrEnum):
    MAGNITUDE = "magnitude"
    LOG = "log"
    POWER = "power"
    PHASE = "phase"


class FeatureKind(StrEnum):
    RAW_IQ = "raw_iq"
    SPECTROGRAM = "spectrogram"
    LOG_SPECTROGRAM = "log_spectrogram"
    STATISTICAL = "statistical"


class ModelArchitecture(StrEnum):
    BASELINE_CNN = "baseline_cnn"
    LIGHTWEIGHT_CNN = "lightweight_cnn"
    RESNET18 = "resnet18"


class OptimizerName(StrEnum):
    ADAM = "adam"
    ADAMW = "adamw"
    SGD = "sgd"


class LRSchedulerName(StrEnum):
    NONE = "none"
    STEP = "step"
    COSINE = "cosine"
    PLATEAU = "plateau"


class DeviceName(StrEnum):
    AUTO = "auto"
    CPU = "cpu"
    CUDA = "cuda"


class ExportFormat(StrEnum):
    CSV = "csv"
    JSON = "json"
    SQLITE = "sqlite"


# --------------------------------------------------------------------------
# config.yaml
# --------------------------------------------------------------------------
class PathsConfig(_StrictModel):
    raw_dir: str = "rf_pipeline/data/raw"
    processed_dir: str = "rf_pipeline/data/processed"
    spectrogram_dir: str = "rf_pipeline/data/spectrograms"
    models_dir: str = "rf_pipeline/data/models"
    plots_dir: str = "rf_pipeline/data/plots"
    reports_dir: str = "rf_pipeline/data/reports"
    exports_dir: str = "rf_pipeline/data/exports"
    db_path: str = "rf_pipeline/data/rf_pipeline.db"


class SourceConfig(_StrictModel):
    type: IQSourceType = IQSourceType.SYNTHETIC
    params: dict[str, str | float | int | bool] = Field(default_factory=dict)


class AppConfig(_StrictModel):
    project_name: str = "eh-clap-rf-pipeline"
    seed: int = 42
    paths: PathsConfig = Field(default_factory=PathsConfig)
    source: SourceConfig = Field(default_factory=SourceConfig)
    dataset_config_path: str = "rf_pipeline/config/dataset.yaml"
    preprocessing_config_path: str = "rf_pipeline/config/preprocessing.yaml"
    synchronization_config_path: str = "rf_pipeline/config/synchronization.yaml"
    transforms_config_path: str = "rf_pipeline/config/transforms.yaml"
    features_config_path: str = "rf_pipeline/config/features.yaml"
    model_config_path: str = "rf_pipeline/config/model.yaml"
    training_config_path: str = "rf_pipeline/config/training.yaml"
    plots_config_path: str = "rf_pipeline/config/plots.yaml"


# --------------------------------------------------------------------------
# dataset.yaml
# --------------------------------------------------------------------------
class ImpairmentRanges(_StrictModel):
    """Per-device RF impairment ranges the synthetic generator samples from.

    Each device draws one fixed value per field (its "fingerprint"); the
    range is how devices differ from one another, not per-sample jitter.
    """

    iq_amplitude_imbalance_db: tuple[float, float] = (0.1, 3.0)
    iq_phase_imbalance_deg: tuple[float, float] = (0.5, 8.0)
    dc_offset_i: tuple[float, float] = (-0.05, 0.05)
    dc_offset_q: tuple[float, float] = (-0.05, 0.05)
    cfo_ppm: tuple[float, float] = (-20.0, 20.0)
    phase_noise_std_rad: tuple[float, float] = (0.001, 0.02)
    pa_nonlinearity_gain: tuple[float, float] = (0.0, 0.15)


class SyntheticDatasetConfig(_StrictModel):
    num_devices: int = 8
    bursts_per_device: int = 120
    sample_rate_hz: float = 2_000_000.0
    center_freq_hz: float = 433_000_000.0
    symbol_rate_hz: float = 62_500.0
    burst_symbols: int = 64
    modulation: str = "gfsk"
    snr_db_range: tuple[float, float] = (5.0, 25.0)
    burst_spacing_symbols: int = 32
    impairments: ImpairmentRanges = Field(default_factory=ImpairmentRanges)

    @model_validator(mode="after")
    def _positive_counts(self) -> SyntheticDatasetConfig:
        if self.num_devices < 2:
            raise ValueError("num_devices must be >= 2 to train a classifier")
        if self.bursts_per_device < 1:
            raise ValueError("bursts_per_device must be >= 1")
        return self


class SplitConfig(_StrictModel):
    train_fraction: float = 0.70
    val_fraction: float = 0.15
    test_fraction: float = 0.15
    split_seed: int = 42

    @model_validator(mode="after")
    def _fractions_sum_to_one(self) -> SplitConfig:
        total = self.train_fraction + self.val_fraction + self.test_fraction
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"train/val/test fractions must sum to 1.0, got {total}")
        return self


class DatasetConfig(_StrictModel):
    dataset_name: str = "synthetic-v1"
    dataset_version: str = "1.0.0"
    synthetic: SyntheticDatasetConfig = Field(default_factory=SyntheticDatasetConfig)
    split: SplitConfig = Field(default_factory=SplitConfig)


# --------------------------------------------------------------------------
# preprocessing.yaml
# --------------------------------------------------------------------------
class DCOffsetConfig(_StrictModel):
    enabled: bool = True


class FrequencyCorrectionConfig(_StrictModel):
    enabled: bool = True
    max_search_ppm: float = 50.0
    fft_size: int = 4096


class NormalizationConfig(_StrictModel):
    enabled: bool = True
    method: NormalizationMethod = NormalizationMethod.UNIT_ENERGY


class IQImbalanceCorrectionConfig(_StrictModel):
    enabled: bool = False


class WindowingConfig(_StrictModel):
    enabled: bool = False
    window: WindowFunction = WindowFunction.HANN


class BandpassFilterConfig(_StrictModel):
    enabled: bool = False
    low_hz: float = 10_000.0
    high_hz: float = 900_000.0
    order: int = 4


class NoiseEstimationConfig(_StrictModel):
    enabled: bool = True
    method: str = "median_psd"


class AGCConfig(_StrictModel):
    enabled: bool = False
    target_rms: float = 1.0
    attack: float = 0.2
    release: float = 0.05


class PreprocessingConfig(_StrictModel):
    chain: list[str] = Field(
        default_factory=lambda: [
            "dc_offset",
            "iq_imbalance",
            "frequency_correction",
            "bandpass_filter",
            "normalization",
        ]
    )
    dc_offset: DCOffsetConfig = Field(default_factory=DCOffsetConfig)
    frequency_correction: FrequencyCorrectionConfig = Field(default_factory=FrequencyCorrectionConfig)
    normalization: NormalizationConfig = Field(default_factory=NormalizationConfig)
    iq_imbalance: IQImbalanceCorrectionConfig = Field(default_factory=IQImbalanceCorrectionConfig)
    windowing: WindowingConfig = Field(default_factory=WindowingConfig)
    bandpass_filter: BandpassFilterConfig = Field(default_factory=BandpassFilterConfig)
    noise_estimation: NoiseEstimationConfig = Field(default_factory=NoiseEstimationConfig)
    agc: AGCConfig = Field(default_factory=AGCConfig)


# --------------------------------------------------------------------------
# synchronization.yaml
# --------------------------------------------------------------------------
class EnergyDetectionConfig(_StrictModel):
    enabled: bool = True
    window_samples: int = 128
    threshold_db_above_noise: float = 6.0


class PreambleDetectionConfig(_StrictModel):
    enabled: bool = False
    preamble_symbols: int = 8
    correlation_threshold: float = 0.6


class BurstExtractionConfig(_StrictModel):
    pre_padding_samples: int = 32
    post_padding_samples: int = 32
    min_burst_samples: int = 64
    max_burst_samples: int = 65536


class SynchronizationConfig(_StrictModel):
    energy_detection: EnergyDetectionConfig = Field(default_factory=EnergyDetectionConfig)
    preamble_detection: PreambleDetectionConfig = Field(default_factory=PreambleDetectionConfig)
    burst_extraction: BurstExtractionConfig = Field(default_factory=BurstExtractionConfig)


# --------------------------------------------------------------------------
# transforms.yaml
# --------------------------------------------------------------------------
class STFTConfig(_StrictModel):
    n_fft: int = 256
    hop_length: int = 64
    win_length: int = 256
    window: WindowFunction = WindowFunction.HANN

    @model_validator(mode="after")
    def _hop_not_larger_than_window(self) -> STFTConfig:
        if self.hop_length > self.win_length:
            raise ValueError("hop_length must not exceed win_length")
        return self


class MelConfig(_StrictModel):
    enabled: bool = False
    n_mels: int = 64
    fmin_hz: float = 0.0
    fmax_hz: float | None = None


class TransformConfig(_StrictModel):
    stft: STFTConfig = Field(default_factory=STFTConfig)
    spectrogram_mode: SpectrogramMode = SpectrogramMode.LOG
    mel: MelConfig = Field(default_factory=MelConfig)


# --------------------------------------------------------------------------
# features.yaml
# --------------------------------------------------------------------------
class StatisticalFeatureConfig(_StrictModel):
    max_moment_order: int = 4

    @model_validator(mode="after")
    def _moment_order_range(self) -> StatisticalFeatureConfig:
        if not (2 <= self.max_moment_order <= 8):
            raise ValueError("max_moment_order must be between 2 and 8")
        return self


class FeatureConfig(_StrictModel):
    kind: FeatureKind = FeatureKind.LOG_SPECTROGRAM
    normalize: bool = True
    statistical: StatisticalFeatureConfig = Field(default_factory=StatisticalFeatureConfig)
    fixed_length_samples: int = 4096


# --------------------------------------------------------------------------
# model.yaml
# --------------------------------------------------------------------------
class ModelConfig(_StrictModel):
    architecture: ModelArchitecture = ModelArchitecture.LIGHTWEIGHT_CNN
    input_channels: int = 1
    num_classes: int = 8
    dropout: float = 0.3
    pretrained_backbone: bool = False

    @model_validator(mode="after")
    def _valid_dropout(self) -> ModelConfig:
        if not (0.0 <= self.dropout < 1.0):
            raise ValueError("dropout must be in [0.0, 1.0)")
        return self


# --------------------------------------------------------------------------
# training.yaml
# --------------------------------------------------------------------------
class EarlyStoppingConfig(_StrictModel):
    enabled: bool = True
    patience: int = 8
    min_delta: float = 1e-4


class LRSchedulerConfig(_StrictModel):
    name: LRSchedulerName = LRSchedulerName.PLATEAU
    step_size: int = 10
    gamma: float = 0.5
    patience: int = 4


class TrainingConfig(_StrictModel):
    epochs: int = 30
    batch_size: int = 32
    learning_rate: float = 1e-3
    weight_decay: float = 1e-4
    optimizer: OptimizerName = OptimizerName.ADAMW
    lr_scheduler: LRSchedulerConfig = Field(default_factory=LRSchedulerConfig)
    early_stopping: EarlyStoppingConfig = Field(default_factory=EarlyStoppingConfig)
    num_workers: int = 0
    device: DeviceName = DeviceName.AUTO
    checkpoint_every_epochs: int = 1
    seed: int = 42


# --------------------------------------------------------------------------
# plots.yaml
# --------------------------------------------------------------------------
class PlotsConfig(_StrictModel):
    dpi: int = 300
    formats: list[str] = Field(default_factory=lambda: ["png"])
    style: str = "seaborn-v0_8-whitegrid"
    palette: str = "deep"
    figure_width_in: float = 8.0
    figure_height_in: float = 5.0
    embedding_method: str = "tsne"

    @model_validator(mode="after")
    def _min_dpi(self) -> PlotsConfig:
        if self.dpi < 300:
            raise ValueError("dpi must be >= 300 for publication-quality output")
        return self
