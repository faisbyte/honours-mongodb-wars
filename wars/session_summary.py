#!/usr/bin/env python3
"""Rebuild the main numbers of a capture-effect session from small files only.

    python -m wars.session_summary extract results/capture_effect/<session>
        needs the raw captures. Writes rejoin_by_run.csv: how many writes of
        each captured run can show the primary rejoining, and how many do.
    python -m wars.session_summary recompute results/capture_effect/<session>
        needs only runs_measured.csv and rejoin_by_run.csv, both in git. Checks
        every number against OUTCOME.md and writes SUMMARY.md, which adds a
        check that was not in the plan: were the secondaries later at 1 ms?

What it cannot do without the raw files: rebuild the values of each run in
runs_measured.csv, which come from the read logs and the packet captures.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
from scipy import stats

from .capture_effect import by_block, direction, verdict
from .captured_pairs import REPO_ROOT, change, components
from .journal_test import early_share


def extract(session: Path) -> None:
    log, rows = pd.read_csv(session / "runs.csv"), []
    for r in log[log["kind"] == "captured"].itertuples():
        share, n = early_share(components(REPO_ROOT / r.capture_dir))
        rows.append({"block": r.block, "pair": r.pair, "interval_ms": r.interval_ms,
                     "run_id": Path(r.run_dir).name, "can_tell": n,
                     "ahead_of_slowest": round(share * n)})
    pd.DataFrame(rows).to_csv(session / "rejoin_by_run.csv", index=False)
    print(pd.DataFrame(rows).groupby("interval_ms")[["can_tell", "ahead_of_slowest"]].sum())


def f(c: dict, unit: str = "points") -> str:
    return f"{c['mean']:+.2f} {unit} ({c['lo']:+.2f} to {c['hi']:+.2f})"


def recompute(session: Path) -> None:
    runs = pd.read_csv(session / "runs_measured.csv")
    rejoin = pd.read_csv(session / "rejoin_by_run.csv")
    blocks = by_block(runs)
    c = {k: change(blocks[k]) for k in blocks}
    at100 = runs[runs["interval_ms"] == 100].pivot(
        index="block", columns="captured", values="stale_time")
    r = rejoin.groupby("interval_ms")[["can_tell", "ahead_of_slowest"]].sum()
    share = r["ahead_of_slowest"] / r["can_tell"]
    lines = [
        f"{verdict(c['difference'])}. Change with capture minus change without: "
        f"{f(c['difference'])}",
        f"the stale rate {direction(c['without'])}: {f(c['without'])}",
        f"it {direction(c['with'])}: {f(c['with'])}",
        f"{share[1]:.1%} of {r.loc[1, 'can_tell']} writes",
        f"{f(change(at100[True] - at100[False]))}"]
    for col in ("time_lo", "time_hi", "counted"):
        lines.append(f(change(by_block(runs, col)["difference"])))
    outcome = (session / "OUTCOME.md").read_text()
    wrong = [x for x in lines if x not in outcome]
    if wrong:
        raise SystemExit("[summary] not in OUTCOME.md:\n" + "\n".join(wrong))

    by = runs.groupby(["captured", "interval_ms"])["stale_time"].mean()
    late = []
    for name, col in (("second secondary, d2", "d2"), ("slowest secondary, d3", "d3"),
                      ("commit, C", "C")):
        w = runs[runs["captured"]].pivot(index="pair", columns="interval_ms", values=col)
        x = w[1] - w[100]
        half = stats.t.ppf(.9875, len(x) - 1) * x.std(ddof=1) / len(x) ** .5
        late.append(f"| {name} | {w[100].mean():.2f} | {w[1].mean():.2f} | "
                    f"{x.mean():+.2f} ({x.mean() - half:+.2f} to {x.mean() + half:+.2f}) | "
                    f"{(x > 0).sum()} of {len(x)} |")
    md = ["# Rebuilt from the small files\n",
          "Made with `python -m wars.session_summary recompute`. Every interval and",
          "share in points 1 to 5 of `OUTCOME.md` was rebuilt from",
          "`runs_measured.csv` and `rejoin_by_run.csv` and is the same.\n",
          "| stale rate by time | 100 ms | 1 ms | change, 95% interval | pairs that fell |",
          "|---|---|---|---|---|",
          *[f"| {name} | {by[k, 100]:.2f}% | {by[k, 1]:.2f}% | {f(c[col])} | "
            f"{(blocks[col] < 0).sum()} of {len(blocks)} |"
            for name, k, col in (("without capture", False, "without"),
                                 ("with capture", True, "with"))],
          "", f"Commits ahead of the slowest secondary: {share[100]:.1%} of "
          f"{r.loc[100, 'can_tell']} writes at 100 ms, {share[1]:.1%} of "
          f"{r.loc[1, 'can_tell']} at 1 ms.\n",
          "## Were the secondaries later? A check outside the plan\n",
          "Not in `../PLAN.md`, and done after the outcome was known. Captured",
          "runs, mean durable-report and commit times in ms, 97.5% intervals.\n",
          "| | 100 ms | 1 ms | change | pairs later |", "|---|---|---|---|---|",
          *late, ""]
    (session / "SUMMARY.md").write_text("\n".join(md))
    print("\n".join(md))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "recompute"])
    ap.add_argument("session", type=Path)
    args = ap.parse_args()
    {"extract": extract, "recompute": recompute}[args.cmd](args.session)


if __name__ == "__main__":
    main()
