# journalCommitInterval at 1 ms: three sessions

What happens to stale majority reads on a secondary, under w:1, when the
primary's `journalCommitInterval` goes from 100 ms to 1 ms? Three sessions on
28 and 29 December 2026 asked this, on the same Mac and the same four nodes.
The stale rate rose in the first and fell in the other two. **The first
session's rise is unexplained.** All three are reported, and they are not
pooled.

## Results

Every run is 120 s and every pair is one 100 ms and one 1 ms run. Changes are
1 ms minus 100 ms, in percentage points, with 95% t intervals.

| | Pairs | 100 ms | 1 ms | Change in the stale rate by time | Pairs that agree |
|---|---|---|---|---|---|
| 1. First session, no capture | 6 | 7.27% | 8.04% | **+0.77 (+0.35 to +1.18): rose** | 6 of 6 |
| 2. Captured pairs | 6 | 9.16% | 8.65% | **-0.51 (-0.76 to -0.26): fell** | 6 of 6 |
| 3. Capture effect, without capture | 12 | 9.29% | 8.63% | **-0.66 (-0.73 to -0.60): fell** | 12 of 12 |
| 3. Capture effect, with capture | 12 | 9.34% | 8.77% | **-0.58 (-0.70 to -0.46): fell** | 12 of 12 |

"By time" is the share of each write interval in which a read would have been
stale. The project's original measure, stale reads / recorded reads, moved the
same way in the first two sessions: +0.55 (+0.21 to +0.89) and -0.52 (-0.80 to
-0.25).

| | Predicted before the runs | Outcome |
|---|---|---|
| 1. First session | a fall of 0.73, counted (the model) | failed: it rose |
| 2. Captured pairs | a rise of 0.77, by time (repeat of session 1) | failed: it fell |
| 3. Capture effect | capture changes the effect by less than 0.5; a fall of about 0.5 either way | held; without capture the fall was a little larger |

The model's own figure by time, -0.70, was written down before session 2 as the
alternative to that plan's prediction. It lies inside the interval of session 2
and of the uncaptured pairs of session 3, and at the very edge of the interval
of the captured pairs of session 3.

## What all three sessions agree on

The primary rejoined the majority at 1 ms. Among the writes that can tell, the
share committed before the slowest secondary's durable report went from under
1% at 100 ms to 46% in session 1 (one capture), 40% in session 2 and 40% in
session 3.

## Packet capture does not explain the disagreement

Session 1's pairs were not captured and session 2's all were, so capture could
have been the reason. Session 3 mixed both kinds in balanced order. The change
with capture minus the change without was +0.09 points (-0.07 to +0.25). For
capture to explain why sessions 1 and 2 disagree it would have to be about
-1.3. A small effect of capture, up to about 0.25 points, is not excluded.

## The first session's rise is unexplained

It was not seen again in 30 later pairs. Session 1 differed from the others in
several ways at once, and none of them has been shown to cause a rise:

| | Session 1 | Sessions 2 and 3 |
|---|---|---|
| Harness started from | Terminal | VS Code, where the nodes were started |
| Chrome | open, playing video for part of it | closed |
| Early read slots filled | 81.8 to 93.2% | 95.9 to 98.8% |

"Early read slots" are those in the first 12 ms after a write; a slow read
makes the harness skip the slots it covers. In six alternating 10 s runs at
100 ms, 39 to 44% of writes were followed by a slow read when the harness was
started from Terminal, and 0 to 8% from VS Code. That shows the starting place
affects the reads. It does not show that it turns a fall into a rise.
Sessions 2 and 3 only accepted runs with at least 95% of those slots filled, a
rule set after session 1, which none of its runs would have met.

## The secondaries were slightly later at 1 ms

Mean change in the secondaries' durable reports at 1 ms, captured runs, with
97.5% intervals:

| | Second secondary, d2 | Slowest secondary, d3 |
|---|---|---|
| Session 2, in its plan | +0.36 ms (-0.07 to +0.79) | +0.26 ms (-0.10 to +0.63) |
| Session 3, **outside its plan** | +0.33 ms (+0.18 to +0.48) | +0.18 ms (+0.03 to +0.33) |

**For session 3 this was a check outside the plan**, made after its outcome was
known. It is a description, not a test that was set up in advance.

**A delay was expected.** The first session's `PREDICTION.md` had already
assumed one of about 0.5 ms for the second report and 0.6 ms for the third,
taken from a November capture under w:"majority". The delay seen here is
smaller. It did not cancel the gain from the primary's vote: in session 3's
captured runs the commit still came 0.62 ms earlier (0.47 to 0.76; 95%
interval).

**Disk contention as the cause is not shown.** All four nodes share one disk,
and at 1 ms the primary flushes at about the same moment as the secondaries, so
contention would fit. So would anything else the extra flushing uses, such as
CPU time. No session separated these. A direct test needs the primary's journal
on a separate disk.

## What can be claimed

- At 1 ms the primary's vote counts towards the majority again.
- In two sessions with few skipped reads the stale rate fell by 0.5 to 0.7
  points, close to the model, and it fell with and without packet capture.
- One earlier session showed a rise of 0.77 points that is unexplained.
- The secondaries' reports came slightly later at 1 ms. Why is not known.
- All of this is one Mac, one shared disk and two days.

## Where the numbers are

| Session | Folder | Plan |
|---|---|---|
| 1 | `journal_test/20261228T085520Z` | `journal_test/PREDICTION.md` |
| 2 | `captured_pairs/20261228T134528Z` | `captured_pairs/PLAN.md` |
| 3 | `capture_effect/20261229T084822Z` | `capture_effect/PLAN.md` |

Each folder's `OUTCOME.md` holds the verdict by its own plan's rules, and this
page changes none of them. Session 2's plan was committed after one short
rehearsal pair had been seen; its prediction was not changed for it.

Session 3's raw files are not in git. `raw/FILES.csv` lists them with sizes and
SHA-256 checksums. `python -m wars.session_summary recompute
results/capture_effect/20261229T084822Z` rebuilds its main numbers from the
values of each run, which are in git.
