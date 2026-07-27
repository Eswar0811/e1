"""Phase D5 -- interchangeable error-correcting-code backends.

Every backend implements :class:`puf_simulation.helper_data.ecc.base.ECCCode`
so :mod:`puf_simulation.helper_data.generator` and
:mod:`puf_simulation.reconstruction.engine` never need to know which one is
active. :func:`create_ecc` is the factory used everywhere else in the
framework.
"""

from __future__ import annotations

from puf_simulation.config.schema import ECCConfig, ECCName
from puf_simulation.helper_data.ecc.base import ECCCode
from puf_simulation.helper_data.ecc.bch import BCHCode
from puf_simulation.helper_data.ecc.reed_solomon import ReedSolomonCode
from puf_simulation.helper_data.ecc.repetition import RepetitionCode

__all__ = ["ECCCode", "RepetitionCode", "BCHCode", "ReedSolomonCode", "create_ecc"]


def create_ecc(config: ECCConfig) -> ECCCode:
    """Build the ECC backend named by ``config.name`` with its parameters."""
    if config.name == ECCName.REPETITION:
        return RepetitionCode(secret_length_bits=config.secret_length_bits, repetition_factor=config.repetition_factor)
    if config.name == ECCName.BCH:
        return BCHCode(secret_length_bits=config.secret_length_bits)
    if config.name == ECCName.REED_SOLOMON:
        return ReedSolomonCode(secret_length_bits=config.secret_length_bits)
    raise ValueError(f"unknown ECC backend: {config.name}")
