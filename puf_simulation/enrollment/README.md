# puf_simulation/enrollment (Phase D2/D3)

The enrollment workflow: boot the device `boot_count` times and, for every
cell, compute a majority-vote reference bit plus a full reliability profile.

- `reliability.py` -- `ReliabilityAnalyzer.analyze(boots)` takes a
  `(boot_count, num_bits)` 0/1 matrix and returns per-cell majority bit,
  confidence (fraction agreeing with the majority), flip probability,
  Shannon entropy, a 95% Wilson confidence interval, a composite
  `reliability_score = confidence * (1 - entropy)`, and a five-tier
  `ReliabilityClass` (`highly_reliable` > `reliable` > `weak` > `unstable` >
  `discarded`) from the four cutoffs in `enrollment.yaml`.
- `engine.py` -- `EnrollmentEngine`. `enroll_from_boots()` is the pure
  algorithm over a raw bit matrix (no dependency on the synthetic
  generator); `enroll_from_images()` wraps it for a list of `SRAMImage`
  (synthetic *or* real captures); `enroll()` is the synthetic-generator
  convenience path used by the CLI and tests.
- `export.py` -- persist/reload an `EnrollmentResult` as `.npz` + JSON
  metadata.

## Example

```python
from puf_simulation.config.loader import load_full_config
from puf_simulation.synthetic.generator import SRAMGenerator
from puf_simulation.enrollment.engine import EnrollmentEngine
from puf_simulation.enrollment.reliability import class_counts

cfg = load_full_config()
gen = SRAMGenerator(cfg.synthetic)
result = EnrollmentEngine(cfg.enrollment).enroll(gen)
print(result.metadata.reliable_bit_count, "/", result.num_bits, "reliable")
print(class_counts(result.reliability_class))
```

## Migrating to real hardware

`EnrollmentEngine.enroll_from_images()` takes a `list[SRAMImage]` from
*any* source. A firmware-integration layer only needs to read N real
ESP32 cold-boot SRAM dumps into that type; this package's algorithm does
not change.
