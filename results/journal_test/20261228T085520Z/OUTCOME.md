# Journal test: outcome

Judged by the rules in `../PREDICTION.md`.

- **Stale rate:** 6.82% at 1 ms, 6.27% at 100 ms. Change +0.55 points, 95% interval +0.21 to +0.89, from 6 pairs. Predicted -0.73.
- **Did it fall?** Not shown.
- **Was the size right?** No: the interval excludes the predicted change.
- **Commit ahead of the slowest secondary at 100 ms:** 0.5% of 381 writes that can tell, expected about 0.7%.
- **Commit ahead of the slowest secondary at 1 ms:** 46.4% of 274 writes that can tell, expected about 64.7%. Primary rejoined: yes.

| pair | interval_ms | stale_rate | late | ack_p50_ms | flushes_per_s | counts | run_id |
|---|---|---|---|---|---|---|---|
| 1 | 100 | 5.93% | 13% | 0.53 | 9 | True | 20261228T090023Z__jci100-w1__rs-secondary-majority__r1 |
| 1 | 1 | 6.56% | 18% | 0.54 | 938 | True | 20261228T090234Z__jci1-w1__rs-secondary-majority__r1 |
| 2 | 1 | 6.49% | 29% | 0.55 | 934 | True | 20261228T090445Z__jci1-w1__rs-secondary-majority__r2 |
| 2 | 100 | 6.29% | 16% | 0.58 | 9 | True | 20261228T090657Z__jci100-w1__rs-secondary-majority__r2 |
| 3 | 100 | 6.37% | 15% | 0.57 | 9 | True | 20261228T090908Z__jci100-w1__rs-secondary-majority__r3 |
| 3 | 1 | 6.78% | 21% | 0.55 | 924 | True | 20261228T091119Z__jci1-w1__rs-secondary-majority__r3 |
| 4 | 1 | 6.80% | 30% | 0.57 | 903 | True | 20261228T091330Z__jci1-w1__rs-secondary-majority__r4 |
| 4 | 100 | 6.36% | 11% | 0.54 | 9 | True | 20261228T091541Z__jci100-w1__rs-secondary-majority__r4 |
| 5 | 100 | 6.12% | 17% | 0.55 | 9 | True | 20261228T091752Z__jci100-w1__rs-secondary-majority__r5 |
| 5 | 1 | 6.61% | 23% | 0.55 | 930 | True | 20261228T092004Z__jci1-w1__rs-secondary-majority__r5 |
| 6 | 1 | 7.70% | 34% | 0.56 | 925 | True | 20261228T092216Z__jci1-w1__rs-secondary-majority__r6 |
| 6 | 100 | 6.56% | 15% | 0.58 | 9 | True | 20261228T092427Z__jci100-w1__rs-secondary-majority__r6 |
