#!/usr/bin/env python3
"""Six captured pairs: why did the stale rate rise at 1 ms?

    python -m wars.captured_pairs predict
        writes results/captured_pairs/PLAN.md and prediction.json. Run and
        committed BEFORE the first run; refuses to overwrite.
    python -m wars.captured_pairs quality <run_dir>
        says whether a run counts by the rules in PLAN.md; exit 1 if not.
    python -m wars.captured_pairs check results/captured_pairs/<session>
        compares a session of PLAN=captured capture/run_journal_test.sh.

The journal test (results/journal_test) is finished and stays as it is.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from . import visibility
from .journal_test import (MAX_FLUSH_PER_S, MIN_FLUSH_PER_S, MIN_SPLIT, WRITES,
                           early_share, flushes_per_s, prompt_inputs, sorted_rd)
from .predict import REPO_ROOT, build_inputs, load_captures, local_run, table
from .simulate import Config, as_run, simulate_run

OUT = REPO_ROOT / "results" / "captured_pairs"
DEC = REPO_ROOT / "results" / "journal_test" / "20261228T085520Z" / "runs.csv"
PAIRS = 6
MIN_SLOTS = 0.95
MATCH = 0.3        # points: harness and wire should agree this well on a change


def change(d: pd.Series) -> dict:
    """Mean of paired differences with its 95% t interval."""
    half = stats.t.ppf(.975, len(d) - 1) * d.std(ddof=1) / len(d) ** .5
    return {"mean": float(d.mean()), "lo": float(d.mean() - half),
            "hi": float(d.mean() + half), "n": len(d)}


def paired(runs: pd.DataFrame, col: str) -> dict:
    w = runs.pivot(index="pair", columns="interval_ms", values=col).dropna()
    return change(w[1] - w[100])


def measure(path: Path) -> dict:
    run = local_run(path)
    s = visibility.stale_by_time(run)
    return {"stale_time": 100 * s["stale_time"],
            "time_lo": 100 * s["stale_time_lo"],
            "time_hi": 100 * s["stale_time_hi"],
            "counted": 100 * visibility.stale_rate(run)["stale_rate"],
            "slots_early": s["slots_early"], "never_fresh": s["never_fresh"],
            "flushes_per_s": flushes_per_s(path), "run_id": path.name}


def counts(slots: float, flushes: float, interval_ms: int) -> bool:
    return bool(slots >= MIN_SLOTS and MIN_FLUSH_PER_S[interval_ms] < flushes
                < MAX_FLUSH_PER_S[interval_ms])


def components(capture: Path) -> pd.DataFrame:
    d = pd.read_csv(capture / "decoded" / "components.csv")
    return d[d["seq"] >= 50].dropna(subset=["C"])      # 50 = 5 s of warmup


def simulate_time(job) -> float:
    inp, cfg = job
    rng, out = np.random.default_rng(1), []
    for _ in range(20):
        w, r, _ = simulate_run(inp, cfg, WRITES + 1, rng)
        out.append(visibility.stale_by_time(as_run(cfg), w, r)["stale_time"])
    return 100 * float(np.mean(out))


# ------------------------------------------------------------------ predict

def predict(args) -> None:
    path = OUT / "prediction.json"
    if path.exists():
        raise SystemExit(f"[pairs] {path} exists. A prediction is written once.")
    log = pd.read_csv(DEC)
    cap = log[log["kind"] == "capture"].set_index("interval_ms")["capture_dir"]
    log = log[log["kind"] == "pair"].reset_index(drop=True)
    nov = load_captures()
    base = build_inputs([c for c in nov.values() if c["run"].w == "1"])
    wmaj = next(c for c in nov.values() if c["run"].w == "majority")
    with ProcessPoolExecutor() as pool:
        dec = pd.DataFrame(pool.map(measure, [REPO_ROOT / p for p in log["run_dir"]]))
        m100, m1 = pool.map(simulate_time, [
            (base, Config()),
            (prompt_inputs(wmaj, base), Config(primary="measured"))])
    dec = pd.concat([log[["pair", "interval_ms"]], dec], axis=1)
    rise = paired(dec, "stale_time")
    half = (rise["hi"] - rise["lo"]) / 2
    a, b = (components(REPO_ROOT / cap[v]) for v in (100, 1))
    s100, s1 = sorted_rd(a), sorted_rd(b)
    e1 = early_share(b)[0]
    step = {"d2": float(s1[:, 1].mean() - s100[:, 1].mean()),
            "d3": float(s1[:, 2].mean() - s100[:, 2].mean()),
            "C": float(b["C"].mean() - a["C"].mean())}
    pred = {"pairs": PAIRS, "min_slots_early": MIN_SLOTS, "match": MATCH,
            "main_change_stale_time": rise["mean"], "december_interval": rise,
            "expected_ci_half_width": half,
            "original_model_change_stale_time": m1 - m100,
            "original_model_levels": {"100": m100, "1": m1},
            "early_share_1ms": e1, "december_capture_changes_ms": step}
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pred, indent=2) + "\n")
    (OUT / "PLAN.md").write_text(plan(pred))
    print(plan(pred))


def plan(p: dict) -> str:
    r, m, s = p["december_interval"], p["original_model_levels"], p["december_capture_changes_ms"]
    return f"""# Plan and prediction: six captured pairs, 1 ms against 100 ms

Written before any run of this test. The git commit that adds this file dates
it. Do not edit it afterwards; the outcome goes in the session folder.

## Question

On 28 December the primary rejoined the majority at 1 ms, but the stale rate
rose instead of falling. The one captured pair did not show the rise, so its
cause was never seen. Here every run is captured.

## Prediction

**At 1 ms the stale rate by time will be {p['main_change_stale_time']:.1f} points higher than at 100 ms.**

This repeats what the six December pairs measured ({r['mean']:+.2f}, 95% interval
{r['lo']:+.2f} to {r['hi']:+.2f}). It is not a prediction of the model. The unchanged
model, fed the November captures, says the opposite: {m['100']:.1f}% to {m['1']:.1f}%, a
change of {p['original_model_change_stale_time']:+.1f}. The two cannot both be right.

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
| Commits ahead of the slowest secondary | above 20% (about {p['early_share_1ms']:.0%}) | December capture |
| Second secondary's durable report, d2 | later | December capture, {s['d2']:+.1f} ms |
| Slowest secondary's durable report, d3 | later | no change in December's capture ({s['d3']:+.1f} ms) |
| Commit time, C | later by about {p['main_change_stale_time']:.1f} ms | 1 ms of commit time is 1 point |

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

- **At least {p['min_slots_early']:.0%} of the read slots in the first 12 ms after a write must hold a
  read.** October and November had 96 to 99%, the December test 82 to 94.7%.
  The limit was chosen from those numbers.
- The primary's flush counter must match the setting: above 200 rounds a second
  at 1 ms, below 20 at 100 ms.
- If either run of a pair fails, the whole pair is dropped and repeated in the
  same order. This is decided from these two numbers only, before any stale
  rate is looked at. At most 10 pairs are run. With fewer than {p['pairs']} good pairs
  there is no verdict.

## How it will be judged

Intervals are 95% t intervals of the paired change. From December's spread,
{p['pairs']} pairs should give about +/- {p['expected_ci_half_width']:.1f} points.

1. **Did the stale rate rise?** Yes if the interval lies wholly above zero. If
   it lies wholly below zero it fell, and the original model had the direction
   right after all. If it includes zero, undecided.
2. **Was the size right?** Yes if it rose and the interval contains
   {p['main_change_stale_time']:+.2f}.
3. **Did the primary rejoin?** The rule of the journal test, all 1 ms runs
   together: above 20% yes, below 5% no, otherwise unclear.
4. **Were the secondaries later?** Yes if the interval of the change in d2 or
   in d3 lies wholly above zero (97.5% intervals, as there are two chances).
5. **Do harness and packets agree?** The change in mean C, in ms, should be
   within {p['match']:.1f} of the change in the stale rate, in points. If not, something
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
"""


# ------------------------------------------------------------------ quality

def quality(args) -> None:
    path = args.run.resolve()
    s = visibility.stale_by_time(local_run(path))["slots_early"]
    v, f = int(path.name.split("__")[1].split("-")[0][3:]), flushes_per_s(path)
    ok = counts(s, f, v)
    print(f"[pairs] {s:.1%} of early read slots filled (at least "
          f"{MIN_SLOTS:.0%} needed), {f:.0f} flush rounds a second at {v} ms: "
          f"{'counts' if ok else 'does not count'}")
    sys.exit(0 if ok else 1)


# -------------------------------------------------------------------- check

def check(args) -> None:
    pred = json.loads((OUT / "prediction.json").read_text())
    log = pd.read_csv(args.session / "runs.csv")
    log = log[log["kind"] == "pair"].reset_index(drop=True)
    rows, parts = [], []
    for r in log.itertuples():
        d = components(REPO_ROOT / r.capture_dir)
        s, m = sorted_rd(d), measure(REPO_ROOT / r.run_dir)
        rows.append({"pair": r.pair, "interval_ms": r.interval_ms, **m,
                     "d2": s[:, 1].mean(), "d3": s[:, 2].mean(),
                     "C": d["C"].mean(),
                     "counts": counts(m["slots_early"], m["flushes_per_s"],
                                      r.interval_ms)})
        parts.append(d)
    runs = pd.DataFrame(rows)
    runs.to_csv(args.session / "runs_measured.csv", index=False)
    good = runs.groupby("pair")["counts"].transform("all") & (
        runs.groupby("pair")["interval_ms"].transform("nunique") == 2)
    use = runs[good]
    n = use["pair"].nunique()
    md = ["# Captured pairs: outcome\n", "Judged by the rules in `../PLAN.md`.\n",
          f"Pairs run: {runs['pair'].nunique()}. Pairs that count: {n}.\n"]
    if n >= 2:
        f = lambda c, u: f"{c['mean']:+.2f} {u} ({c['lo']:+.2f} to {c['hi']:+.2f})"  # noqa: E731
        t, main_ = paired(use, "stale_time"), pred["main_change_stale_time"]
        rose, fell = t["lo"] > 0, t["hi"] < 0
        by = use.groupby("interval_ms")["stale_time"].mean()
        verdict = "yes" if rose else "no, it fell" if fell else "undecided"
        size = "yes" if rose and t["lo"] <= main_ <= t["hi"] else "no"
        e, k = early_share(pd.concat(
            [parts[i] for i in use.index if use.loc[i, "interval_ms"] == 1]))
        back = ("unclear" if k < MIN_SPLIT or .05 <= e <= .2
                else "yes" if e > .2 else "no")
        late = {}
        for c in ("d2", "d3"):
            w = use.pivot(index="pair", columns="interval_ms", values=c)
            x = w[1] - w[100]
            h = stats.t.ppf(.9875, n - 1) * x.std(ddof=1) / n ** .5
            late[c] = {"mean": x.mean(), "lo": x.mean() - h, "hi": x.mean() + h}
        C = paired(use, "C")
        gap = abs(C["mean"] - t["mean"])
        if n < pred["pairs"]:
            md.append(f"**Fewer than {pred['pairs']} good pairs: no verdict.** "
                      f"What follows is description only.\n")
        md += [f"1. **Did the stale rate rise?** {verdict}. By time "
               f"{by[1]:.2f}% at 1 ms, {by[100]:.2f}% at 100 ms, change "
               f"{f(t, 'points')}.",
               f"2. **Was the size right?** {size}. Predicted {main_:+.2f}; the "
               f"original model {pred['original_model_change_stale_time']:+.2f}.",
               f"3. **Did the primary rejoin?** {back}: {e:.1%} of {k} writes "
               f"that can tell.",
               f"4. **Were the secondaries later?** "
               f"{'yes' if any(v['lo'] > 0 for v in late.values()) else 'not shown'}. "
               f"d2 {f(late['d2'], 'ms')}, d3 {f(late['d3'], 'ms')}, "
               f"97.5% intervals.",
               f"5. **Do harness and packets agree?** "
               f"{'yes' if gap <= pred['match'] else 'no'}. Commit time "
               f"{f(C, 'ms')}, {gap:.2f} from the change in 1.", "",
               f"Other forms of 1: lower bound {f(paired(use, 'time_lo'), 'points')}, "
               f"upper bound {f(paired(use, 'time_hi'), 'points')}, original "
               f"counted rate {f(paired(use, 'counted'), 'points')}.", ""]
    show = runs.assign(slots_early=[f"{x:.1%}" for x in runs["slots_early"]])
    md += [*table(show, {c: ".2f" for c in ("stale_time", "time_lo", "time_hi",
                                            "counted", "d2", "d3", "C")}
                  | {"flushes_per_s": ".0f"}), ""]
    (args.session / "OUTCOME.md").write_text("\n".join(md))
    print("\n".join(md))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("predict")
    sub.add_parser("quality").add_argument("run", type=Path)
    sub.add_parser("check").add_argument("session", type=Path)
    args = ap.parse_args()
    {"predict": predict, "quality": quality, "check": check}[args.cmd](args)


if __name__ == "__main__":
    main()
