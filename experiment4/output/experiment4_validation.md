# Experiment 4 -- Validation Report

## Overall: PASS

| Check | Result | Detail |
|---|---|---|
| protocol reuse | PASS | fresh packet -> AUTH_SUCCESS, identical resend -> AUTH_REPLAY |
| experiment 2 integration | PASS | real capture rows per primitive: {'idle': 2600, 'puf': 2476, 'ascon': 2950, 'ecdh': 361} |
| adaptive authentication | PASS | modes seen: ['FULL', 'LIGHT', 'NORMAL'], transition types: 4 |
| replay evaluation | PASS | Detection Rate (%) = 100.0 |
| forgery evaluation | PASS | Detection Rate (%) = 92.29166666666669 |
| tampering evaluation | PASS | Detection Rate (%) = 93.02325581395348 |
| report completeness | PASS | all required sections present |
| figure completeness | PASS | 56/56 figure files present |
| table completeness | PASS | 10/10 table files present |
