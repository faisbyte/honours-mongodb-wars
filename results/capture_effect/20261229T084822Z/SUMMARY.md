# Rebuilt from the small files

Made with `python -m wars.session_summary recompute`. Every interval and
share in points 1 to 5 of `OUTCOME.md` was rebuilt from
`runs_measured.csv` and `rejoin_by_run.csv` and is the same.

| stale rate by time | 100 ms | 1 ms | change, 95% interval | pairs that fell |
|---|---|---|---|---|
| without capture | 9.29% | 8.63% | -0.66 points (-0.73 to -0.60) | 12 of 12 |
| with capture | 9.34% | 8.77% | -0.58 points (-0.70 to -0.46) | 12 of 12 |

Commits ahead of the slowest secondary: 0.7% of 7776 writes at 100 ms, 40.2% of 6700 at 1 ms.

## Were the secondaries later? A check outside the plan

Not in `../PLAN.md`, and done after the outcome was known. Captured
runs, mean durable-report and commit times in ms, 97.5% intervals.

| | 100 ms | 1 ms | change | pairs later |
|---|---|---|---|---|
| second secondary, d2 | 7.55 | 7.88 | +0.33 (+0.18 to +0.48) | 11 of 12 |
| slowest secondary, d3 | 9.80 | 9.98 | +0.18 (+0.03 to +0.33) | 9 of 12 |
| commit, C | 9.85 | 9.23 | -0.62 (-0.79 to -0.45) | 0 of 12 |
