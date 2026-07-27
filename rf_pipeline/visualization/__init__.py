"""Publication-quality figures: IQ waveform, spectrograms, confusion matrix, ROC/PR, training curves, embeddings."""

from rf_pipeline.visualization.plots import (
    plot_confusion_matrix,
    plot_embedding,
    plot_iq_waveform,
    plot_log_spectrogram,
    plot_precision_recall_curves,
    plot_roc_curves,
    plot_spectrogram,
    plot_training_curves,
    save_figure,
)

__all__ = [
    "plot_confusion_matrix",
    "plot_embedding",
    "plot_iq_waveform",
    "plot_log_spectrogram",
    "plot_precision_recall_curves",
    "plot_roc_curves",
    "plot_spectrogram",
    "plot_training_curves",
    "save_figure",
]
