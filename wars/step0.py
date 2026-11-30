#!/usr/bin/env python3
"""Step 0: end-to-end distributions from the existing re-collects.

These frame the component model but cannot split it: on direct secondaries
we see F+A (fetch + apply), on rs-secondary-majority we see C+B (commit +
the commit point reaching the secondary, plus its snapshot step). Step 1
separates them with packet captures.

Outputs, in results/step0/<stamp>/:
    per_write.csv        one row per (version, run, write): ack and the
                         visibility interval on that run's read path
    acks.csv             write ack latency per write, every cell
    stale_rates.csv      measured stale rate per run (findings definition)
    summary.csv          percentiles of every quantity, per version
    model_check.csv      stale rate predicted from the per-write visibility
                         intervals vs measured, for rs-secondary-majority w:1
    fig0a..fig0e *.png   see STEP0.md
    STEP0.md             what each figure shows and the headline numbers

Usage:
    python -m wars.step0                      # every version in sources.yaml
    python -m wars.step0 --versions 8.3.7
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import sources, visibility
from .plotting import (VERSION_STYLE, ecdf_band, ecdf_line, finish, new_axes,
                       save)

REPO_ROOT = Path(__file__).resolve().parent.parent
SECONDARIES = ["direct-27018", "direct-27019", "direct-27020"]
NODE_COLOURS = {"direct-27017": "#7f7f7f", "direct-27018": "#1f77b4",
                "direct-27019": "#2ca02c", "direct-27020": "#d62728"}
WC_COLOURS = {"1": "#1f77b4", "2": "#d62728", "3": "#2ca02c",
              "majority": "#ff7f0e"}


def pct(s: pd.Series, q: float) -> float:
    s = s.dropna()
    return round(float(s.quantile(q)), 3) if len(s) else np.nan


def collect(versions: list[str]):
    per_write, acks, stale = [], [], []
    for ver in versions:
        runs = sources.plan_runs(ver)
        print(f"[step0] {ver}: {len(runs)} runs")
        for run in runs:
            acks.append(visibility.ack_table(run))
            stale.append(visibility.stale_rate(run))
            # Linearizable reads cannot keep up with the read grid, so their
            # visibility intervals are too wide to mean anything here.
            if run.target != "rs-primary-linearizable":
                per_write.append(visibility.per_write(run))
    return (pd.concat(per_write, ignore_index=True),
            pd.concat(acks, ignore_index=True), pd.DataFrame(stale))


def summarise(pw: pd.DataFrame, acks: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (ver, w, tgt), s in pw.groupby(["version", "w", "target"]):
        ok = s[~s["censored"]]
        rows.append({
            "version": ver, "quantity": "visibility_from_send", "w": w,
            "target": tgt, "writes": len(s),
            "censored": round(s["censored"].mean(), 4),
            "fresh_at_first_read": round(s["fresh_at_first_read"].mean(), 3),
            "lo_p50": pct(ok["lo_send_ms"], .5), "hi_p50": pct(ok["hi_send_ms"], .5),
            "lo_p90": pct(ok["lo_send_ms"], .9), "hi_p90": pct(ok["hi_send_ms"], .9),
            "lo_p99": pct(ok["lo_send_ms"], .99), "hi_p99": pct(ok["hi_send_ms"], .99),
            "width_p50": pct(ok["width_ms"], .5),
            "regressions_per_write": round(s["regressions"].mean(), 4),
        })
    # Linearizable readers slow the writer (findings, Figure 4), so their cells
    # are left out of the ack distributions.
    plain = acks[acks["target"] != "rs-primary-linearizable"]
    for (ver, w), s in plain.groupby(["version", "w"]):
        rows.append({"version": ver, "quantity": "ack", "w": w,
                     "target": "all cells", "writes": len(s),
                     "hi_p50": pct(s["ack_ms"], .5), "hi_p90": pct(s["ack_ms"], .9),
                     "hi_p99": pct(s["ack_ms"], .99)})
    return pd.DataFrame(rows)


def model_check(pw: pd.DataFrame, stale: pd.DataFrame) -> pd.DataFrame:
    """Predict each run's stale rate from its own per-write intervals.

    A read between ack_k and ack_{k+1} is stale iff it starts before V_k.
    Reads are spread uniformly in time, so the stale share is
    sum_k clip(V_k - ack_k, 0, gap_k) / sum_k gap_k, with gap_k the time from
    ack_k to ack_{k+1}. Using the lower and upper bounds of V_k gives bounds
    on the prediction; the measured rate should fall between them.
    """
    rows = []
    for rid, s in pw.groupby("run_id"):
        s = s.dropna(subset=["next_ack_ms"])
        gap = (s["next_ack_ms"] - s["ack_ms"]).clip(lower=0)
        lo = (s["lo_ack_ms"]).clip(lower=0).clip(upper=gap)
        hi = (s["hi_ack_ms"].fillna(gap)).clip(lower=0).clip(upper=gap)
        meas = stale[stale["run_id"] == rid].iloc[0]
        rows.append({"version": s["version"].iloc[0], "run_id": rid,
                     "w": s["w"].iloc[0], "target": s["target"].iloc[0],
                     "predicted_lo": lo.sum() / gap.sum(),
                     "predicted_hi": hi.sum() / gap.sum(),
                     "measured": meas["stale_rate"]})
    out = pd.DataFrame(rows)
    out["inside"] = ((out["measured"] >= out["predicted_lo"] - 1e-4)
                     & (out["measured"] <= out["predicted_hi"] + 1e-4))
    return out


# ---------------------------------------------------------------- figures

def fig_fa(pw: pd.DataFrame, versions: list[str], out: Path) -> None:
    """F+A per secondary: from send to visible on a direct local read."""
    fig, axes = new_axes(len(versions))
    for ax, ver in zip(axes, versions):
        sub = pw[(pw["version"] == ver) & (pw["w"] == "1")
                 & pw["target"].str.startswith("direct-") & ~pw["censored"]]
        for tgt in ["direct-27017"] + SECONDARIES:
            s = sub[sub["target"] == tgt]
            if len(s):
                ecdf_band(ax, s["lo_send_ms"], s["hi_send_ms"],
                          NODE_COLOURS[tgt],
                          f"{tgt}{' (primary)' if tgt.endswith('17') else ''}")
        finish(ax, f"MongoDB {ver}: F + A per node (w:1, local read)",
               "visible after write sent (ms, log)", xlim=(0.05, 5))
    save(fig, out / "fig0a_fa_per_secondary.png")


def fig_cb(pw: pd.DataFrame, acks: pd.DataFrame, versions: list[str],
           out: Path) -> None:
    """C+B against the ack distributions it should relate to."""
    fig, axes = new_axes(len(versions))
    for ax, ver in zip(axes, versions):
        s = pw[(pw["version"] == ver) & (pw["w"] == "1")
               & (pw["target"] == "rs-secondary-majority") & ~pw["censored"]]
        ecdf_band(ax, s["lo_send_ms"], s["hi_send_ms"], "#9467bd",
                  "C + B: majority read on a secondary (w:1)")
        a = acks[(acks["version"] == ver)
                 & (acks["target"] == "rs-primary-local")]
        for w in ["1", "2", "3", "majority"]:
            x = a.loc[a["w"] == w, "ack_ms"]
            if len(x):
                ecdf_line(ax, x, WC_COLOURS[w], f"ack w:{w}", ls="--")
        finish(ax, f"MongoDB {ver}: commit chain vs acknowledgements",
               "ms after write sent (log)", xlim=(0.2, 40))
    save(fig, out / "fig0b_cb_vs_acks.png")


def fig_hist(pw: pd.DataFrame, acks: pd.DataFrame, versions: list[str],
             out: Path) -> None:
    """Fine bins, to show the steps (flush timing) the ECDFs hint at."""
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(versions), 1, figsize=(9, 3.2 * len(versions)),
                             squeeze=False, sharex=True)
    bins = np.arange(0, 25.25, 0.25)
    for ax, ver in zip(axes[:, 0], versions):
        s = pw[(pw["version"] == ver) & (pw["w"] == "1")
               & (pw["target"] == "rs-secondary-majority") & ~pw["censored"]]
        a = acks[(acks["version"] == ver) & (acks["w"] == "majority")
                 & (acks["target"] == "rs-primary-local")]
        ax.hist(s["hi_send_ms"], bins=bins, alpha=0.55, color="#9467bd",
                label="C + B upper bound (w:1, majority read)")
        ax.hist(a["ack_ms"], bins=bins, alpha=0.55, color="#ff7f0e",
                label='ack w:"majority"')
        ax.set_title(f"MongoDB {ver}", fontsize=10, loc="left")
        ax.set_ylabel("writes per 0.25 ms")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    axes[-1, 0].set_xlabel("ms after write sent")
    save(fig, out / "fig0c_hist_steps.png")


def fig_drift(pw: pd.DataFrame, acks: pd.DataFrame, versions: list[str],
              out: Path) -> None:
    """Component against time in the run: drift, or periodic flush effects."""
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(versions), 2, figsize=(13, 3.2 * len(versions)),
                             squeeze=False)
    for row, ver in zip(axes, versions):
        panels = [
            (pw[(pw["version"] == ver) & (pw["w"] == "1")
                & (pw["target"] == "rs-secondary-majority") & ~pw["censored"]],
             "hi_send_ms", "C + B upper bound (w:1)"),
            (acks[(acks["version"] == ver) & (acks["w"] == "majority")
                  & (acks["target"] == "rs-primary-local")],
             "ack_ms", 'ack w:"majority"'),
        ]
        for ax, (s, col, label) in zip(row, panels):
            for i, (rid, r) in enumerate(s.groupby("run_id")):
                r = r.sort_values("t_in_run_s")
                ax.scatter(r["t_in_run_s"], r[col], s=3, alpha=0.35,
                           label=f"round {i + 1}")
                ax.plot(r["t_in_run_s"], r[col].rolling(50, center=True).median(),
                        lw=1.2)
            ax.set_title(f"MongoDB {ver}: {label}", fontsize=10, loc="left")
            ax.set_xlabel("time in run (s)")
            ax.set_ylabel("ms")
            ax.set_ylim(0, 25)
            ax.grid(alpha=0.3)
            ax.legend(fontsize=7, markerscale=3)
    save(fig, out / "fig0d_drift.png")


def fig_versions(pw: pd.DataFrame, acks: pd.DataFrame, versions: list[str],
                 out: Path) -> None:
    """The same end-to-end quantities, both versions on one axis."""
    fig, axes = new_axes(2)
    for ver in versions:
        st = VERSION_STYLE.get(ver, "-")
        s = pw[(pw["version"] == ver) & (pw["w"] == "1")
               & pw["target"].isin(SECONDARIES) & ~pw["censored"]]
        ecdf_line(axes[0], s["hi_send_ms"], "#1f77b4",
                  f"F + A, all secondaries pooled, {ver}", ls=st)
        s = pw[(pw["version"] == ver) & (pw["w"] == "1")
               & (pw["target"] == "rs-secondary-majority") & ~pw["censored"]]
        ecdf_line(axes[1], s["hi_send_ms"], "#9467bd", f"C + B, {ver}", ls=st)
        a = acks[(acks["version"] == ver) & (acks["w"] == "majority")
                 & (acks["target"] == "rs-primary-local")]
        ecdf_line(axes[1], a["ack_ms"], "#ff7f0e", f'ack w:"majority", {ver}',
                  ls=st)
    finish(axes[0], "Data reaching the secondaries (upper bounds)",
           "ms after write sent (log)", xlim=(0.1, 5))
    finish(axes[1], "Commit chain (upper bounds)", "ms after write sent (log)",
           xlim=(1, 40))
    save(fig, out / "fig0e_versions.png")


# ---------------------------------------------------------------- report

def write_report(out: Path, summ: pd.DataFrame, mc: pd.DataFrame,
                 versions: list[str]) -> None:
    def row(ver, q, w, tgt):
        r = summ[(summ["version"] == ver) & (summ["quantity"] == q)
                 & (summ["w"] == w) & (summ["target"] == tgt)]
        return r.iloc[0] if len(r) else None

    lines = ["# Step 0: end-to-end distributions\n",
             f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC}. "
             "All times in ms from when the write was sent. Visibility is an "
             "interval: `lo` is the start of the last read that was still "
             "stale, `hi` the end of the first fresh read.\n",
             "| version | quantity | lo p50 | hi p50 | hi p90 | hi p99 | "
             "fresh at first read | width p50 |",
             "|---|---|---|---|---|---|---|---|"]
    for ver in versions:
        for tgt in SECONDARIES:
            r = row(ver, "visibility_from_send", "1", tgt)
            if r is not None:
                lines.append(f"| {ver} | F+A {tgt} | {r.lo_p50} | {r.hi_p50} | "
                             f"{r.hi_p90} | {r.hi_p99} | "
                             f"{r.fresh_at_first_read} | {r.width_p50} |")
        r = row(ver, "visibility_from_send", "1", "rs-secondary-majority")
        if r is not None:
            lines.append(f"| {ver} | C+B (w:1, majority read) | {r.lo_p50} | "
                         f"{r.hi_p50} | {r.hi_p90} | {r.hi_p99} | "
                         f"{r.fresh_at_first_read} | {r.width_p50} |")
        for w in ["1", "2", "3", "majority"]:
            r = row(ver, "ack", w, "all cells")
            if r is not None:
                lines.append(f"| {ver} | ack w:{w} | | {r.hi_p50} | {r.hi_p90} "
                             f"| {r.hi_p99} | | |")
    lines += ["",
              "## Consistency check: predicted vs measured stale rate\n",
              "For `rs-secondary-majority` under w:1, the stale rate predicted "
              "from each run's own per-write visibility intervals, against the "
              "rate measured from the reads. If the interval logic is right the "
              "measured rate falls inside the predicted bounds.\n",
              "| version | run | predicted lo | predicted hi | measured | inside |",
              "|---|---|---|---|---|---|"]
    sel = mc[(mc["target"] == "rs-secondary-majority") & (mc["w"] == "1")]
    for _, r in sel.iterrows():
        lines.append(f"| {r.version} | {r.run_id} | {r.predicted_lo:.4f} | "
                     f"{r.predicted_hi:.4f} | {r.measured:.4f} | {r.inside} |")
    lines += ["",
              "## Figures\n",
              "- `fig0a_fa_per_secondary.png`: F + A per node, band between "
              "the lower- and upper-bound ECDFs. The primary is the reference.",
              "- `fig0b_cb_vs_acks.png`: C + B against the w:1/2/3/majority "
              "ack ECDFs. If C+B sits just right of the majority ack, the "
              "commit point reaches secondaries soon after the primary "
              "commits (small B).",
              "- `fig0c_hist_steps.png`: 0.25 ms bins of C + B and the "
              "majority ack, to see the steps.",
              "- `fig0d_drift.png`: both quantities against time in the run, "
              "with a 50-write rolling median, per round.",
              "- `fig0e_versions.png`: 8.3.7 against 7.0.45.",
              "",
              "## What Step 0 cannot tell you\n",
              "- F and A are not separable, nor C, B and the snapshot step.",
              "- rs-secondary-majority does not record which secondary served "
              "each read, so C+B is a mixture over the three secondaries.",
              "- Each read path was measured in its own run, so there is no "
              "per-write joint distribution across secondaries and no "
              "independence test. Step 1's packet captures give both."]
    (out / "STEP0.md").write_text("\n".join(lines) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--versions", nargs="*", default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    versions = args.versions or sources.all_versions()
    out = args.out or (REPO_ROOT / "results" / "step0" /
                       f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}")
    out.mkdir(parents=True, exist_ok=True)

    pw, acks, stale = collect(versions)
    pw.to_csv(out / "per_write.csv", index=False)
    acks.to_csv(out / "acks.csv", index=False)
    stale.to_csv(out / "stale_rates.csv", index=False)
    summ = summarise(pw, acks)
    summ.to_csv(out / "summary.csv", index=False)
    mc = model_check(pw, stale)
    mc.to_csv(out / "model_check.csv", index=False)

    fig_fa(pw, versions, out)
    fig_cb(pw, acks, versions, out)
    fig_hist(pw, acks, versions, out)
    fig_drift(pw, acks, versions, out)
    fig_versions(pw, acks, versions, out)
    write_report(out, summ, mc, versions)
    print((out / "STEP0.md").read_text())
    print(f"[step0] wrote {out}")


if __name__ == "__main__":
    main()
