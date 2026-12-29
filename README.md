# honours-mongodb-wars

A component model of replica staleness in MongoDB, in the spirit of the WARS
model of PBS (Bailis et al.). It breaks the time between a write and a fresh
majority read on a secondary into the steps the replica set goes through, and
measures each one.

This repo builds on two frozen datasets and never writes to them:

| repo | MongoDB | used for |
|---|---|---|
| `honours-mongodb` | 8.3.7 | Step 0 (re-collect plan `20261019T030223Z`) |
| `honours-mongodb-2` | 7.0.45 | Step 0 (re-collect plan `20261020T103929Z`) |

Clone all three side by side; `sources.yaml` points at the other two.

```
~/code/honours-mongodb/
~/code/honours-mongodb-2/
~/code/honours-mongodb-wars/      <- this repo
```

## The chain being modelled

For a write sent at t = 0 with oplog timestamp T, and each secondary i:

| symbol | event | how it is seen |
|---|---|---|
| F_i | the oplog entry reaches i | getMore reply on `local.oplog.rs` carrying T |
| Ra_i, Rw_i, Rd_i | i reports it applied / written (8.0+) / durable | `replSetUpdatePosition` arriving at the primary |
| C | the primary sends out a commit point >= T | first `lastOpCommitted >= T` leaving the primary |
| B_i | that commit point reaches i | first `lastOpCommitted >= T` arriving at i |
| V_i | i serves this write to a majority read | the harness's own reads, on the wire |

`d2` (second-earliest Rd_i) is when a majority of four could first be durable;
`slack = C - d2` is the primary's turnaround after that. A large or variable
slack means the model is missing a step (the primary's own flush, or a report
queued behind another, SERVER-83182).

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python tests/test_pcap.py          # synthetic capture, should print ok
```

## Step 0: end-to-end distributions from data you already have

```bash
python -m wars.step0               # both versions, about 5 minutes
```

Writes `results/step0/<stamp>/`, with `STEP0.md` explaining every figure.
Visibility is an interval (last stale read's start, first fresh read's end),
and the plots show the ECDF of both bounds; the true curve lies between.
The run also predicts each run's stale rate from its own per-write intervals
and checks it against the measured rate.

What it gives: F+A per secondary (direct local reads), C+B (majority reads on
a secondary under w:1), and the w:1/2/3/majority acks, for both versions.
What it cannot give: anything inside those sums, which node served a majority
read, or whether secondaries are correlated. That is Step 1.

## Step 1: component timings from packet captures

### What changed in the harness

`harness/` is copied from `honours-mongodb-2` at `fbcf303`, with one change:
every read record now has `server` (which node served it), from the
command listener's `connection_id`. Nothing else in collection changed.

`config/wars-w1.yaml` and `config/wars-wmaj.yaml` are the re-collect's
`threaded-w1` and `threaded-wmaj` with three extra targets,
`direct-2701x-majority`, so the snapshot step can be timed per secondary.

### Collect

```bash
scripts/start.sh unchained                      # star topology
capture/run_step1.sh                            # ~25 min; ROUNDS=1 for a first look
```

Or one cell by hand:

```bash
capture/capture.sh w1-rs-maj -- python -m harness.collect \
    --config config/wars-w1.yaml --target rs-secondary-majority --calibrate
```

`capture.sh` runs `tcpdump` on `lo0` for ports 27017 to 27020 (sudo, or
Wireshark's ChmodBPF), snapshots `lsof` every 5 s so ephemeral ports can be
named, and saves `rs.conf()`, `rs.status()` and each node's version and net
options. **Read `tcpdump.log` after every capture: it reports dropped
packets.** Each capture is roughly 150 to 250 MB.

Node-to-node traffic is compressed by default (snappy). The decoder handles
snappy, zlib and zstd, so there is no need to change the server's settings.

### Decode and plot

```bash
python -m wars.step1 captures/*wars-w1__rs-secondary-majority* --decode
python -m wars.step1 captures/*wars-wmaj__rs-primary-local* --decode
```

`--decode` runs `wars.pcap` (packets to event tables, in
`<capture>/decoded/*.parquet`) and `wars.components` (one row per write,
`decoded/components.csv`). Then `results/step1/<stamp>/` gets:

| file | shows |
|---|---|
| `fig1a_components_ecdf.png` | every component, one line per secondary |
| `fig1b_hist.png` | 0.25 ms bins: steps from flush timing |
| `fig1c_independence.png` | F_i vs F_j and Rd_i vs Rd_j for the same write, with Spearman correlations |
| `fig1d_time.png` | C and Rd over the capture: drift or periodic effects |
| `fig1e_sum_check.png` | C rebuilt from the durable reports (joint and independent resampling) against C on the wire |
| `STEP1.md` | percentiles, correlations and the sum-check KS distances |

Check `decoded/stats.parquet` first: `undecodable` and `unnamed_ports` should
be 0, and `resyncs` small (resyncs mean tcpdump dropped bytes).

### Is the capture itself changing the system?

`run_step1.sh` interleaves uncaptured control runs. Compare captured and
uncaptured runs of the same cell on ack latency and stale rate (the copied
`harness.ack_latency` and `harness.analyse` work on this repo's runs). If
they differ, the capture is perturbing what it measures and that has to be
reported.

## Predictor: does the model reproduce the measurements?

```bash
python -m wars.predict             # one to two minutes
```

Draws whole writes from the Step 1 report times, applies the majority rule,
and polls the result on the harness's read grid. The simulated logs go through
the same analysis code as real ones. Writes `results/predictor/<stamp>/`, with
`PREDICTOR.md` comparing commit times, visibility curves and the stale rate
with the measurements, for several assumptions about the primary's flush.

`wars/simulate.py` lists what goes in and what is never fed in (commit times
per write, visibility times, stale rates). `Config` sets node count, journal
default, write interval and the primary's role; only the measured setup has
been checked so far.

## Journal test: a prediction made before the run

`results/journal_test/PREDICTION.md` says what should happen under w:1 when
the primary's `journalCommitInterval` goes from 100 ms to 1 ms, and how the
result will be judged. To run it:

```bash
scripts/start.sh unchained
QUICK=1 capture/run_journal_test.sh     # 2 minute rehearsal, nothing kept
capture/run_journal_test.sh             # about 35 minutes, asks for sudo early
```

The script changes the setting on the primary only, checks that the flush
thread follows it, and puts it back when it ends or is interrupted. It ends by
writing `results/journal_test/<stamp>/OUTCOME.md`. For this test `harness/` has
one more change: a config's `expect` block can require the primary's
`journalCommitInterval`, and every run records it in its topology files.

A follow-up with every run captured has its own plan,
`results/captured_pairs/PLAN.md`, and runs with `PLAN=captured` in front of the
same script. A third session, `results/capture_effect/PLAN.md`, mixes captured
and uncaptured pairs and runs with `PLAN=capture_effect`. The stale rate rose in
the first session and fell in the other two; the rise is unexplained.
`results/JOURNAL_INTERVAL.md` reports all three.

## Raw files

Runs up to 28 December 2026 have their read logs in git. From 29 December on,
`measurements/` and `captures/` stay out of git, and packet captures always
have. `raw/FILES.csv` lists every raw file that is not in git, with its size and
SHA-256 checksum. To copy them to another disk and check the copy:

```bash
scripts/backup_raw.sh /Volumes/<drive>/honours-mongodb-wars-raw
```

Never run `git clean` with `-x` or `-X` here: it deletes ignored files, and
that is where the only copy of the raw files may be.

## Layout

```
wars/sources.py      load runs from the frozen repos (plan + VALID.csv)
wars/visibility.py   per-write visibility intervals from client logs
wars/step0.py        Step 0 tables, figures, STEP0.md
wars/pcap.py         pcap -> wire messages -> event tables
wars/components.py   event tables -> per-write components
wars/step1.py        Step 1 figures and sum check
wars/simulate.py     the predictor: commit chain and a simulated harness run
wars/predict.py      predictor against the measurements, PREDICTOR.md
wars/journal_test.py the journal test: prediction, and the check against it
wars/captured_pairs.py  the follow-up with every run captured
wars/capture_effect.py  does packet capture change the effect?
wars/session_summary.py rebuild that session's main numbers from small files
wars/plotting.py     ECDF helpers
capture/             capture.sh, run_step1.sh, run_journal_test.sh
tests/               test_pcap.py (synthetic capture), fake_capture.py,
                     test_simulate.py (hand-worked cases)
harness/ scripts/    collector, from honours-mongodb-2 (see above)
```

## Limits to keep in mind

- Packet times are when a message crossed loopback, not when the work was
  done. Rd_i includes the trip back and any queueing before the report.
- The primary's own journal flush never appears on the wire. It shows up
  only as slack.
- pcap timestamps are microseconds; Step 0's client-side intervals are about
  0.5 to 0.7 ms wide because of the read grid.
