# rf_pipeline/training

Phase F6. `Trainer` owns the model/optimizer/scheduler and runs the epoch
loop; every choice (optimizer, LR schedule, early stopping patience, device,
checkpoint cadence) comes from `training.yaml`.

## Example

```python
from pathlib import Path
from torch.utils.data import DataLoader
from rf_pipeline.models import create_model
from rf_pipeline.training import Trainer, set_seed

set_seed(cfg.training.seed)
model = create_model(cfg.model)
trainer = Trainer(model, cfg.training, checkpoint_dir=Path("rf_pipeline/data/models/run-001"))

train_loader = DataLoader(train_ds, batch_size=cfg.training.batch_size, shuffle=True)
val_loader = DataLoader(val_ds, batch_size=cfg.training.batch_size)
history = trainer.fit(train_loader, val_loader)

print(history.best_epoch, history.best_val_loss, history.stopped_early)
```

`trainer.save_checkpoint()`/`trainer.load_checkpoint()` persist/restore
model, optimizer, and scheduler state plus the current epoch and best
val-loss bookkeeping — `load_checkpoint()` then `fit()` resumes training
from `checkpoint["epoch"] + 1`. `checkpoint_dir/best.pt` always holds the
lowest-val-loss checkpoint; `last.pt` is overwritten every
`checkpoint_every_epochs` epochs.
