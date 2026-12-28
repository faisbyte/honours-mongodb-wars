# Plan and prediction: six captured pairs, 1 ms against 100 ms

Written before any run of this test. The git commit that adds this file dates
it. Do not edit it afterwards; the outcome goes in the session folder.

## Question

On 28 December the primary rejoined the majority at 1 ms, but the stale rate
rose instead of falling. The one captured pair did not show the rise, so its
cause was never seen. Here every run is captured.

## Prediction

**At 1 ms the stale rate by time will be 0.8 points higher than at 100 ms.**

This repeats what the six December pairs measured (+0.77, 95% interval
+0.35 to +1.18). It is not a prediction of the model. The unchanged
model, fed the November captures, says the opposite: 9.2% to 8.5%, a
change of -0.7. The two cannot both be right.

There is a real chance the rise does not return. In December the harness lost
many reads just after each write, and this plan rejects runs like that. In a
check before this plan was committed (six alternating 10 s runs), 39 to 44% of
writes were followed by a slow read when the harness was started from the
Terminal app, and 0 to 8% when it was started from inside VS Code, as the nodes
were. Slots filled were 82 to 88% and 90 to 98%, so starting from VS Code helps
but does not guarantee that a run counts. December's test was started from
Terminal.

The explanation being tested: at 1 ms the primary flushes at the same moment as
the secondaries, on the same disk, and makes them later by more than its own
vote gains. It predicts, at 1 ms:

| measure | prediction | from |
|---|---|---|
| Commits ahead of the slowest secondary | above 20% (about 46%) | December capture |
| Second secondary's durable report, d2 | later | December capture, +0.5 ms |
| Slowest secondary's durable report, d3 | later | no change in December's capture (+0.0 ms) |
| Commit time, C | later by about 0.8 ms | 1 ms of commit time is 1 point |

## Main measure

**Stale rate by time** (`stale_time` in `wars/visibility.py`): for each write,
the time from its ack until it is visible, as a share of the write interval.
Visibility is known as a lower and an upper bound; the main measure is the
midpoint, and both bounds are reported. It does not depend on how many reads
were recorded. The original counted rate is reported next to it and decides
nothing.

## Design

- 6 pairs of 120 s runs, w:1, read path rs-secondary-majority. Only the
  primary's `journalCommitInterval` changes.
- The order alternates: 100 ms first in pairs 1, 3, 5 and 1 ms first in 2, 4, 6.
- Every run is packet-captured, so any effect of capturing is in both halves.
- A 20 s check at 100 ms comes first. If it fails the slot rule below, the test
  does not start.

## Which runs count

- **At least 95% of the read slots in the first 12 ms after a write must hold a
  read.** October and November had 96 to 99%, the December test 82 to 94.7%.
  The limit was chosen from those numbers.
- The primary's flush counter must match the setting: above 200 rounds a second
  at 1 ms, below 20 at 100 ms.
- If either run of a pair fails, the whole pair is dropped and repeated in the
  same order. This is decided from these two numbers only, before any stale
  rate is looked at. At most 10 pairs are run. With fewer than 6 good pairs
  there is no verdict.

## How it will be judged

Intervals are 95% t intervals of the paired change. From December's spread,
6 pairs should give about +/- 0.4 points.

1. **Did the stale rate rise?** Yes if the interval lies wholly above zero. If
   it lies wholly below zero it fell, and the original model had the direction
   right after all. If it includes zero, undecided.
2. **Was the size right?** Yes if it rose and the interval contains
   +0.77.
3. **Did the primary rejoin?** The rule of the journal test, all 1 ms runs
   together: above 20% yes, below 5% no, otherwise unclear.
4. **Were the secondaries later?** Yes if the interval of the change in d2 or
   in d3 lies wholly above zero (97.5% intervals, as there are two chances).
5. **Do harness and packets agree?** The change in mean C, in ms, should be
   within 0.3 of the change in the stale rate, in points. If not, something
   between commit and read is missing and 4 cannot explain 1.

| outcome | what it means |
|---|---|
| rose, rejoined, secondaries later, agree | the explanation is supported |
| rose, but the secondaries were not later | the explanation is wrong |
| rose, but not rejoined, or harness and packets disagree | the explanation is not supported |
| fell | the December rise probably came from that session's conditions |
| undecided | the effect is too small for 6 pairs; no claim either way |

Support is not proof that the disk is what they compete for. That needs the
primary on a separate disk.

## Conditions

Started from VS Code's own terminal, the app the nodes were started from, and
not from Terminal as in December. Mains power, lid open, Chrome and other
apps quit, no video or sound, nobody using the Mac. Each run's slot share shows whether that was enough.

Made with `python -m wars.captured_pairs predict` (seed 1). Numbers in full:
`prediction.json`.
