# puf_simulation/helper_data/ecc (Phase D5)

Every ECC backend implements `base.ECCCode` (`encode`, `decode`,
`codeword_length_bits`, `params()`), so `helper_data.generator` and
`reconstruction.engine` are written once against the interface and never
change when a backend is swapped.

| Backend | Status | Notes |
|---|---|---|
| `repetition.py` -- `RepetitionCode` | fully implemented | Each secret bit repeated `repetition_factor` times (must be odd); decoded by per-block majority vote, correcting up to `(repetition_factor - 1) // 2` errors per block. Default and only backend with a real `decode()` today. |
| `bch.py` -- `BCHCode` | placeholder | Exposes `codeword_length_bits` from a placeholder code rate so pipeline sizing/tests work today; `encode`/`decode` raise `NotImplementedError` until a real BCH implementation is wired in. |
| `reed_solomon.py` -- `ReedSolomonCode` | placeholder | Same role as `BCHCode`, for a symbol-domain RS code. |

`create_ecc(config: ECCConfig) -> ECCCode` (in `__init__.py`) is the factory
every caller should use, keyed off `reconstruction.yaml`'s `ecc.name`.

## Upgrading from the repetition code

Swapping in a real BCH/RS decoder means implementing `encode`/`decode` in
`bch.py`/`reed_solomon.py` and pointing `reconstruction.yaml`'s `ecc.name`
at it -- nothing in `helper_data.generator`, `reconstruction.engine`, or the
CLI needs to change, since they only ever call the `ECCCode` interface.

## Example

```python
import numpy as np
from puf_simulation.helper_data.ecc.repetition import RepetitionCode

ecc = RepetitionCode(secret_length_bits=128, repetition_factor=5)
secret = np.random.default_rng(0).integers(0, 2, 128, dtype=np.uint8)
codeword = ecc.encode(secret)
noisy = codeword.copy(); noisy[0] ^= 1; noisy[1] ^= 1   # 2 errors in one block -- within (5-1)//2=2
assert (ecc.decode(noisy) == secret).all()
```
