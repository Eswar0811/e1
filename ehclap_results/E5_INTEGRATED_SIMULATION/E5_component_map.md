# E5 Component Map

Built from the prior audit (`E5_Audit_Report.md`) plus direct inspection.
This lists what is reused as-is, what is adapted, and what is newly written
for this integrated simulation.

## 1. Lyapunov engine

- **Found**: `energy_simulation/optimization/lyapunov.py` — real, working
  `LyapunovStrategy` (virtual queue `Q(t)`, drift-plus-penalty objective
  `Q(t)*energy_cost - V*security_value`, priority-floor override for
  critical packets), plus `GreedyStrategy`/`ThresholdStrategy` baselines.
- **Reuse decision**: the *mathematical formulation* (queue update rule,
  drift-plus-penalty objective, priority-floor override) is reused
  verbatim in `e5_simulation.py`. The class hierarchy itself is not
  imported directly because `energy_simulation`'s `AuthLevel` enum has 5
  tiers (CRITICAL/HIGH/NORMAL/LOW/MINIMAL) and a single fixed `V=50.0`,
  neither of which matches this brief's 3-tier L1/L2/L3 model or its
  required `V` sweep — re-implementing the same formula against the
  3-tier model was more direct than bending the 5-tier config schema.

## 2. Energy simulator / battery model

- **Found**: `energy_simulation/harvesting/models.py` +
  `energy_simulation/config/schema.py` (`PanelConfig`: 0.005 m² @ 20%
  efficiency; `BatteryCellConfig`: 100 mAh @ 3.7 V nominal, 0.10 SoC
  postpone/reserve threshold).
- **Reuse decision**: these physical constants are reused directly (real,
  already-validated defaults for a small IoT sensor node), converted to
  Joules: capacity = 0.1 Ah x 3.7 V x 3600 s/h = **1332 J**; minimum
  reserve = 10% = **133.2 J**. The battery update rule
  `B(t+1) = B(t) + Harvest(t) - Consumption(t)` is implemented fresh
  per the brief's Step 6 spec (this exact discrete-time form was not
  already present verbatim in `energy_simulation`, which integrates
  continuously at 1 s resolution).

## 3. Attack simulator

- **Found**: `experiment4/sim24h/attacks.py` — real Forgery/Replay/
  Tampering attacks against the ASCON/replay-protection path.
- **Reuse decision**: **not reused directly** — those are packet-integrity
  attacks against a different protocol layer than the three attacks this
  brief requires (RF spoofing, PUF cloning, energy manipulation), which
  target the RF-fingerprint gate, the PUF gate, and the energy gate
  specifically. New attack models were written (`attacks.py` in this
  package) but grounded in the *same real measured statistics* E1/E3
  already produced (see Section 5), not arbitrary numbers.

## 4. Authentication logic (L1/L2/L3)

- **Found**: no existing code implements literal L1/L2/L3 tiers.
  `energy_simulation` uses 5 tiers; `experiment5/` (a different,
  already-complete study — see the prior audit) derives FULL/NORMAL/LIGHT
  thresholds from a voltage sweep, not from Lyapunov/battery state.
- **New**: L1/L2/L3 defined fresh for this simulation (Step 4), with
  energy costs taken directly from measured `E2_results/` (Section 5) and
  security scores built from measured E1/E3 statistics (documented
  formula in the final report — this scoring *formula* is a stated
  modeling choice, not itself an independent measurement).

## 5. E1/E2/E3/E4 outputs actually loaded (real, on-disk, re-parsed at run time)

| Source | File | Value(s) used |
|---|---|---|
| E1 | `experiment1/E1_results/intra_device_BER.csv` | mean intra-device BER (recomputed from the raw per-capture rows, not copied from `statistics.txt`) |
| E1 | `experiment1/E1_results/inter_device_HD.csv` | mean inter-device Hamming distance (PUF-cloning attack model) |
| E2 | `experiment2/E2_results/E2_summary_statistics.csv` | mean energy (uJ) for Idle, SRAM-PUF verification, ASCON-128 encrypt+tag, ECDH-P256 key agreement |
| E3 | `experiment3/E3_results/Table_E3_RF_Fingerprint.csv` | best classifier's Accuracy and AUROC (RF-confidence gate + RF-spoofing attack model) |
| E4 | `authentication/rf_authenticator.py` (+ `experiment3/confidence.py`'s Cphi) | referenced, not re-executed: this is the live system's real RF-confidence consumer. This simulation approximates per-decision RF confidence from E3's aggregate measured accuracy/AUROC rather than re-running live CNN inference inside a 1,440-slot loop — a stated approximation, not a fabricated one. |

## 6. Irradiance input

- **Found in this audit**: originally sourced from a NASA POWER export sitting
  in one contributor's local `~/Downloads` — genuine NASA POWER Source Native
  Resolution Hourly Data, `ALLSKY_SFC_SW_DWN` (Wh/m^2), lat 13.08, lon 80.27,
  full year 2025, 8,760 hourly rows. This is real NASA POWER data (not present
  anywhere inside the repo itself at the time of that audit — the repo's own
  checked-in irradiance files are explicitly self-labeled samples, per the
  prior audit).
- **Now checked into the repo** at `E5_inputs/nasa_power_raw.csv`
  (`e5_simulation.py`'s `_NASA_POWER_CSV` constant is a relative path against
  this file, not an absolute path on one machine) so the simulation is
  reproducible by anyone who clones the repo. Source: NASA POWER
  (power.larc.nasa.gov), public domain / free redistribution per NASA POWER's
  data-use policy; the file's own 9-line header records the exact query
  (location, date range, parameter) it was pulled with.
- **Used**: 24 real consecutive hourly values (2025-01-01, the first day
  in the file) are extracted and linearly interpolated to 1,440 one-minute
  slots for `E5_inputs/energy_trace.csv`. Interpolation is a standard
  upsampling step between real measured points, not synthetic data
  generation.
