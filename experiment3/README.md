# Experiment 3 — RF Fingerprint CNN

CNN training and evaluation framework that classifies which physical Heltec
LoRa node transmitted a captured packet, from the spectrogram images
produced by **Phase F** (`ehclap_rf_original/rf_preprocess.py`). Phase F
code and its outputs are never modified — this package only reads
`node<N>_dataset/spectrograms/*.png` (or a flat `dataset/node<N>/*.png`
layout) and everything downstream (splits, model, training, evaluation,
inference, reporting) lives here.

```
node1_dataset/spectrograms/*.png ─┐
node2_dataset/spectrograms/*.png ─┼─> dataset.py ─> cnn_model.py ─> train.py ─┬─> checkpoints/*.pt
node3_dataset/spectrograms/*.png ─┘   (labels: 0,1,2)   (Conv/BN/ReLU/       │      + history.json
                                                           MaxPool x N,       │
                                                           GAP, FC)          │
                                                                              ├─> infer.py     (single image -> node + confidence)
                                                                              ├─> evaluate.py  (confusion matrix, P/R/F1, ROC)
                                                                              ├─> confidence.py (C-phi = softmax prob)
                                                                              └─> visualization.py (curves, CM, ROC, t-SNE)
                                                                                          |
                                                                                    cli.py (train / infer / evaluate / report)
```

## Layout

| File | Phase | Responsibility |
|---|---|---|
| `dataset.py` | G1 | Discovers Phase F output dirs, infers labels, builds stratified train/val/test `torch.utils.data.Dataset`/`DataLoader`, normalizes images to `[0, 1]` |
| `cnn_model.py` | G2 | `RFFingerprintCNN`: configurable Conv-BN-ReLU-MaxPool blocks -> GAP -> FC, default 3 classes |
| `metrics.py` | G4/G6 | Accuracy, precision/recall/F1 (macro + per-class), confusion matrix, ROC curves |
| `train.py` | G3/G4 | Training loop: device auto-select (CUDA/MPS/CPU), Adam, `ReduceLROnPlateau`, early stopping, TensorBoard logging, best + last checkpoints |
| `infer.py` | G5 | Single-spectrogram inference: predicted node, confidence, full class-probability vector |
| `evaluate.py` | G6 | Full-split evaluation: confusion matrix, P/R/F1, ROC, per-class accuracy, JSON + PNG report |
| `confidence.py` | G7 | `C-phi` — softmax probability of the predicted (or a chosen) class, in `[0, 1]` |
| `visualization.py` | G8 | Loss/accuracy curves, confusion matrix, ROC curves, t-SNE of penultimate-layer embeddings |
| `cli.py` | G9 | `train` / `infer` / `evaluate` / `report` subcommands |
| `configs/train.yaml` | G10 | All hyperparameters, paths, and split ratios |
| `tests/` | G11 | Unit tests for the dataset loader, model, metrics, confidence, training loop, evaluation, and visualization, run against a synthetic mini dataset |

## Requirements

Already installed in this repo's `.venv` (torch/torchvision/scikit-learn are
the `rf` extra in the root `pyproject.toml`; `tensorboard` was added for
this package):

```bash
.venv/bin/pip install torch torchvision scikit-learn tensorboard numpy matplotlib pyyaml typer
```

Image decode/resize/grayscale uses Pillow + `torchvision.transforms` rather
than OpenCV — same functionality, and it's already a `torchvision`
dependency, so no extra package is needed (the same tradeoff `rf_pipeline`'s
`pyproject.toml` makes for its own image export).

## Training guide

1. Point `configs/train.yaml`'s `dataset_root` at the Phase F output
   directory (default: `ehclap_rf_original`, which already contains
   `node1_dataset/`, `node2_dataset/`, `node3_dataset/`).
2. Run:

   ```bash
   .venv/bin/python -m experiment3.cli train --config experiment3/configs/train.yaml
   ```

   This prints per-epoch train/val loss, accuracy, precision, recall, and
   F1; writes TensorBoard logs to `experiment3/runs/tensorboard/<run_id>/`;
   and saves `best_model.pt`, `last_model.pt`, and `history.json` under
   `experiment3/runs/checkpoints/`. Training stops early if `val_loss`
   hasn't improved for `early_stopping.patience` epochs.
3. Watch training live:

   ```bash
   .venv/bin/tensorboard --logdir experiment3/runs/tensorboard
   ```

Every hyperparameter (epochs, batch size, learning rate, optimizer,
scheduler, image size, split ratios, model width/depth, checkpoint paths)
is set in `configs/train.yaml` — nothing is hardcoded in `train.py`.

## Evaluation guide

```bash
# Confusion matrix, precision/recall/F1, ROC, per-class accuracy on the held-out test split
.venv/bin/python -m experiment3.cli evaluate --checkpoint experiment3/runs/checkpoints/best_model.pt --split test

# Single-spectrogram inference: predicted node + confidence (C-phi) + full probability vector
.venv/bin/python -m experiment3.cli infer --image ehclap_rf_original/node2_dataset/spectrograms/packet_0001.png

# Full report bundle: training curves, confusion matrix, ROC, t-SNE, report.md
.venv/bin/python -m experiment3.cli report --checkpoint experiment3/runs/checkpoints/best_model.pt
```

`evaluate` and `report` write to `experiment3/runs/reports/`:
`evaluation_<split>.json`, `confusion_matrix_<split>.png`,
`roc_curves_<split>.png`, `training_curves.png`, `tsne_embeddings.png`, and
(for `report`) a summary `report.md`.

> The CLI is not registered as the global `rfpipe` console script because
> that name is already used by the unrelated `rf_pipeline` package in this
> repo — invoke it via `python -m experiment3.cli <command>`.

## Tests

```bash
.venv/bin/python -m pytest experiment3/tests -q
```

Tests build a small synthetic dataset (matching Phase F's
`node<N>_dataset/spectrograms/` layout) under `tmp_path`, so they don't
depend on or modify the real captured data in `ehclap_rf_original/`.

## Notes on the real dataset

`ehclap_rf_original/node{1,2,3}_dataset/spectrograms/` is built from
`node{1,2,3}.iq` (~1.0/1.6/1.7 GB RTL-SDR captures) via
`rf_preprocess.py`'s blind energy-detection burst segmentation, validated
against each node's `node{N}_tx.csv` TX telemetry log as ground truth —
see `ehclap_rf_original/diagnose_captures.py` and
`ehclap_rf_original/diagnostics/node{1,2,3}/diagnostics.json` for the full
investigation (power-vs-time, waterfall, burst-duration/SNR/CFO
histograms, fine-resolution burst morphology comparisons).

Current counts: **179 / 107 / 84** (up from the original small capture's
23/20/26; older intermediate regenerations preserved under
`node{1,2,3}_dataset_bak_<timestamp>/`).

**node1: exact match, validated.** `rf_preprocess.py` correctly finds every
real burst (~45 dB SNR, sustained ~85 ms envelopes at a clean ~1119 ms
cadence) but its default `--min-gap-ms 120` doesn't merge a handful of
fragmentation episodes (a brief mid-burst energy dip re-crosses the
threshold as a separate detection), causing 242 detections against 179
logged TX events. The inter-burst-gap distribution is cleanly bimodal
(fragment gaps < 310 ms, real gaps > 1118 ms, nothing between), so
`--min-gap-ms 650` merges exactly the fragments: **179/179, exact.**
`--min-gap-ms`/`--pad-ms` are now exposed on `rf_preprocess.py`'s CLI
(they already existed as `detect_bursts()` parameters, just not wired to
argparse).

**node2/node3: not a detector problem — a capture SNR problem.** Both
nodes' signal never clearly rises above the noise floor the way node1's
does, in *both* the original and the newer capture session (see
`node{2,3}_OLD_power_vs_time.png` in `diagnostics/`) — at best a few dB
above a -42 dB floor, vs. node1's sustained ~45 dB. Fine-resolution
inspection (`diagnostics/node2/fine_zoom_spike.png` vs.
`diagnostics/node1/fine_zoom_real_burst.png`) shows node2's "detections"
are sub-millisecond impulsive spikes, not the sustained flat-topped
envelope a real LoRa packet produces — consistent with noise/interference,
not recoverable packets. `threshold_mad=6.0` is the best empirical
compromise (8.0 under-detects further; 4.0 floods with 400+ detections
that are almost certainly noise). No detector parameter recovers anything
close to the ~181/182 logged TX events here; this needs a re-capture with
adequate gain/antenna placement for node2/node3, not further tuning.

**Effect on the CNN**: retraining on the validated 179/107/84 dataset with
class-weighted loss gives node1 F1=1.00 (up from a fragmentation-degraded
baseline), node2 F1=0.73, and node3 F1=0.35 (up from 0.00 on the
pre-validation dataset) — macro F1 0.54 → 0.69. The t-SNE embedding still
shows node2/node3 overlapping in feature space (matching the SNR
diagnosis: there's a limit to what clean burst *extraction* alone can fix
when the underlying node2/node3 signal itself is weak).

## Firmware

[`firmware/experiment3_sender.ino`](firmware/experiment3_sender.ino) is
the real ESP32 (Heltec) sketch behind the captures above — it's what
actually transmitted the LoRa packets RTL-SDR recorded into
`node{1,2,3}.iq`, logging each TX event's `Timestamp_ms` (plus
voltage/current/power telemetry) to `node{1,2,3}_tx.csv` over Serial,
which `diagnose_captures.py` uses as ground truth against
`rf_preprocess.py`'s burst detector.

It's a light adaptation of [`firmware/sender_node02.ino`](../firmware/sender_node02.ino)
(the original, which hardcoded `NODE_ID=2`): the LoRa PHY config
(915 MHz, SF7, 125 kHz BW), the CSV column schema, and the ~1125 ms TX
cadence are preserved exactly, since `diagnose_captures.py`'s per-node
burst-detector tuning (`DEFAULT_THRESHOLD_MAD`/`DEFAULT_MIN_GAP_MS`) was
calibrated against this exact signal chain — changing any of those
requires recalibrating detection on the receiver side too. The only
functional change is `NODE_ID` (1/2/3) as a build-time `#define` instead
of a hand-edited literal, so the same sketch flashes to any of the three
physical boards.

Given the node2/node3 SNR findings above, a re-capture with better gain/
antenna placement on those two boards (same sketch, same `rf_preprocess.py`
pipeline) is the next concrete step toward closing their F1 gap — not
further burst-detector tuning.

**Not compiled or flashed against real hardware in this environment** (no
Arduino toolchain available here) — verify on your bench before a fresh
capture run, especially if your installed Heltec board-support-package
version differs from whatever produced the original captures.
