**SIMULATED DATA.** Detection results against the injected ground truth.

| Method | Dispense drift: working days to detect | Hot zone: working days to detect | Sample swaps caught | Upload errors caught | False alarms per week (fault-free twin) |
|---|---|---|---|---|---|
| Naive (raw values): Shewhart, 3 sigma | missed | missed | 0 of 3 | 0 of 8 | 5.0 |
| Naive (raw values): Shewhart + Western Electric rules | missed | 9 | 0 of 3 | 0 of 8 | 23.1 |
| Naive (raw values): EWMA | missed | missed | 0 of 3 | 0 of 8 | 9.5 |
| Naive (raw values): CUSUM | missed | missed | 0 of 3 | 0 of 8 | 10.3 |
| Normalized (recipe residuals): Shewhart, 3 sigma | 9 | 4 | 3 of 3 | 5 of 8 | 1.1 |
| Normalized (recipe residuals): Shewhart + Western Electric rules | 1 | 2 | 3 of 3 | 5 of 8 | 4.5 |
| Normalized (recipe residuals): EWMA | 5 | 2 | 3 of 3 | 5 of 8 | 1.9 |
| Normalized (recipe residuals): CUSUM | 5 | 2 | 3 of 3 | 5 of 8 | 1.9 |
| Reconciliation, station log vs lab database (SQL) | n/a | n/a | n/a | 8 of 8 | 0.0 |
| Swap check, cross-step consistency | n/a | n/a | 3 of 3 | n/a | 0.0 |
