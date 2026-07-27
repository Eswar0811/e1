# User Guide

Every `pufsim` command, end to end. All commands accept `--config
<path>` (default `puf_simulation/config/config.yaml`); use it to point at
an isolated set of YAML files for a specific experiment without touching
the defaults.

## `pufsim generate`

Fabricates a synthetic device (from `synthetic.yaml`, or `--seed` to
override) and captures `--count` power-up images, writing them to
`<output_dir>/seed-<N>/synthetic.{npy,csv,json,bin}` per `--formats`.

```bash
pufsim generate --count 20 --formats npy,json
```

## `pufsim enroll`

Runs the full enrollment workflow (`--boot-count` to override
`enrollment.yaml`) and publishes helper data in every export format to the
same `seed-<N>/` directory: `enrollment.npz`, `helper.bin`, `helper.json`,
`helper.h`, `helper_nvs.json`. Prints a summary table (reliable bit count,
per-class cell counts, ECC parameters, device-key fingerprint).

```bash
pufsim enroll
pufsim enroll --seed 7 --boot-count 50
```

`--dump-secret-for-testing` additionally writes the raw enrolled secret to
`secret.debug.json` -- **debug/simulation only**, never do this against
real hardware; it exists so `pufsim derive-key`/tests can exercise the
secret without re-running enrollment in-process.

## `pufsim reconstruct <helper.json|helper.bin>`

Re-derives the same synthetic device (from the helper data's stored seed
and memory size), captures one more noisy boot under the requested
conditions, and attempts reconstruction:

```bash
pufsim reconstruct puf_simulation/datasets/seed-42/helper.json \
    --random-flip-prob 0.03 --temperature-c 60 --aging-cycles 10000
```

Prints `SUCCESS`/`FAILURE`, confidence, diagnostics (errors corrected,
checksum match), and -- on success -- the derived key's fingerprint.
`--export-key hex|base64` also prints the full key material (treat the
output as a secret).

## `pufsim derive-key --secret-hex <hex>`

Standalone KDF utility: derives and prints a key's fingerprint (and,
with `--export-key`, its full value) from an explicit secret, without
running enrollment/reconstruction. Useful for cross-checking against a
firmware-computed key from a shared test vector.

## `pufsim simulate`

Runs a Monte Carlo noise sweep (`reconstruction.yaml`'s `monte_carlo`
section, or `--noise-levels`/`--trials-per-level`/`--base-seed` to
override) and writes `reports/monte_carlo/trials.{csv,json,sqlite}`.
Prints a per-noise-level BER summary table and the overall reconstruction
success rate with its 95% CI.

```bash
pufsim simulate --noise-levels 0,0.02,0.05,0.1,0.2 --trials-per-level 200
```

## `pufsim report`

Runs one enrollment (for the per-cell figures) plus a Monte Carlo sweep
(unless `--trials-csv` points at a `simulate` output to reuse), and writes
every figure in `puf_simulation.visualization.plots` to `reports/plots/`.

```bash
pufsim report
pufsim report --trials-csv puf_simulation/reports/monte_carlo/trials.csv
```

## `pufsim show-config`

Prints the fully resolved, merged configuration (all six YAML files) --
useful for confirming `--config` overrides took effect before a long run.
