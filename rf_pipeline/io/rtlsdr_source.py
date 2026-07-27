"""RTL-SDR live IQ source (Phase F1 stub — hardware not yet available).

This is the **only** file that needs real code once the RTL-SDR arrives.
The constructor signature and :class:`~rf_pipeline.io.base.IQSource`
contract are final now so nothing above this layer (preprocessing,
synchronization, transforms, features, datasets, training, inference) has
to change: swap ``source.type: synthetic`` for ``source.type: rtlsdr`` in
``config/config.yaml`` and everything downstream keeps working unmodified.

Implementation plan for when hardware is available (``pip install pyrtlsdr``)::

    from rtlsdr import RtlSdr

    def connect(self) -> None:
        self._device = RtlSdr(device_index=self.device_index)
        self._device.sample_rate = self.sample_rate_hz
        self._device.center_freq = self.center_freq_hz
        self._device.gain = self.gain_db if self.gain_db is not None else "auto"
        self._connected = True

    def read(self) -> IQRecording | None:
        samples = self._device.read_samples(self.num_samples_per_read)
        return IQRecording(samples=samples.astype(np.complex64), ...)

    def disconnect(self) -> None:
        self._device.close()
"""

from __future__ import annotations

from rf_pipeline.io.base import IQRecording, IQSource

_INSTALL_HINT = (
    "RTLSDRIQSource is a stub: no RTL-SDR hardware/driver integration exists yet. "
    "Install `pyrtlsdr` and implement connect()/read()/disconnect() per the module "
    "docstring in rf_pipeline/io/rtlsdr_source.py — no other module needs to change."
)


class RTLSDRIQSource(IQSource):
    """Live RTL-SDR capture source. Not yet implemented — see module docstring."""

    def __init__(
        self,
        device_index: int = 0,
        sample_rate_hz: float = 2_000_000.0,
        center_freq_hz: float = 433_000_000.0,
        gain_db: float | None = None,
        num_samples_per_read: int = 262_144,
    ) -> None:
        super().__init__()
        self.device_index = device_index
        self.sample_rate_hz = sample_rate_hz
        self.center_freq_hz = center_freq_hz
        self.gain_db = gain_db
        self.num_samples_per_read = num_samples_per_read

    def connect(self) -> None:
        raise NotImplementedError(_INSTALL_HINT)

    def disconnect(self) -> None:
        raise NotImplementedError(_INSTALL_HINT)

    def read(self) -> IQRecording | None:
        raise NotImplementedError(_INSTALL_HINT)
