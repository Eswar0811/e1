# rf_pipeline/visualization

Phase F9. Every `plot_*` function writes to every format in `plots.yaml`'s
`formats` list at `>= 300` DPI (validated by `PlotsConfig`), never calls
`plt.show()`, and returns the list of files written. `palette.py` is a
self-contained copy of `puf_simulation/visualization/palette.py`'s
colorblind-safe chart chrome.

| Function | Figure |
|---|---|
| `plot_iq_waveform` | I/Q vs. time |
| `plot_spectrogram` / `plot_log_spectrogram` | STFT magnitude / log-magnitude image |
| `plot_confusion_matrix` | Annotated heatmap |
| `plot_roc_curves` / `plot_precision_recall_curves` | One-vs-rest, per label |
| `plot_training_curves` | Train/val loss + accuracy vs. epoch |
| `plot_embedding` | 2-D t-SNE of feature vectors, colored by device label |

## Example

```python
from rf_pipeline.visualization import plot_confusion_matrix, plot_training_curves

plot_confusion_matrix(metrics.confusion_matrix, metrics.labels, Path("rf_pipeline/data/plots/confusion"), cfg.plots)
plot_training_curves(history, Path("rf_pipeline/data/plots/training_curves"), cfg.plots)
```

`plot_embedding(method="umap")` raises `NotImplementedError` — `umap-learn`
isn't a project dependency; only `t-SNE` (scikit-learn) is wired up.
