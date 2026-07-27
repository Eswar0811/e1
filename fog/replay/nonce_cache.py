"""Bounded, TTL-expiring cache of recently seen (node_id, nonce) pairs."""

from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass(slots=True)
class NonceCache:
    max_size: int = 4096
    ttl_s: float = 3600.0
    _entries: OrderedDict[tuple[int, bytes], float] = field(default_factory=OrderedDict, init=False, repr=False)

    def seen(self, node_id: int, nonce: bytes, now: float | None = None) -> bool:
        """Record (node_id, nonce). Returns True if it was already present (replay)."""
        now = time.time() if now is None else now
        self.expire(now)
        key = (node_id, nonce)
        if key in self._entries:
            self._entries.move_to_end(key)
            return True
        self._entries[key] = now + self.ttl_s
        if len(self._entries) > self.max_size:
            self._entries.popitem(last=False)
        return False

    def expire(self, now: float | None = None) -> int:
        """Remove expired entries; returns the number removed."""
        now = time.time() if now is None else now
        removed = 0
        for key in list(self._entries.keys()):
            if self._entries[key] <= now:
                del self._entries[key]
                removed += 1
            else:
                break  # OrderedDict insertion order == expiry order
        return removed

    def __len__(self) -> int:
        return len(self._entries)
