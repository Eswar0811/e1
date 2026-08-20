# ehclap_results/

Consolidated, publication-ready results archive for all five EH-CLAP
experiments (E1-E5). Everything under this folder is a **copy** of results
already generated elsewhere in this repository — no raw experiment file was
modified to build this archive. See `EHCLAP_FINAL_SUMMARY.md` for a
narrative summary, `experiment_status.csv` for a one-line-per-experiment
status table, and `ehclap_results_manifest.txt` for a full file/checksum
inventory.

## Layout

```
ehclap_results/
├── README.md                       (this file)
├── EHCLAP_FINAL_SUMMARY.md
├── experiment_status.csv
├── ehclap_results_manifest.txt
├── E1_SRAM_PUF/
│   ├── raw/            node{1,2,3}_boot.csv
│   ├── analysis/       boot_summary.csv, intra_device_BER.csv, inter_device_HD.csv, statistics.txt
│   ├── plots/          ber_distribution, reliability, hamming_distance, ber_over_boot_index
│   ├── E1_SRAM_PUF_Report.md
│   └── E1_summary.json
├── E2_ENERGY_MEASUREMENT/
│   ├── raw/            node{1,2,3}_{idle,puf,ascon,ecdh}.csv
│   ├── analysis/       E2_summary_statistics.csv, E2_node_energy_results.csv, E2_model_comparison.csv, E2_file_validation_report.csv, Table_VIII_E2_Energy_Measurement.csv
│   ├── plots/          current waveforms per primitive, energy_comparison_bar, node_variation
│   ├── E2_Energy_Measurement_Report.md
│   └── E2_summary.json
├── E3_REAL_RF_CAPTURE/
│   ├── raw/            node{1,2,3}_tx.csv, node{1,2,3}.iq
│   ├── processed/      E3_features.csv, train/test_features.csv, E3_dataset_validation.csv, E3_metrics.csv, E3_AUROC.csv, Table_E3_RF_Fingerprint.csv
│   ├── plots/          confusion_matrix, ROC_curve, spectrogram_examples, TSNE, PCA
│   ├── E3_RF_Capture_Report.md
│   └── E3_summary.json
├── E4_PUBLIC_RF_DATASET/
│   ├── dataset_description.md
│   ├── cnn_results.csv, cfo_results.csv, calibration_results.csv
│   ├── plots/           accuracy_comparison, ROC_curve, reliability_diagram, confusion_matrix
│   ├── E4_RF_Public_Dataset_Report.md
│   └── E4_summary.json
└── E5_INTEGRATED_SIMULATION/
    ├── inputs/          energy_trace.csv (NASA POWER-derived, 1,440 x 1-min slots)
    ├── outputs/         lyapunov_sweep.csv, attack_results.csv, baseline_comparison.csv, battery_trace.csv, energy_costs.json, Table_VI/VII/VIII_*.csv
    ├── plots/           battery_trace, lyapunov_V_sweep, attack_detection, authentication_distribution, security_energy_tradeoff
    ├── E5_Integrated_Energy_Security_Report.md
    ├── E5_component_map.md
    ├── E5_Audit_Report.md
    └── E5_summary.json
```

## Source mapping (repo path -> archive folder)

| Archive folder | Repo source | Notes |
|---|---|---|
| `E1_SRAM_PUF/` | `experiment1/`, `experiment1/E1_results/` | `experiment1/e1_paper_pipeline.py` produced `E1_results/`. Older parallel result sets (`experiment1/results/`, `experiment1/results_exp1/`, top-level `exp1_results/`) exist in the repo but are earlier/duplicate runs, not the paper pipeline's output, and were **not** copied here. |
| `E2_ENERGY_MEASUREMENT/` | `experiment2/results/` (raw), `experiment2/E2_results/` (analysis) | `experiment2/e2_paper_pipeline.py` produced `E2_results/`. |
| `E3_REAL_RF_CAPTURE/` | `experiment3/` (raw), `experiment3/E3_results/` (processed) | `experiment3/e3_paper_pipeline.py` produced `E3_results/`. The intermediate segmented-packet arrays in `experiment3/E3_processed/*.npy` (~1.7GB) are a processing byproduct between raw IQ and the feature CSVs already included here, and were **not** duplicated into this archive to keep its size reasonable. |
| `E4_PUBLIC_RF_DATASET/` | `e4_public_rffi/` (new) | See "Important content deviation: E4" below — this experiment did not exist anywhere in the repo before this archive was built. |
| `E5_INTEGRATED_SIMULATION/` | `e5_integrated/`, plus top-level `E5_Audit_Report.md` | `e5_integrated/` is this repo's actual, current implementation of "Experiment 5" as a 24h/1,440-slot Lyapunov energy-security co-simulation. |

## Important naming deviation: E5

This repo has **two unrelated things both called "Experiment 5"**:

1. `experiment5/` — "Anchor Stability vs Supply Voltage": a real, already-executed
   study deriving FULL/NORMAL/LIGHT authentication-mode voltage thresholds
   from E1's PUF BER and E3's RF-confidence CNN. This is **not** included in
   this archive.
2. `e5_integrated/` — a 24h, 1,440-slot, NASA-POWER-driven Lyapunov
   energy-security co-simulation with a V-parameter sweep and RF-spoofing /
   PUF-cloning / energy-manipulation attack injection. **This is the "E5" in
   this archive** — it matches the integrated-simulation description this
   archive was built against, and a same-day audit (`E5_Audit_Report.md`,
   included in `E5_INTEGRATED_SIMULATION/`) documents why `e5_integrated/`
   was built to fill a gap that neither `experiment5/` nor two other
   candidate simulators (`energy_simulation/`, `experiment4/sim24h/`) fully
   covered.

## Important content deviation: E4

The archive brief this folder was built from described E4 as an evaluation
against a public "Liverpool RFFI" dataset. No such dataset, evaluation, or
result of any kind existed anywhere in this repository. The real dataset
turned out to be available separately as `~/Downloads/LoRa_RFFI.zip`
(16.6GB, LoRa_RFFI by Shen, Zhang & Marshall, IEEE DataPort 2022, DOI
10.21227/qqt4-kz19), which was itself corrupted (bad Zip64
central-directory offsets) and had to be repaired (`zip -FF`) before
anything could be built against it. A new package, `e4_public_rffi/`, was
built from scratch to run a genuine (not fabricated) baseline CNN +
CFO-based classifier evaluation with calibration analysis against the
repaired dataset — see `E4_PUBLIC_RF_DATASET/dataset_description.md` and
`E4_RF_Public_Dataset_Report.md` for full methodology, and
`e4_public_rffi/` (repo root) for the pipeline code. The repaired zip and
extracted dataset (~19GB total) are kept outside both the git repo and
this archive, at `~/Downloads/Research/data/raw/lora_rffi_e4/`, since only
small processed results belong in a results archive.

## What was intentionally excluded

Per the archiving brief, this is a **results** archive, not a code archive:
source code (`.py`), test suites, `__pycache__`, `.pio` build artifacts,
and firmware `.ino` sources are not duplicated here — they remain in their
original repo locations (`experiment1/` .. `experiment5/`, `e5_integrated/`,
`e4_public_rffi/`, `firmware/`).
