# puf_simulation/reconstruction (Phase D6)

`ReconstructionEngine(ecc, max_residual_errors_warn=...).reconstruct(noisy_image, helper)`
recovers the enrolled secret from a noisy `SRAMImage` plus previously
published `HelperData`:

1. Read the noisy image's bits at `helper.positions`.
2. XOR with `helper.helper_bits` to get a candidate (noisy) codeword.
3. `ecc.decode()` the candidate to a candidate secret.
4. Re-encode and compare against the candidate codeword to count corrected
   errors (a diagnostic -- see the module docstring for why this is the only
   observable error count without ground truth).
5. **Success is determined solely by `SHA-256(candidate_secret) ==
   helper.secret_checksum`** -- the engine never has access to the enrolled
   reference response or secret, exactly like firmware wouldn't.

Returns a `ReconstructionResult` with `success`, `recovered_secret` (`None`
on failure), confidence, and a `diagnostics` dict (error counts, warnings
when residual errors are close to the ECC's correction limit).

## Example

```python
from puf_simulation.reconstruction.engine import ReconstructionEngine

engine = ReconstructionEngine(ecc, max_residual_errors_warn=cfg.reconstruction.max_residual_errors_warn)
result = engine.reconstruct(noisy_image, helper_data)
if result.success:
    key = derive_key(result.recovered_secret, cfg.crypto)
else:
    print(result.diagnostics)
```
