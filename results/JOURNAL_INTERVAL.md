# journalCommitInterval at 1 ms: two sessions, opposite results

What happens to stale majority reads on a secondary, under w:1, when the
primary's `journalCommitInterval` goes from 100 ms to 1 ms? Two sessions on
28 December 2026 asked this on the same Mac and the same four nodes. In the
first the stale rate rose. In the second it fell. Both are reported here, and
they are not pooled.

## Results

Each session has 6 pairs of 120 s runs. Changes are 1 ms minus 100 ms, in
percentage points, with 95% t intervals over the pairs.

| | First session | Captured pairs |
|---|---|---|
| Session folder | `journal_test/20261228T085520Z` | `captured_pairs/20261228T134528Z` |
| Predicted change | -0.73, counted (the model) | +0.77, by time (repeat of the first session) |
| **Stale rate by time** | 7.27% to 8.04% | 9.16% to 8.65% |
| **Change by time** | **+0.77 (+0.35 to +1.18): rose** | **-0.51 (-0.76 to -0.26): fell** |
| Change in the counted rate | +0.55 (+0.21 to +0.89) | -0.52 (-0.80 to -0.25) |
| Pairs that moved the same way | 6 of 6 up | 6 of 6 down |
| Commits ahead of the slowest secondary at 1 ms | 46.4% (one capture) | 40.3% (six captures) |
| Early read slots filled | 81.8 to 93.2% | 97.5 to 98.8% |

"By time" is the share of each write interval in which a read would have been
stale. "Counted" is the project's original measure, stale reads / recorded
reads. "Early read slots" are those in the first 12 ms after a write; a slow
read makes the harness skip the slots it covers.

**Both predictions, made before the runs, failed.** The first session's was the
model's, a fall. The second's was a repeat of the first session's rise. The
model's own figure for the second session, a change of -0.70 by time, was
written down in the same plan as the alternative, and lies inside the interval
measured there.

## What both sessions agree on

The primary rejoined the majority at 1 ms. At 100 ms almost no commit came
before the slowest secondary's durable report (0.5% in the first session's
capture); at 1 ms 40 to 46% did, among the writes that can tell.

## What the captured pairs add

- The commit point came 0.52 ms earlier at 1 ms (0.26 to 0.79). With a write
  every 100 ms that is worth about 0.52 points, which matches the fall the
  harness saw (0.51). In that session the fall is explained by earlier commits.
- The model's levels were also close: 9.2% to 8.5% predicted, 9.16% to 8.65%
  measured.

## Disk contention: not shown

One explanation for the first session's rise is that at 1 ms the primary
flushes at the same moment as the secondaries, on the disk all four nodes
share, and delays them by more than its own vote gains.

**This is not shown. It is not ruled out either.**

- In the captured pairs the secondaries' durable reports were later on average
  at 1 ms: the second by 0.36 ms (-0.07 to +0.79) and the third by 0.26 ms
  (-0.10 to +0.63; 97.5% intervals). Both intervals include zero, and both
  also allow a real delay.
- Any such delay was smaller than the primary's gain in that session, as the
  stale rate fell.
- The first session's six pairs were not captured, so whether the secondaries
  were delayed there cannot be checked.

A direct test needs the primary's journal on a separate disk.

## Why the sessions disagree: not known

They differed in more than one way, so neither result can be put down to a
single cause:

| | First session | Captured pairs |
|---|---|---|
| Packet capture during the six pairs | no | yes |
| Harness started from | Terminal | VS Code, where the nodes were started |
| Chrome | open, playing video for part of it | closed |
| Slow reads just after writes | many | few |

- **Where it was started** affects the reads. In six alternating 10 s runs at
  100 ms, 39 to 44% of writes were followed by a slow read when started from
  Terminal, and 0 to 8% from VS Code. That this can turn a fall into a rise has
  not been shown.
- **Packet capture** has not been separated from the rest. The first session
  also had one captured pair, and it showed almost no change by time (6.69% to
  6.66%) while the uncaptured pairs rose. That is one pair, but it is a reason
  to test capture directly.

## What can be claimed

- At 1 ms the primary's vote counts towards the majority again. Both sessions
  show it.
- In a session with few skipped reads, with every run captured, the stale rate
  fell by about half a point, as the model said it would.
- Whether it also falls without packet capture is open: the only uncaptured
  pairs so far rose, in a session with many skipped reads.
- All of this is one Mac, one day, one shared disk.

The verdicts by each plan's own rules are in the session folders'
`OUTCOME.md` and are not changed by this page.
