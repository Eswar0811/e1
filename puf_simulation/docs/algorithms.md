# Algorithms

Detailed enough to reimplement each step in firmware and get matching
results against this framework's output.

## 1. Cell physics model (`synthetic.generator.SRAMGenerator`)

Each cell `i` in a `(memory_size_bytes, seed)` device gets a fixed
intrinsic bias `bias[i] in [-1, 1]` at "fabrication" time (drawn once from
`seed`, analogous to a real SRAM cell's fixed threshold-voltage mismatch):

```
ideal_bit[i]      = 1 if bias[i] > 0 else 0
category[i]       ~ Categorical(stable | weak | unstable), per cell_mix fractions
|bias[i]|         ~ Uniform(range depending on category[i]) -- unstable cells sit
                    near the |bias|=0 metastable point, stable cells sit far from it
base_flip_prob[i] ~ Uniform(range depending on category[i])
```

For one boot at temperature `T`, voltage `V`, and `aging_cycles` cycles:

```
multiplier   = (1 + temp_coeff * |T - T_nominal|) * (1 + volt_coeff * |V - V_nominal|)
aging_bonus  = min(aging_drift_per_kcycle * aging_cycles / 1000, max_aging_bias_bonus)
aging_relief = 1 - 0.5 * (aging_bonus / max_aging_bias_bonus)   # aging -> more stable
flip_prob[i] = clip(base_flip_prob[i] * multiplier * aging_relief, 0, 0.5)
bit[i]       = ideal_bit[i] XOR Bernoulli(flip_prob[i])
```

then an optional `NoiseProfile` (independent extra random-flip probability,
plus contiguous burst errors) is applied on top.

## 2. Enrollment (`enrollment.engine.EnrollmentEngine`, `enrollment.reliability.ReliabilityAnalyzer`)

Given `boot_count` captures of the same device, per cell `i`:

```
p1[i]              = (# boots where bit[i]==1) / boot_count
majority_bit[i]     = 1 if p1[i] >= 0.5 else 0
confidence[i]        = p1[i] if majority_bit[i]==1 else 1 - p1[i]
flip_probability[i]   = 1 - confidence[i]
entropy[i]              = -p1[i]*log2(p1[i]) - (1-p1[i])*log2(1-p1[i])   (binary Shannon entropy)
reliability_score[i]      = confidence[i] * (1 - entropy[i])
```

`reliability_score` is classified into five tiers by the four cutoffs in
`enrollment.yaml`'s `reliability_thresholds`
(`highly_reliable > reliable > weak > unstable > discarded`), and a cell is
kept in the `reliability_mask` iff `reliability_score >=
reliability_mask_threshold`.

A 95% Wilson-score confidence interval on `p1[i]` (not the naive
normal-approximation interval, which misbehaves near 0/1 or with a small
`boot_count`) is also computed, for reporting.

## 3. Helper-data generation -- code-offset fuzzy extractor (`helper_data.generator.HelperDataGenerator`)

Standard construction (Dodis et al.):

```
positions   = first ecc.codeword_length_bits reliable cell indices (ascending)
reference   = EnrollmentResult.reference_response[positions]
secret      ~ Uniform{0,1}^ecc.secret_length_bits         # fresh random, NOT the SRAM response
codeword    = ecc.encode(secret)
helper_bits = codeword XOR reference
checksum    = SHA-256(pack_bits(secret))                  # verifier only, one-way
```

`HelperData` stores `positions`, `helper_bits`, `checksum`, and ECC
metadata -- **never `secret` or `reference`**.

## 4. Reconstruction (`reconstruction.engine.ReconstructionEngine`)

```
noisy_bits         = noisy_image.bits[helper.positions]
candidate_codeword = helper.helper_bits XOR noisy_bits
candidate_secret    = ecc.decode(candidate_codeword)
success              = SHA-256(pack_bits(candidate_secret)) == helper.secret_checksum
```

`errors_corrected = hamming_distance(candidate_codeword,
ecc.encode(candidate_secret))` is reported as a diagnostic (the only
observable error count without the ground-truth secret); `success` is the
sole correctness criterion, exactly mirroring what firmware can check
without ever storing the enrolled secret or reference response.

## 5. ECC: repetition code (`helper_data.ecc.repetition.RepetitionCode`)

```
encode(secret)[j*r : (j+1)*r] = secret[j] repeated r times      # r = repetition_factor (odd)
decode(codeword)[j]           = majority(codeword[j*r : (j+1)*r])
```

Corrects up to `(r - 1) // 2` bit errors per `r`-bit block. `BCHCode` and
`ReedSolomonCode` (`helper_data/ecc/`) expose the same interface with a
placeholder `codeword_length_bits` but raise `NotImplementedError` from
`encode`/`decode` until a real polynomial-code implementation is wired in
-- see `helper_data/ecc/README.md`.

## 6. Key derivation (`crypto.kdf`)

```
HKDF-SHA256 (default):  PRK = HMAC-SHA256(salt, secret_bytes)
                         key = HKDF-Expand(PRK, info=hkdf_info, length=key_length_bits/8)
SHA-256 (fallback):     key = SHA-256(salt || secret_bytes || hkdf_info)[:key_length_bits/8]
```

Deterministic in `(secret_bits, CryptoConfig)` -- this is exactly what
firmware must reproduce from its own ECC-decoded secret for the two sides'
derived keys to match.
