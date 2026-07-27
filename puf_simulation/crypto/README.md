# puf_simulation/crypto (Phase D7)

Deterministic device key derivation from a reconstructed PUF secret.

- `derive_key(secret_bits, config: CryptoConfig, *, salt=b"") -> DeviceKey`
  -- HKDF-SHA256 (RFC 5869, hand-rolled over `hmac`/`hashlib`, no extra
  dependency) or a plain SHA-256 fallback, selected by
  `config.algorithm`. Supports 128/192/256-bit output.
- `verify_key(reference_key, candidate_key) -> bool` -- constant-time
  comparison (`hmac.compare_digest`); never compare `DeviceKey.key_bytes`
  with `==` directly.
- `export_key(key, fmt="hex"|"base64") -> str` -- the only place key
  material is turned into text; call it explicitly and treat the result as
  a secret. `DeviceKey.__repr__` never prints `key_bytes` (only a
  16-hex-char SHA-256 fingerprint via `.fingerprint()`), so accidental
  `print(key)`/logging can't leak it.

## Example

```python
from puf_simulation.crypto.kdf import derive_key, verify_key, export_key

key = derive_key(secret_bits, cfg.crypto)
print(key)                     # DeviceKey(length_bits=256, algorithm='hkdf-sha256', fingerprint='...')
print(export_key(key, "hex"))  # the actual key material -- opt-in only
```

## Firmware parity

`derive_key` is deterministic and takes only `secret_bits` +
`CryptoConfig` -- the same inputs firmware must reproduce independently
from its own ECC-decoded secret. Matching `key.fingerprint()` (or, in a
real integration, the full key) between this module and firmware is the
acceptance test for "the algorithms match" -- see
`puf_simulation/docs/architecture.md`.
