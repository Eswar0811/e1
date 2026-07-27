# Experiment 3 -- RF Fingerprint CNN Report

Checkpoint: `experiment3/results_exp3/checkpoints/best_model.pt`
Test samples: 96

## Overall Metrics

- Accuracy: 0.9062
- Precision (macro): 0.9043
- Recall (macro): 0.8997
- F1 (macro): 0.8999

## Per-class Accuracy

| Class | Accuracy | Precision | Recall | F1 | ROC AUC |
|---|---|---|---|---|---|
| node1 | 1.0000 | 0.9000 | 1.0000 | 0.9474 | 0.9935 |
| node2 | 0.8462 | 0.8462 | 0.8462 | 0.8462 | 0.9758 |
| node3 | 0.8529 | 0.9667 | 0.8529 | 0.9062 | 0.9839 |

## Plots

![training curves](training_curves.png)
![confusion matrix](confusion_matrix_test.png)
![roc curves](roc_curves_test.png)
![t-SNE embeddings](tsne_embeddings.png)
