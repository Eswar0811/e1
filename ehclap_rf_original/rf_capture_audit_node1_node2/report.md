# RF Capture Quality Audit — Node1 & Node2 (Experiment 3)

**Scope:** pure RF capture quality audit of `node1.iq` / `node2.iq` and
`node1_tx.csv` / `node2_tx.csv`. Node3 is out of scope. No CNN training or
evaluation was performed, and no existing project file was modified — all
outputs below are new files under
`ehclap_rf_original/rf_capture_audit_node1_node2/`.

Burst detection reuses this project's own already-calibrated detector
settings (`ehclap_rf_original/diagnose_captures.py`'s
`DEFAULT_THRESHOLD_MAD`/`DEFAULT_MIN_GAP_MS`, validated against each node's
TX log): node1 `threshold_mad=8.0, min_gap_ms=650`; node2
`threshold_mad=6.0, min_gap_ms=120`. Sample rate is 2 Msps (RTL-SDR
default used throughout this project).

Raw data: `packet_stats_node1.csv`, `packet_stats_node2.csv`,
`tx_validation.json`, `iq_integrity.json`, `packet_summary.json`. Plots:
`plots/`.

---

## STEP 1 — Capture Integrity

| Metric | Node1 | Node2 |
|---|---|---|
| File size | 1,003,749,376 bytes (~1.00 GB) | 1,202,454,528 bytes (~1.20 GB) |
| IQ samples | 501,874,688 | 601,227,264 |
| Sample rate | 2,000,000 Sa/s | 2,000,000 Sa/s |
| Duration | 250.94 s | 300.61 s |
| Packets (detected, Step 3) | 179 | 166 |
| Dropped/stuck-ADC runs (>500 identical samples) | 2 (max 0.254 ms) | 0 (max 0.014 ms) |
| Corrupted sections | None found | None found |
| I/Q clipping (samples at 0 or 255) | **4.35%** of all samples | **0.00%** of all samples |
| DC offset (I, Q; ±1 scale) | −0.130, −0.129 (mag 0.183) | −0.133, −0.133 (mag 0.188) |

- Neither file shows dropped-sample or corrupted-section evidence (stuck-ADC
  run lengths are negligible on both).
- Node1 clips the ADC on **4.35%** of samples, split evenly across I and Q,
  high and low rail — the signature of a genuinely strong received signal
  driving the RTL-SDR gain into saturation, not a fault. It's mild
  distortion, not data loss.
- Node2 shows **zero** clipping across 601M samples — the receiver never
  came close to full scale, consistent with a very weak or absent signal.
- DC offset magnitude is small and near-identical for both nodes (~0.18 on
  a ±1 scale) — normal RTL-SDR ADC bias, not a quality issue.

---

## STEP 2 — tx.csv Validation

| Check | Node1 | Node2 |
|---|---|---|
| Header matches schema | ✓ | ✓ |
| Valid data rows | 179 | 165 |
| Malformed rows | 0 | 0 |
| Duplicate packet numbers | 0 | 0 |
| Missing packet numbers (sequence gaps) | 0 | 0 |
| Out-of-order rows | 0 | 0 |
| Device ID consistent | ✓ (`F890769E9EF0`) | ✓ (`FC25769E9EF0`) |
| TxFailed non-zero rows | 0 | 0 |
| Packet interval (median / min / max) | 1125 / 1125 / 1126 ms | 1126 / 1125 / 1126 ms |
| Interval outliers (>50% off median) | 0 | 0 |
| TX-log span vs. IQ recording length | 200.3 s of 250.9 s | 184.7 s of 300.6 s |

**Both tx.csv logs are pristine** — no malformed entries, no duplicate or
missing sequence numbers, no dropped packets at the logging level, and
metronomic ~1125 ms TX cadence throughout. The only asymmetry is that each
TX log's active span is shorter than its IQ recording (node1: 200s of
251s; node2: 185s of 301s) — the RTL-SDR capture ran before/after the
logged TX window, which is expected slack, not a defect.

**Packet ↔ IQ burst correspondence:** node1: 179 detected / 179 logged
(exact). Node2: 166 detected / 165 logged (ratio 1.006, near-exact by
count). See Step 4 — for node2 this numeric match is misleading; the
detected windows do not contain a signal distinguishable from noise (next
section).

---

## STEP 3 — Packet Extraction Quality

Per-packet statistics (full table: `packet_stats_node{1,2}.csv`):

| Metric | Node1 | Node2 |
|---|---|---|
| Packets detected | 179 | 166 |
| Duration (median / p95 / max) | 96.3 / 383.0 / 30,474 ms | 59.4 / 2,179.1 / 8,305 ms |
| RMS power (mean ± std) | 0.800 ± 0.173 | 0.00774 ± 0.0000754 |
| Peak power (mean of per-packet max, unitless ±1 scale) | ~2.0 (near full scale) | ~0.002 |
| Bandwidth, 99% power (mean / median / std) | 300.0 / 228.5 / 361.2 kHz | 1968.3 / 1968.8 / 1.3 kHz |
| PAPR (mean) | 4.98 dB | 11.42 dB |
| Center-frequency offset (mean) | ~2.9 kHz (packet 1 example) | ~−1.0 kHz (packet 1 example) |
| Carrier drift, 2nd-half − 1st-half CFO (median) | −4.88 kHz | 0.0 Hz |

- **Node1** packet durations cluster tightly around **~96 ms** (p5=90.1,
  p95=383 — the 383ms tail and the 30.5s max come from 1 severe outlier,
  see Step 5), consistent with a real, fixed-length LoRa SF7 packet
  time-on-air. Occupied bandwidth (~228 kHz median) is narrowband and
  matches a 125 kHz-BW LoRa chirp plus detector margin.
- **Node2** packet "durations" range from **2 ms to 8.3 seconds** with no
  consistent center — not physically plausible for a fixed LoRa payload,
  and a strong sign these are noise crossings of an adaptive threshold
  rather than real packet boundaries. Occupied bandwidth is **~1.97 MHz**
  — essentially the *entire* 2 MHz Nyquist band, with almost no
  packet-to-packet variation (std = 1.3 kHz) — the spectral signature of
  broadband noise, not a narrowband chirp signal.

---

## STEP 4 — Signal Quality

| Metric | Node1 | Node2 |
|---|---|---|
| SNR (mean / median / min / max) | 38.89 / 40.78 / **−0.01** / 40.92 dB | 0.065 / 0.046 / −0.025 / 0.77 dB |
| SNR std | 8.39 dB | 0.083 dB |
| Spectral leakage ratio (mean, energy outside 99%-power band) | 1.00% | 1.00% |
| Frequency stability (instantaneous-freq std, mean)* | 408.3 kHz | 572.0 kHz |
| Amplitude stability (coefficient of variation, mean)* | 0.97 | 0.43 |

\* These two metrics are computed on the raw waveform and are dominated by
LoRa's own chirp-spread-spectrum modulation (frequency intentionally sweeps
across the channel), so their absolute values are not a pure "instability"
signal for either node — they're included for completeness and are more
useful as a relative node1-vs-node2 comparison than an absolute pass/fail
threshold.

**This is the single clearest finding of the audit.** Node1's packets sit
~39 dB above the noise floor on average — a strong, unambiguous signal.
Node2's packets average **0.065 dB** SNR — statistically indistinguishable
from the noise floor itself (min/max span barely 0.8 dB). Distributions:
see `plots/node1_gallery_*.png` and `plots/node2_gallery_*.png` (PSD/FFT
panels) and `plots/fft_comparison_node1_vs_node2.png`.

---

## STEP 5 — Packet Consistency & Outliers

Z-scores computed per node across duration, RMS power, and bandwidth;
`|z| > 3` flagged as an outlier (full list in `packet_summary.json`).

- **Node1**: 8 / 179 packets (4.5%) flagged — packet IDs 45, 61, 66, 90,
  143, 148, 154, 176. All 8 share the same signature: abnormally low power
  (z ≈ −4.57) paired with abnormally wide bandwidth (z ≈ +4.6) — i.e. the
  fixed extraction window for these 8 packets didn't land squarely on the
  real burst (or a fragmentation/edge case slipped through the 650ms
  merge). Packet 154 is also a severe duration outlier (30.5s span, z ≈
  12.9) — worth dropping from any training split. Excluding these 8, the
  remaining 171 packets (95.5%) are tightly clustered and clean.
- **Node2**: 10 / 166 packets (6%) flagged by the same z-score test, but
  this is close to meaningless here — with the *entire* population sitting
  at ~0 dB SNR, "outlier" only means "very slightly less noise-like than
  its neighbors," not "real packet vs. bad packet." There is no clean
  subpopulation to recover by outlier removal.

---

## STEP 6 — Visual Inspection

Per-node galleries (IQ scatter, I/Q waveform, magnitude, phase, FFT,
spectrogram, PSD), one for the packet closest to the node's **median SNR**
("representative") and one for its **lowest-SNR** packet ("worst"):

- `plots/node1_gallery_representative.png` (packet 167) — clean chirp
  spiral visible in the IQ constellation and spectrogram, structured FFT
  peak.
- `plots/node1_gallery_worst.png` (packet 45, the SNR/power/bandwidth
  outlier from Step 5) — visibly degraded relative to the representative
  packet, consistent with a misaligned extraction window.
- `plots/node2_gallery_representative.png` (packet 38) — flat,
  structureless spectrogram and PSD, no chirp signature anywhere in the
  packet.
- `plots/node2_gallery_worst.png` (packet 154) — same noise character,
  no visible burst structure.
- `plots/iq_constellation_node1_vs_node2.png` is the single most telling
  image in this audit: node1's constellation is a continuous **spiral**
  (the expected shape for a LoRa chirp sweeping frequency over time,
  traced through many ADC codes) with clear amplitude clipping (points
  pinned to the ±1.0 square boundary, matching the 4.35% clipping
  measured in Step 1). Node2's constellation is not a cloud of noise so
  much as a **sparse, regular lattice of ~6×6 discrete points near the
  origin** — at signal levels this low, the 8-bit ADC only ever resolves
  a handful of quantization steps, so what's plotted is quantization
  structure, not modulation. There is no continuous trajectory of any
  kind — direct visual proof that no analog waveform is being captured,
  only ADC quantization noise.
- `plots/node1_power_vs_time.png` / `_zoom.png` — full-capture and
  first-15s power envelope with detected bursts shaded; node1's bursts are
  visually obvious spikes above the floor.
- `plots/node2_power_vs_time.png` / `_zoom.png` — same view for node2; the
  shaded "detections" sit on a power trace that never clearly departs from
  the floor.

---

## STEP 7 — Node Comparison

| Characteristic | Node1 | Node2 | Difference |
|---|---|---|---|
| Avg SNR | 38.89 dB | 0.065 dB | **38.8 dB** — node1 vastly stronger |
| Avg RMS power | 0.800 | 0.00774 | ~103× stronger |
| Occupied bandwidth | ~228–300 kHz (narrowband) | ~1.97 MHz (full-band) | Node1 spectrally consistent with a LoRa chirp; node2 with broadband noise |
| Carrier offset / drift | Non-zero, packet-varying CFO/drift (median drift ≈ −4.9 kHz) | Flat 0 Hz throughout | Node2 has no lockable carrier at all |
| Packet duration | Tight cluster ~90–96 ms | Scattered 2 ms–8.3 s | Node1 physically plausible; node2 is not |
| PAPR | 4.98 dB | 11.42 dB | Node2's higher PAPR is typical of noise, not a modulated carrier |
| ADC clipping | 4.35% | 0.00% | Node1 saturates on a real strong signal; node2 never approaches full scale |

`plots/fft_comparison_node1_vs_node2.png` and
`plots/iq_constellation_node1_vs_node2.png` show this directly: node1's
FFT has a clear ~20dB raised hump over its occupied band and its
constellation is a continuous chirp spiral (clipped at ±1.0); node2's FFT
is flat across the full 2MHz span with no raised band, and its
constellation is a sparse ADC-quantization lattice with no continuous
trajectory at all.

**Node1 and Node2 are trivially distinguishable from each other** — but
for the wrong reason for RF fingerprinting purposes: the difference is
"real signal vs. noise," not "device A's RF fingerprint vs. device B's."
A classifier trained on this pair would separate them easily on power/SNR
alone, without learning any device-specific fingerprint from node2.

---

## STEP 8 — Suitability for Experiment 3

1. **Are Node1 IQ captures clean?** Yes — 38.9 dB avg SNR, narrowband
   spectrum matching LoRa SF7/125kHz, tight ~96ms packet duration
   clustering, exact 179/179 burst-count match to the TX log.
2. **Are Node2 IQ captures clean?** No — 0.065 dB avg SNR (at the noise
   floor), ~1.97 MHz occupied bandwidth (full-band noise signature),
   packet durations scattered 2ms–8.3s with no physical consistency.
3. **Are the tx.csv logs complete?** Yes for both — 0 malformed/duplicate/
   missing/out-of-order rows in either file.
4. **Do all transmitted packets appear in the IQ recordings?** By count,
   yes for both (179/179, 166/165). For node2 this is coincidental —
   the "detections" carry no signal above the noise floor.
5. **Is packet quality sufficient for RF fingerprinting?** Node1: yes.
   Node2: no.
6. **Is SNR adequate?** Node1: yes (>30dB typical). Node2: no (~0dB, zero
   margin above the noise floor).
7. **Are there corrupted packets?** No dropped-sample or ADC-dropout
   corruption in either file. Node1 has mild ADC clipping (4.35%, from a
   strong signal, not data loss) plus 8 packets (4.5%) with a misaligned-
   extraction signature. Node2 has no clipping, but its packets aren't
   signal to begin with.
8. **Are the captures consistent enough for training?** Node1: yes, after
   dropping the 8 flagged outlier packets (packet_summary.json). Node2:
   no — there's no clean subset to recover; the inconsistency *is* the
   finding.
9. **Would you recommend recollecting Node1?** No. Minor cleaning only:
   drop the 8 outlier packets (IDs 45, 61, 66, 90, 143, 148, 154, 176) and
   consider slightly reducing RTL-SDR gain in a future session to remove
   the 4.35% clipping.
10. **Would you recommend recollecting Node2?** Yes. The tx.csv is fine as
    a ground-truth log, but the IQ capture itself never recorded a signal
    distinguishable from noise — this matches the project's own prior
    finding (`ehclap_rf_original/README.md` / `diagnose_captures.py`) that
    node2/node3 need a recapture with adequate gain/antenna placement, not
    further detector tuning.

---

## FINAL VERDICT

### Node1: ⚠ MINOR CLEANING REQUIRED
Strong signal (~39 dB SNR), complete and clean TX log, exact burst-count
match, physically consistent packet durations. Drop the 8 flagged outlier
packets before training; otherwise ready for Experiment 3.

### Node2: ✗ RECAPTURE REQUIRED
Clean TX log, but the IQ capture contains no signal distinguishable from
the noise floor (0.065 dB avg SNR, full-Nyquist occupied bandwidth, no
lockable carrier, non-physical duration scatter). Not usable for RF
fingerprinting as captured — needs a recapture with adequate gain/antenna
placement.
