# Does packet capture change the 1 ms effect: outcome

Judged by the rules in `../PLAN.md`.

Complete blocks: 12 of 12. Pairs dropped: 0 captured, 0 uncaptured.

1. **Does capture change the effect?** no difference as large as 0.5. Change with capture minus change without: +0.09 points (-0.07 to +0.25). Predicted about 0.
2. **Without capture** the stale rate fell: -0.66 points (-0.73 to -0.60). Predicted -0.51.
3. **With capture** it fell: -0.58 points (-0.70 to -0.46). Predicted -0.51.
4. **Did the primary rejoin?** yes: 40.2% of 6700 writes that can tell (captured runs).
5. **Captured minus uncaptured at 100 ms:** +0.05 points (-0.04 to +0.14).

The difference in 1 by other measures: lower bound +0.05 points (-0.12 to +0.22), upper bound +0.12 points (-0.04 to +0.29), counted rate +0.03 points (-0.14 to +0.20).

| block | with | without | difference |
|---|---|---|---|
| 1.0 | -0.19 | -0.84 | +0.65 |
| 2.0 | -0.68 | -0.75 | +0.07 |
| 3.0 | -0.76 | -0.57 | -0.19 |
| 4.0 | -0.54 | -0.81 | +0.27 |
| 5.0 | -0.75 | -0.65 | -0.11 |
| 6.0 | -0.28 | -0.61 | +0.33 |
| 7.0 | -0.80 | -0.49 | -0.31 |
| 8.0 | -0.63 | -0.61 | -0.02 |
| 9.0 | -0.45 | -0.62 | +0.18 |
| 10.0 | -0.58 | -0.69 | +0.11 |
| 11.0 | -0.58 | -0.67 | +0.08 |
| 12.0 | -0.67 | -0.66 | -0.00 |

| block | pair | captured | interval_ms | stale_time | time_lo | time_hi | counted | slots_early | never_fresh | flushes_per_s | run_id | counts | d2 | d3 | C |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1 | True | 100 | 9.35 | 8.96 | 9.75 | 9.20 | 97.8% | 1 | 9 | 20261229T084855Z__jci100-w1__rs-secondary-majority__r1 | True | 7.62 | 9.81 | 9.86 |
| 1 | 1 | True | 1 | 9.16 | 8.76 | 9.57 | 9.00 | 97.6% | 0 | 902 | 20261229T085116Z__jci1-w1__rs-secondary-majority__r1 | True | 8.01 | 10.13 | 9.64 |
| 1 | 2 | False | 100 | 9.22 | 8.85 | 9.58 | 9.08 | 98.4% | 0 | 9 | 20261229T085337Z__jci100-w1__rs-secondary-majority__r2 | True | nan | nan | nan |
| 1 | 2 | False | 1 | 8.37 | 7.99 | 8.76 | 8.21 | 97.8% | 0 | 920 | 20261229T085559Z__jci1-w1__rs-secondary-majority__r2 | True | nan | nan | nan |
| 2 | 3 | False | 1 | 8.65 | 8.29 | 9.01 | 8.52 | 98.1% | 0 | 912 | 20261229T085821Z__jci1-w1__rs-secondary-majority__r3 | True | nan | nan | nan |
| 2 | 3 | False | 100 | 9.40 | 9.00 | 9.79 | 9.24 | 98.4% | 0 | 9 | 20261229T090042Z__jci100-w1__rs-secondary-majority__r3 | True | nan | nan | nan |
| 2 | 4 | True | 1 | 8.70 | 8.35 | 9.06 | 8.56 | 97.8% | 0 | 914 | 20261229T090304Z__jci1-w1__rs-secondary-majority__r4 | True | 7.90 | 9.97 | 9.19 |
| 2 | 4 | True | 100 | 9.38 | 8.97 | 9.80 | 9.19 | 98.4% | 0 | 9 | 20261229T090524Z__jci100-w1__rs-secondary-majority__r4 | True | 7.42 | 9.78 | 9.82 |
| 3 | 5 | False | 100 | 9.26 | 8.91 | 9.61 | 9.14 | 98.8% | 0 | 9 | 20261229T090745Z__jci100-w1__rs-secondary-majority__r5 | True | nan | nan | nan |
| 3 | 5 | False | 1 | 8.69 | 8.34 | 9.03 | 8.55 | 98.3% | 0 | 917 | 20261229T091007Z__jci1-w1__rs-secondary-majority__r5 | True | nan | nan | nan |
| 3 | 6 | True | 100 | 9.39 | 9.02 | 9.76 | 9.24 | 98.8% | 0 | 9 | 20261229T091228Z__jci100-w1__rs-secondary-majority__r6 | True | 7.42 | 9.80 | 9.83 |
| 3 | 6 | True | 1 | 8.63 | 8.24 | 9.01 | 8.46 | 98.3% | 0 | 912 | 20261229T091449Z__jci1-w1__rs-secondary-majority__r6 | True | 7.66 | 9.73 | 9.07 |
| 4 | 7 | True | 1 | 8.63 | 8.23 | 9.03 | 8.45 | 98.3% | 0 | 920 | 20261229T091710Z__jci1-w1__rs-secondary-majority__r7 | True | 7.84 | 10.04 | 9.07 |
| 4 | 7 | True | 100 | 9.18 | 8.81 | 9.54 | 9.03 | 98.3% | 0 | 9 | 20261229T091930Z__jci100-w1__rs-secondary-majority__r7 | True | 7.43 | 9.60 | 9.66 |
| 4 | 8 | False | 1 | 8.47 | 8.13 | 8.81 | 8.35 | 98.4% | 0 | 913 | 20261229T092152Z__jci1-w1__rs-secondary-majority__r8 | True | nan | nan | nan |
| 4 | 8 | False | 100 | 9.28 | 8.92 | 9.64 | 9.15 | 97.9% | 2 | 9 | 20261229T092413Z__jci100-w1__rs-secondary-majority__r8 | True | nan | nan | nan |
| 5 | 9 | True | 1 | 8.63 | 8.24 | 9.03 | 8.46 | 97.8% | 0 | 917 | 20261229T092635Z__jci1-w1__rs-secondary-majority__r9 | True | 7.82 | 9.99 | 9.10 |
| 5 | 9 | True | 100 | 9.39 | 9.05 | 9.72 | 9.30 | 98.4% | 0 | 9 | 20261229T092855Z__jci100-w1__rs-secondary-majority__r9 | True | 7.50 | 9.85 | 9.91 |
| 5 | 10 | False | 1 | 8.64 | 8.28 | 9.00 | 8.50 | 97.7% | 1 | 912 | 20261229T093116Z__jci1-w1__rs-secondary-majority__r10 | True | nan | nan | nan |
| 5 | 10 | False | 100 | 9.29 | 8.95 | 9.62 | 9.18 | 98.3% | 0 | 9 | 20261229T093337Z__jci100-w1__rs-secondary-majority__r10 | True | nan | nan | nan |
| 6 | 11 | False | 100 | 9.23 | 8.82 | 9.64 | 9.04 | 98.2% | 0 | 9 | 20261229T093600Z__jci100-w1__rs-secondary-majority__r11 | True | nan | nan | nan |
| 6 | 11 | False | 1 | 8.62 | 8.25 | 8.98 | 8.57 | 97.4% | 1 | 910 | 20261229T093822Z__jci1-w1__rs-secondary-majority__r11 | True | nan | nan | nan |
| 6 | 12 | True | 100 | 9.22 | 8.88 | 9.56 | 9.10 | 98.3% | 0 | 9 | 20261229T094043Z__jci100-w1__rs-secondary-majority__r12 | True | 7.58 | 9.67 | 9.72 |
| 6 | 12 | True | 1 | 8.94 | 8.45 | 9.42 | 8.66 | 95.9% | 0 | 902 | 20261229T094303Z__jci1-w1__rs-secondary-majority__r12 | True | 8.11 | 10.14 | 9.49 |
| 7 | 13 | False | 1 | 8.77 | 8.43 | 9.12 | 8.65 | 97.9% | 0 | 913 | 20261229T094524Z__jci1-w1__rs-secondary-majority__r13 | True | nan | nan | nan |
| 7 | 13 | False | 100 | 9.26 | 8.87 | 9.65 | 9.10 | 98.3% | 0 | 9 | 20261229T094746Z__jci100-w1__rs-secondary-majority__r13 | True | nan | nan | nan |
| 7 | 14 | True | 1 | 8.71 | 8.31 | 9.10 | 8.54 | 98.0% | 0 | 912 | 20261229T095006Z__jci1-w1__rs-secondary-majority__r14 | True | 7.76 | 9.84 | 9.16 |
| 7 | 14 | True | 100 | 9.51 | 9.17 | 9.85 | 9.40 | 98.5% | 0 | 9 | 20261229T095227Z__jci100-w1__rs-secondary-majority__r14 | True | 7.72 | 9.97 | 10.01 |
| 8 | 15 | True | 100 | 9.17 | 8.82 | 9.52 | 9.03 | 98.1% | 0 | 9 | 20261229T095447Z__jci100-w1__rs-secondary-majority__r15 | True | 7.48 | 9.62 | 9.67 |
| 8 | 15 | True | 1 | 8.54 | 8.16 | 8.91 | 8.38 | 97.6% | 0 | 916 | 20261229T095707Z__jci1-w1__rs-secondary-majority__r15 | True | 7.67 | 9.83 | 9.00 |
| 8 | 16 | False | 100 | 9.42 | 9.07 | 9.77 | 9.30 | 98.1% | 1 | 9 | 20261229T095928Z__jci100-w1__rs-secondary-majority__r16 | True | nan | nan | nan |
| 8 | 16 | False | 1 | 8.81 | 8.46 | 9.16 | 8.69 | 97.6% | 0 | 905 | 20261229T100150Z__jci1-w1__rs-secondary-majority__r16 | True | nan | nan | nan |
| 9 | 17 | True | 100 | 9.44 | 9.07 | 9.80 | 9.29 | 98.4% | 0 | 9 | 20261229T100411Z__jci100-w1__rs-secondary-majority__r17 | True | 7.60 | 9.87 | 9.92 |
| 9 | 17 | True | 1 | 8.99 | 8.61 | 9.37 | 8.84 | 98.0% | 0 | 905 | 20261229T100631Z__jci1-w1__rs-secondary-majority__r17 | True | 8.09 | 10.03 | 9.46 |
| 9 | 18 | False | 100 | 9.44 | 9.07 | 9.82 | 9.30 | 98.4% | 0 | 9 | 20261229T100854Z__jci100-w1__rs-secondary-majority__r18 | True | nan | nan | nan |
| 9 | 18 | False | 1 | 8.82 | 8.44 | 9.20 | 8.68 | 97.8% | 0 | 904 | 20261229T101115Z__jci1-w1__rs-secondary-majority__r18 | True | nan | nan | nan |
| 10 | 19 | False | 1 | 8.50 | 8.16 | 8.84 | 8.38 | 98.2% | 1 | 910 | 20261229T101337Z__jci1-w1__rs-secondary-majority__r19 | True | nan | nan | nan |
| 10 | 19 | False | 100 | 9.19 | 8.84 | 9.54 | 9.05 | 98.0% | 1 | 9 | 20261229T101559Z__jci100-w1__rs-secondary-majority__r19 | True | nan | nan | nan |
| 10 | 20 | True | 1 | 8.81 | 8.43 | 9.18 | 8.65 | 97.7% | 0 | 919 | 20261229T101820Z__jci1-w1__rs-secondary-majority__r20 | True | 8.13 | 10.14 | 9.28 |
| 10 | 20 | True | 100 | 9.39 | 9.03 | 9.74 | 9.26 | 98.3% | 0 | 9 | 20261229T102040Z__jci100-w1__rs-secondary-majority__r20 | True | 7.51 | 9.83 | 9.88 |
| 11 | 21 | False | 100 | 9.30 | 8.93 | 9.67 | 9.17 | 98.3% | 1 | 9 | 20261229T102302Z__jci100-w1__rs-secondary-majority__r21 | True | nan | nan | nan |
| 11 | 21 | False | 1 | 8.63 | 8.26 | 9.01 | 8.48 | 98.1% | 0 | 913 | 20261229T102523Z__jci1-w1__rs-secondary-majority__r21 | True | nan | nan | nan |
| 11 | 22 | True | 100 | 9.29 | 8.91 | 9.67 | 9.13 | 97.8% | 0 | 9 | 20261229T102744Z__jci100-w1__rs-secondary-majority__r22 | True | 7.54 | 9.75 | 9.80 |
| 11 | 22 | True | 1 | 8.71 | 8.34 | 9.07 | 8.56 | 97.9% | 0 | 914 | 20261229T103005Z__jci1-w1__rs-secondary-majority__r22 | True | 7.82 | 9.94 | 9.19 |
| 12 | 23 | True | 1 | 8.74 | 8.29 | 9.18 | 8.49 | 97.5% | 0 | 915 | 20261229T103225Z__jci1-w1__rs-secondary-majority__r23 | True | 7.73 | 9.96 | 9.15 |
| 12 | 23 | True | 100 | 9.40 | 9.05 | 9.75 | 9.42 | 98.7% | 2 | 9 | 20261229T103446Z__jci100-w1__rs-secondary-majority__r23 | True | 7.78 | 10.06 | 10.12 |
| 12 | 24 | False | 1 | 8.56 | 8.15 | 8.97 | 8.36 | 98.4% | 1 | 922 | 20261229T103707Z__jci1-w1__rs-secondary-majority__r24 | True | nan | nan | nan |
| 12 | 24 | False | 100 | 9.23 | 8.87 | 9.58 | 9.08 | 98.4% | 0 | 9 | 20261229T103929Z__jci100-w1__rs-secondary-majority__r24 | True | nan | nan | nan |
