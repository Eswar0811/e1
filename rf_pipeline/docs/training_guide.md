# Training Guide

## Choosing a feature representation

`features.yaml`'s `kind` selects what `RFFingerprintDataset` feeds the
model — see `rf_pipeline/features/README.md` for the full shape table.
`log_spectrogram` (the default) is the standard RF-fingerprinting choice:
it's what most published CNN architectures for this task assume, and its
dB scale compresses the dynamic range between the burst and the noise floor
better than raw magnitude.

```yaml
# features.yaml
kind: log_spectrogram
fixed_length_samples: 4096   # every recording is padded/cropped to this before feature extraction
```

`fixed_length_samples` should comfortably cover your longest burst
(including synchronization padding) — anything shorter gets zero-padded,
anything longer gets center-cropped.

## Choosing an architecture

```yaml
# model.yaml
architecture: lightweight_cnn   # baseline_cnn | lightweight_cnn | resnet18
num_classes: 8                  # rfpipe train overrides this from the actual label count
```

- `lightweight_cnn` — depthwise-separable, few parameters, fastest to
  iterate with (use this first).
- `baseline_cnn` — plain stride-2 conv stack, more capacity.
- `resnet18` — `torchvision`'s ResNet18 with an adapted stem;
  `pretrained_backbone: true` transfer-learns from ImageNet weights for
  every layer except the stem (whose channel count differs from RGB).

`rfpipe train` sets `input_channels`/`num_classes` automatically from the
feature extractor's `output_shape` and the dataset's label count — you
don't need to compute those by hand.

## The training loop

```yaml
# training.yaml
epochs: 30
batch_size: 32
optimizer: adamw          # adam | adamw | sgd
lr_scheduler:
  name: plateau            # none | step | cosine | plateau
  patience: 4
  gamma: 0.5
early_stopping:
  enabled: true
  patience: 8
  min_delta: 0.0001
device: auto               # auto | cpu | cuda
```

`Trainer.fit()` (`rf_pipeline/training/trainer.py`) runs the epoch loop,
saves `best.pt` (lowest val loss so far) after every improving epoch and
`last.pt` every `checkpoint_every_epochs` epochs, and stops early once
`early_stopping.patience` epochs pass without a `min_delta` improvement in
val loss.

## Resuming

```python
from rf_pipeline.training import Trainer

trainer = Trainer(model, cfg.training, checkpoint_dir=run_dir)
trainer.load_checkpoint(run_dir / "last.pt")   # restores model/optimizer/scheduler state + epoch
history = trainer.fit(train_loader, val_loader)  # continues from checkpoint["epoch"] + 1
```

The CLI doesn't expose a `--resume` flag directly (each `rfpipe train`
invocation is a fresh run); use the `Trainer` API directly in a script if
you need to resume a specific run — `checkpoint["epoch"]` is the last
*completed* epoch, so `start_epoch` is set to `epoch + 1`.

## Reproducibility

`rf_pipeline.training.seed.set_seed()` pins `random`/`numpy`/`torch`
together. `rfpipe train` calls it with `training.yaml`'s `seed` before
building the model/loaders — a fixed seed + a fixed processed dataset
(itself seeded — see `docs/dataset_guide.md`) reproduces the same run.
`num_workers: 0` (the default) is required for exact reproducibility;
`DataLoader` with `num_workers > 0` interleaves worker output
nondeterministically.

## Diagnosing a run

`rfpipe report <run_id>` renders `training_curves.png` (train/val loss +
accuracy vs. epoch) alongside the confusion matrix and ROC/PR curves —
usually the fastest way to tell overfitting (train/val loss diverging) from
underfitting (both plateau high) from a bad feature/architecture match
(loss barely moves at all).
