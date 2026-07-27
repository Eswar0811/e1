# Experiment 4 -- Statistical Significance Tests

Cross-mode comparison (FULL vs. NORMAL vs. LIGHT) at alpha=0.05.
Per field: Shapiro-Wilk tests each mode's distribution for normality, Levene's test checks homogeneity of variance across modes; one-way ANOVA is used only when both hold, otherwise the non-parametric Kruskal-Wallis test.

## Latency_ms

| Mode | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| FULL | 900 | 5.52e-46 | no |
| NORMAL | 900 | 6.895e-47 | no |
| LIGHT | 900 | 7.01e-43 | no |

- Levene's test: p=0.01002 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 1756.36, p-value: 0 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.6505 (large)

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
