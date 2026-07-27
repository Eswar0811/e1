# fog/replay

Cross-packet replay-attack defense, run once per packet after `AuthEngine`
reports success.

- `sliding_window.py` — `SlidingWindow` (IPsec/WireGuard-style bitmap window
  per node): accepts in-order and moderately out-of-order sequence numbers,
  rejects anything too old or already-seen within the window
- `nonce_cache.py` — `NonceCache`: bounded, TTL-expiring cache of
  `(node_id, nonce)` pairs, LRU-evicted when full
- `sequence_cache.py` — `SequenceCache`: bounded LRU set of exact
  `(node_id, sequence_number)` pairs — catches an exact duplicate
  resubmission independent of window position
- `protection.py` — `ReplayProtector.check(packet)` runs timestamp-drift,
  sequence-cache, sliding-window, and nonce-cache checks in that order,
  returning `AuthResult.AUTH_SUCCESS` or `AUTH_REPLAY`/`AUTH_TIMEOUT` with a
  human-readable reason. Cache sizes and TTLs come entirely from
  `authentication.yaml`'s nested `replay:` block.

## Example

```python
from fog.replay import ReplayProtector

protector = ReplayProtector(auth_config.replay)
result = protector.check(packet)
if not result.ok:
    print(result.result, result.reason)   # e.g. AUTH_REPLAY, "duplicate nonce"
```

## Tests

`fog/tests/test_replay.py`
