# puf_simulation/core

Data models and numeric primitives shared by every pipeline stage.

- `models.py` -- `SRAMImage`, `CellProfile`, `EnrollmentResult`,
  `HelperData`, `ReconstructionResult`, `DeviceKey`, and the
  `ReliabilityClass`/`CellStabilityCategory` enums. **`SRAMImage` is the one
  type every later stage depends on and the synthetic generator is the only
  thing that knows how to produce it** -- a firmware/serial reader that
  captures real ESP32 cold-boot SRAM and returns `SRAMImage` objects is a
  drop-in replacement (see the top-level `puf_simulation/README.md`).
- `math_utils.py` -- binary Shannon entropy, Wilson-score confidence
  intervals, Hamming distance/popcount, bit<->byte packing. Pure functions,
  no framework dependencies, used by `enrollment`, `statistics`, and
  `crypto`.

## Example

```python
import numpy as np
from puf_simulation.core.math_utils import binary_entropy, wilson_score_interval

p = np.array([0.5, 0.9, 0.99])
print(binary_entropy(p))                       # bits of uncertainty per cell
print(wilson_score_interval(np.array([18]), 20))  # 95% CI for 18/20 successes
```
