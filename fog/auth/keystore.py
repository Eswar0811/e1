"""Pluggable key material sources.

Swapping ``authentication.yaml``'s ``key_provider`` from ``simulated`` to
``firmware`` is the *only* change required to move from simulator-generated
keys to real firmware-provisioned keys — the :class:`KeyStore` interface and
everything that consumes it (the auth engine) stays identical.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path

from fog.config.schema import AuthConfig, KeyProviderType


class KeyProvider(ABC):
    """Resolves a node ID to its shared authentication key."""

    @abstractmethod
    def get_key(self, node_id: int) -> bytes | None: ...

    @abstractmethod
    def has_key(self, node_id: int) -> bool: ...


class SimulatedKeyProvider(KeyProvider):
    """Keys sourced directly from ``authentication.yaml`` (hex-encoded)."""

    def __init__(self, simulated_keys: dict[int, str]) -> None:
        self._keys: dict[int, bytes] = {node_id: bytes.fromhex(hex_key) for node_id, hex_key in simulated_keys.items()}

    def get_key(self, node_id: int) -> bytes | None:
        return self._keys.get(node_id)

    def has_key(self, node_id: int) -> bool:
        return node_id in self._keys


class FirmwareKeyProvider(KeyProvider):
    """Keys sourced from a JSON file written by the real hardware's key exchange.

    File format: ``{"<node_id>": "<hex key>", ...}`` — identical shape to
    ``simulated_keys`` in ``authentication.yaml`` so the two providers are
    drop-in compatible.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._keys: dict[int, bytes] = {}
        self.reload()

    def reload(self) -> None:
        if not self._path.exists():
            self._keys = {}
            return
        with self._path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self._keys = {int(node_id): bytes.fromhex(hex_key) for node_id, hex_key in raw.items()}

    def get_key(self, node_id: int) -> bytes | None:
        return self._keys.get(node_id)

    def has_key(self, node_id: int) -> bool:
        return node_id in self._keys


class KeyStore:
    """Thin façade the auth engine talks to, independent of the active provider."""

    def __init__(self, provider: KeyProvider) -> None:
        self._provider = provider

    def get_key(self, node_id: int) -> bytes | None:
        return self._provider.get_key(node_id)

    def has_key(self, node_id: int) -> bool:
        return self._provider.has_key(node_id)


def build_key_store(auth_config: AuthConfig) -> KeyStore:
    """Construct the :class:`KeyStore` selected by ``authentication.yaml``."""
    if auth_config.key_provider == KeyProviderType.SIMULATED:
        return KeyStore(SimulatedKeyProvider(auth_config.simulated_keys))
    if auth_config.key_provider == KeyProviderType.FIRMWARE:
        if auth_config.firmware_key_store_path is None:
            raise ValueError("key_provider is 'firmware' but firmware_key_store_path is unset")
        return KeyStore(FirmwareKeyProvider(auth_config.firmware_key_store_path))
    raise ValueError(f"unknown key_provider {auth_config.key_provider!r}")
