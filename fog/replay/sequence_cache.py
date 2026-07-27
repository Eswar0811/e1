"""Bounded LRU cache of exact (node_id, sequence_number) pairs.

Complements :class:`~fog.replay.sliding_window.SlidingWindow`: the window
handles ordering/out-of-window rejection, this cache catches exact-duplicate
resubmission of a sequence number regardless of window position.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field


@dataclass(slots=True)
class SequenceCache:
    max_size: int = 4096
    _seen: OrderedDict[tuple[int, int], None] = field(default_factory=OrderedDict, init=False, repr=False)

    def is_duplicate(self, node_id: int, sequence_number: int) -> bool:
        key = (node_id, sequence_number)
        if key in self._seen:
            self._seen.move_to_end(key)
            return True
        self._seen[key] = None
        if len(self._seen) > self.max_size:
            self._seen.popitem(last=False)
        return False

    def __len__(self) -> int:
        return len(self._seen)
