# Experiment 2 -- Statistical Significance Tests

Cross-primitive comparison (idle vs. PUF vs. ASCON vs. ECDH) at alpha=0.05. Per field: Shapiro-Wilk tests each primitive's distribution for normality, Levene's test checks homogeneity of variance across primitives; one-way ANOVA is used only when both hold, otherwise the non-parametric Kruskal-Wallis H-test.

## Latency

| Primitive | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| idle | 2600 | 2.456e-11 | no |
| puf | 2476 | 2.311e-58 | no |
| ascon | 2950 | 2.923e-52 | no |
| ecdh | 480 | 4.049e-22 | no |

- Levene's test (homogeneity of variance): p=0 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 7749.02, p-value: 0 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.9111 (large)

## Voltage

| Primitive | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| idle | 2600 | 1.224e-42 | no |
| puf | 2476 | 1.831e-53 | no |
| ascon | 2950 | 2.456e-65 | no |
| ecdh | 480 | 9.536e-42 | no |

- Levene's test (homogeneity of variance): p=7.846e-46 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 1146.63, p-value: 2.78762e-248 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.1345 (medium)

## Current

| Primitive | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| idle | 2600 | 7.999e-47 | no |
| puf | 2476 | 3.778e-50 | no |
| ascon | 2950 | 8.377e-43 | no |
| ecdh | 480 | 5.69e-43 | no |

- Levene's test (homogeneity of variance): p=1.436e-26 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 68.2292, p-value: 1.02181e-14 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.007672 (negligible)

## Power

| Primitive | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| idle | 2600 | 2.185e-47 | no |
| puf | 2476 | 2.977e-53 | no |
| ascon | 2950 | 8.868e-49 | no |
| ecdh | 480 | 3.11e-43 | no |

- Levene's test (homogeneity of variance): p=9.037e-10 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 67.3965, p-value: 1.54032e-14 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.007574 (negligible)

## Energy

| Primitive | n | Shapiro-Wilk p | Normal? |
|---|---|---|---|
| idle | 2600 | 2.209e-47 | no |
| puf | 2476 | 3.154e-53 | no |
| ascon | 2950 | 9.022e-49 | no |
| ecdh | 480 | 3.109e-43 | no |

- Levene's test (homogeneity of variance): p=7.08e-13 (unequal variances)
- Method used: **kruskal-wallis**
- Statistic: 5907.53, p-value: 0 (significant at alpha=0.05)
- Effect size (epsilon_squared): 0.6945 (large)
