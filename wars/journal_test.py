#!/usr/bin/env python3
"""The journal test: the primary's journalCommitInterval at 1 ms, not 100 ms.

    python -m wars.journal_test predict
        writes results/journal_test/PREDICTION.md and prediction.json. Run
        and committed BEFORE any measurement; refuses to overwrite.
    python -m wars.journal_test check results/journal_test/<session>
        compares a session of capture/run_journal_test.sh with it.

How the primary behaves at 1 ms has not been measured. The stand-in is the
w:"majority" capture, where the waiting writer makes the primary flush once
per write, straight away. That capture also contains the side effect that
matters on one machine: a fourth node flushing to the shared disk just when
the three secondaries do.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from . import visibility
from .predict import (LATE_MS, REPO_ROOT, build_inputs, load_captures,
                      local_run, table)
from .simulate import Config, Inputs, as_run, simulate_run

OUT = REPO_ROOT / "results" / "journal_test"
PAIRS = 6
WRITES = 1150                 # per 120 s run after warmup
SPLIT_MS = 1.0                # d2 and d3 in different flush ticks
MIN_SPLIT = 100               # fewer such writes than this decide nothing
EARLY_MS = 0.5                # commit clearly ahead of the slowest secondary
MIN_FLUSH_PER_S = {1: 200, 100: 0}
MAX_FLUSH_PER_S = {1: np.inf, 100: 20}


def sorted_rd(d: pd.DataFrame) -> np.ndarray:
    return np.sort(d.filter(regex=r"^Rd_").to_numpy(), axis=1)


def early_share(d: pd.DataFrame) -> tuple[float, int]:
    """Among writes whose second and third durable reports fall in different
    flush ticks: the share committed before the third. Only the primary's own
    copy can complete the majority there. Also returns how many such writes."""
    s = sorted_rd(d)
    split = s[:, 2] - s[:, 1] > SPLIT_MS
    early = d["C"].to_numpy() < s[:, 2] - EARLY_MS
    return float(early[split].mean()), int(split.sum())


def prompt_inputs(wmaj: dict, w1: Inputs) -> Inputs:
    """Secondaries' reports from the w:"majority" capture, with the primary's
    ready time read off the commit: C says when the third of four was ready.
    Where C sits on d2 the primary was no later than d2 (0 here), and where it
    sits on d3 no earlier than d3 (never). Acks stay those of w:1 writes."""
    d = wmaj["d"]
    s = sorted_rd(d)
    c = d["C"].to_numpy() - w1.turnaround
    P = np.where(c <= s[:, 1], 0.0, np.where(c >= s[:, 2], np.inf, c))
    secs = sorted(x[3:] for x in d.columns if x.startswith("Rd_"))
    ack = np.random.default_rng(0).choice(w1.ack, len(d))
    return replace(w1, Rd=d[[f"Rd_{n}" for n in secs]].to_numpy(),
                   Rw=d[[f"Rw_{n}" for n in secs]].to_numpy(), ack=ack, P=P)


def simulate(inp: Inputs, cfg: Config, reps: int, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    rate, late, C = [], [], []
    for _ in range(reps):
        w, r, c = simulate_run(inp, cfg, WRITES + 1, rng)
        run = as_run(cfg)
        rate.append(visibility.stale_rate(run, w, r)["stale_rate"])
        v = visibility.per_write(run, w, r)
        late.append((v.loc[~v["censored"], "hi_send_ms"] > LATE_MS).mean())
        C.append(c.mean())
    return {"stale_rate": float(np.mean(rate)), "late": float(np.mean(late)),
            "C_mean": float(np.mean(C))}


# ------------------------------------------------------------------ predict

def predict(args) -> None:
    path = OUT / "prediction.json"
    if path.exists():
        raise SystemExit(f"[journal] {path} exists. A prediction is written "
                         f"once; delete it by hand if no run has been made.")
    caps = load_captures()
    w1 = [c for c in caps.values() if c["run"].w == "1"]
    wmaj = next(c for c in caps.values() if c["run"].w == "majority")
    base = build_inputs(w1)
    prompt = prompt_inputs(wmaj, base)
    cases = {
        "100 ms (control)": (base, Config()),
        "1 ms: MAIN PREDICTION": (prompt, Config(primary="measured")),
        "1 ms, if the extra flush did not disturb the secondaries":
            (base, Config(primary="secondary")),
        "1 ms, if the primary always arrived in time, undisturbed":
            (base, Config(primary="instant")),
        "1 ms, if the primary disturbed them and never helped":
            (prompt, Config(primary="absent")),
    }
    with ProcessPoolExecutor() as pool:
        jobs = {k: pool.submit(simulate, i, c, args.reps, args.seed)
                for k, (i, c) in cases.items()}
        res = {k: j.result() for k, j in jobs.items()}
    ctrl, main_ = list(res)[:2]
    change = {k: v["stale_rate"] - res[ctrl]["stale_rate"]
              for k, v in res.items()}

    # Run-to-run spread of the measured rate, for how sharp the test can be.
    nov = [visibility.stale_rate(local_run(p))["stale_rate"] for p in
           sorted((REPO_ROOT / "measurements").glob("*__wars-w1__*"))]
    sd = float(np.std(nov, ddof=1))
    half = float(stats.t.ppf(.975, PAIRS - 1) * sd * np.sqrt(2 / PAIRS))
    e1 = early_share(pd.concat([c["d"] for c in w1]))
    em = early_share(wmaj["d"])

    pred = {"pairs": PAIRS, "seed": args.seed, "reps": args.reps,
            "control": res[ctrl], "main": res[main_],
            "change": change[main_], "change_by_case": change,
            "early_share": {"control": e1[0], "main": em[0]},
            "run_sd": sd, "expected_ci_half_width": half}
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pred, indent=2) + "\n")

    t = pd.DataFrame([{"case": k, "stale rate": f"{v['stale_rate']:.1%}",
                       "change (points)": "" if k == ctrl
                       else f"{100 * change[k]:+.1f}",
                       f"writes fresh only after {LATE_MS:g} ms":
                       f"{v['late']:.0%}", "mean commit (ms)":
                       f"{v['C_mean']:.1f}"} for k, v in res.items()])
    m, c = res[main_], res[ctrl]
    md = f"""# Prediction: primary's journalCommitInterval at 1 ms, w:1

Written before any run at 1 ms on the Mac's replica set. The git commit that
adds this file dates it. Do not edit it afterwards; the outcome goes in the
session folder. Short runs at 1 ms were made on a scratch Linux replica set to
rehearse the script; nothing from them went into the numbers below.

**With the setting at 1 ms on the primary only, {m['stale_rate']:.1%} of
majority reads on a secondary will be stale, against {c['stale_rate']:.1%} at
the default 100 ms: a fall of {-100 * change[main_]:.1f} points.** The primary rejoins the
majority, but the stale rate does not drop sharply.

{chr(10).join(table(t, {}))}

## Why the fall is small

A read is stale while the newest acknowledged write is not yet committed. With
a write every 100 ms, each millisecond off the commit time is worth about one
point. Even a primary that was always in time could only move the commit from
the slowest secondary to the second slowest, and those two often finish in the
same flush tick. That is the {res[list(res)[3]]['stale_rate']:.1%} row, the largest fall this model allows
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

`capture/run_journal_test.sh` runs {PAIRS} pairs of uncaptured 120 s runs
(100 ms and 1 ms, order swapped every pair), read path rs-secondary-majority.
Two captured runs, one per setting, come first and do not count towards the
stale rate. November runs of the same workload differ by {100 * sd:.2f} points (standard
deviation), so {PAIRS} pairs should pin the change down to about +/- {100 * half:.1f} points.

1. **Did the primary rejoin?** From the captures: among writes whose second and
   third durable reports are more than {SPLIT_MS:g} ms apart, the share committed at least
   {EARLY_MS:g} ms before the third. Only the primary can cause that. Measured so far:
   {e1[0]:.1%} under w:1, {em[0]:.1%} under w:"majority". Above 20% at 1 ms counts as
   rejoined, below 5% as not, anything between (or under {MIN_SPLIT} such writes) as
   unclear.
2. **Did the stale rate fall?** Yes if the 95% interval of the paired change
   (t, {PAIRS} pairs) lies wholly below zero.
3. **Was the size right?** The prediction holds if that interval contains
   {100 * change[main_]:+.1f} and excludes zero. It fails if the interval excludes {100 * change[main_]:+.1f}, even
   if the rate fell. An interval holding both is too wide to decide.
4. **Late writes.** Predicted share first seen fresh after {LATE_MS:g} ms:
   {c['late']:.0%} at 100 ms, {m['late']:.0%} at 1 ms. Reported, not part of the verdict.

A run counts only if the primary's flush counter agrees with its setting
(above {MIN_FLUSH_PER_S[1]} rounds a second at 1 ms, below {MAX_FLUSH_PER_S[100]} at 100 ms). The absolute rates can
shift from day to day, so the change is the prediction that is tested.

Made with `python -m wars.journal_test predict` (seed {args.seed}, {args.reps} simulated runs
per row). Numbers in full: `prediction.json`.
"""
    (OUT / "PREDICTION.md").write_text(md)
    print(md)


# -------------------------------------------------------------------- check

def flushes_per_s(run_dir: Path) -> float:
    s = [json.loads((run_dir / "provenance" / f"server_status_{x}.json")
                    .read_text()) for x in ("before", "after")]
    n = [x["wiredTiger"]["log"]["log flush operations"] for x in s]
    return (n[1] - n[0]) / ((s[1]["uptimeMillis"] - s[0]["uptimeMillis"]) / 1e3)


def check(args) -> None:
    pred = json.loads((OUT / "prediction.json").read_text())
    log = pd.read_csv(args.session / "runs.csv")
    log["run_dir"] = log["run_dir"].map(lambda p: REPO_ROOT / p)
    rows = []
    for r in log[log["kind"] == "pair"].itertuples():
        run = local_run(r.run_dir)
        v = visibility.per_write(run)
        f = flushes_per_s(r.run_dir)
        rows.append({"pair": r.pair, "interval_ms": r.interval_ms,
                     "stale_rate": visibility.stale_rate(run)["stale_rate"],
                     **visibility.stale_by_time(run),
                     "late": (v.loc[~v["censored"], "hi_send_ms"]
                              > LATE_MS).mean(),
                     "ack_p50_ms": v["ack_ms"].median(), "flushes_per_s": f,
                     "counts": MIN_FLUSH_PER_S[r.interval_ms] < f
                     < MAX_FLUSH_PER_S[r.interval_ms],
                     "run_id": r.run_dir.name})
    runs = pd.DataFrame(rows)
    runs.to_csv(args.session / "stale_rates.csv", index=False)
    wide = (runs[runs["counts"]].pivot(index="pair", columns="interval_ms",
                                       values="stale_rate")
            .reindex(columns=[1, 100]).dropna())
    diff = wide[1] - wide[100]
    pct = lambda x: f"{100 * x:+.2f}"                               # noqa: E731

    md = ["# Journal test: outcome\n",
          "Judged by the rules in `../PREDICTION.md`.\n"]
    if len(diff) < 2:
        md.append(f"Only {len(diff)} complete pair(s): no verdict on the "
                  f"stale rate.\n")
    else:
        half = stats.t.ppf(.975, len(diff) - 1) * diff.std(ddof=1) / len(diff) ** .5
        lo, hi = diff.mean() - half, diff.mean() + half
        inside = lo <= pred["change"] <= hi
        size = ("No" if not inside else "Yes" if hi < 0 else "Undecided")
        md += [f"- **Stale rate:** {wide[1].mean():.2%} at 1 ms, "
               f"{wide[100].mean():.2%} at 100 ms. Change "
               f"{pct(diff.mean())} points, 95% interval {pct(lo)} to "
               f"{pct(hi)}, from {len(diff)} pairs. Predicted "
               f"{pct(pred['change'])}.",
               f"- **Did it fall?** {'Yes' if hi < 0 else 'Not shown'}.",
               f"- **Was the size right?** {size}: the "
               f"interval {'contains' if inside else 'excludes'} the "
               f"predicted change"
               f"{' but also zero' if size == 'Undecided' else ''}."]
        if len(diff) < pred["pairs"]:
            md.append(f"- Fewer pairs than the {pred['pairs']} planned, so "
                      f"this is not the full test.")
    for r in log[log["kind"] == "capture"].itertuples():
        comp = REPO_ROOT / r.capture_dir / "decoded" / "components.csv"
        if not comp.exists():
            md.append(f"- **Capture at {r.interval_ms} ms:** not decoded.")
            continue
        d = pd.read_csv(comp)
        d = d[d["seq"] >= 50].dropna(subset=["C"])  # 50 = 5 s of warmup
        s, n = early_share(d)
        word = ("" if r.interval_ms != 1 else " Primary rejoined: " +
                ("unclear." if n < MIN_SPLIT or .05 <= s <= .2
                 else "yes." if s > .2 else "no."))
        key = "main" if r.interval_ms == 1 else "control"
        md.append(f"- **Commit ahead of the slowest secondary at "
                  f"{r.interval_ms} ms:** {s:.1%} of {n} writes that can "
                  f"tell, expected about {pred['early_share'][key]:.1%}."
                  f"{word}")
    show = runs.assign(late=[f"{x:.0%}" for x in runs["late"]],
                       slots_early=[f"{x:.1%}" for x in runs["slots_early"]],
                       **{c: [f"{x:.2%}" for x in runs[c]] for c in
                          ("stale_rate", "stale_time", "stale_time_lo",
                           "stale_time_hi")})
    md += ["", *table(show, {"ack_p50_ms": ".2f", "flushes_per_s": ".0f"}), ""]
    if not runs["counts"].all():
        md.append("Runs with counts = False had a flush rate that does not "
                  "match their setting and are left out.\n")
    (args.session / "OUTCOME.md").write_text("\n".join(md))
    print("\n".join(md))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("predict")
    p.add_argument("--reps", type=int, default=20)
    p.add_argument("--seed", type=int, default=1)
    c = sub.add_parser("check")
    c.add_argument("session", type=Path)
    args = ap.parse_args()
    {"predict": predict, "check": check}[args.cmd](args)


if __name__ == "__main__":
    main()
