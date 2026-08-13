"""SRAM-PUF provisioning + on-device key reconstruction for Experiment 4.

Reuses ``puf_simulation``'s real enrollment/helper-data/reconstruction/KDF
engines unchanged (:mod:`puf_simulation.enrollment.engine`,
:mod:`puf_simulation.helper_data.generator`,
:mod:`puf_simulation.reconstruction.engine`, :mod:`puf_simulation.crypto.kdf`)
-- nothing here reimplements fuzzy extraction.

Security model (standard code-offset fuzzy extractor, e.g. Intrinsic ID's
QuiddiKey): enrollment happens *once*, offline, at provisioning time
(:func:`provision_device`) -- it is the only place the raw enrolled secret
and derived key ever exist together. What gets shipped afterward is:

* to the device: ``HelperData`` (public, no secret material -- see its
  docstring) baked into firmware, so *every* cold boot the physical SRAM
  can independently re-derive the identical key from a fresh, noisy
  reading (:func:`reconstruct_device_key`) without ever storing the key in
  flash.
* to the fog node: the derived key's hex, loaded into the *existing*
  :class:`fog.auth.keystore.SimulatedKeyProvider`/``authentication.yaml``
  exactly like an HMAC key today -- the fog never sees a raw PUF reading
  and never re-runs reconstruction itself. This is why
  ``experiment4/auth_engine.py`` has no separate "PUF check" step: PUF
  involvement is provisioning-time-only, and correct ASCON verification
  under the provisioned key *is* the PUF check (a wrong/absent device
  could not have derived that key).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from puf_simulation.config.schema import CryptoConfig, EnrollmentConfig, SyntheticConfig
from puf_simulation.core.models import DeviceKey, HelperData, ReconstructionResult, SRAMImage
from puf_simulation.crypto.kdf import derive_key
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.helper_data.ecc.base import ECCCode
from puf_simulation.helper_data.ecc.repetition import RepetitionCode
from puf_simulation.helper_data.generator import HelperDataGenerator
from puf_simulation.reconstruction.engine import ReconstructionEngine
from puf_simulation.synthetic.generator import SRAMGenerator


@dataclass(slots=True)
class ProvisionedDevice:
    """Everything provisioning produces for one device."""

    node_id: int
    helper: HelperData
    device_key: DeviceKey
    sram_generator: SRAMGenerator | None
    """Kept only so the *simulated* sender can draw fresh noisy boots that
    are consistent with this device's fabricated cell profile -- a stand-in
    for a real board's physical SRAM. Not part of what a real device ships.
    None for a device provisioned from real hardware captures (see
    experiment4.crypto.provision_from_capture) -- draw_noisy_boot() must
    never be called on one of those; there is no synthetic profile to draw
    from, only the real board itself."""


def build_ecc(repetition_factor: int = 5, secret_length_bits: int = 128) -> ECCCode:
    """The ECC backend Experiment 4 uses -- ``RepetitionCode``, the one
    fully-implemented backend in ``puf_simulation`` (``bch``/``reed_solomon``
    are documented placeholders, see ``puf_simulation/helper_data/ecc/bch.py``)."""
    return RepetitionCode(secret_length_bits=secret_length_bits, repetition_factor=repetition_factor)


def provision_device(
    node_id: int,
    *,
    synthetic_config: SyntheticConfig,
    enrollment_config: EnrollmentConfig,
    ecc: ECCCode,
    crypto_config: CryptoConfig,
    rng_seed: int,
) -> ProvisionedDevice:
    """One-time enrollment: fabricate the device's SRAM, enroll a reliable
    reference response, generate fuzzy-extractor helper data, and derive
    the long-term device key -- exactly the sequence a factory provisioning
    step would run against real cold-boot captures
    (``EnrollmentEngine.enroll_from_images``, see its docstring).
    """
    generator = SRAMGenerator(synthetic_config)
    engine = EnrollmentEngine(enrollment_config)
    enrollment = engine.enroll(generator)

    rng = np.random.default_rng(rng_seed)
    helper, secret_bits = HelperDataGenerator(ecc).generate(enrollment, rng)
    device_key = derive_key(secret_bits, crypto_config, salt=node_id.to_bytes(2, "big"))

    return ProvisionedDevice(
        node_id=node_id,
        helper=helper,
        device_key=device_key,
        sram_generator=generator,
    )


def draw_noisy_boot(device: ProvisionedDevice, boot_index: int) -> SRAMImage:
    """A fresh, independent noisy SRAM capture for ``device`` -- the
    simulated stand-in for power-cycling a real board between sessions."""
    return device.sram_generator.generate_boot(boot_index)


def reconstruct_device_key(
    noisy_image: SRAMImage, helper: HelperData, ecc: ECCCode, crypto_config: CryptoConfig, *, node_id: int
) -> tuple[DeviceKey | None, ReconstructionResult]:
    """On-device key re-derivation from a fresh noisy reading + baked-in
    helper data. Returns ``(None, result)`` if reconstruction's checksum
    check fails (see :class:`puf_simulation.reconstruction.engine.ReconstructionEngine`) --
    the caller should treat that as "this boot could not recover the PUF
    key" (e.g. abandon a FULL-mode session, or fall back a tier).
    """
    result = ReconstructionEngine(ecc).reconstruct(noisy_image, helper)
    if not result.success or result.recovered_secret is None:
        return None, result
    key = derive_key(result.recovered_secret, crypto_config, salt=node_id.to_bytes(2, "big"))
    return key, result
