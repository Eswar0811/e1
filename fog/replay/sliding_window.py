"""Per-node anti-replay sliding window over sequence numbers.

Classic IPsec/WireGuard-style bitmap window: sequence numbers within
``window_size`` of the highest one seen are accepted once each; anything
older than the window, or already marked seen inside it, is a replay.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class SlidingWindow:
    window_size: int = 64
    _highest: int = -1
    _bitmap: int = 0  # bit i set => (_highest - i) has been seen

    def check_and_update(self, sequence_number: int) -> bool:
        """Return True if ``sequence_number`` is new (accept), False if replayed."""
        if sequence_number > self._highest:
            shift = sequence_number - self._highest
            if shift >= self.window_size:
                self._bitmap = 0
            else:
                self._bitmap <<= shift
                self._bitmap &= (1 << self.window_size) - 1
            self._bitmap |= 1
            self._highest = sequence_number
            return True

        distance = self._highest - sequence_number
        if distance >= self.window_size:
            return False  # too old, outside window

        bit = 1 << distance
        if self._bitmap & bit:
            return False  # already seen
        self._bitmap |= bit
        return True

    def reset(self) -> None:
        self._highest = -1
        self._bitmap = 0


@dataclass(slots=True)
class PerNodeSlidingWindow:
    """One :class:`SlidingWindow` per node ID, created lazily."""

    window_size: int = 64
    _windows: dict[int, SlidingWindow] = field(default_factory=dict)

    def check_and_update(self, node_id: int, sequence_number: int) -> bool:
        window = self._windows.setdefault(node_id, SlidingWindow(self.window_size))
        return window.check_and_update(sequence_number)

    def reset(self, node_id: int | None = None) -> None:
        if node_id is None:
            self._windows.clear()
        else:
            self._windows.pop(node_id, None)
