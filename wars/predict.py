#!/usr/bin/env python3
"""Does the component model reproduce what was measured?

Feeds the November wire timings into wars.simulate and compares the result
with three things, from the least to the most independent:

    commit times       C on the wire, per capture. The simulation for a
                       capture uses only the other captures (leave one out).
    visibility curves  the 8.3.7 re-collect of 19 October (rs-secondary-
                       majority, w:1), which no input comes from
    stale rate         the same October runs (8.79%), and the November runs

Every comparison is made for more than one assumption about the primary, so
it is clear which part of a match comes from the model's structure.

Outputs, in results/predictor/<stamp>/:
    PREDICTOR.md  stale_rates.csv  commit_times.csv  visibility.csv  inputs.csv
    fig2a_commit.png  fig2b_visibility.png  fig2c_stale_rate.png

Usage:
    python -m wars.predict
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import sources, visibility
from .plotting import ecdf_band, ecdf_line, finish, new_axes, save
from .simulate import Config, Inputs, as_run, commit_times, simulate_run

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = "rs-secondary-majority"
BASE = Config()
VARIANTS = {
    "primary absent": BASE,
    "primary absent, independent secondaries": replace(BASE, independent=True),
    "primary flushes like a secondary": replace(BASE, primary="secondary"),
    "primary instant": replace(BASE, primary="instant"),
}
MAIN = "primary absent"
# Between the middle (~8.7 ms) and late (~12.6 ms) flush ticks. The share of
# writes first seen fresh after it says how often the late tick decided.
LATE_MS = 11.0
QS = [.1, .25, .5, .75, .9, .99]


# ------------------------------------------------------------------ loading

def local_run(path: Path) -> sources.Run:
    return sources.Run("8.3.7", path.name, path,
                       json.loads((path / "manifest.json").read_text()))


def step1_runs() -> list[Path]:
    return sorted((REPO_ROOT / "measurements").glob("*__wars-*"))


def load_captures() -> dict[str, dict]:
    """Each capture's components joined to the client log of the run it
    recorded: the first run of the same cell started after the capture.
    Baseline (seq -1) and warmup writes are dropped. Only Step 1 cells
    (wars-*): the journal test's captures must not become inputs."""
    runs = step1_runs()
    out = {}
    for cap in sorted((REPO_ROOT / "captures").glob("*__wars-*")):
        stamp, cell = cap.name.split("__", 1)
        path = next(p for p in runs if p.name.split("__", 1)[1] == cell
                    and p.name > stamp)
        run = local_run(path)
        w = visibility.load_writes(run)
        d = pd.read_csv(cap / "decoded" / "components.csv")
        d = d.merge(w.loc[~w["warmup"].astype(bool), ["seq", "ack_ms"]],
                    on="seq", validate="one_to_one")
        r = visibility.load_reads(run)
        c = {"run": run, "d": d,
             "read_ms": ((r["t_end_ns"] - r["t_start_ns"]) / 1e6).to_numpy()}
        c["client_offset"] = client_offset(c)
        out[cap.name] = c
    return out


def client_offset(c: dict) -> float | None:
    """Write start -> wire, minus read start -> wire: the last stale read
    before each write turned fresh, as the client timed it and as the wire
    did. Only direct runs qualify, where one node serves every read."""
    target = c["run"].target
    if not (target.startswith("direct-") and target.endswith("-majority")):
        return None
    node = target.split("-")[1]
    v = visibility.per_write(c["run"]).merge(
        c["d"][["seq", f"Vlo_{node}"]], on="seq")
    return float((v["lo_send_ms"] - v[f"Vlo_{node}"]).median())


def third(d: pd.DataFrame) -> np.ndarray:
    return np.sort(d.filter(regex=r"^Rd_").to_numpy(), axis=1)[:, 2]


def build_inputs(caps: list[dict]) -> Inputs:
    d = pd.concat([c["d"] for c in caps], ignore_index=True)
    secs = sorted(x[3:] for x in d.columns if x.startswith("Rd_"))
    offs = [c["client_offset"] for c in caps if c["client_offset"] is not None]
    return Inputs(
        Rd=d[[f"Rd_{n}" for n in secs]].to_numpy(),
        Rw=d[[f"Rw_{n}" for n in secs]].to_numpy(),
        ack=d["ack_ms"].to_numpy(),
        read_ms=np.concatenate([c["read_ms"] for c in caps]),
        turnaround=float(np.median(d["C"] - third(d))),
        broadcast=float(np.median(np.concatenate(
            [d[f"B_{n}"] - d["C"] for n in secs]))),
        client_offset=float(np.mean(offs)))


# -------------------------------------------------------------- simulation

def sim_stale(inp: Inputs, cfg: Config, reps: int, n: int, seed: int
              ) -> np.ndarray:
    """Stale rate of `reps` simulated runs of n writes."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        w, r, _ = simulate_run(inp, cfg, n + 1, rng)     # + 1 warmup write
        out.append(visibility.stale_rate(as_run(cfg), w, r)["stale_rate"])
    return np.array(out)


def sim_visibility(inp: Inputs, cfg: Config, reps: int, n: int, seed: int
                   ) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(reps):
        w, r, _ = simulate_run(inp, cfg, n + 1, rng)
        out.append(visibility.per_write(as_run(cfg), w, r))
    return pd.concat(out, ignore_index=True)


def ks(a, b) -> float:
    a, b = np.sort(np.asarray(a)), np.sort(np.asarray(b))
    grid = np.concatenate([a, b])
    return float(np.max(np.abs(np.searchsorted(a, grid, side="right") / len(a)
                               - np.searchsorted(b, grid, side="right") / len(b))))


def compare(name: dict, measured, simulated) -> dict:
    row = {**name, "ks": ks(measured, simulated),
           "measured_mean": np.mean(measured), "simulated_mean": np.mean(simulated)}
    for q in QS:
        row[f"measured_p{int(q * 100)}"] = np.quantile(measured, q)
        row[f"simulated_p{int(q * 100)}"] = np.quantile(simulated, q)
    return row


# ------------------------------------------------------------------- report

def table(df: pd.DataFrame, fmt: dict) -> list[str]:
    lines = ["| " + " | ".join(df.columns) + " |",
             "|" + "---|" * len(df.columns)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(
            format(r[c], fmt[c]) if c in fmt else str(r[c])
            for c in df.columns) + " |")
    return lines


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=40,
                    help="simulated runs per stale-rate estimate")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    out = args.out or (REPO_ROOT / "results" / "predictor" /
                       f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}")
    out.mkdir(parents=True, exist_ok=True)

    caps = load_captures()
    w1 = {k: c for k, c in caps.items() if c["run"].w == "1"}
    wmaj = {k: c for k, c in caps.items() if c["run"].w == "majority"}
    full = build_inputs(list(w1.values()))
    short = lambda k: k.split("__")[2]                              # noqa: E731

    # --- inputs, per capture: how much do they vary from run to run?
    rows = []
    for k, c in caps.items():
        s = np.sort(c["d"].filter(regex=r"^Rd_").to_numpy(), axis=1)
        rows.append({"capture": k, "writes": len(c["d"]),
                     "d2_mean": s[:, 1].mean(), "d3_mean": s[:, 2].mean(),
                     "C_mean": c["d"]["C"].mean(),
                     "ack_mean": c["d"]["ack_ms"].mean(),
                     "client_offset": c["client_offset"]})
    inputs = pd.DataFrame(rows)
    inputs.to_csv(out / "inputs.csv", index=False)

    # --- 0. no resampling: each write's own reports against its own C
    d1 = pd.concat([c["d"] for c in w1.values()])
    own = np.abs(d1["C"] - third(d1) - full.turnaround) < 0.2
    # How far apart are two measured runs? The scale for every KS below.
    Cs = [c["d"]["C"] for c in w1.values()]
    ks_C = [ks(a, b) for i, a in enumerate(Cs) for b in Cs[i + 1:]]

    # --- 1. commit times, leave one capture out
    rows, loo_C = [], {}
    for k, c in w1.items():
        inp = build_inputs([x for j, x in w1.items() if j != k])
        for v, cfg in VARIANTS.items():
            C = commit_times(inp, cfg, 50_000, np.random.default_rng(args.seed))[1]
            loo_C.setdefault(v, []).append(C)
            rows.append(compare({"variant": v, "write": "w:1", "run": k},
                                c["d"]["C"], C))
    for k, c in wmaj.items():          # inputs still come from w:1 captures
        for v, cfg in VARIANTS.items():
            C = commit_times(full, replace(cfg, w="majority"), 50_000,
                             np.random.default_rng(args.seed))[1]
            rows.append(compare({"variant": v, "write": "w:majority", "run": k},
                                c["d"]["C"], C))
    commit = pd.DataFrame(rows)
    commit.to_csv(out / "commit_times.csv", index=False)

    # --- 2. visibility curves, against October
    octo = [r for r in sources.plan_runs("8.3.7")
            if r.w == "1" and r.target == TARGET]
    per_run = {r.run_id: visibility.per_write(r)
               for r in octo + [local_run(p) for p in step1_runs()
                                if TARGET in p.name]}
    per_run = {k: v[~v["censored"]] for k, v in per_run.items()}
    pw = pd.concat([per_run[r.run_id] for r in octo], ignore_index=True)
    ks_oct = {b: ks(*(per_run[r.run_id][b] for r in octo))
              for b in ("lo_send_ms", "hi_send_ms")}
    n = int(round(np.mean([len(visibility.ack_table(r)) for r in octo])))
    rows, vis = [], {}
    for v, cfg in VARIANTS.items():
        s = sim_visibility(full, cfg, 10, n, args.seed)
        vis[v] = s = s[~s["censored"]]
        for b in ("lo_send_ms", "hi_send_ms"):
            rows.append({**compare({"variant": v, "bound": b[:2]}, pw[b], s[b]),
                         "measured_late": (pw[b] > LATE_MS).mean(),
                         "simulated_late": (s[b] > LATE_MS).mean()})
    visib = pd.DataFrame(rows)
    by_run = pd.DataFrame([
        {"run": k, **{f"{b[:2]}_p{int(q * 100)}": v[b].quantile(q)
                      for b in ("lo_send_ms", "hi_send_ms")
                      for q in (.25, .5, .75, .9)},
         "hi_late": (v["hi_send_ms"] > LATE_MS).mean(),
         "ks_lo_vs_simulated": ks(v["lo_send_ms"], vis[MAIN]["lo_send_ms"])}
        for k, v in per_run.items()])
    by_run.to_csv(out / "visibility_by_run.csv", index=False)
    visib.to_csv(out / "visibility.csv", index=False)

    # --- 3. stale rates
    rows = []
    # The four November captures disagree with each other by more than the
    # simulation's own noise, so the prediction is also made from each alone.
    few = max(args.reps // 4, 5)
    with ProcessPoolExecutor() as pool:
        go = lambda i, c, k: pool.submit(sim_stale, i, c, k, n, args.seed)  # noqa: E731
        jobs = {v: (go(full, cfg, args.reps),
                    [go(build_single(c, full), cfg, few) for c in w1.values()])
                for v, cfg in VARIANTS.items()}
        zero = go(replace_constants(full), BASE, args.reps).result().mean()
        jobs = {v: (a.result(), [x.result().mean() for x in b])
                for v, (a, b) in jobs.items()}
    for v, (s, alone) in jobs.items():
        rows.append({"variant": v, "predicted": s.mean(),
                     "run_p2.5": np.quantile(s, .025),
                     "run_p97.5": np.quantile(s, .975),
                     "lowest_capture": min(alone), "highest_capture": max(alone)})
    pred = pd.DataFrame(rows)
    pred.loc[len(pred)] = {"variant": "primary absent, constants set to 0",
                           "predicted": zero}
    pred.to_csv(out / "stale_rates.csv", index=False)

    meas = [{"when": "October", "captured": False, **visibility.stale_rate(r),
             **visibility.stale_by_time(r)} for r in octo]
    cap_ids = {c["run"].run_id for c in caps.values()}
    for p in step1_runs():
        r = local_run(p)
        if r.w == "1":
            meas.append({"when": "November", "captured": r.run_id in cap_ids,
                         **visibility.stale_rate(r),
                         **visibility.stale_by_time(r)})
    meas = pd.DataFrame(meas)
    meas.to_csv(out / "measured_stale_rates.csv", index=False)
    o = meas[meas["when"] == "October"]
    headline = o["stale"].sum() / o["reads"].sum()

    # --- figures
    colours = dict(zip(VARIANTS, ["#9467bd", "#17becf", "#2ca02c", "#7f7f7f"]))
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    ecdf_line(ax, pd.concat([c["d"]["C"] for c in w1.values()]), "#ff7f0e",
              "C measured on the wire, w:1", lw=2.2)
    for v in VARIANTS:
        ecdf_line(ax, np.concatenate(loo_C[v]), colours[v],
                  f"simulated: {v}", ls="--")
    finish(ax, "Commit time, simulated from the other captures",
           "ms after write sent (log)", xlim=(3, 25))
    save(fig, out / "fig2a_commit.png")

    fig, axes = new_axes(2)
    for ax, v in zip(axes, [MAIN, "primary flushes like a secondary"]):
        ecdf_band(ax, pw["lo_send_ms"], pw["hi_send_ms"], "#ff7f0e",
                  "measured, October 8.3.7")
        ecdf_band(ax, vis[v]["lo_send_ms"], vis[v]["hi_send_ms"], colours[v],
                  "simulated from November")
        finish(ax, f"Majority read on a secondary, w:1: {v}",
               "fresh after write sent (ms, log)", xlim=(3, 25))
    save(fig, out / "fig2b_visibility.png")

    fig, ax = plt.subplots(figsize=(8, 3.6))
    show = pred[pred["variant"].isin(VARIANTS)].reset_index(drop=True)
    y = np.arange(len(show))[::-1]
    ax.hlines(y, 100 * show["lowest_capture"], 100 * show["highest_capture"],
              color="#9467bd", lw=6, alpha=0.3,
              label="range when built from one capture")
    ax.plot(100 * show["predicted"], y, "o", color="#9467bd", label="predicted")
    ax.axvspan(100 * o["stale_rate"].min(), 100 * o["stale_rate"].max(),
               color="#ff7f0e", alpha=0.2, lw=0, label="two October runs")
    ax.axvline(100 * headline, color="#ff7f0e",
               label=f"measured, {100 * headline:.2f}%")
    ax.set_yticks(y, show["variant"], fontsize=8)
    ax.set_ylim(-0.6, len(show) - 0.4)
    ax.set_xlabel("stale majority reads on a secondary after w:1 (%)")
    ax.grid(alpha=0.3, axis="x")
    ax.legend(fontsize=7, loc="center left", bbox_to_anchor=(1.01, 0.5))
    save(fig, out / "fig2c_stale_rate.png")

    # --- report
    pcols = [c for c in pred.columns if c != "variant"]
    ptab = pred.copy().astype({c: object for c in pcols})
    for c in pcols:
        ptab[c] = [f"{x:.2%}" if np.isfinite(x) else "" for x in pred[c]]
    agg = (commit.groupby(["write", "variant"], sort=False)
           [["ks", "measured_mean", "simulated_mean", "measured_p50",
             "simulated_p50", "measured_p90", "simulated_p90"]].mean()
           .reset_index())
    m2 = meas[["when", "run_id", "captured", "reads", "stale_rate", "stale_time",
               "slots_early"]]
    v2 = visib[["variant", "bound", "ks", "measured_p50", "simulated_p50",
                "measured_p90", "simulated_p90", "measured_late",
                "simulated_late"]]
    f = lambda df: {c: ".3f" for c in df.columns                    # noqa: E731
                    if df[c].dtype.kind == "f"}
    md = ["# Predictor: does the component model reproduce the measurements?\n",
          f"Inputs: {sum(len(c['d']) for c in w1.values()):,} w:1 writes from "
          f"{len(w1)} captures (baseline and warmup writes removed). "
          f"Constants: turnaround {full.turnaround:.3f} ms, broadcast "
          f"{full.broadcast:.3f} ms, client offset {full.client_offset:.3f} ms. "
          f"Seed {args.seed}.\n",
          "## Stale rate\n",
          f"Measured in October: **{headline:.2%}**. No input comes from those "
          "runs. `run_p2.5` and `run_p97.5` bound a single simulated run; the "
          "capture columns give the prediction built from one capture alone.\n",
          *table(ptab, {}), "",
          *table(m2, {"stale_rate": ".2%", "stale_time": ".2%",
                      "slots_early": ".1%", "reads": ","}), "",
          "## Commit times\n",
          "For w:1 each capture is simulated from the other three, then "
          "averaged. For w:majority the inputs are the w:1 captures.\n",
          f"Write by write, without resampling, C falls within 0.2 ms of the "
          f"slowest secondary's durable report plus the turnaround in "
          f"{own.mean():.1%} of w:1 writes. Two measured w:1 captures differ "
          f"from each other by a KS distance of {min(ks_C):.3f} to "
          f"{max(ks_C):.3f}, which is the scale to read `ks` against.\n",
          *table(agg, f(agg)), "",
          "## Visibility curves against October\n",
          "Bounds as in Step 0, produced by the same code from the simulated "
          "read log.\n", 
          f"The two October runs differ from each other by a KS distance of "
          f"{ks_oct['lo_send_ms']:.3f} (lo) and {ks_oct['hi_send_ms']:.3f} "
          f"(hi).\n",
          f"`late` is the share of writes above {LATE_MS:g} ms, i.e. decided by "
          "the late flush tick. KS alone barely separates the primary "
          "assumptions here; the late share and p90 do.\n",
          *table(v2, f(v2)), "",
          "Each rs-secondary-majority w:1 run on its own:\n",
          *table(by_run, f(by_run)), "",
          "## Inputs by capture\n", *table(inputs, f(inputs)), "",
          "## What is and is not independent here\n",
          "- The turnaround and broadcast constants are medians of measured "
          "C and B. The row with them set to 0 shows how little they matter.",
          "- That the primary is absent under w:1 was first noticed in these "
          "same November captures. So the November commit times are a "
          "consistency check. The October runs are the real test.",
          "- Report times are measured, not predicted: the model takes the "
          "flush timing as given and derives commit, visibility and staleness."]
    (out / "PREDICTOR.md").write_text("\n".join(md) + "\n")
    print("\n".join(md))
    print(f"[predict] wrote {out}")


def build_single(c: dict, full: Inputs) -> Inputs:
    """Inputs from one capture; the client offset stays pooled because the
    rs-secondary-majority capture cannot give one."""
    d = c["d"]
    secs = sorted(x[3:] for x in d.columns if x.startswith("Rd_"))
    return replace(full, Rd=d[[f"Rd_{n}" for n in secs]].to_numpy(),
                   Rw=d[[f"Rw_{n}" for n in secs]].to_numpy(),
                   ack=d["ack_ms"].to_numpy())


def replace_constants(inp: Inputs) -> Inputs:
    return replace(inp, turnaround=0.0, broadcast=0.0, client_offset=0.0)


if __name__ == "__main__":
    main()
