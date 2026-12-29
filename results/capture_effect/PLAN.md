# Plan and prediction: does packet capture change the 1 ms effect?

Written before any run of this test. The git commit that adds this file dates
it. Do not edit it afterwards; the outcome goes in the session folder.

## Question

On 28 December the primary's `journalCommitInterval` was set to 1 ms in two
sessions. Without packet capture the stale rate by time rose by 0.77
points; with capture it fell by 0.51. The sessions also differed in where the
harness was started and in how many reads were skipped, so capture may or may
not be the reason. Here both kinds of pair run in one session, started the same
way.

The number tested is **the difference between the two effects**: the change
from 100 ms to 1 ms with capture, minus the same change without capture.

## Prediction

**Capture does not change the effect by 0.5 points or more. The difference will
be about 0, and the stale rate will fall by about 0.5 points at 1 ms both with
and without capture.**

Why: the fall seen with capture matched the earlier commits and the model,
which knows nothing about capture. The first session, which rose, had many slow
reads just after writes, and this plan rejects runs like that.

This could well be wrong. If capture alone explained why the two sessions
disagree, the difference would be about -1.3 points. In the first session the
one captured pair did not rise while the uncaptured pairs did, which points
that way.

## Main measure

**Stale rate by time** (`stale_time` in `wars/visibility.py`, midpoint of its
two bounds), as in `results/captured_pairs/PLAN.md`. The counted rate is
reported and decides nothing.

## Design

- 12 blocks. Each block has one captured pair and one uncaptured pair, next to
  each other in time. Each pair has one 100 ms and one 1 ms run of 120 s. In
  all 24 pairs, 48 runs.
- Balanced order: captured pair first in half the blocks, and 100 ms first in
  half, in every combination equally often (3 blocks each). Both pairs of a
  block use the same 100/1 ms order.

| blocks | order within the block |
|---|---|
| 1, 8, 9 | captured pair first, 100 ms first |
| 2, 7, 10 | uncaptured pair first, 1 ms first |
| 3, 6, 11 | uncaptured pair first, 100 ms first |
| 4, 5, 12 | captured pair first, 1 ms first |

- w:1, read path rs-secondary-majority. Only the primary's
  `journalCommitInterval` changes, and whether `capture/capture.sh` is running.
- "Capture" means all that `capture.sh` does: tcpdump, and `lsof` every 5 s.
  The test cannot tell those two apart.
- Uncaptured runs wait as long before and after as `capture.sh` does, so the
  spacing between runs is the same.
- A 20 s check at 100 ms comes first. If it fails the slot rule below, the test
  does not start.

## How many pairs

The change within a pair varied with a standard deviation of 0.24 points in
the captured pairs and 0.40 in the first session. The difference between two
effects varies more than either one. Blocks needed to detect a true difference
of 0.5 points (two-sided 5% t test on the block differences):

| if the pairs vary like | SD of the difference | blocks for 80% | blocks for 90% | chance with 12 blocks | chance the interval fits inside +/- 0.5 if there is no difference |
|---|---|---|---|---|---|
| the captured session, both kinds | 0.34 | 6 | 7 | over 99% | over 99% |
| each kind did before | 0.46 | 9 | 12 | 93% | 85% |
| the first session, both kinds | 0.56 | 12 | 16 | 80% | 61% |

12 blocks, so 24 pairs, are used: enough for about 90% on the middle row and
still about 80% if every pair varies as much as in the first session. These
standard deviations come from 6 pairs each, so they are rough. The number of
blocks is fixed; it is not changed after looking at results.

## Which runs count

The same rule as the captured pairs, for both kinds of run:

- **At least 95% of the read slots in the first 12 ms after a write must hold a
  read.**
- The primary's flush counter must match the setting: above 200 rounds a second
  at 1 ms, below 20 at 100 ms.
- If either run of a pair fails, the pair is dropped and repeated at once in
  the same order. This is decided from these two numbers only, before any stale
  rate is looked at. After 6 repeats in all, the next failure ends the
  session. With fewer than 12 complete blocks there is no verdict.
- The outcome lists how many pairs of each kind were dropped. If capture itself
  causes slow reads, that is where it shows.

## How it will be judged

95% t intervals over the 12 blocks. With 12 blocks the main one should be about
+/- 0.2 to 0.4 points wide on each side.

1. **Does capture change the effect?** From the interval of the difference:

| interval of the difference | verdict |
|---|---|
| wholly inside -0.5 to +0.5, includes 0 | no difference as large as 0.5: the prediction holds |
| wholly inside -0.5 to +0.5, excludes 0 | a difference, but smaller than 0.5: the prediction holds |
| excludes 0, not wholly inside | capture changes the effect: the prediction fails |
| includes 0, not wholly inside | undecided |

2. **Did the stale rate fall without capture?** Fell if the interval of the
   uncaptured change lies wholly below zero, rose if wholly above, else
   undecided. Predicted: fell.
3. **And with capture?** The same rule. Predicted: fell, as before.
4. **Did the primary rejoin?** Captured runs only, by the rule used before:
   above 20% yes, below 5% no, otherwise unclear. It cannot be seen without
   capture.
5. **Does capture shift the stale rate itself?** Captured minus uncaptured at
   100 ms, with its interval. Reported, not predicted.

| 1 | 2 | what it means |
|---|---|---|
| no difference as large as 0.5 | fell | capture does not explain why the sessions disagreed; the fall holds without it |
| capture changes the effect, difference negative | rose | capture hides or removes a real rise; the captured pairs do not describe the uncaptured system |
| capture changes the effect | fell or undecided | capture changes the size of the effect, but does not explain the whole disagreement |
| any other combination | | reported as it is, with no claim about why the sessions disagreed |

Whatever the result, this does not test starting from Terminal, and it does not
test disk contention.

## Conditions

All runs in one session, from one command in VS Code's own terminal, the app
the nodes were started from. Mains power, lid open, screen kept on, Chrome and
other apps quit, no video or sound, nobody using the Mac. About 2 hours, up to
half an hour more if pairs repeat.

Made with `python -m wars.capture_effect predict`. Numbers in full:
`prediction.json`.
