# Step 0: end-to-end distributions

Generated 2026-11-30 01:35 UTC. All times in ms from when the write was sent. Visibility is an interval: `lo` is the start of the last read that was still stale, `hi` the end of the first fresh read.

| version | quantity | lo p50 | hi p50 | hi p90 | hi p99 | fresh at first read | width p50 |
|---|---|---|---|---|---|---|---|
| 8.3.7 | F+A direct-27018 | 0.0 | 0.735 | 1.164 | 1.71 | 0.735 | 0.691 |
| 8.3.7 | F+A direct-27019 | 0.0 | 0.779 | 1.206 | 1.643 | 0.616 | 0.702 |
| 8.3.7 | F+A direct-27020 | 0.0 | 0.804 | 1.203 | 1.648 | 0.575 | 0.718 |
| 8.3.7 | C+B (w:1, majority read) | 8.452 | 9.21 | 13.099 | 14.604 | 0.0 | 0.665 |
| 8.3.7 | ack w:1 | | 0.58 | 0.701 | 0.992 | | |
| 8.3.7 | ack w:2 | | 1.067 | 1.185 | 1.648 | | |
| 8.3.7 | ack w:3 | | 1.067 | 1.197 | 1.626 | | |
| 8.3.7 | ack w:majority | | 9.044 | 12.634 | 13.726 | | |
| 7.0.45 | F+A direct-27018 | 0.454 | 1.148 | 1.25 | 1.357 | 0.299 | 0.716 |
| 7.0.45 | F+A direct-27019 | 0.453 | 1.157 | 1.28 | 1.535 | 0.222 | 0.725 |
| 7.0.45 | F+A direct-27020 | 0.454 | 1.144 | 1.24 | 1.624 | 0.237 | 0.711 |
| 7.0.45 | C+B (w:1, majority read) | 8.947 | 9.657 | 13.616 | 15.635 | 0.0 | 0.675 |
| 7.0.45 | ack w:1 | | 0.571 | 0.709 | 1.035 | | |
| 7.0.45 | ack w:2 | | 1.079 | 1.197 | 1.575 | | |
| 7.0.45 | ack w:3 | | 1.063 | 1.158 | 1.562 | | |
| 7.0.45 | ack w:majority | | 12.681 | 14.964 | 15.593 | | |

## Consistency check: predicted vs measured stale rate

For `rs-secondary-majority` under w:1, the stale rate predicted from each run's own per-write visibility intervals, against the rate measured from the reads. If the interval logic is right the measured rate falls inside the predicted bounds.

| version | run | predicted lo | predicted hi | measured | inside |
|---|---|---|---|---|---|
| 8.3.7 | 20261019T031041Z__threaded-w1__rs-secondary-majority__r1 | 0.0893 | 0.0960 | 0.0911 | True |
| 8.3.7 | 20261019T033950Z__threaded-w1__rs-secondary-majority__r2 | 0.0827 | 0.0900 | 0.0846 | True |
| 7.0.45 | 20261020T104748Z__threaded-w1__rs-secondary-majority__r1 | 0.0904 | 0.0974 | 0.0920 | True |
| 7.0.45 | 20261020T111659Z__threaded-w1__rs-secondary-majority__r2 | 0.0959 | 0.1029 | 0.0977 | True |

## Figures

- `fig0a_fa_per_secondary.png`: F + A per node, band between the lower- and upper-bound ECDFs. The primary is the reference.
- `fig0b_cb_vs_acks.png`: C + B against the w:1/2/3/majority ack ECDFs. If C+B sits just right of the majority ack, the commit point reaches secondaries soon after the primary commits (small B).
- `fig0c_hist_steps.png`: 0.25 ms bins of C + B and the majority ack, to see the steps.
- `fig0d_drift.png`: both quantities against time in the run, with a 50-write rolling median, per round.
- `fig0e_versions.png`: 8.3.7 against 7.0.45.

## What Step 0 cannot tell you

- F and A are not separable, nor C, B and the snapshot step.
- rs-secondary-majority does not record which secondary served each read, so C+B is a mixture over the three secondaries.
- Each read path was measured in its own run, so there is no per-write joint distribution across secondaries and no independence test. Step 1's packet captures give both.
