**SIMULATED DATA.** Robustness checks for the detection results.

## Across 20 seeds

Each seed is a fresh simulated data set with the same lab and fault settings. Delays are counted over the seeds where the fault was caught.

| Method | Drift caught | Drift: working days, median (range) | Hot zone caught | Hot zone: working days, median (range) | Swaps caught | Upload errors caught | False alarms per week, median (range) |
|---|---|---|---|---|---|---|---|
| Naive (raw values): Shewhart, 3 sigma | 2 of 20 | 4 (3 to 5) | 5 of 20 | 3 (1 to 6) | 6 of 60 | 0 of 160 | 10.3 (0.3 to 21.9) |
| Naive (raw values): Shewhart + Western Electric rules | 5 of 20 | 5 (3 to 12) | 11 of 20 | 5 (1 to 12) | 12 of 60 | 0 of 160 | 23.8 (12.7 to 34.7) |
| Naive (raw values): EWMA | 6 of 20 | 8 (4 to 14) | 9 of 20 | 7 (2 to 12) | 5 of 60 | 2 of 160 | 9.1 (4.7 to 18.5) |
| Naive (raw values): CUSUM | 8 of 20 | 12 (5 to 14) | 9 of 20 | 7 (1 to 12) | 5 of 60 | 0 of 160 | 8.6 (5.3 to 18.1) |
| Normalized (recipe residuals): Shewhart, 3 sigma | 20 of 20 | 4 (1 to 10) | 13 of 20 | 5 (1 to 12) | 60 of 60 | 89 of 160 | 1.3 (0.5 to 2.7) |
| Normalized (recipe residuals): Shewhart + Western Electric rules | 20 of 20 | 1 (0 to 5) | 20 of 20 | 2 (1 to 6) | 60 of 60 | 86 of 160 | 4.8 (3.4 to 7.4) |
| Normalized (recipe residuals): EWMA | 20 of 20 | 3 (1 to 5) | 20 of 20 | 3 (1 to 9) | 59 of 60 | 82 of 160 | 1.9 (1.0 to 4.8) |
| Normalized (recipe residuals): CUSUM | 20 of 20 | 3 (1 to 5) | 20 of 20 | 3 (1 to 7) | 59 of 60 | 81 of 160 | 1.8 (1.0 to 4.0) |
| Reconciliation, station log vs lab database (SQL) | n/a | n/a | n/a | n/a | n/a | 160 of 160 | 0.0 (0.0 to 0.0) |
| Swap check, cross-step consistency | n/a | n/a | n/a | n/a | 55 of 60 | n/a | 0.0 (0.0 to 0.0) |

## Swap detection rate over every possible swap

Every pair of different-recipe runs that shared a firing, swapped one at a time on the fault-free twins of the same 20 seeds: 19746 swaps. Caught overall: 98% (per seed 95% to 100%). Swaps where the check flagged some other pair instead: 4.

| Expected D50, larger / smaller | Expected recovered mass within 3% | Expected recovered mass differs by 3% or more |
|---|---|---|
| under 1.1x | 25% of 119 | 99% of 1316 |
| 1.1x to 1.25x | 75% of 114 | 98% of 1700 |
| 1.25x to 1.5x | 100% of 180 | 99% of 2384 |
| 1.5x to 2x | 99% of 366 | 99% of 3383 |
| 2x or more | 99% of 808 | 99% of 9376 |
| all pairs | 92% of 1587 | 99% of 18159 |
