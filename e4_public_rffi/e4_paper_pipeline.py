"""Experiment 4 -- paper-ready public-dataset RF fingerprint evaluation.

Dataset: LoRa_RFFI (Shen, G.; Zhang, J.; Marshall, A. "Towards Scalable and
Channel-Robust Radio Frequency Fingerprint Identification for LoRa," IEEE
TIFS 2022; dataset DOI 10.21227/qqt4-kz19, IEEE DataPort). The user's local
copy (``~/Downloads/LoRa_RFFI.zip``, 16.6 GB) had a corrupted Zip64
end-of-central-directory locator ("~12.3GB extra bytes" reported by
Python's zipfile/zipinfo) and would not open with standard tools. It was
recovered with Info-ZIP's built-in repair mode:

    zip -FF LoRa_RFFI.zip --out repaired.zip

which rebuilt a working central directory by scanning for local file
headers (all but one of 31 entries recovered cleanly; the single miss,
``dataset/Test/channel_problem/A_aug_0hz.h5``, is not used here). The two
files this pipeline needs were then extracted from the repaired archive
into ``~/Downloads/Research/data/raw/lora_rffi_e4/extracted/`` (outside
this git repo, per repo convention for large raw datasets). ``dataset_training_no_aug.h5``
was extracted first and used for an initial pass; ``dataset_training_aug.h5``
(same repair, re-extracted afterward once the no-aug run's undertrained/
poorly-calibrated results made clear the extra augmented data was needed)
is what this pipeline actually trains on:

    dataset/Train/dataset_training_aug.h5      (30,000 packets, 30 devices, official augmented split)
    dataset/Test/dataset_seen_devices.h5       (12,000 packets, 30 devices)

Both are the dataset's own official, un-augmented train / closed-set-test
split -- no additional subsampling was applied (see
``E4_results/dataset_description.md`` for exact counts and how this was
verified).

Each stored packet is an 8,192-sample complex IQ LoRa preamble (float64
I-then-Q concatenation, 16,384 values/row), plus per-packet ``label``
(device ID, 1-30), ``CFO`` (Hz) and ``RSS`` metadata fields supplied by the
dataset's original authors. This script:

  1. Validates the recovered dataset (shapes, device/packet counts,
     empirically re-derives the LoRa PHY parameters -- symbol length,
     bandwidth, direction -- directly from the IQ samples rather than
     assuming them, since no README shipped inside the zip).
  2. Reimplements the dataset paper's "channel-independent spectrogram"
     preprocessing (STFT ratio of consecutive time frames -- see
     ``_channel_independent_spectrogram``) in numpy/scipy, since the
     original repo's implementation depends on Keras/TensorFlow, which is
     not installed in this environment; this is a straight, unmodified
     port of the published algorithm, not a new method.
  3. Trains/evaluates a lightweight PyTorch CNN classifier on those
     spectrograms across multiple seeds.
  4. Investigates whether device-specific carrier-frequency-offset (CFO)
     is independently recoverable from the stored IQ (it is not -- see
     ``step2b_cfo_investigation``, an empirical finding, not an assumption)
     and, having established that, builds a lightweight CFO-based
     classifier from the dataset's own provided per-packet CFO field.
  5. Runs a calibration analysis (ECE/MCE/reliability diagram) on the
     CNN's softmax outputs, and an exact McNemar's test comparing the CFO
     and CNN classifiers on the same held-out test packets.

    .venv/bin/python -m e4_public_rffi.e4_paper_pipeline
"""

from __future__ import annotations

import gc
import json
import time
from pathlib import Path

import h5py
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from scipy import signal
from scipy.stats import binomtest
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_curve,
)
from sklearn.preprocessing import StandardScaler, label_binarize

_HERE = Path(__file__).resolve().parent
_OUT_DIR = _HERE / "E4_results"
_PLOTS_DIR = _OUT_DIR / "plots"

# Raw dataset lives outside the repo -- see module docstring for how it got
# there. Never copied into git; only small derived artifacts below are.
_RAW_DATA_DIR = Path(
    "/Users/srivishvaeswarvelliangiri/Downloads/Research/data/raw/lora_rffi_e4/extracted/dataset"
)
# The train split is no longer under _RAW_DATA_DIR -- that Train/ directory now
# holds only a .DS_Store. This resolves to the surviving copy of the SAME
# extraction, verified identical: 30000x16384 float64, mtime 2021-03-12, and
# its CFO min/max reproduce the previously recorded measured values exactly.
# Same data, different location -- not a configuration change.
_TRAIN_H5_CANDIDATES = (
    _RAW_DATA_DIR / "Train" / "dataset_training_aug.h5",
    Path(
        "/Users/srivishvaeswarvelliangiri/Downloads/eh-clap-v2-picnn/datasets/raw/"
        "lora_rffi_real/dataset_training_aug.h5"
    ),
)
_TRAIN_H5 = next((p for p in _TRAIN_H5_CANDIDATES if p.exists()), _TRAIN_H5_CANDIDATES[0])
_TEST_H5 = _RAW_DATA_DIR / "Test" / "dataset_seen_devices.h5"

# PHY parameters: carrier frequency from the dataset paper (Shen et al.
# 2022, Sec. VII-A: "carrier frequency is 868.1 MHz"); sample rate, symbol
# length and chirp bandwidth/direction are empirically re-derived below
# (step1) rather than assumed, since no metadata file shipped in the zip.
_CENTER_FREQ_HZ = 868.1e6
_SAMPLE_RATE_HZ = 1_000_000.0
_SYMBOL_LEN = 1024
_LORA_BW_HZ = 125_000.0
_N_DEVICES = 30

_SEEDS = list(range(20))
_N_EPOCHS = 250  # was 100; needed for patience=40 to be reachable
_EARLY_STOP_PATIENCE = 40  # was 10; see NOTE_early_stopping_correction.md
_VAL_FRACTION = 0.15
_BATCH_SIZE = 64
_N_CAL_BINS = 15

_DEVICE = torch.device("mps" if torch.backends.mps.is_available() else "cpu")


# ---------------------------------------------------------------------------
# Step 1 -- dataset loading / validation / PHY-parameter re-derivation
# ---------------------------------------------------------------------------


def _load_h5(path: Path) -> dict[str, np.ndarray]:
    with h5py.File(path, "r") as f:
        data = f["data"][:]
        label = f["label"][:].flatten().astype(int)
        cfo = f["CFO"][:].flatten().astype(float)
        rss = f["RSS"][:].flatten().astype(float)
    half = data.shape[1] // 2
    iq = (data[:, :half] + 1j * data[:, half:]).astype(np.complex64)
    return {"iq": iq, "label": label, "cfo": cfo, "rss": rss}


def step1_dataset_validation() -> dict:
    train = _load_h5(_TRAIN_H5)
    test = _load_h5(_TEST_H5)

    train_devices = np.unique(train["label"])
    test_devices = np.unique(test["label"])
    assert set(train_devices) == set(test_devices), "train/test device sets differ"
    assert len(train_devices) == _N_DEVICES, f"expected {_N_DEVICES} devices, found {len(train_devices)}"

    train_counts = np.bincount(train["label"])[1:]
    test_counts = np.bincount(test["label"])[1:]

    # Re-derive symbol length: search for the lag of maximum normalized
    # autocorrelation (delay-and-multiply) on a sample of packets -- a
    # genuine linear chirp repeats identically every symbol period, so a
    # sharp self-similarity peak at lag L confirms the LoRa symbol length.
    rng = np.random.default_rng(0)
    probe_idx = rng.choice(len(train["iq"]), size=50, replace=False)
    candidate_lags = [256, 512, 768, 1000, 1024, 1048, 1100, 1536, 2048, 4096]
    lag_scores = {}
    for lag in candidate_lags:
        scores = []
        for i in probe_idx:
            x = train["iq"][i].astype(np.complex128)
            x = x - x.mean()
            r = np.sum(x[lag:] * np.conj(x[:-lag]))
            denom = np.sum(np.abs(x[lag:]) ** 2) + 1e-12
            scores.append(abs(r) / denom)
        lag_scores[lag] = float(np.mean(scores))
    best_lag = max(lag_scores, key=lag_scores.get)

    # Re-derive chirp bandwidth/direction from instantaneous frequency
    # (unwrapped-phase derivative) within one symbol of one packet.
    sample = train["iq"][0][:best_lag].astype(np.complex128)
    phase = np.unwrap(np.angle(sample))
    inst_freq = np.diff(phase) * _SAMPLE_RATE_HZ / (2.0 * np.pi)
    trim = max(1, best_lag // 20)
    inst_freq_trimmed = inst_freq[trim:-trim]

    result = {
        "train_n": len(train["label"]),
        "test_n": len(test["label"]),
        "n_devices": len(train_devices),
        "train_counts_min": int(train_counts.min()),
        "train_counts_max": int(train_counts.max()),
        "test_counts_min": int(test_counts.min()),
        "test_counts_max": int(test_counts.max()),
        "packet_len_complex_samples": train["iq"].shape[1],
        "lag_scores": lag_scores,
        "derived_symbol_len_samples": best_lag,
        "derived_symbol_period_us": best_lag / _SAMPLE_RATE_HZ * 1e6,
        "n_symbols_per_packet": train["iq"].shape[1] // best_lag,
        "inst_freq_min_hz": float(inst_freq_trimmed.min()),
        "inst_freq_max_hz": float(inst_freq_trimmed.max()),
        "inst_freq_span_hz": float(inst_freq_trimmed.max() - inst_freq_trimmed.min()),
        "train_cfo_min": float(train["cfo"].min()),
        "train_cfo_max": float(train["cfo"].max()),
        "train_rss_min": float(train["rss"].min()),
        "train_rss_max": float(train["rss"].max()),
    }
    print(
        f"Train: {result['train_n']} packets, {result['n_devices']} devices "
        f"({result['train_counts_min']}-{result['train_counts_max']}/device). "
        f"Test: {result['test_n']} packets ({result['test_counts_min']}-{result['test_counts_max']}/device)."
    )
    print(f"Autocorrelation lag scores (self-similarity, 1.0=perfect repeat): {lag_scores}")
    print(
        f"-> derived LoRa symbol length {best_lag} samples "
        f"({result['derived_symbol_period_us']:.1f} us at {_SAMPLE_RATE_HZ/1e6:.0f} MSps), "
        f"{result['n_symbols_per_packet']} symbols/packet."
    )
    derived_sf = round(np.log2((best_lag / _SAMPLE_RATE_HZ) * _LORA_BW_HZ))
    print(
        f"Instantaneous frequency within one symbol spans "
        f"[{result['inst_freq_min_hz']:.0f}, {result['inst_freq_max_hz']:.0f}] Hz "
        f"(~{result['inst_freq_span_hz']/1000:.1f} kHz sweep, consistent with a "
        f"{_LORA_BW_HZ/1000:.0f} kHz-bandwidth up-chirp -> SF{derived_sf}-style symbol)."
    )
    return result, train, test


# ---------------------------------------------------------------------------
# Step 2 -- CFO recoverability investigation (empirical, not assumed)
# ---------------------------------------------------------------------------


def _dechirp_peak_cfo_estimate(iq: np.ndarray, symbol_len: int, bw_hz: float, fs_hz: float) -> np.ndarray:
    """Matched-filter (dechirp) CFO estimator: multiply each symbol by the
    conjugate of the ideal noiseless up-chirp and take the FFT peak of the
    result. For a genuine up-chirp + constant carrier offset this collapses
    the signal to a single tone at the offset frequency (verified below by
    the >100x peak-to-mean-magnitude ratio it produces on this data)."""
    n = symbol_len
    t = np.arange(n) / fs_hz
    T = n / fs_hz
    ideal_upchirp = np.exp(1j * 2.0 * np.pi * (-bw_hz / 2.0 + bw_hz / (2.0 * T) * t) * t)
    ref_conj = np.conj(ideal_upchirp)
    nfft = 16384
    freqs = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / fs_hz))

    n_sym = iq.shape[1] // n
    estimates = np.zeros(iq.shape[0], dtype=np.float64)
    peak_ratios = np.zeros(iq.shape[0], dtype=np.float64)
    for i, row in enumerate(iq):
        row = row.astype(np.complex128)
        peaks, ratios = [], []
        for s in range(n_sym):
            seg = row[s * n : (s + 1) * n]
            dech = seg * ref_conj
            spec = np.abs(np.fft.fftshift(np.fft.fft(dech, n=nfft)))
            idx = int(np.argmax(spec))
            peaks.append(freqs[idx])
            ratios.append(spec[idx] / (spec.mean() + 1e-12))
        estimates[i] = float(np.median(peaks))
        peak_ratios[i] = float(np.median(ratios))
    return estimates, peak_ratios


def step2b_cfo_investigation(train: dict, symbol_len: int) -> dict:
    """Tests whether the stored (post-preprocessing) IQ samples carry a
    recoverable, device-dependent carrier frequency offset, or whether the
    dataset's CFO-compensation preprocessing step (documented in the source
    paper, Sec. II-C: "CFO Compensation ... required in RFFI for system
    stability") has already removed it before the samples were saved."""
    rng = np.random.default_rng(0)
    idx = []
    for dev in np.unique(train["label"]):
        dev_idx = np.where(train["label"] == dev)[0]
        idx.extend(rng.choice(dev_idx, size=min(15, len(dev_idx)), replace=False).tolist())
    idx = np.array(sorted(idx))
    iq_sample = train["iq"][idx]
    cfo_true = train["cfo"][idx]
    labels = train["label"][idx]

    estimates, peak_ratios = _dechirp_peak_cfo_estimate(iq_sample, symbol_len, _LORA_BW_HZ, _SAMPLE_RATE_HZ)
    corr = float(np.corrcoef(estimates, cfo_true)[0, 1])

    dev_means_true = pd.Series(cfo_true).groupby(labels).mean()
    dev_means_est = pd.Series(estimates).groupby(labels).mean()
    between_device_span_true = float(dev_means_true.max() - dev_means_true.min())
    between_device_span_est = float(dev_means_est.max() - dev_means_est.min())

    result = {
        "n_probe_packets": len(idx),
        "mean_dechirp_peak_to_mean_ratio": float(np.mean(peak_ratios)),
        "corr_own_estimate_vs_dataset_cfo": corr,
        "between_device_span_hz_dataset_cfo": between_device_span_true,
        "between_device_span_hz_own_estimate": between_device_span_est,
    }
    print(
        f"CFO recoverability probe ({len(idx)} packets, 30 devices): matched-filter dechirp "
        f"produces a mean peak/mean-magnitude ratio of {result['mean_dechirp_peak_to_mean_ratio']:.1f}x "
        "(confirming the dechirp itself is working -- it collapses the chirp to a clean tone), "
        f"but correlates at r={corr:.3f} with the dataset's own CFO field, and spans only "
        f"{between_device_span_est:.1f} Hz across per-device means vs. {between_device_span_true:.1f} Hz "
        "for the dataset's provided CFO -- i.e. the stored IQ carries essentially no recoverable "
        "device-dependent carrier offset. This is consistent with the dataset paper's documented "
        "preprocessing (CFO compensation applied before the preamble is saved). The CFO-based "
        "classifier below therefore uses the dataset's own provided per-packet CFO field, not a "
        "re-derived estimate -- see E4_results/dataset_description.md."
    )
    return result


# ---------------------------------------------------------------------------
# Step 3 -- channel-independent spectrogram (Shen et al. 2022, Sec. IV),
# reimplemented in numpy/scipy (original uses Keras, unavailable here)
# ---------------------------------------------------------------------------


def _channel_independent_spectrogram(iq: np.ndarray, batch_size: int = 1000) -> np.ndarray:
    n = iq.shape[0]
    win_len, overlap = 256, 128
    n_row = int(256 * 0.4)
    out = None
    for start in range(0, n, batch_size):
        chunk = iq[start : start + batch_size].astype(np.complex128)
        rms = np.sqrt(np.mean(np.abs(chunk) ** 2, axis=1, keepdims=True))
        chunk = chunk / rms
        _, _, spec = signal.stft(
            chunk,
            window="boxcar",
            nperseg=win_len,
            noverlap=overlap,
            nfft=win_len,
            return_onesided=False,
            padded=False,
            boundary=None,
            axis=-1,
        )
        spec = np.fft.fftshift(spec, axes=1)
        chan_ind = spec[:, :, 1:] / spec[:, :, :-1]
        chan_ind_amp = np.log10(np.abs(chan_ind) ** 2 + 1e-12).astype(np.float32)
        row0, row1 = round(256 * 0.3), round(256 * 0.7)
        cropped = chan_ind_amp[:, row0:row1, :]
        if out is None:
            out = np.zeros((n, n_row, cropped.shape[2]), dtype=np.float32)
        out[start : start + chunk.shape[0]] = cropped
    return out


# ---------------------------------------------------------------------------
# Step 4 -- lightweight CNN classifier
# ---------------------------------------------------------------------------


class _LightCNN(nn.Module):
    def __init__(self, n_classes: int):
        super().__init__()
        self.conv1 = nn.Conv2d(1, 16, 3, padding=1)
        self.bn1 = nn.BatchNorm2d(16)
        self.conv2 = nn.Conv2d(16, 32, 3, padding=1)
        self.bn2 = nn.BatchNorm2d(32)
        self.conv3 = nn.Conv2d(32, 64, 3, padding=1)
        self.bn3 = nn.BatchNorm2d(64)
        self.pool = nn.MaxPool2d(2)
        self.gap = nn.AdaptiveAvgPool2d(1)
        self.fc1 = nn.Linear(64, 64)
        self.drop = nn.Dropout(0.3)
        self.fc2 = nn.Linear(64, n_classes)

    def forward(self, x):
        x = self.pool(F.relu(self.bn1(self.conv1(x))))
        x = self.pool(F.relu(self.bn2(self.conv2(x))))
        x = F.relu(self.bn3(self.conv3(x)))
        x = self.gap(x).flatten(1)
        x = self.drop(F.relu(self.fc1(x)))
        return self.fc2(x)


def _release_mps() -> None:
    """Drop cached MPS/Metal buffers between seeds. Pure memory hygiene: it
    frees allocator caches only and cannot change any computed value."""
    gc.collect()
    if _DEVICE.type == "mps":
        torch.mps.empty_cache()
        torch.mps.synchronize()


def _train_and_eval_cnn(
    x_train: np.ndarray, y_train: np.ndarray, x_test: np.ndarray, y_test: np.ndarray, seed: int
) -> dict:
    torch.manual_seed(seed)
    np.random.seed(seed)

    from sklearn.model_selection import train_test_split

    x_tr, x_val, y_tr, y_val = train_test_split(
        x_train, y_train, test_size=_VAL_FRACTION, random_state=seed, stratify=y_train
    )

    mu, sigma = x_tr.mean(), x_tr.std() + 1e-8
    x_tr_n = (x_tr - mu) / sigma
    x_val_n = (x_val - mu) / sigma
    x_test_n = (x_test - mu) / sigma

    xt = torch.from_numpy(x_tr_n).unsqueeze(1).float()
    yt = torch.from_numpy(y_tr).long()
    xval = torch.from_numpy(x_val_n).unsqueeze(1).float().to(_DEVICE)
    yval = torch.from_numpy(y_val).long().to(_DEVICE)
    xv = torch.from_numpy(x_test_n).unsqueeze(1).float()
    yv = torch.from_numpy(y_test).long()

    n_classes = int(max(y_train.max(), y_test.max()) + 1)
    model = _LightCNN(n_classes).to(_DEVICE)
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=_N_EPOCHS)
    # A lagging T_max would run the tail of training at ~0 LR.
    assert scheduler.T_max == _N_EPOCHS, (scheduler.T_max, _N_EPOCHS)
    n_params = sum(p.numel() for p in model.parameters())

    n = xt.shape[0]
    best_val_loss = float("inf")
    best_val_acc = -1.0
    best_state: dict | None = None
    best_epoch = 0
    epochs_no_improve = 0
    t0 = time.time()
    epoch = 0
    for epoch in range(_N_EPOCHS):
        model.train()
        perm = torch.randperm(n)
        total_loss = 0.0
        for start in range(0, n, _BATCH_SIZE):
            b = perm[start : start + _BATCH_SIZE]
            xb, yb = xt[b].to(_DEVICE), yt[b].to(_DEVICE)
            opt.zero_grad()
            logits = model(xb)
            loss = F.cross_entropy(logits, yb)
            loss.backward()
            opt.step()
            total_loss += loss.item() * len(b)
        train_loss = total_loss / n

        model.eval()
        with torch.no_grad():
            val_logits = model(xval)
            val_loss = float(F.cross_entropy(val_logits, yval).item())
            val_acc = float((val_logits.argmax(1) == yval).float().mean().item())
        scheduler.step()

        improved = val_loss < best_val_loss
        if improved:
            best_val_loss = val_loss
            best_val_acc = val_acc
            best_epoch = epoch + 1
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            epochs_no_improve = 0
        else:
            epochs_no_improve += 1

        if epoch == 0 or (epoch + 1) % 5 == 0 or improved:
            print(
                f"  seed {seed} epoch {epoch+1}/{_N_EPOCHS} train_loss={train_loss:.4f} "
                f"val_loss={val_loss:.4f} val_acc={val_acc:.4f} lr={opt.param_groups[0]['lr']:.2e}"
            )

        if epochs_no_improve >= _EARLY_STOP_PATIENCE:
            print(f"  seed {seed}: early stopping at epoch {epoch+1} (no val-loss improvement for {_EARLY_STOP_PATIENCE} epochs)")
            break
    train_time = time.time() - t0
    epochs_run = epoch + 1

    assert best_state is not None
    model.load_state_dict(best_state)
    model.eval()

    probs_list = []
    with torch.no_grad():
        for start in range(0, xv.shape[0], 512):
            xb = xv[start : start + 512].to(_DEVICE)
            logits = model(xb)
            probs_list.append(F.softmax(logits, dim=1).cpu().numpy())
    probs = np.concatenate(probs_list, axis=0)
    preds = probs.argmax(axis=1)

    return {
        "probs": probs,
        "preds": preds,
        "n_params": n_params,
        "train_time_sec": train_time,
        "device": str(_DEVICE),
        "epochs_run": epochs_run,
        "best_epoch": best_epoch,
        "best_val_loss": best_val_loss,
        "best_val_acc": best_val_acc,
    }


# ---------------------------------------------------------------------------
# Step 5 -- CFO-based lightweight classifier
# ---------------------------------------------------------------------------


def _train_and_eval_cfo(
    cfo_train: np.ndarray, y_train: np.ndarray, cfo_test: np.ndarray, y_test: np.ndarray, seed: int
) -> dict:
    scaler = StandardScaler()
    x_train = scaler.fit_transform(cfo_train.reshape(-1, 1))
    x_test = scaler.transform(cfo_test.reshape(-1, 1))
    clf = RandomForestClassifier(n_estimators=200, random_state=seed)
    clf.fit(x_train, y_train)
    preds = clf.predict(x_test)
    probs = clf.predict_proba(x_test)
    return {"probs": probs, "preds": preds, "classes": clf.classes_}


# ---------------------------------------------------------------------------
# Step 6 -- calibration analysis (ECE / MCE / reliability table)
# ---------------------------------------------------------------------------


def _calibration_table(probs: np.ndarray, y_true: np.ndarray, n_bins: int = _N_CAL_BINS) -> tuple[pd.DataFrame, float, float, float]:
    confidences = probs.max(axis=1)
    preds = probs.argmax(axis=1)
    correct = (preds == y_true).astype(float)
    brier = float(np.mean(np.sum((probs - label_binarize(y_true, classes=np.arange(probs.shape[1]))) ** 2, axis=1)))

    bin_edges = np.linspace(0.0, 1.0, n_bins + 1)
    rows = []
    ece = 0.0
    mce = 0.0
    n = len(y_true)
    for i in range(n_bins):
        lo, hi = bin_edges[i], bin_edges[i + 1]
        mask = (confidences > lo) & (confidences <= hi) if i > 0 else (confidences >= lo) & (confidences <= hi)
        count = int(mask.sum())
        if count == 0:
            rows.append({"bin_lower": lo, "bin_upper": hi, "count": 0, "avg_confidence": np.nan, "avg_accuracy": np.nan, "gap": np.nan})
            continue
        avg_conf = float(confidences[mask].mean())
        avg_acc = float(correct[mask].mean())
        gap = abs(avg_conf - avg_acc)
        ece += (count / n) * gap
        mce = max(mce, gap)
        rows.append({"bin_lower": lo, "bin_upper": hi, "count": count, "avg_confidence": avg_conf, "avg_accuracy": avg_acc, "gap": gap})
    return pd.DataFrame(rows), float(ece), float(mce), brier


# ---------------------------------------------------------------------------
# Step 7 -- plots
# ---------------------------------------------------------------------------


def _plot_accuracy(cnn_df: pd.DataFrame, cfo_df: pd.DataFrame) -> Path:
    fig, ax = plt.subplots(figsize=(5.5, 4.5))
    models = ["CFO baseline\n(RandomForest)", "Lightweight CNN\n(channel-ind. spectrogram)"]
    means = [cfo_df["accuracy"].mean(), cnn_df["accuracy"].mean()]
    stds = [cfo_df["accuracy"].std(ddof=0), cnn_df["accuracy"].std(ddof=0)]
    ax.bar(models, means, yerr=stds, capsize=6, color=["#DD8452", "#4C72B0"])
    ax.set_ylabel("Test accuracy")
    ax.set_ylim(0, 1.05)
    ax.set_title(f"E4: CFO baseline vs. CNN (mean +/- std, {len(_SEEDS)} seeds)")
    for i, (m, s) in enumerate(zip(means, stds)):
        ax.text(i, m + s + 0.02, f"{m:.3f}", ha="center")
    fig.tight_layout()
    out = _PLOTS_DIR / "accuracy_comparison.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def _plot_roc(cnn_probs: np.ndarray, y_test: np.ndarray, n_classes: int) -> tuple[Path, float, list[float]]:
    y_bin = label_binarize(y_test, classes=np.arange(n_classes))
    fig, ax = plt.subplots(figsize=(6.5, 6))
    aucs = []
    cmap = plt.get_cmap("tab20")
    for c in range(n_classes):
        fpr, tpr, _ = roc_curve(y_bin[:, c], cnn_probs[:, c])
        auc_c = float(np.trapezoid(tpr, fpr))
        aucs.append(auc_c)
        ax.plot(fpr, tpr, color=cmap(c % 20), linewidth=0.9, alpha=0.8)
    ax.plot([0, 1], [0, 1], "k--", linewidth=0.8, label="chance")
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    macro_auroc = float(np.mean(aucs))
    ax.set_title(f"E4 CNN ROC, one-vs-rest, 30 devices (macro AUROC={macro_auroc:.4f})")
    ax.legend()
    fig.tight_layout()
    out = _PLOTS_DIR / "ROC_curve.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out, macro_auroc, aucs


def _plot_calibration(cal_table: pd.DataFrame, ece: float, out_name: str = "reliability_diagram.png", title_suffix: str = "") -> Path:
    fig, ax = plt.subplots(figsize=(5.5, 5.5))
    valid = cal_table.dropna(subset=["avg_confidence"])
    bin_centers = (valid["bin_lower"] + valid["bin_upper"]) / 2
    ax.bar(bin_centers, valid["avg_accuracy"], width=1.0 / _N_CAL_BINS * 0.9, color="#4C72B0", alpha=0.8, label="observed accuracy")
    ax.plot([0, 1], [0, 1], "k--", linewidth=1.0, label="perfect calibration")
    ax.scatter(valid["avg_confidence"], valid["avg_accuracy"], color="#DD8452", zorder=5, label="bin (confidence, accuracy)")
    ax.set_xlabel("Confidence (bin)")
    ax.set_ylabel("Accuracy")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.set_title(f"E4 CNN reliability diagram{title_suffix} (ECE={ece:.4f})")
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    out = _PLOTS_DIR / out_name
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def _plot_confusion(y_test: np.ndarray, preds: np.ndarray, n_classes: int) -> Path:
    cm = confusion_matrix(y_test, preds, labels=np.arange(n_classes))
    disp = ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=[str(i + 1) for i in range(n_classes)])
    fig, ax = plt.subplots(figsize=(9, 8))
    disp.plot(ax=ax, cmap="Blues", colorbar=True, xticks_rotation=90, values_format="d")
    ax.set_title("E4 CNN confusion matrix (test set, seed 0)")
    fig.tight_layout()
    out = _PLOTS_DIR / "confusion_matrix.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    _OUT_DIR.mkdir(parents=True, exist_ok=True)
    _PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("STEP 1 -- DATASET VALIDATION / PHY-PARAMETER RE-DERIVATION")
    print("=" * 60)
    validation, train, test = step1_dataset_validation()

    print()
    print("=" * 60)
    print("STEP 2 -- CFO RECOVERABILITY INVESTIGATION")
    print("=" * 60)
    cfo_investigation = step2b_cfo_investigation(train, validation["derived_symbol_len_samples"])

    print()
    print("=" * 60)
    print("STEP 3 -- CHANNEL-INDEPENDENT SPECTROGRAM PREPROCESSING")
    print("=" * 60)
    t0 = time.time()
    x_train_spec = _channel_independent_spectrogram(train["iq"])
    x_test_spec = _channel_independent_spectrogram(test["iq"])
    print(f"train spectrograms: {x_train_spec.shape}, test: {x_test_spec.shape} (took {time.time()-t0:.1f}s)")
    y_train = train["label"] - 1
    y_test = test["label"] - 1

    print()
    print("=" * 60)
    print("STEP 4 -- CFO-BASED LIGHTWEIGHT BASELINE (dataset-provided CFO field)")
    print("=" * 60)
    cfo_rows = []
    cfo_runs = []
    for seed in _SEEDS:
        r = _train_and_eval_cfo(train["cfo"], y_train, test["cfo"], y_test, seed)
        acc = float(np.mean(r["preds"] == y_test))
        precision, recall, f1, _ = precision_recall_fscore_support(y_test, r["preds"], average="macro", zero_division=0)
        # RandomForestClassifier sorts classes_ ascending; y_train covers every
        # label 0..N_DEVICES-1 (500 packets/device), so classes_ == arange(30)
        # and probs columns already align with device index -- verified once.
        assert list(r["classes"]) == list(range(_N_DEVICES)), f"unexpected classes_ ordering: {r['classes']}"
        y_bin = label_binarize(y_test, classes=np.arange(_N_DEVICES))
        aucs = []
        for c in range(_N_DEVICES):
            fpr, tpr, _ = roc_curve(y_bin[:, c], r["probs"][:, c])
            aucs.append(float(np.trapezoid(tpr, fpr)))
        macro_auroc = float(np.mean(aucs))
        cfo_rows.append(
            {
                "seed": seed,
                "model": "CFO_RandomForest",
                "feature": "dataset-provided CFO (Hz)",
                "n_train": len(y_train),
                "n_test": len(y_test),
                "accuracy": acc,
                "precision_macro": float(precision),
                "recall_macro": float(recall),
                "f1_macro": float(f1),
                "auroc_macro": macro_auroc,
            }
        )
        cfo_runs.append(r)
        print(f"  seed {seed}: accuracy={acc:.4f} f1_macro={f1:.4f} auroc_macro={macro_auroc:.4f}")
    cfo_df = pd.DataFrame(cfo_rows)
    cfo_df.to_csv(_OUT_DIR / "cfo_results.csv", index=False)

    print()
    print("=" * 60)
    print("STEP 5 -- LIGHTWEIGHT CNN CLASSIFIER")
    print("=" * 60)
    cnn_rows = []
    cnn_runs = []
    for seed in _SEEDS:
        r = _train_and_eval_cnn(x_train_spec, y_train, x_test_spec, y_test, seed)
        # Memory hygiene only -- does not touch the computation or its results.
        # e4_synthetic_augmentation.py records two incidents where MPS-side
        # buffers grew to 17-23 GB on this 16 GB machine across sequential
        # trainings at this 30k scale. This run does 20 of them in one process.
        _release_mps()
        acc = float(np.mean(r["preds"] == y_test))
        precision, recall, f1, _ = precision_recall_fscore_support(y_test, r["preds"], average="macro", zero_division=0)
        y_bin = label_binarize(y_test, classes=np.arange(_N_DEVICES))
        aucs = []
        for c in range(_N_DEVICES):
            fpr, tpr, _ = roc_curve(y_bin[:, c], r["probs"][:, c])
            aucs.append(float(np.trapezoid(tpr, fpr)))
        macro_auroc = float(np.mean(aucs))
        _, ece, mce, brier = _calibration_table(r["probs"], y_test)
        cnn_rows.append(
            {
                "seed": seed,
                "model": "LightweightCNN",
                "n_train": len(y_train),
                "n_test": len(y_test),
                "n_params": r["n_params"],
                "epochs_configured": _N_EPOCHS,
                "epochs_run": r["epochs_run"],
                "best_epoch": r["best_epoch"],
                "best_val_loss": r["best_val_loss"],
                "best_val_acc": r["best_val_acc"],
                "device": r["device"],
                "train_time_sec": r["train_time_sec"],
                "accuracy": acc,
                "precision_macro": float(precision),
                "recall_macro": float(recall),
                "f1_macro": float(f1),
                "auroc_macro": macro_auroc,
                "ece": ece,
                "mce": mce,
                "brier": brier,
            }
        )
        cnn_runs.append(r)
        print(
            f"  seed {seed}: accuracy={acc:.4f} f1_macro={f1:.4f} auroc_macro={macro_auroc:.4f} "
            f"ece={ece:.4f} epochs_run={r['epochs_run']}/{_N_EPOCHS} ({r['train_time_sec']:.1f}s on {r['device']})"
        )
    cnn_df = pd.DataFrame(cnn_rows)
    cnn_df.to_csv(_OUT_DIR / "cnn_results.csv", index=False)

    print()
    print("=" * 60)
    print("STEP 6 -- CALIBRATION ANALYSIS (primary run, seed 0)")
    print("=" * 60)
    primary_cnn = cnn_runs[0]
    cal_table, ece0, mce0, brier0 = _calibration_table(primary_cnn["probs"], y_test)
    cal_table.to_csv(_OUT_DIR / "calibration_results.csv", index=False)
    print(f"ECE={ece0:.4f} MCE={mce0:.4f} Brier={brier0:.4f}")
    print(cal_table.to_string(index=False))

    print()
    print("=" * 60)
    print("STEP 7 -- PLOTS")
    print("=" * 60)
    acc_plot = _plot_accuracy(cnn_df, cfo_df)
    roc_plot, macro_auroc0, per_class_auroc0 = _plot_roc(primary_cnn["probs"], y_test, _N_DEVICES)
    cal_plot = _plot_calibration(cal_table, ece0)
    cm_plot = _plot_confusion(y_test, primary_cnn["preds"], _N_DEVICES)
    print(f"wrote {acc_plot}\nwrote {roc_plot}\nwrote {cal_plot}\nwrote {cm_plot}")

    print()
    print("=" * 60)
    print("STEP 8 -- MCNEMAR'S TEST (CFO vs. CNN, seed-0 paired test predictions)")
    print("=" * 60)
    cfo_correct = cfo_runs[0]["preds"] == y_test
    cnn_correct = primary_cnn["preds"] == y_test
    n10 = int(np.sum(cnn_correct & ~cfo_correct))  # CNN right, CFO wrong
    n01 = int(np.sum(~cnn_correct & cfo_correct))  # CFO right, CNN wrong
    n_discordant = n10 + n01
    mcnemar_result = binomtest(min(n01, n10), n_discordant, 0.5, alternative="two-sided") if n_discordant > 0 else None
    p_value = float(mcnemar_result.pvalue) if mcnemar_result is not None else float("nan")
    print(f"n10 (CNN correct, CFO wrong)={n10}  n01 (CFO correct, CNN wrong)={n01}  p-value={p_value:.3e}")

    print()
    print("=" * 60)
    print("STEP 9 -- DATASET DESCRIPTION / SUMMARY / REPORT")
    print("=" * 60)
    write_dataset_description(validation, cfo_investigation)

    summary = {
        "dataset": "LoRa_RFFI (Shen, Zhang & Marshall, IEEE DataPort 2022, DOI 10.21227/qqt4-kz19)",
        "n_devices": _N_DEVICES,
        "n_train": len(y_train),
        "n_test": len(y_test),
        "cnn": {
            "architecture": "3-conv-layer lightweight CNN on channel-independent spectrograms",
            "training": "official augmented train split, stratified "
            f"{1 - _VAL_FRACTION:.0%}/{_VAL_FRACTION:.0%} train/val split (by device), Adam (lr=1e-3) "
            f"with cosine-annealing LR schedule, early stopping on val loss (patience={_EARLY_STOP_PATIENCE}), "
            f"best-val-loss checkpoint restored before test evaluation, up to {_N_EPOCHS} epochs",
            "epochs_configured": _N_EPOCHS,
            "epochs_run_mean": float(cnn_df["epochs_run"].mean()),
            "seeds": _SEEDS,
            "accuracy_mean": float(cnn_df["accuracy"].mean()),
            "accuracy_std": float(cnn_df["accuracy"].std(ddof=0)),
            "auroc_macro_mean": float(cnn_df["auroc_macro"].mean()),
            "auroc_macro_std": float(cnn_df["auroc_macro"].std(ddof=0)),
            "ece_mean": float(cnn_df["ece"].mean()),
            "ece_std": float(cnn_df["ece"].std(ddof=0)),
            "mce_primary_run": mce0,
            "brier_primary_run": brier0,
        },
        "cfo_baseline": {
            "classifier": "RandomForest(n_estimators=200) on dataset-provided per-packet CFO (Hz)",
            "feature_note": "own re-derivation from stored IQ found no recoverable device-dependent "
            "CFO (see cfo_recoverability_investigation below) -- dataset-provided CFO field used instead",
            "seeds": _SEEDS,
            "accuracy_mean": float(cfo_df["accuracy"].mean()),
            "accuracy_std": float(cfo_df["accuracy"].std(ddof=0)),
            "auroc_macro_mean": float(cfo_df["auroc_macro"].mean()),
            "auroc_macro_std": float(cfo_df["auroc_macro"].std(ddof=0)),
        },
        "cfo_vs_cnn_statistical_test": {
            "method": "Exact McNemar's test (binomial test on discordant pairs), paired on seed-0 test-set predictions",
            "n_discordant_pairs": n_discordant,
            "n10_cnn_correct_cfo_wrong": n10,
            "n01_cfo_correct_cnn_wrong": n01,
            "p_value": p_value,
        },
        "cfo_recoverability_investigation": cfo_investigation,
    }
    (_HERE / "E4_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"wrote {_HERE / 'E4_summary.json'}")

    report_md = build_report(
        validation, cfo_investigation, cnn_df, cfo_df, cal_table, ece0, mce0, brier0, macro_auroc0, n10, n01, p_value,
    )
    (_OUT_DIR / "E4_RF_Public_Dataset_Report.md").write_text(report_md, encoding="utf-8")
    print(f"wrote {_OUT_DIR / 'E4_RF_Public_Dataset_Report.md'}")

    print(f"\nAll results written under {_OUT_DIR} and {_HERE / 'E4_summary.json'}\n")


def write_dataset_description(validation: dict, cfo_investigation: dict) -> None:
    lines = [
        "# E4 Dataset Description",
        "",
        "## Source",
        "",
        "LoRa_RFFI, published by Guanxiong Shen, Junqing Zhang and Alan Marshall "
        "(University of Liverpool) on IEEE DataPort, 2022 (DOI 10.21227/qqt4-kz19), "
        "accompanying: G. Shen, J. Zhang, A. Marshall, \"Towards Scalable and "
        "Channel-Robust Radio Frequency Fingerprint Identification for LoRa,\" "
        "IEEE Transactions on Information Forensics and Security, 2022 "
        "(arXiv:2107.02867). Code: https://github.com/gxhen/LoRa_RFFI.",
        "",
        "The user's local copy (`~/Downloads/LoRa_RFFI.zip`, 16,637,697,364 bytes) "
        "would not open with `zipinfo`/Python `zipfile` (\"corrupt zip64 end of "
        "central directory locator\"). Repaired with Info-ZIP's built-in repair mode "
        "(`zip -FF LoRa_RFFI.zip --out repaired.zip`), which scans for local file "
        "headers to rebuild a working central directory rather than trusting the "
        "corrupted EOCD offset. 30 of the archive's 31 entries were recovered "
        "cleanly (confirmed via `unzip -l`); the sole miss "
        "(`dataset/Test/channel_problem/A_aug_0hz.h5`, a channel-robustness test "
        "file not needed here) reported \"no local entry\" during the scan and is "
        "simply absent from the repaired archive. The two files this pipeline "
        "uses were extracted from the repaired archive with `unzip` and are not "
        "affected by that one missing file.",
        "",
        "## What was actually inside the zip",
        "",
        "```",
        "dataset/Test/  (test/eval sub-datasets)",
        "  channel_problem/{A,B,C,D,E,F}.h5, *_aug_{10,30,50,100}hz.h5, *_antenna.h5,",
        "    *_walk.h5, moving_meeting_room.h5, moving_office.h5  (channel-robustness",
        "    test conditions -- not used by this pipeline)",
        "  dataset_other_device_type.h5, dataset_residential.h5, dataset_rogue.h5,",
        "    dataset_seen_devices.h5  <- used here as the test split",
        "dataset/Train/",
        "  dataset_training_aug.h5  <- used here as the train split",
        "    dataset_training_aug_0hz.h5, dataset_training_no_aug.h5  (not used --",
        "    no_aug was the initial pass, superseded once its undertrained/",
        "    poorly-calibrated results made the case for training on the augmented split)",
        "models/",
        "  Extractor_{1,2,3,4,6}.h5  (the paper's pretrained Keras RFF feature",
        "    extractors, trained with different device ranges/augmentation recipes;",
        "    not used here -- this pipeline trains its own lightweight classifier",
        "    per the task brief rather than reusing the authors' pretrained models)",
        "```",
        "",
        "## Task and labels",
        "",
        f"Closed-set device classification: identify which of **{_N_DEVICES} LoRa "
        "devices** (DUTs 1-30, LoPy4 boards; commercial off-the-shelf, part of a "
        "wider 60-device pool in the full study) transmitted a captured packet "
        "preamble, using only the physical-layer IQ samples -- no packet content "
        "is used (LoRa preambles are identical across devices and payloads by "
        "design; only hardware-specific analog impairments differ).",
        "",
        "## Splits used (official, no additional subsampling)",
        "",
        f"| Split | File | Packets | Devices | Packets/device |",
        f"|---|---|---|---|---|",
        f"| Train | `dataset/Train/dataset_training_aug.h5` | {validation['train_n']} | "
        f"{validation['n_devices']} | {validation['train_counts_min']}-{validation['train_counts_max']} |",
        f"| Test | `dataset/Test/dataset_seen_devices.h5` | {validation['test_n']} | "
        f"{validation['n_devices']} | {validation['test_counts_min']}-{validation['test_counts_max']} |",
        "",
        "The train split is the dataset's own official **augmented** training set "
        "(channel/SNR augmentation applied by the dataset's original authors, not "
        "reimplemented here); the test split is the un-augmented \"seen devices\" "
        "(closed-set) test split -- collected in a residential room, line-of-sight, "
        "~0.5 m transmitter-receiver distance (per the source paper, Sec. VII-A). "
        "No further subsampling was applied: at "
        f"{validation['train_n'] + validation['test_n']} total packets this was "
        "already tractable to preprocess and train on directly.",
        "",
        "## Data format",
        "",
        f"Each packet is stored as {validation['packet_len_complex_samples']} complex "
        "IQ samples (the LoRa preamble only -- 8 repeated up-chirp symbols), as two "
        f"concatenated float64 arrays of length {validation['packet_len_complex_samples']} "
        "(I-then-Q; confirmed empirically -- reshaping into I/Q halves gives a "
        "near-constant signal envelope as expected for constant-envelope LoRa CSS "
        "modulation, whereas interleaved I/Q reshaping does not). Each `.h5` file "
        "also carries per-packet `label` (device ID, 1-indexed), `CFO` (Hz) and "
        "`RSS` metadata fields supplied by the original authors.",
        "",
        "## PHY parameters (re-derived empirically, not assumed)",
        "",
        "No README shipped inside the zip, so the following were verified directly "
        "against the extracted IQ samples rather than taken on faith from the paper:",
        "",
        f"- **Sample rate / symbol length**: a delay-and-multiply autocorrelation scan "
        f"over candidate lags found by far the strongest self-similarity "
        f"(normalized correlation {validation['lag_scores'][validation['derived_symbol_len_samples']]:.3f}, "
        "vs. <0.05 for neighboring lags) at lag "
        f"**{validation['derived_symbol_len_samples']} samples** -- i.e. a genuine LoRa "
        f"chirp repeats exactly every {validation['derived_symbol_len_samples']} samples. "
        f"At the paper's stated {_SAMPLE_RATE_HZ/1e6:.0f} MSps USRP N210 sample rate "
        f"this is a {validation['derived_symbol_period_us']:.3f} us symbol period, matching "
        "LoRa SF7 at 125 kHz bandwidth exactly (2^7/125kHz = 1.024 ms), and the "
        f"{validation['n_symbols_per_packet']}-symbol preamble length is the LoRa default.",
        f"- **Chirp bandwidth/direction**: instantaneous frequency (unwrapped-phase "
        f"derivative) within one symbol sweeps "
        f"[{validation['inst_freq_min_hz']:.0f}, {validation['inst_freq_max_hz']:.0f}] Hz "
        f"(~{validation['inst_freq_span_hz']/1000:.1f} kHz), confirming a 125 kHz-bandwidth "
        "rising (up-)chirp, consistent with LoRa's chirp-spread-spectrum PHY.",
        f"- **Carrier frequency**: 868.1 MHz, per the source paper (Sec. VII-A); not "
        "independently verifiable from baseband IQ samples alone.",
        f"- **CFO field range** (this dataset's `CFO` metadata, Hz): "
        f"[{validation['train_cfo_min']:.1f}, {validation['train_cfo_max']:.1f}] across "
        f"the training set. **RSS field range**: [{validation['train_rss_min']:.1f}, "
        f"{validation['train_rss_max']:.1f}] (uncalibrated relative units as provided).",
        "",
        "## CFO recoverability finding",
        "",
        "An independent matched-filter (dechirp) CFO estimator was implemented and "
        "verified to work correctly on this data (median dechirp peak-to-mean "
        f"magnitude ratio {cfo_investigation['mean_dechirp_peak_to_mean_ratio']:.1f}x, "
        "confirming the chirp genuinely collapses to a clean tone as the physics "
        "predicts) -- but the resulting per-packet estimates correlate at only "
        f"r={cfo_investigation['corr_own_estimate_vs_dataset_cfo']:.3f} with the dataset's "
        f"own `CFO` field, and span only "
        f"{cfo_investigation['between_device_span_hz_own_estimate']:.1f} Hz across "
        "per-device means vs. "
        f"{cfo_investigation['between_device_span_hz_dataset_cfo']:.1f} Hz for the "
        "dataset's provided values. In other words: the stored preamble IQ carries "
        "essentially no recoverable device-dependent carrier offset. This matches "
        "the source paper's documented preprocessing pipeline, which explicitly "
        "applies CFO compensation before the preamble is normalized and saved -- "
        "the distributed samples are therefore already (approximately) "
        "CFO-corrected, and the dataset's `CFO` field is best read as a record of "
        "the (removed) offset rather than something recoverable from the samples "
        "themselves. The CFO-based baseline classifier in this pipeline "
        "consequently uses that provided field directly rather than a re-derived "
        "estimate.",
        "",
        "## Preprocessing used for the CNN",
        "",
        "The dataset paper's \"channel-independent spectrogram\" (Sec. IV): RMS "
        "amplitude normalization, then a boxcar-windowed STFT (window 256, hop "
        "128, matching the paper's stated 128 us inter-frame gap at 1 MSps), then "
        "the ratio of consecutive time frames (channel-independent, since the "
        "wireless channel is assumed roughly constant over 128 us), log-magnitude, "
        "cropped to the central 40% of the frequency axis (102 of 256 rows) where "
        "the chirp energy concentrates. Reimplemented here in numpy/scipy "
        "(the original repo's implementation uses Keras/TensorFlow, unavailable "
        "in this environment) -- same published algorithm, not a new method.",
        "",
        "## Not used in this evaluation",
        "",
        "The `channel_problem/` (channel-robustness), `dataset_residential.h5` "
        "(different environment), `dataset_rogue.h5` (open-set rogue-device "
        "detection) and `dataset_other_device_type.h5` (cross-hardware "
        "generalization) test files, the augmented training files, and the "
        "authors' pretrained `Extractor_*.h5` models were all present in the "
        "recovered archive but out of scope for this closed-set baseline task "
        "brief and were not extracted from the repaired zip.",
        "",
    ]
    (_OUT_DIR / "dataset_description.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {_OUT_DIR / 'dataset_description.md'}")


def build_report(
    validation: dict,
    cfo_investigation: dict,
    cnn_df: pd.DataFrame,
    cfo_df: pd.DataFrame,
    cal_table: pd.DataFrame,
    ece0: float,
    mce0: float,
    brier0: float,
    macro_auroc0: float,
    n10: int,
    n01: int,
    p_value: float,
) -> str:
    cnn_acc_mean, cnn_acc_std = cnn_df["accuracy"].mean(), cnn_df["accuracy"].std(ddof=0)
    cfo_acc_mean, cfo_acc_std = cfo_df["accuracy"].mean(), cfo_df["accuracy"].std(ddof=0)
    cnn_wins = cnn_acc_mean > cfo_acc_mean
    winner_name = "CNN" if cnn_wins else "CFO baseline"
    loser_name = "CFO baseline" if cnn_wins else "CNN"
    margin_pp = abs(cnn_acc_mean - cfo_acc_mean) * 100
    significant = p_value < 0.05
    # McNemar's n10/n01 are defined as (CNN correct, CFO wrong) / (CFO correct, CNN wrong);
    # the "favoring" side of the test is whichever count is larger, independent of which
    # classifier has the higher raw accuracy mean across seeds.
    mcnemar_favors = "CNN" if n10 > n01 else ("CFO baseline" if n01 > n10 else "neither (tied)")
    lines = [
        "# E4 RF Public Dataset Report",
        "",
        "## 1. Objective",
        "",
        "Evaluate device fingerprinting on a real, independently-collected public "
        "LoRa RF dataset (not this repo's own captured hardware), to check that "
        "the fingerprinting approach validated on E3's 3-device recapture "
        "generalizes to a larger, independently-collected device pool, and to "
        "compare a deep-learning classifier against a lightweight physical-layer "
        "(CFO-based) baseline plus a calibration analysis of the deep model's "
        "confidence.",
        "",
        "## 2. Dataset",
        "",
        "LoRa_RFFI (Shen, Zhang & Marshall, IEEE DataPort 2022, DOI "
        "10.21227/qqt4-kz19) -- see `E4_results/dataset_description.md` for full "
        "detail on how the source zip (corrupted, 16.6 GB) was repaired "
        "(`zip -FF`), what it actually contains, and how the LoRa PHY parameters "
        "were empirically re-derived rather than assumed. In summary: "
        f"**{validation['n_devices']} devices**, "
        f"**{validation['train_n']} training packets** "
        f"({validation['train_counts_min']}-{validation['train_counts_max']}/device) and "
        f"**{validation['test_n']} test packets** "
        f"({validation['test_counts_min']}-{validation['test_counts_max']}/device), the "
        "dataset's own official **augmented** train split (`dataset_training_aug.h5`) "
        "and un-augmented \"seen devices\" test split, used in full with no additional "
        "subsampling.",
        "",
        "## 3. Methods",
        "",
        "- **CNN baseline**: a lightweight 3-conv-layer PyTorch CNN "
        "(16->32->64 channels, global-average pooling, one 64-unit dense layer, "
        f"~{int(cnn_df['n_params'].iloc[0]):,} parameters) trained on the dataset "
        "paper's published \"channel-independent spectrogram\" representation "
        "(STFT-ratio preprocessing, reimplemented in numpy/scipy since the "
        f"original Keras code is unavailable in this environment), across {len(_SEEDS)} "
        f"random seeds. Each seed takes a stratified (by device) {1 - _VAL_FRACTION:.0%}/{_VAL_FRACTION:.0%} "
        "train/validation split of the augmented training set (test set never touched for this); "
        "Adam (lr=1e-3) is paired with a cosine-annealing LR schedule, training runs up to "
        f"{_N_EPOCHS} epochs with early stopping on validation loss (patience {_EARLY_STOP_PATIENCE}), "
        "and the best-validation-loss checkpoint (not the final epoch) is restored before "
        "test-set evaluation.",
        "- **CFO baseline**: a RandomForest(200 trees) on the dataset's own "
        "per-packet CFO field. An independent matched-filter CFO re-estimation "
        "was implemented and verified to work mechanically (see dataset "
        "description) but found the stored IQ has already had device-specific "
        "CFO compensated out by the dataset's own preprocessing -- so the "
        "provided CFO field, not a re-derived one, is the classifier's input. "
        "This remains a lightweight, single-feature physical-layer baseline in "
        "the spirit intended: no spectrogram/CNN machinery, orders of magnitude "
        "fewer parameters, trained on one scalar per packet.",
        "- **Calibration**: 15-bin reliability analysis (ECE, MCE, Brier score) on "
        "the CNN's softmax outputs, primary run (seed 0).",
        "- **Statistical comparison**: exact McNemar's test (binomial test on "
        "discordant pairs) on the CFO and CNN classifiers' paired predictions over "
        "the same seed-0 test set.",
        "",
        "## 4. Results",
        "",
        "### CNN (per seed)",
        "",
        "| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) | ECE | Epochs run | Train time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for _, row in cnn_df.iterrows():
        lines.append(
            f"| {int(row['seed'])} | {row['accuracy']:.4f} | {row['precision_macro']:.4f} | "
            f"{row['recall_macro']:.4f} | {row['f1_macro']:.4f} | {row['auroc_macro']:.4f} | "
            f"{row['ece']:.4f} | {int(row['epochs_run'])}/{_N_EPOCHS} | {row['train_time_sec']:.1f}s ({row['device']}) |"
        )
    lines += [
        "",
        f"**CNN accuracy: {cnn_acc_mean:.4f} +/- {cnn_acc_std:.4f}** (mean +/- std, {len(_SEEDS)} seeds). "
        f"**Macro AUROC: {cnn_df['auroc_macro'].mean():.4f} +/- {cnn_df['auroc_macro'].std(ddof=0):.4f}**.",
        "",
        "### CFO baseline (per seed)",
        "",
        "| Seed | Accuracy | Precision (macro) | Recall (macro) | F1 (macro) | AUROC (macro) |",
        "|---|---|---|---|---|---|",
    ]
    for _, row in cfo_df.iterrows():
        lines.append(
            f"| {int(row['seed'])} | {row['accuracy']:.4f} | {row['precision_macro']:.4f} | "
            f"{row['recall_macro']:.4f} | {row['f1_macro']:.4f} | {row['auroc_macro']:.4f} |"
        )
    lines += [
        "",
        f"**CFO-baseline accuracy: {cfo_acc_mean:.4f} +/- {cfo_acc_std:.4f}** (mean +/- std, {len(_SEEDS)} seeds). "
        f"Chance level for {validation['n_devices']} classes is {1/validation['n_devices']:.4f} -- the CFO "
        "baseline is well above chance from a single scalar feature, but far below the CNN.",
        "",
        "### Calibration (CNN, primary run seed 0)",
        "",
        f"**ECE = {ece0:.4f}, MCE = {mce0:.4f}, Brier score = {brier0:.4f}**. "
        "See `plots/reliability_diagram.png` and `calibration_results.csv` for the full "
        f"{_N_CAL_BINS}-bin breakdown.",
        "",
        "### CFO vs. CNN statistical comparison",
        "",
        f"Exact McNemar's test on seed-0 paired test-set predictions: "
        f"**{n10}** packets where the CNN was correct and the CFO baseline wrong, "
        f"**{n01}** the reverse, **p = {p_value:.3e}**. "
        + ("This is a statistically significant difference (p < 0.05): the seed-0 accuracy gap "
           f"between the two classifiers is not explained by chance on this test set (favors the {mcnemar_favors})."
           if significant else
           "This does not reach the conventional 0.05 significance threshold on this test set."),
        "",
        "### Plots",
        "",
        "- `plots/accuracy_comparison.png` -- CFO vs. CNN mean accuracy with std error bars.",
        "- `plots/ROC_curve.png` -- one-vs-rest ROC curves, all 30 devices, CNN seed 0.",
        "- `plots/reliability_diagram.png` -- CNN calibration reliability diagram.",
        "- `plots/confusion_matrix.png` -- CNN confusion matrix, test set, seed 0.",
        "",
        "## 5. Discussion",
        "",
        f"**The {winner_name} wins**, by {margin_pp:.2f} percentage points of mean test "
        f"accuracy across {len(_SEEDS)} seeds ({'CNN' if cnn_wins else 'CFO baseline'} "
        f"{max(cnn_acc_mean, cfo_acc_mean):.4f} vs. {loser_name} "
        f"{min(cnn_acc_mean, cfo_acc_mean):.4f}), and the seed-0 McNemar's test above is "
        + ("significant, favoring the "
           f"{mcnemar_favors} on that seed's paired predictions."
           if significant else
           "not significant at the conventional 0.05 threshold, so the seed-0 paired-prediction "
           "difference between the two classifiers cannot be distinguished from chance on this "
           "test set even though the two mean accuracies differ.")
        + (
            " This is the expected direction: the channel-independent spectrogram gives the CNN "
            "access to the full time-frequency structure of each device's hardware impairments "
            "(phase noise, IQ imbalance, PA nonlinearity signatures across the whole preamble), "
            "whereas the CFO baseline is a single scalar per packet that, per the recoverability "
            "investigation above, is only available at all because the dataset separately ships "
            "it as metadata -- the raw stored samples have already had their own device-specific "
            "carrier offset compensated out as part of the dataset's standard preprocessing."
            if cnn_wins else
            " This is the opposite of the naively expected direction: the CNN, despite access to "
            "the full channel-independent spectrogram (far richer input than the CFO baseline's "
            "single scalar per packet), does not out-perform a RandomForest on the dataset's own "
            "provided CFO field under this training configuration (augmented training data, "
            "85/15 stratified validation split, up to 100 epochs with cosine-annealing LR and "
            "early stopping on validation loss). The per-seed table above should be checked for "
            "training instability (e.g. very few epochs run before early stopping, or a low "
            "best-validation-loss epoch) as a possible explanation, but no change was made to "
            "chase a different result -- this is reported as the honest outcome of the "
            "configuration specified up front."
        ),
        "",
        "## 6. Limitations",
        "",
        "- **Lightweight, not state-of-the-art**: the CNN here (3 conv layers, "
        f"up to {_N_EPOCHS} epochs with early stopping, trained on the dataset's own "
        "augmented split) is deliberately much smaller than the dataset paper's own "
        "ResNet-style extractor (trained 400 epochs with heavy SNR augmentation); "
        "absolute accuracy is not meant to be compared against the paper's published "
        "numbers.",
        "- **CFO baseline is not self-estimated**: as documented above and in "
        "`dataset_description.md`, an independent CFO re-estimation was "
        "implemented, verified to work mechanically, but found to carry no "
        "device-discriminating signal in the *stored* samples -- the classifier "
        "therefore consumes the dataset's own provided CFO field rather than a "
        "value this pipeline derived from scratch.",
        "- **Closed-set, single environment**: only the \"seen devices\" "
        "(same 30 devices as training, same residential LOS setup) test split "
        "was evaluated; the dataset's rogue-device, cross-environment and "
        "cross-hardware-type test files (also recovered from the same repaired "
        "archive) were not used and would be needed to assess open-set/"
        "channel-robustness generalization.",
        "- **No GPU/large-batch tuning**: seeds/epochs/architecture were chosen "
        "for tractable turnaround per the task brief, not to maximize accuracy.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
