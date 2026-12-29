# The unchanged model, fed the 28 December captures

Made with `check_today.py` in this folder (seed 1, 40 simulated runs per row).
Nothing in `wars/` was changed or tuned. It was run after the journal test's
outcome was known, so it is a diagnosis, not a prediction, and it does not
change the verdict in `results/journal_test/20261228T085520Z/OUTCOME.md`.

Stale rates in %. "Counted" is the project's definition: stale reads / recorded
reads. "By time" is the share of each write interval in which a read would have
been stale, as lower and upper bounds. It does not depend on how many reads
were recorded.

| 100 ms setting | counted | by time |
|---|---|---|
| Model, November captures | 9.12 | 8.78 to 9.73 |
| Model, 28 Dec capture | 6.78 | 6.26 to 7.32 |
| Measured, the captured run itself | 6.20 | 6.24 to 7.15 |
| Measured, mean of the 6 test runs | 6.27 | 6.76 to 7.78 |

| 1 ms setting | counted | by time |
|---|---|---|
| Model, 28 Dec capture (primary's time read off C) | 6.49 | 6.17 to 7.17 |
| Measured, the captured run itself | 5.92 | 6.22 to 7.11 |
| Measured, mean of the 6 test runs | 6.82 | 7.47 to 8.61 |

## What it shows

1. Most of the 100 ms miss came from the November timings: 9.12 falls to 6.78,
   against 6.27 measured.
2. The counted rate is too low on 28 December. In all 14 runs it is below the
   lower bound by time. Reads are missing where stale reads happen: in the
   first 12 ms after a write 86 to 89% of the read slots hold a read in the
   test runs (means per setting), against 97 to 99% in October and November.
   A slow read makes the harness skip the slots it covers. In October and
   November the counted rate lies inside the bounds.
3. By time, the rise at 1 ms is still there: +0.70 (95% interval +0.35 to
   +1.05) on the lower bound, +0.83 (+0.29 to +1.38) on the upper.
4. The captured runs do not represent the test runs, most of all at 1 ms.

## Limits

- Comparing the model with the captured run is a consistency check: its report
  times come from that run. At 1 ms the primary's time is also read off the
  measured commit, so that row is close to circular.
- There is one capture per setting.
- Why reads were slower on 28 December is not known.
