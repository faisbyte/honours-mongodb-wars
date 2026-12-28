# Captured pairs: outcome

Judged by the rules in `../PLAN.md`.

Pairs run: 6. Pairs that count: 6.

1. **Did the stale rate rise?** no, it fell. By time 8.65% at 1 ms, 9.16% at 100 ms, change -0.51 points (-0.76 to -0.26).
2. **Was the size right?** no. Predicted +0.77; the original model -0.70.
3. **Did the primary rejoin?** yes: 40.3% of 3289 writes that can tell.
4. **Were the secondaries later?** not shown. d2 +0.36 ms (-0.07 to +0.79), d3 +0.26 ms (-0.10 to +0.63), 97.5% intervals.
5. **Do harness and packets agree?** yes. Commit time -0.52 ms (-0.79 to -0.26), 0.01 from the change in 1.

Other forms of 1: lower bound -0.52 points (-0.79 to -0.25), upper bound -0.50 points (-0.73 to -0.26), original counted rate -0.52 points (-0.80 to -0.25).

| pair | interval_ms | stale_time | time_lo | time_hi | counted | slots_early | never_fresh | flushes_per_s | run_id | d2 | d3 | C | counts |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 100 | 9.14 | 8.80 | 9.49 | 9.03 | 98.0% | 0 | 9 | 20261228T134602Z__jci100-w1__rs-secondary-majority__r1 | 7.43 | 9.61 | 9.67 | True |
| 1 | 1 | 8.74 | 8.36 | 9.13 | 8.58 | 97.9% | 1 | 912 | 20261228T134822Z__jci1-w1__rs-secondary-majority__r1 | 7.75 | 9.96 | 9.19 | True |
| 2 | 1 | 8.68 | 8.33 | 9.03 | 8.56 | 98.1% | 0 | 915 | 20261228T135042Z__jci1-w1__rs-secondary-majority__r2 | 7.90 | 9.86 | 9.17 | True |
| 2 | 100 | 9.13 | 8.78 | 9.48 | 9.00 | 98.6% | 0 | 9 | 20261228T135303Z__jci100-w1__rs-secondary-majority__r2 | 7.46 | 9.58 | 9.62 | True |
| 3 | 100 | 9.10 | 8.73 | 9.47 | 8.94 | 98.8% | 1 | 9 | 20261228T135524Z__jci100-w1__rs-secondary-majority__r3 | 7.30 | 9.50 | 9.55 | True |
| 3 | 1 | 8.50 | 8.14 | 8.86 | 8.37 | 98.1% | 0 | 913 | 20261228T135744Z__jci1-w1__rs-secondary-majority__r3 | 7.49 | 9.67 | 8.97 | True |
| 4 | 1 | 8.43 | 8.07 | 8.79 | 8.29 | 97.5% | 0 | 921 | 20261228T140005Z__jci1-w1__rs-secondary-majority__r4 | 7.78 | 9.86 | 8.94 | True |
| 4 | 100 | 9.24 | 8.90 | 9.58 | 9.14 | 98.3% | 0 | 9 | 20261228T140225Z__jci100-w1__rs-secondary-majority__r4 | 7.50 | 9.69 | 9.73 | True |
| 5 | 100 | 9.16 | 8.79 | 9.53 | 9.01 | 98.3% | 1 | 9 | 20261228T140445Z__jci100-w1__rs-secondary-majority__r5 | 7.45 | 9.57 | 9.63 | True |
| 5 | 1 | 9.03 | 8.69 | 9.37 | 8.91 | 97.9% | 0 | 911 | 20261228T140707Z__jci1-w1__rs-secondary-majority__r5 | 8.42 | 10.31 | 9.54 | True |
| 6 | 1 | 8.51 | 8.12 | 8.89 | 8.35 | 97.8% | 0 | 911 | 20261228T140928Z__jci1-w1__rs-secondary-majority__r6 | 7.51 | 9.53 | 8.97 | True |
| 6 | 100 | 9.19 | 8.85 | 9.52 | 9.08 | 98.3% | 0 | 9 | 20261228T141149Z__jci100-w1__rs-secondary-majority__r6 | 7.54 | 9.65 | 9.70 | True |
