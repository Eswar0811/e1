# puf_simulation/helper_data (Phase D4/D5)

Helper-data generation (code-offset fuzzy extractor) and the interchangeable
ECC backend abstraction it's built on.

- `generator.py` -- `HelperDataGenerator(ecc).generate(enrollment, rng)`.
  Picks the first `ecc.codeword_length_bits` reliable cell positions from
  the enrollment result, draws a fresh random `secret`, ECC-encodes it, and
  XORs the codeword with the device's reference bits at those positions to
  produce `helper_bits`. Returns `(HelperData, secret_bits)` -- **the
  secret is the only sensitive output and is never part of `HelperData`**;
  only a SHA-256 checksum of it is stored, used solely to verify (not
  recover) a later reconstruction. Raises `InsufficientReliableBitsError`
  if enrollment didn't yield enough reliable cells for the chosen ECC.
- `export.py` -- write/read `HelperData` as binary (compact,
  firmware-parseable struct layout), JSON (human-readable), a C header
  (compile-time embedding), and an NVS image (the logical `nvs_set_blob`
  key/value blobs firmware would write under namespace `"puf"` -- see the
  module docstring for why this isn't a literal ESP-IDF NVS partition
  binary).
- `ecc/` -- the pluggable error-correction layer, see
  [`ecc/README.md`](ecc/README.md).

## Example

```python
import numpy as np
from puf_simulation.helper_data.ecc import create_ecc
from puf_simulation.helper_data.generator import HelperDataGenerator
from puf_simulation.helper_data import export as hd_export

ecc = create_ecc(cfg.reconstruction.ecc)
helper, secret = HelperDataGenerator(ecc).generate(enrollment_result, np.random.default_rng(1))
hd_export.export_json(helper, "helper.json")
hd_export.export_c_header(helper, "helper.h")
```
