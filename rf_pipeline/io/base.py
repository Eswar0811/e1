"""Abstract IQ source.

Every transport (synthetic generator, local files, a directory of captures,
SigMF recordings, live RTL-SDR hardware) implements this same interface.
Nothing above this layer (preprocessing, synchronization, transforms,
features, datasets, training, inference...) is allowed to know which
concrete source is active — see ``rf_pipeline/io/factory.py`` and
``config/config.yaml``'s ``source`` block. This mirrors the
``fog.io.base.PacketSource`` convention used elsewhere in this repo.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

import numpy as np


@dataclass(slots=True)
class IQRecording:
    """One contiguous complex-baseband IQ capture handed up from an :class:`IQSource`."""

    samples: np.ndarray
    sample_rate_hz: float
    center_freq_hz: float = 0.0
    label: str | None = None
    """Device/class label, when known (e.g. from a synthetic generator or a labeled dataset directory)."""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.samples.dtype != np.complex64:
            self.samples = self.samples.astype(np.complex64)
        if self.samples.ndim != 1:
            raise ValueError(f"IQRecording.samples must be 1-D, got shape {self.samples.shape}")

    @property
    def num_samples(self) -> int:
        return self.samples.shape[0]

    @property
    def duration_s(self) -> float:
        return self.num_samples / self.sample_rate_hz


class IQSourceError(RuntimeError):
    """Raised for connection / transport / decode failures in an IQSource."""


class IQSource(ABC):
    """Abstract base class for anything that can produce :class:`IQRecording` objects."""

    def __init__(self) -> None:
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    @abstractmethod
    def connect(self) -> None:
        """Open the underlying transport / prepare the underlying dataset."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the underlying transport."""

    @abstractmethod
    def read(self) -> IQRecording | None:
        """Return the next available recording, or ``None`` once exhausted."""

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.disconnect()

    def __iter__(self) -> IQSource:
        return self

    def __next__(self) -> IQRecording:
        recording = self.read()
        if recording is None:
            raise StopIteration
        return recording
