# fog/auth

Authentication as an explicit state machine, plus pluggable key material.

- `engine.py` — `AuthEngine.authenticate(packet)` walks:
  `RECEIVED -> VALIDATING_INTEGRITY -> VALIDATING_TIMESTAMP -> VALIDATING_NONCE
  -> VALIDATING_SEQUENCE -> VERIFYING_TAG -> SUCCESS | FAILED`, returning an
  `AuthDecision(result: AuthResult, state: AuthState, reason: str)`. Results:
  `AUTH_SUCCESS`, `AUTH_FAIL`, `AUTH_TIMEOUT`, `AUTH_REPLAY`,
  `AUTH_INVALID_KEY`, `AUTH_BAD_PACKET`, `AUTH_BAD_NONCE`, `AUTH_BAD_SEQUENCE`
- `crypto.py` — `compute_tag`/`verify_tag` (HMAC-SHA256, truncated), shared
  by the engine *and* the simulator so both sides compute tags identically
- `keystore.py` — `KeyProvider` ABC with two implementations:
  `SimulatedKeyProvider` (reads `authentication.yaml`'s `simulated_keys`) and
  `FirmwareKeyProvider` (reads a JSON file firmware's key exchange writes).
  `build_key_store(auth_config)` picks one based on `key_provider` —
  **swapping simulated keys for firmware-issued keys is a one-line config
  change**, everything downstream only ever calls `KeyStore.get_key(node_id)`.

`AuthEngine` only checks packet-local *format* correctness (is there a
nonce, is the sequence number sane) — it never returns `AUTH_REPLAY`.
Cross-packet replay detection (has this exact nonce/sequence been seen
before) is a separate pipeline stage that runs after authentication
succeeds — see `fog/replay/`.

## Example

```python
from fog.auth import AuthEngine, build_key_store

key_store = build_key_store(auth_config)          # from authentication.yaml
engine = AuthEngine(auth_config, key_store)
decision = engine.authenticate(packet)
print(decision.result, decision.reason)
```

## Tests

`fog/tests/test_auth.py`
