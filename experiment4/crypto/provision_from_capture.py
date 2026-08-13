"""Provisions one Experiment 4 device from *real* cold-boot SRAM captures.

``experiment4.crypto.puf.provision_device`` enrolls against
``SRAMGenerator`` -- a synthetic, fabricated SRAM model. That's correct for
the software-only simulation, but its output must never be baked into
``firmware/sender_exp4/provisioning_data.h``: synthetic helper data cannot
reconstruct against a real board's physical SRAM, so
``puf_reconstruct_key()`` will fail its checksum check on every real boot
(this is precisely what a "PUF reconstruction FAILED -- checksum mismatch"
firmware log means -- the provisioning data on file doesn't come from that
board's real SRAM, not a bug in the reconstruction algorithm).

This module runs the *same* enrollment/helper-data pipeline
(:mod:`puf_simulation.enrollment.engine`, :mod:`puf_simulation.helper_data`)
against real captured images instead, via
``EnrollmentEngine.enroll_from_images`` -- the exact seam
that module's docstring says is "the exact call a firmware-integration
layer will make once real ESP32 cold-boot captures are available."

Capture format expected: one raw binary file per cold boot, each exactly
``memory_size_bytes`` bytes (1024 for ``sender_exp4.ino``'s
``puf_sram_region`` -- see ``configs/experiment4.yaml``'s
``puf.synthetic.memory_size_bytes``), containing the SRAM bytes read
directly off the device. At least 2 are required; enrollment's majority
vote and reliability classification need enough independent boots to tell
a stable cell from a noisy one -- ``puf.enrollment.boot_count`` (default 20
in ``configs/experiment4.yaml``) is the number this repo's synthetic path
uses and a reasonable real-hardware target too.

No such capture firmware exists yet for ``sender_exp4.ino``'s 1024-byte
region specifically. ``firmware/experiment1_sender/experiment1_sender.ino``
+ ``experiment1.capture.SerialSRAMSource`` is this repo's proven
real-hardware SRAM-capture pipeline (``BEGIN_CAPTURE``/``DATA=<hex>``/
``CRC32=<hex>``/``END_CAPTURE`` framing over serial) -- it captures a
different, 512-byte region (``configs/experiment1.yaml``), so it cannot be
pointed at this module unmodified, but it is the reference implementation
to adapt (dump ``puf_sram_region`` instead of Experiment 1's own capture
buffer) rather than writing a new capture protocol from scratch.

Note: ``ProvisionedDevice.device_key`` (from ``puf_simulation.crypto.kdf
.derive_key``) is computed here for API parity with
``experiment4.crypto.puf.provision_device``, but it will **not** match the
key ``sender_exp4.ino`` prints at boot -- ``puf_fuzzy_extractor.cpp``'s
``mbedtls_hkdf`` call salts with the raw 4-byte little-endian ``node_id``
(``sizeof(uint32_t)``), while ``derive_key`` is always called elsewhere in
this repo with a 2-byte big-endian salt. The two were never meant to be
compared: the real per-device key is obtained by copying what the firmware
itself prints once at boot (see ``sender_exp4.ino``'s "PUF KEY" block),
never by independently recomputing it here.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from puf_simulation.config.schema import CryptoConfig, EnrollmentConfig
from puf_simulation.core.models import SRAMImage
from puf_simulation.crypto.kdf import derive_key
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.helper_data.ecc.base import ECCCode
from puf_simulation.helper_data.generator import HelperDataGenerator

from experiment4.crypto.puf import ProvisionedDevice, build_ecc


class CaptureFormatError(ValueError):
    """Raised when a capture file doesn't match the expected size/count."""


def load_boot_images(capture_dir: Path, *, memory_size_bytes: int, seed: int) -> list[SRAMImage]:
    """Reads every ``*.bin`` file in ``capture_dir`` (sorted by name, so
    filenames should sort in capture order -- e.g. ``boot_000.bin``,
    ``boot_001.bin``, ...) as one raw SRAM capture each.
    """
    paths = sorted(capture_dir.glob("*.bin"))
    if len(paths) < 2:
        raise CaptureFormatError(
            f"found {len(paths)} *.bin file(s) in {capture_dir}, need at least 2 cold-boot captures to enroll"
        )

    images = []
    for i, path in enumerate(paths):
        raw = path.read_bytes()
        if len(raw) != memory_size_bytes:
            raise CaptureFormatError(
                f"{path.name}: {len(raw)} bytes, expected exactly {memory_size_bytes} "
                f"(sender_exp4.ino's puf_sram_region size)"
            )
        bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8))
        images.append(
            SRAMImage(
                bits=bits,
                memory_size_bytes=memory_size_bytes,
                boot_index=i,
                seed=seed,
                source="hardware",
                metadata={"capture_file": path.name},
            )
        )
    return images


def provision_device_from_real_capture(
    node_id: int,
    boot_images: list[SRAMImage],
    *,
    enrollment_config: EnrollmentConfig,
    ecc: ECCCode,
    crypto_config: CryptoConfig,
    rng_seed: int,
) -> ProvisionedDevice:
    """Enrolls ``boot_images`` (real hardware captures) and returns a
    :class:`ProvisionedDevice` renderable via
    ``experiment4.crypto.provisioning_export.render_c_header`` -- the
    real-capture counterpart of
    ``experiment4.crypto.puf.provision_device``.
    """
    engine = EnrollmentEngine(enrollment_config)
    enrollment = engine.enroll_from_images(boot_images)

    rng = np.random.default_rng(rng_seed)
    helper, secret_bits = HelperDataGenerator(ecc).generate(enrollment, rng)
    device_key = derive_key(secret_bits, crypto_config, salt=node_id.to_bytes(2, "big"))

    return ProvisionedDevice(
        node_id=node_id,
        helper=helper,
        device_key=device_key,
        sram_generator=None,  # no synthetic stand-in needed -- boots were real
    )
