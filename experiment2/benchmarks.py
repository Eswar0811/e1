"""Experiment 2 -- benchmark wrappers around each authentication primitive.

Per the experiment brief, these wrappers never implement cryptography
themselves:

* :class:`PUFBenchmark` calls the real, already-validated
  :class:`puf_simulation.synthetic.generator.SRAMGenerator` (Phase D) --
  the same power-up model ``pufsim`` uses elsewhere in this repo, so a
  "read" here is that same operation, not a reimplementation.
* :class:`ASCONBenchmark` and :class:`ECDHBenchmark` call well-vetted
  external libraries the operator installs (the ``ascon`` PyPI package for
  ASCON-128; ``cryptography`` for ECDH-P256). If the optional dependency
  isn't installed, ``run()`` raises a documented ``NotImplementedError`` --
  exactly the "stub until the driver/dependency is installed" convention
  already established by ``authentication.energy_monitor.INA219EnergyMonitor``
  and ``rf_pipeline.io.rtlsdr_source.RTLSDRIQSource`` -- rather than a
  hand-rolled substitute cipher.
"""

from __future__ import annotations

import logging
import os
import time
from abc import ABC, abstractmethod
from typing import Any

from experiment2.config import Experiment2Config
from experiment2.energy import EnergyIntegrator
from experiment2.logger import INA219Logger, TimingWindow, create_timing_window
from experiment2.models import IterationRecord

logger = logging.getLogger(__name__)


class PrimitiveBenchmark(ABC):
    """Base class: warmup -> timed repetitions -> per-iteration energy sample.

    Subclasses implement :meth:`_operation`, the single unit of work being
    measured (one SRAM-PUF read, one ASCON encrypt+tag, one ECDH key
    agreement, ...). Everything else -- the timing window, INA219 sampling,
    and trapezoidal integration -- is identical across primitives and lives
    here exactly once.
    """

    name: str

    def __init__(self, config: Experiment2Config, repetitions: int | None = None) -> None:
        self.config = config
        self.repetitions = repetitions if repetitions is not None else config.repetitions
        self._timing_window: TimingWindow = create_timing_window(config)
        self._logger = INA219Logger(config, primitive=self.name)

    def warmup(self, count: int | None = None) -> None:
        """Run the operation ``count`` times unmeasured (cache/branch warmup)."""
        n = count if count is not None else self.config.warmup
        for _ in range(n):
            self._operation()

    def run(self) -> list[IterationRecord]:
        """Run :attr:`repetitions` measured iterations; return one record each."""
        records: list[IterationRecord] = []
        with self._logger:
            for i in range(self.repetitions):
                self._timing_window.begin()
                self._operation()
                duration_s = self._timing_window.end()
                samples = self._logger.sample(duration_s)
                energy = EnergyIntegrator.integrate(samples)
                records.append(
                    IterationRecord(
                        timestamp=samples[0].timestamp,
                        primitive=self.name,
                        iteration=i,
                        voltage_v=EnergyIntegrator.mean_voltage_v(samples),
                        current_a=EnergyIntegrator.mean_current_a(samples),
                        power_w=EnergyIntegrator.mean_power_w(samples),
                        energy_j=energy.energy_j,
                        duration_s=duration_s,
                    )
                )
        return records

    def cleanup(self) -> None:
        """Release any resources the primitive's real implementation opened.
        Default no-op; override where a real backend holds a handle."""

    @abstractmethod
    def _operation(self) -> None:
        """Perform exactly one primitive execution (the unit being timed)."""


class IdleBenchmark(PrimitiveBenchmark):
    """Idle loop -- the MCU baseline every primitive's energy is measured
    against (see :class:`experiment2.energy.IdleEnergyCalculator`)."""

    name = "idle"

    def __init__(self, config: Experiment2Config, repetitions: int | None = None) -> None:
        super().__init__(config, repetitions if repetitions is not None else config.idle.repetitions)
        self._duration_s = config.idle.duration_s

    def _operation(self) -> None:
        time.sleep(self._duration_s)


class PUFBenchmark(PrimitiveBenchmark):
    """SRAM-PUF read -- delegates to the existing :mod:`puf_simulation` engine."""

    name = "puf"

    def __init__(self, config: Experiment2Config, repetitions: int | None = None) -> None:
        super().__init__(config, repetitions)
        from puf_simulation.config.schema import SyntheticConfig
        from puf_simulation.synthetic.generator import SRAMGenerator

        synth_cfg = SyntheticConfig(memory_size_bytes=config.puf.memory_size_bytes, seed=config.seed)
        self._generator = SRAMGenerator(synth_cfg)
        self._boot_index = 0

    def _operation(self) -> None:
        self._generator.generate_boot(self._boot_index)
        self._boot_index += 1


_ASCON_INSTALL_HINT = (
    "ASCONBenchmark requires the 'ascon' PyPI package (the pure-Python NIST "
    "lightweight-AEAD-competition-winner reference implementation) -- run "
    "`pip install ascon`. This wrapper intentionally does not implement ASCON "
    "itself; once installed, run() calls ascon.encrypt() directly with no other "
    "change needed."
)

try:
    import ascon as _ascon
except ImportError:  # pragma: no cover - exercised only when the optional dep is absent
    _ascon = None


class ASCONBenchmark(PrimitiveBenchmark):
    """ASCON-128 encrypt+tag -- delegates to the ``ascon`` PyPI reference implementation.

    Stub (raises :class:`NotImplementedError`) if that optional dependency
    isn't installed -- see the module docstring and ``_ASCON_INSTALL_HINT``.
    """

    name = "ascon"

    def __init__(self, config: Experiment2Config, repetitions: int | None = None) -> None:
        super().__init__(config, repetitions)
        cfg = config.ascon
        self._key = os.urandom(cfg.key_size_bytes)
        self._nonce = os.urandom(cfg.nonce_size_bytes)
        self._associated_data = os.urandom(cfg.associated_data_size_bytes)
        self._plaintext = os.urandom(cfg.plaintext_size_bytes)
        self._variant = cfg.variant

    def _operation(self) -> None:
        if _ascon is None:
            raise NotImplementedError(_ASCON_INSTALL_HINT)
        _ascon.encrypt(self._key, self._nonce, self._associated_data, self._plaintext, variant=self._variant)


_ECDH_INSTALL_HINT = (
    "ECDHBenchmark requires the 'cryptography' PyPI package (pyca/cryptography, "
    "OpenSSL-backed) -- run `pip install cryptography`. This wrapper intentionally "
    "does not implement ECDH itself; once installed, run() calls "
    "cryptography.hazmat.primitives.asymmetric.ec directly with no other change needed."
)

_ec: Any
try:
    from cryptography.hazmat.primitives.asymmetric import ec as _ec
except ImportError:  # pragma: no cover - exercised only when the optional dep is absent
    _ec = None

#: Fixed-size pool of ephemeral peer public keys, cycled via modulo so pool
#: size is independent of ``repetitions`` -- key *generation* is not part of
#: the "key agreement" primitive being measured, only exchange() itself.
_ECDH_PEER_POOL_SIZE = 64

_ECDH_CURVES = {"secp256r1": "SECP256R1", "secp384r1": "SECP384R1", "secp521r1": "SECP521R1"}


def _resolve_curve(name: str) -> Any:
    if _ec is None:
        raise NotImplementedError(_ECDH_INSTALL_HINT)
    if name not in _ECDH_CURVES:
        raise ValueError(f"unknown curve {name!r} (choose one of {sorted(_ECDH_CURVES)})")
    return getattr(_ec, _ECDH_CURVES[name])()


class ECDHBenchmark(PrimitiveBenchmark):
    """ECDH-P256 key agreement -- delegates to ``cryptography``'s OpenSSL-backed EC.

    Each iteration exchanges against a fresh-looking (pre-generated, pooled)
    peer public key, as a real handshake would, and times only the
    ``exchange()`` call -- matching the "Key Agreement" primitive
    definition, not key generation.
    """

    name = "ecdh"
    _local_key: Any
    _peer_public_keys: list[Any]
    _index: int

    def __init__(self, config: Experiment2Config, repetitions: int | None = None) -> None:
        super().__init__(config, repetitions)
        if _ec is None:
            self._local_key = None
            self._peer_public_keys = []
            self._index = 0
            return
        curve = _resolve_curve(config.ecdh.curve)
        self._local_key = _ec.generate_private_key(curve)
        self._peer_public_keys = [_ec.generate_private_key(curve).public_key() for _ in range(_ECDH_PEER_POOL_SIZE)]
        self._index = 0

    def _operation(self) -> None:
        if _ec is None or self._local_key is None:
            raise NotImplementedError(_ECDH_INSTALL_HINT)
        peer_public_key = self._peer_public_keys[self._index % len(self._peer_public_keys)]
        self._index += 1
        self._local_key.exchange(_ec.ECDH(), peer_public_key)


#: Maps the CLI's ``--primitive`` name to its wrapper class.
BENCHMARK_REGISTRY: dict[str, type[PrimitiveBenchmark]] = {
    "idle": IdleBenchmark,
    "puf": PUFBenchmark,
    "ascon": ASCONBenchmark,
    "ecdh": ECDHBenchmark,
}
