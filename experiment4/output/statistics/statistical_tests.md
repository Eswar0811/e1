# Experiment 4 -- Statistical Significance Tests

Cross-mode comparison (FULL vs. NORMAL vs. LIGHT) at alpha=0.05.
Per field: Shapiro-Wilk tests each mode's distribution for normality, Levene's test checks homogeneity of variance across modes; one-way ANOVA is used only when both hold, otherwise the non-parametric Kruskal-Wallis test.

## Latency_ms

| Mode | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| FULL | 900 | 2.399e-19 | no |
| NORMAL | 900 | 7.831e-16 | no |
| LIGHT | 900 | 3.258e-22 | no |

- Levene's test: p=0.0003355 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 1825.5, p-value: 0 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.6761 (large)

## Energy_uJ

| Mode | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| FULL | 900 | 0.09406 | yes |
| NORMAL | 900 | 0.09487 | yes |
| LIGHT | 900 | 0.09516 | yes |

- Levene's test: p=0 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 2399.11, p-value: 0 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.8888 (large)
