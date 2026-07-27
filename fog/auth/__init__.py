"""Authentication engine, key material, and low-level crypto helpers."""

from fog.auth.crypto import compute_tag, verify_tag
from fog.auth.engine import AuthDecision, AuthEngine
from fog.auth.keystore import (
    FirmwareKeyProvider,
    KeyProvider,
    KeyStore,
    SimulatedKeyProvider,
    build_key_store,
)

__all__ = [
    "AuthDecision",
    "AuthEngine",
    "FirmwareKeyProvider",
    "KeyProvider",
    "KeyStore",
    "SimulatedKeyProvider",
    "build_key_store",
    "compute_tag",
    "verify_tag",
]
