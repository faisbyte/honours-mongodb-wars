#!/usr/bin/env python3
"""Step 1: plot the per-write components from one or more captures.

Reads decoded/components.csv from each capture folder (run wars.pcap and
wars.components first, or pass --decode to do both here).

Outputs, in results/step1/<stamp>/:
    fig1a_components_ecdf.png   ECDF of every component, one line per secondary
    fig1b_hist.png              0.25 ms bins of Rd per secondary, C and ack
    fig1c_independence.png      Rd_i against Rd_j for the same write
    fig1d_time.png              C and Rd against time in the capture
    fig1e_sum_check.png         C from the components (joint and independent
                                resampling) against C seen on the wire
    correlations.csv            Spearman correlation of each component pair
    summary.csv                 percentiles per component
    STEP1.md

Usage:
    python -m wars.step1 captures/<run1> captures/<run2> --decode
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import components, pcap
from .plotting import ecdf_band, ecdf_line, finish, save

REPO_ROOT = Path(__file__).resolve().parent.parent
NODE_COLOURS = {"27018": "#1f77b4", "27019": "#2ca02c", "27020": "#d62728"}
COMPONENTS = [("F", "oplog entry reaches i"),
              ("Ra", "i's 'applied' report reaches primary"),
              ("Rw", "i's 'written' report reaches primary"),
              ("Rd", "i's 'durable' report reaches primary"),
              ("B", "commit point reaches i"),
              ("Vhi", "first fresh majority read on i (upper bound)")]


def decode(capture_dir: Path) -> None:
    tables = pcap.parse(capture_dir)
    out = capture_dir / "decoded"
    out.mkdir(exist_ok=True)
    for k, df in tables.items():
        df.to_parquet(out / f"{k.lstrip('_')}.parquet", index=False)
    print(tables["_stats"].to_string(index=False))
    df = components.per_write(capture_dir)
    df.to_csv(out / "components.csv", index=False)


def load(dirs: list[Path]) -> pd.DataFrame:
    frames = []
    for d in dirs:
        df = pd.read_csv(d / "decoded" / "components.csv")
        df["capture"] = d.name
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def secondaries(df: pd.DataFrame) -> list[str]:
    return sorted({c.split("_", 1)[1] for c in df.columns if c.startswith("F_")})


def fig_ecdf(df, secs, out):
    present = [(c, t) for c, t in COMPONENTS
               if any(df.get(f"{c}_{n}", pd.Series(dtype=float)).notna().any()
                      for n in secs)]
    n = len(present) + 1
    cols = 3
    rows = int(np.ceil(n / cols))
    fig, axes = plt.subplots(rows, cols, figsize=(6.2 * cols, 4.2 * rows),
                             squeeze=False)
    axes = axes.ravel()
    for ax, (c, title) in zip(axes, present):
        for node in secs:
            col = f"{c}_{node}"
            if c == "Vhi" and f"Vlo_{node}" in df:
                ecdf_band(ax, df[f"Vlo_{node}"], df[col], NODE_COLOURS.get(node),
                          node)
            elif col in df:
                ecdf_line(ax, df[col], NODE_COLOURS.get(node), node)
        finish(ax, f"{c}: {title}", "ms after write sent (log)")
    ax = axes[len(present)]
    for col, colour, label in (("ack", "#7f7f7f", "ack"),
                               ("d2", "#9467bd", "d2: 2nd durable report"),
                               ("C", "#ff7f0e", "C: commit point leaves primary")):
        ecdf_line(ax, df[col], colour, label)
    finish(ax, "Once per write", "ms after write sent (log)")
    for ax in axes[n:]:
        ax.axis("off")
    save(fig, out / "fig1a_components_ecdf.png")


def fig_hist(df, secs, out):
    bins = np.arange(0, 25.25, 0.25)
    series = [(f"Rd_{n}", NODE_COLOURS.get(n), f"Rd {n}") for n in secs]
    series += [("C", "#ff7f0e", "C"), ("ack", "#7f7f7f", "ack")]
    fig, axes = plt.subplots(len(series), 1, figsize=(9, 1.8 * len(series)),
                             sharex=True, squeeze=False)
    for ax, (col, colour, label) in zip(axes[:, 0], series):
        if col in df:
            ax.hist(df[col].dropna(), bins=bins, color=colour, alpha=0.75)
        ax.set_ylabel(label, fontsize=8)
        ax.grid(alpha=0.3)
    axes[-1, 0].set_xlabel("ms after write sent")
    save(fig, out / "fig1b_hist.png")


def fig_independence(df, secs, out):
    pairs = [(a, b) for i, a in enumerate(secs) for b in secs[i + 1:]]
    fig, axes = plt.subplots(2, max(len(pairs), 1), figsize=(5 * len(pairs), 9),
                             squeeze=False)
    corr = []
    for k, (a, b) in enumerate(pairs):
        for row, comp in enumerate(("F", "Rd")):
            x, y = df[f"{comp}_{a}"], df[f"{comp}_{b}"]
            ok = x.notna() & y.notna()
            ax = axes[row, k]
            ax.scatter(x[ok], y[ok], s=4, alpha=0.35)
            lim = [min(x[ok].min(), y[ok].min()), max(x[ok].max(), y[ok].max())] \
                if ok.any() else [0, 1]
            ax.plot(lim, lim, color="grey", lw=0.8)
            rho = x[ok].corr(y[ok], method="spearman") if ok.sum() > 2 else np.nan
            corr.append({"component": comp, "a": a, "b": b, "n": int(ok.sum()),
                         "spearman": rho})
            ax.set_title(f"{comp}: {a} vs {b}, Spearman {rho:.2f}", fontsize=9,
                         loc="left")
            ax.set_xlabel(f"{comp}_{a} (ms)")
            ax.set_ylabel(f"{comp}_{b} (ms)")
            ax.grid(alpha=0.3)
    save(fig, out / "fig1c_independence.png")
    return pd.DataFrame(corr)


def fig_time(df, secs, out):
    fig, axes = plt.subplots(len(secs) + 1, 1, figsize=(12, 2.2 * (len(secs) + 1)),
                             sharex=True, squeeze=False)
    for ax, col in zip(axes[:, 0], ["C"] + [f"Rd_{n}" for n in secs]):
        for cap, s in df.groupby("capture"):
            ax.scatter(s["t_in_capture_s"], s[col], s=3, alpha=0.4, label=cap)
        ax.set_ylabel(f"{col} (ms)", fontsize=8)
        ax.set_ylim(0, 25)
        ax.grid(alpha=0.3)
    axes[0, 0].legend(fontsize=6, markerscale=3)
    axes[-1, 0].set_xlabel("time in capture (s)")
    save(fig, out / "fig1d_time.png")


def second_smallest(a: np.ndarray) -> np.ndarray:
    return np.sort(a, axis=1)[:, 1]


def fig_sum_check(df, secs, out, n_boot=20_000, seed=1):
    """Does C follow from the durable reports? Three versions of 'when a
    majority is durable', against C as seen on the wire:

      joint        d2 from each write's own Rd vector (keeps correlation)
      independent  d2 from Rd_i drawn independently per secondary (the PBS
                   assumption)
    Both are shifted by the median slack (primary turnaround), so a gap
    between 'joint' and the measured C is a component the model is missing.
    """
    rd_cols = [f"Rd_{n}" for n in secs]
    ok = df[rd_cols + ["C"]].dropna()
    if len(ok) < 10 or len(secs) < 2:
        return {}
    rng = np.random.default_rng(seed)
    rd = ok[rd_cols].to_numpy()
    slack = float(np.median(ok["C"] - second_smallest(rd)))
    joint = second_smallest(rd[rng.integers(0, len(rd), n_boot)]) + slack
    indep = second_smallest(np.column_stack(
        [rd[rng.integers(0, len(rd), n_boot), j] for j in range(rd.shape[1])])) + slack
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    ecdf_line(ax, ok["C"], "#ff7f0e", "C measured")
    ecdf_line(ax, pd.Series(joint), "#9467bd", "d2 + slack, joint resample", ls="--")
    ecdf_line(ax, pd.Series(indep), "#17becf", "d2 + slack, independent", ls=":")
    if "ack" in ok:
        ecdf_line(ax, df["ack"], "#7f7f7f", "ack", ls="-.")
    finish(ax, f"Sum check (median slack {slack:.3f} ms)",
           "ms after write sent (log)")
    save(fig, out / "fig1e_sum_check.png")

    def ks(a, b):
        grid = np.sort(np.concatenate([a, b]))
        fa = np.searchsorted(np.sort(a), grid, side="right") / len(a)
        fb = np.searchsorted(np.sort(b), grid, side="right") / len(b)
        return float(np.max(np.abs(fa - fb)))

    # Four-node model: majority = 3 of {P, Rd_1, Rd_2, Rd_3}. P (primary's
    # own flush) is not on the wire, so draw it from the pooled secondary
    # Rd distribution, which the independence test supports.
    srt = np.sort(rd, axis=1)
    d3_meas = srt[:, 2]
    over_d3 = float(np.mean(ok["C"].to_numpy() > d3_meas + slack + 0.2))
    pooled = rd.ravel()
    rows = rd[rng.integers(0, len(rd), n_boot)]
    s = np.sort(rows, axis=1)
    P = pooled[rng.integers(0, len(pooled), n_boot)]
    four = np.maximum(s[:, 1], np.minimum(P, s[:, 2])) + slack
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    ecdf_line(ax, ok["C"], "#ff7f0e", "C measured")
    ecdf_line(ax, pd.Series(joint), "#9467bd", "3 secondaries only", ls="--")
    ecdf_line(ax, pd.Series(four), "#2ca02c", "4-node model (with P)", ls=":")
    finish(ax, "Sum check: does the primary's flush explain C?",
           "ms after write sent (log)")
    save(fig, out / "fig1f_four_node.png")
    extra = {"share_C_after_d3": over_d3,
             "ks_four_node_vs_C": ks(four, ok["C"].to_numpy())}
    return {**extra,
            "median_slack_ms": slack,
            "ks_joint_vs_C": ks(joint, ok["C"].to_numpy()),
            "ks_independent_vs_C": ks(indep, ok["C"].to_numpy())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("captures", nargs="+", type=Path)
    ap.add_argument("--decode", action="store_true",
                    help="run wars.pcap and wars.components on each first")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    if args.decode:
        for d in args.captures:
            print(f"[step1] decoding {d}")
            decode(d)
    out = args.out or (REPO_ROOT / "results" / "step1" /
                       f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}")
    out.mkdir(parents=True, exist_ok=True)

    df = load(args.captures)
    secs = secondaries(df)
    num = df.select_dtypes("number").drop(columns=["seq", "op_ts"],
                                          errors="ignore")
    summ = num.describe(percentiles=[.1, .5, .9, .99]).T.round(3)
    summ.to_csv(out / "summary.csv")
    fig_ecdf(df, secs, out)
    fig_hist(df, secs, out)
    corr = fig_independence(df, secs, out)
    corr.to_csv(out / "correlations.csv", index=False)
    fig_time(df, secs, out)
    check = fig_sum_check(df, secs, out)

    md = ["# Step 1: component timings\n",
          f"Captures: {', '.join(d.name for d in args.captures)}. "
          f"{len(df):,} writes. Secondaries: {', '.join(secs)}.\n",
          "## Percentiles (ms after write sent)\n", "```",
          summ[["count", "10%", "50%", "90%", "99%"]].to_string(), "```", "",
          "## Independence (Spearman, same write)\n", "```",
          corr.round(3).to_string(index=False), "```", "",
          "If these are well above 0, PBS's independence assumption fails here "
          "and the model must resample whole per-write vectors.\n",
          "## Sum check\n", "```", str(check), "```", "",
          "KS distance between C measured and C rebuilt from the durable "
          "reports. Small for 'joint' means C is explained by the second "
          "durable report plus a fixed turnaround.\n"]
    (out / "STEP1.md").write_text("\n".join(md))
    print("\n".join(md))
    print(f"[step1] wrote {out}")


if __name__ == "__main__":
    main()
