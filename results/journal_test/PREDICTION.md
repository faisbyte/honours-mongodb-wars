# Prediction: primary's journalCommitInterval at 1 ms, w:1

Written before any run at 1 ms on the Mac's replica set. The git commit that
adds this file dates it. Do not edit it afterwards; the outcome goes in the
session folder. Short runs at 1 ms were made on a scratch Linux replica set to
rehearse the script; nothing from them went into the numbers below.

**With the setting at 1 ms on the primary only, 8.4% of
majority reads on a secondary will be stale, against 9.1% at
the default 100 ms: a fall of 0.7 points.** The primary rejoins the
majority, but the stale rate does not drop sharply.

| case | stale rate | change (points) | writes fresh only after 11 ms | mean commit (ms) |
|---|---|---|---|---|
| 100 ms (control) | 9.1% |  | 26% | 9.7 |
| 1 ms: MAIN PREDICTION | 8.4% | -0.7 | 13% | 9.0 |
| 1 ms, if the extra flush did not disturb the secondaries | 7.9% | -1.2 | 7% | 8.5 |
| 1 ms, if the primary always arrived in time, undisturbed | 7.2% | -1.9 | 4% | 7.8 |
| 1 ms, if the primary disturbed them and never helped | 9.7% | +0.6 | 40% | 10.3 |

## Why the fall is small

A read is stale while the newest acknowledged write is not yet committed. With
a write every 100 ms, each millisecond off the commit time is worth about one
point. Even a primary that was always in time could only move the commit from
the slowest secondary to the second slowest, and those two often finish in the
same flush tick. That is the 7.2% row, the largest fall this model allows
without the secondaries themselves getting faster.

## What is assumed about the primary's flush

It has not been measured at 1 ms. What is known:

- At 100 ms the primary's own counters show about 1,135 journal syncs per 120 s
  run, one per timer round, not one per write (about 1,200). So a write waits
  tens of ms for the primary's flush, which is why it misses the majority.
- At 1 ms on a scratch Linux replica set running the same MongoDB version
  (8.3.7), the timer went round about 1,000 times a second, and the disk was
  synced once per write and not at all when idle. So a flush should start 0 to
  1 ms after the write.
- Under w:"majority" the primary also syncs about once per write, straight
  away. The main prediction therefore takes the secondaries' report times and
  the primary's inferred ready time from that capture (1,153 writes).

All four nodes share one disk. In that capture the secondaries' durable
reports came later than under w:1 (second report 8.2 against 7.7 ms on
average, third 10.2 against 9.6), which fits a fourth flush competing with
them. The main prediction carries that cost. The third row leaves it out.

Weak points: it rests on one w:"majority" capture, and a 1 ms timer starts the
flush up to 1 ms later than a waiting writer does.

## How it will be judged

`capture/run_journal_test.sh` runs 6 pairs of uncaptured 120 s runs
(100 ms and 1 ms, order swapped every pair), read path rs-secondary-majority.
Two captured runs, one per setting, come first and do not count towards the
stale rate. November runs of the same workload differ by 0.23 points (standard
deviation), so 6 pairs should pin the change down to about +/- 0.3 points.

1. **Did the primary rejoin?** From the captures: among writes whose second and
   third durable reports are more than 1 ms apart, the share committed at least
   0.5 ms before the third. Only the primary can cause that. Measured so far:
   0.7% under w:1, 64.7% under w:"majority". Above 20% at 1 ms counts as
   rejoined, below 5% as not, anything between (or under 100 such writes) as
   unclear.
2. **Did the stale rate fall?** Yes if the 95% interval of the paired change
   (t, 6 pairs) lies wholly below zero.
3. **Was the size right?** The prediction holds if that interval contains
   -0.7 and excludes zero. It fails if the interval excludes -0.7, even
   if the rate fell. An interval holding both is too wide to decide.
4. **Late writes.** Predicted share first seen fresh after 11 ms:
   26% at 100 ms, 13% at 1 ms. Reported, not part of the verdict.

A run counts only if the primary's flush counter agrees with its setting
(above 200 rounds a second at 1 ms, below 20 at 100 ms). The absolute rates can
shift from day to day, so the change is the prediction that is tested.

Made with `python -m wars.journal_test predict` (seed 1, 20 simulated runs
per row). Numbers in full: `prediction.json`.
