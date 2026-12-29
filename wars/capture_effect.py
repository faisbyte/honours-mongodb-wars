#!/usr/bin/env python3
"""Does packet capture change the effect of journalCommitInterval 1 ms?

    python -m wars.capture_effect predict
        writes results/capture_effect/PLAN.md and prediction.json. Run and
        committed BEFORE the first run; refuses to overwrite.
    python -m wars.capture_effect check results/capture_effect/<session>
        compares a session of PLAN=capture_effect capture/run_journal_test.sh.

A block is one captured and one uncaptured pair, a pair is one 100 ms and one
1 ms run. Whether a run counts is decided by wars.captured_pairs quality.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .captured_pairs import (DEC, MIN_SLOTS, REPO_ROOT, change, components,
                             counts, measure, paired)
from .journal_test import MIN_SPLIT, early_share, sorted_rd
from .predict import table

OUT = REPO_ROOT / "results" / "capture_effect"
CAPTURED = (REPO_ROOT / "results" / "captured_pairs" / "20261228T134528Z"
            / "runs_measured.csv")
BLOCKS = 12
MAX_REPEATS = 6
MARGIN = 0.5       # points: the difference the test has to be able to see


def power(n: int, sd: float, diff: float = MARGIN) -> float:
    """Chance that a two-sided 5% paired t test on n blocks sees diff."""
    t, nc = stats.t.ppf(.975, n - 1), diff / (sd / n ** .5)
    return float(1 - stats.nct.cdf(t, n - 1, nc) + stats.nct.cdf(-t, n - 1, nc))


def blocks_needed(sd: float, want: float) -> int:
    return next(n for n in range(3, 200) if power(n, sd) >= want)


def within_margin(n: int, sd: float) -> float:
    """Chance that the 95% interval fits inside +/- MARGIN if there is no
    difference at all."""
    rng = np.random.default_rng(1)
    m = rng.normal(0, sd / n ** .5, 200_000)
    s = sd * np.sqrt(rng.chisquare(n - 1, 200_000) / (n - 1))
    half = stats.t.ppf(.975, n - 1) * s / n ** .5
    return float((np.abs(m) + half < MARGIN).mean())


def by_block(runs: pd.DataFrame, col: str = "stale_time") -> pd.DataFrame:
    """One row per complete block: the 1 ms change with and without capture,
    and the difference (with minus without). A pair with a run that does not
    count is left out; only one pair of each kind per block can count."""
    ok = runs[runs.groupby("pair")["counts"].transform("all")
              & (runs.groupby("pair")["interval_ms"].transform("nunique") == 2)]
    w = ok.pivot(index=["block", "captured"], columns="interval_ms", values=col)
    d = (w[1] - w[100]).unstack("captured").reindex(columns=[True, False]).dropna()
    d.columns = ["with", "without"]
    return d.assign(difference=d["with"] - d["without"])


def direction(c: dict) -> str:
    return "rose" if c["lo"] > 0 else "fell" if c["hi"] < 0 else "undecided"


def verdict(diff: dict) -> str:
    """The rule of PLAN.md for the 95% interval of the difference."""
    inside = -MARGIN < diff["lo"] and diff["hi"] < MARGIN
    zero = diff["lo"] <= 0 <= diff["hi"]
    if inside:
        return ("no difference as large as 0.5" if zero
                else "a difference, but smaller than 0.5")
    return "undecided" if zero else "capture changes the effect"


# ------------------------------------------------------------------ predict

def predict(args) -> None:
    path = OUT / "prediction.json"
    if path.exists():
        raise SystemExit(f"[capture] {path} exists. A prediction is written once.")
    log = pd.read_csv(DEC)
    log = log[log["kind"] == "pair"].reset_index(drop=True)
    with ProcessPoolExecutor(4) as pool:
        got = pd.DataFrame(pool.map(measure, [REPO_ROOT / p for p in log["run_dir"]]))
    first = pd.concat([log[["pair", "interval_ms"]], got], axis=1)
    second = pd.read_csv(CAPTURED)
    sd = {}
    for name, d in (("without", first), ("with", second)):
        w = d.pivot(index="pair", columns="interval_ms", values="stale_time")
        sd[name] = float((w[1] - w[100]).std(ddof=1))
    spread = {"quiet": sd["with"] * 2 ** .5,
              "expected": (sd["with"] ** 2 + sd["without"] ** 2) ** .5,
              "noisy": sd["without"] * 2 ** .5}
    with_, without = paired(second, "stale_time"), paired(first, "stale_time")
    pred = {"blocks": BLOCKS, "max_repeats": MAX_REPEATS, "margin": MARGIN,
            "min_slots_early": MIN_SLOTS,
            "predicted_difference": 0.0,
            "predicted_change_each": with_["mean"],
            "difference_if_capture_explained_both_sessions":
                with_["mean"] - without["mean"],
            "sd_of_paired_change": sd, "earlier_changes":
                {"with": with_, "without": without},
            "design": {k: {"sd_difference": s,
                           "blocks_for_80%": blocks_needed(s, .8),
                           "blocks_for_90%": blocks_needed(s, .9),
                           "power": power(BLOCKS, s),
                           "within_margin_if_none": within_margin(BLOCKS, s),
                           "half_width": float(stats.t.ppf(.975, BLOCKS - 1)
                                               * s / BLOCKS ** .5)}
                       for k, s in spread.items()}}
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pred, indent=2) + "\n")
    (OUT / "PLAN.md").write_text(plan(pred))
    print(plan(pred))


def plan(p: dict) -> str:
    sd, d, e = p["sd_of_paired_change"], p["design"], p["earlier_changes"]
    each = p["predicted_change_each"]
    alt = p["difference_if_capture_explained_both_sessions"]
    pct = lambda x: "over 99%" if x > .99 else f"{x:.0%}"  # noqa: E731
    row = lambda k, what: (  # noqa: E731
        f"| {what} | {d[k]['sd_difference']:.2f} | {d[k]['blocks_for_80%']} | "
        f"{d[k]['blocks_for_90%']} | {pct(d[k]['power'])} | "
        f"{pct(d[k]['within_margin_if_none'])} |")
    return f"""# Plan and prediction: does packet capture change the 1 ms effect?

Written before any run of this test. The git commit that adds this file dates
it. Do not edit it afterwards; the outcome goes in the session folder.

## Question

On 28 December the primary's `journalCommitInterval` was set to 1 ms in two
sessions. Without packet capture the stale rate by time rose by {e['without']['mean']:.2f}
points; with capture it fell by {-e['with']['mean']:.2f}. The sessions also differed in where the
harness was started and in how many reads were skipped, so capture may or may
not be the reason. Here both kinds of pair run in one session, started the same
way.

The number tested is **the difference between the two effects**: the change
from 100 ms to 1 ms with capture, minus the same change without capture.

## Prediction

**Capture does not change the effect by 0.5 points or more. The difference will
be about 0, and the stale rate will fall by about {-each:.1f} points at 1 ms both with
and without capture.**

Why: the fall seen with capture matched the earlier commits and the model,
which knows nothing about capture. The first session, which rose, had many slow
reads just after writes, and this plan rejects runs like that.

This could well be wrong. If capture alone explained why the two sessions
disagree, the difference would be about {alt:+.1f} points. In the first session the
one captured pair did not rise while the uncaptured pairs did, which points
that way.

## Main measure

**Stale rate by time** (`stale_time` in `wars/visibility.py`, midpoint of its
two bounds), as in `results/captured_pairs/PLAN.md`. The counted rate is
reported and decides nothing.

## Design

- {p['blocks']} blocks. Each block has one captured pair and one uncaptured pair, next to
  each other in time. Each pair has one 100 ms and one 1 ms run of 120 s. In
  all {2 * p['blocks']} pairs, {4 * p['blocks']} runs.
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

The change within a pair varied with a standard deviation of {sd['with']:.2f} points in
the captured pairs and {sd['without']:.2f} in the first session. The difference between two
effects varies more than either one. Blocks needed to detect a true difference
of {p['margin']} points (two-sided 5% t test on the block differences):

| if the pairs vary like | SD of the difference | blocks for 80% | blocks for 90% | chance with {p['blocks']} blocks | chance the interval fits inside +/- {p['margin']} if there is no difference |
|---|---|---|---|---|---|
{row('quiet', 'the captured session, both kinds')}
{row('expected', 'each kind did before')}
{row('noisy', 'the first session, both kinds')}

{p['blocks']} blocks, so {2 * p['blocks']} pairs, are used: enough for about 90% on the middle row and
still about 80% if every pair varies as much as in the first session. These
standard deviations come from 6 pairs each, so they are rough. The number of
blocks is fixed; it is not changed after looking at results.

## Which runs count

The same rule as the captured pairs, for both kinds of run:

- **At least {p['min_slots_early']:.0%} of the read slots in the first 12 ms after a write must hold a
  read.**
- The primary's flush counter must match the setting: above 200 rounds a second
  at 1 ms, below 20 at 100 ms.
- If either run of a pair fails, the pair is dropped and repeated at once in
  the same order. This is decided from these two numbers only, before any stale
  rate is looked at. After {p['max_repeats']} repeats in all, the next failure ends the
  session. With fewer than {p['blocks']} complete blocks there is no verdict.
- The outcome lists how many pairs of each kind were dropped. If capture itself
  causes slow reads, that is where it shows.

## How it will be judged

95% t intervals over the {p['blocks']} blocks. With {p['blocks']} blocks the main one should be about
+/- {d['quiet']['half_width']:.1f} to {d['noisy']['half_width']:.1f} points wide on each side.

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
"""


# -------------------------------------------------------------------- check

def check(args) -> None:
    pred = json.loads((OUT / "prediction.json").read_text())
    log = pd.read_csv(args.session / "runs.csv")
    log["captured"] = log["kind"] == "captured"
    with ProcessPoolExecutor(4) as pool:
        got = pd.DataFrame(pool.map(measure, [REPO_ROOT / p for p in log["run_dir"]]))
    runs = pd.concat([log[["block", "pair", "captured", "interval_ms"]], got], axis=1)
    runs["counts"] = [counts(r.slots_early, r.flushes_per_s, r.interval_ms)
                      for r in runs.itertuples()]
    parts = {}
    for i in runs.index[runs["captured"]]:
        parts[i] = d = components(REPO_ROOT / log.loc[i, "capture_dir"])
        s = sorted_rd(d)
        runs.loc[i, ["d2", "d3", "C"]] = s[:, 1].mean(), s[:, 2].mean(), d["C"].mean()
    runs.to_csv(args.session / "runs_measured.csv", index=False)

    pairs = runs.groupby("pair").agg(captured=("captured", "first"),
                                     ok=("counts", "all"), n=("counts", "size"))
    bad = pairs[~(pairs["ok"] & (pairs["n"] == 2))]
    blocks = by_block(runs)
    n = len(blocks)
    md = ["# Does packet capture change the 1 ms effect: outcome\n",
          "Judged by the rules in `../PLAN.md`.\n",
          f"Complete blocks: {n} of {pred['blocks']}. Pairs dropped: "
          f"{int(bad['captured'].sum())} captured, "
          f"{int((~bad['captured']).sum())} uncaptured.\n"]
    if n >= 2:
        f = lambda c, u="points": f"{c['mean']:+.2f} {u} ({c['lo']:+.2f} to {c['hi']:+.2f})"  # noqa: E731
        c = {k: change(blocks[k]) for k in blocks}
        if n < pred["blocks"]:
            md.append(f"**Fewer than {pred['blocks']} complete blocks: no verdict.** "
                      f"What follows is description only.\n")
        used = runs[runs["block"].isin(blocks.index)
                    & ~runs["pair"].isin(bad.index)]
        e, k = early_share(pd.concat([parts[i] for i in used.index
                                      if used.loc[i, "captured"]
                                      and used.loc[i, "interval_ms"] == 1]))
        back = ("unclear" if k < MIN_SPLIT or .05 <= e <= .2
                else "yes" if e > .2 else "no")
        at100 = used[used["interval_ms"] == 100].pivot(
            index="block", columns="captured", values="stale_time")
        md += [f"1. **Does capture change the effect?** "
               f"{verdict(c['difference'])}. Change with capture minus change "
               f"without: {f(c['difference'])}. Predicted about 0.",
               f"2. **Without capture** the stale rate {direction(c['without'])}: "
               f"{f(c['without'])}. Predicted {pred['predicted_change_each']:+.2f}.",
               f"3. **With capture** it {direction(c['with'])}: {f(c['with'])}. "
               f"Predicted {pred['predicted_change_each']:+.2f}.",
               f"4. **Did the primary rejoin?** {back}: {e:.1%} of {k} writes "
               f"that can tell (captured runs).",
               f"5. **Captured minus uncaptured at 100 ms:** "
               f"{f(change(at100[True] - at100[False]))}.", "",
               "The difference in 1 by other measures: " + ", ".join(
                   f"{name} {f(change(by_block(runs, col)['difference']))}"
                   for name, col in (("lower bound", "time_lo"),
                                     ("upper bound", "time_hi"),
                                     ("counted rate", "counted"))) + ".", "",
               *table(blocks.reset_index(), {x: "+.2f" for x in blocks}), ""]
    show = runs.assign(slots_early=[f"{x:.1%}" for x in runs["slots_early"]])
    md += [*table(show, {x: ".2f" for x in ("stale_time", "time_lo", "time_hi",
                                            "counted", "d2", "d3", "C")}
                  | {"flushes_per_s": ".0f"}), ""]
    (args.session / "OUTCOME.md").write_text("\n".join(md))
    print("\n".join(md))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("predict")
    sub.add_parser("check").add_argument("session", type=Path)
    args = ap.parse_args()
    {"predict": predict, "check": check}[args.cmd](args)


if __name__ == "__main__":
    main()
