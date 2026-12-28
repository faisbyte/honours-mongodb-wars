"""When did each write become visible on a read path? As an interval.

A read is served by the server at some instant inside [t_start, t_end] of the
client's round trip. So, for one write and one path:

    lower bound = t_start of the last read that still returned an older value
                  (before the first fresh one); 0 if the very first read after
                  the write was sent was already fresh
    upper bound = t_end of the first read that returned this write or newer

The true visibility instant V satisfies lower < V <= upper. Nothing in Step 0
pretends to know V more precisely than that: plots show the ECDF of both
bounds, and the true ECDF lies between them.

All times are relative to the write's send (t_start_ns) and, separately, to
its acknowledgement. Each run is handled on its own because perf_counter_ns
values from different processes share no epoch.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .sources import Run, read_jsonl, ts_int

MS = 1e6


def load_writes(run: Run) -> pd.DataFrame:
    w = read_jsonl(run.path, "writes.jsonl")
    w = w[w["error"].isna()].sort_values("t_start_ns").copy()
    w["op_ts"] = w["operationTime"].map(ts_int)
    w["ack_ms"] = (w["t_ack_ns"] - w["t_start_ns"]) / MS
    w["t_in_run_s"] = (w["t_start_ns"] - w["t_start_ns"].iloc[0]) / 1e9
    return w


def load_reads(run: Run) -> pd.DataFrame:
    r = read_jsonl(run.path, "reads.jsonl")
    r = r[r["error"].isna()].sort_values("t_start_ns").copy()
    r["observed_seq"] = pd.to_numeric(r["observed_seq"], errors="coerce")
    r = r.dropna(subset=["observed_seq"])
    r["observed_seq"] = r["observed_seq"].astype(int)
    return r


def per_write(run: Run, w: pd.DataFrame | None = None,
              r: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per non-warmup write: ack, and the visibility interval on this
    run's read path, from send and from ack. Pass w and r to analyse tables
    already in memory (the simulator's) with exactly the same code."""
    w = load_writes(run) if w is None else w.copy()
    r = load_reads(run) if r is None else r

    ws = w[["seq", "t_start_ns", "t_ack_ns", "warmup"]].rename(
        columns={"t_start_ns": "w_start", "t_ack_ns": "w_ack",
                 "warmup": "w_warmup"})
    # Each read belongs to the most recently SENT write.
    r = pd.merge_asof(r, ws, left_on="t_start_ns", right_on="w_start",
                      direction="backward").dropna(subset=["seq"])
    r["seq"] = r["seq"].astype(int)
    r = r[~r["w_warmup"].astype(bool)]
    r["fresh"] = r["observed_seq"] >= r["seq"]

    g = r.groupby("seq")
    first_fresh = r[r["fresh"]].groupby("seq").agg(
        ff_start=("t_start_ns", "min"), ff_end=("t_end_ns", "min"))
    r = r.join(first_fresh["ff_start"], on="seq")
    last_stale_before = (r[~r["fresh"] & (r["t_start_ns"] < r["ff_start"])]
                         .groupby("seq")["t_start_ns"].max().rename("ls_start"))
    # Any stale read AFTER a fresh one: on rs-secondary-* the driver picks a
    # secondary per read, so a later read can land on a node that is behind.
    last_stale_any = (r[~r["fresh"]].groupby("seq")["t_start_ns"].max()
                      .rename("ls_any_start"))
    regress = (r[~r["fresh"] & (r["t_start_ns"] > r["ff_start"])]
               .groupby("seq").size().rename("regressions"))

    v = (g.agg(w_start=("w_start", "first"), w_ack=("w_ack", "first"),
               n_reads=("fresh", "size"))
         .join([first_fresh, last_stale_before, last_stale_any, regress]))
    v["regressions"] = v["regressions"].fillna(0).astype(int)
    v["censored"] = v["ff_end"].isna()      # never fresh before the next write
    v["fresh_at_first_read"] = v["ls_start"].isna() & ~v["censored"]

    v["ack_ms"] = (v["w_ack"] - v["w_start"]) / MS
    v["hi_send_ms"] = (v["ff_end"] - v["w_start"]) / MS
    v["lo_send_ms"] = ((v["ls_start"] - v["w_start"]) / MS).where(
        ~v["fresh_at_first_read"], 0.0)
    # The time by which every node the driver happened to pick had it.
    v["all_lo_send_ms"] = (v["ls_any_start"] - v["w_start"]) / MS
    v["hi_ack_ms"] = v["hi_send_ms"] - v["ack_ms"]
    v["lo_ack_ms"] = v["lo_send_ms"] - v["ack_ms"]
    v["width_ms"] = v["hi_send_ms"] - v["lo_send_ms"]

    v = v.reset_index()
    # Reads after this write's ack are judged against it until the next ack.
    w["next_ack_ms"] = (w["t_ack_ns"].shift(-1) - w["t_start_ns"]) / MS
    wmeta = w.set_index("seq")[["op_ts", "t_in_run_s", "next_ack_ms"]]
    v = v.join(wmeta, on="seq")
    v["version"] = run.version
    v["run_id"] = run.run_id
    v["config"] = run.config
    v["w"] = run.w
    v["target"] = run.target
    return v


def stale_rate(run: Run, w: pd.DataFrame | None = None,
               r: pd.DataFrame | None = None) -> dict:
    """Measured stale rate with the findings' definition: a read is stale if
    it returns a value older than the latest write ACKNOWLEDGED before the
    read started. Warmup excluded. w and r as in per_write."""
    w = load_writes(run) if w is None else w
    r = load_reads(run) if r is None else r
    r = r[~r["warmup"].astype(bool)]
    acked = w[["seq", "t_ack_ns"]].sort_values("t_ack_ns")
    r = pd.merge_asof(r.sort_values("t_start_ns"), acked,
                      left_on="t_start_ns", right_on="t_ack_ns",
                      direction="backward").dropna(subset=["seq"])
    stale = (r["observed_seq"] < r["seq"]).to_numpy()
    return {"version": run.version, "run_id": run.run_id, "w": run.w,
            "target": run.target, "reads": int(len(r)),
            "stale": int(stale.sum()),
            "stale_rate": float(stale.mean()) if len(r) else np.nan}


EARLY_MS = 12.0     # the reads just after a write, where the stale ones are


def stale_by_time(run: Run, w: pd.DataFrame | None = None,
                  r: pd.DataFrame | None = None) -> dict:
    """The stale rate by time, next to stale_rate's count of reads.

    A slow read makes the harness skip the slots it covers. If that happens
    just after writes, stale reads go missing and the counted rate is too low.
    Here each write is stale from its ack until it is visible, whatever number
    of reads fell in between, as a share of the write interval:

        stale_time_lo, _hi   from the two bounds of per_write
        stale_time           halfway between them
        slots_early          share of the read slots in the first EARLY_MS
                             after a write that hold a read; 1 = none skipped
        never_fresh          writes left out: not seen before the next one

    Warmup excluded. w and r as in per_write."""
    w = load_writes(run) if w is None else w
    r = load_reads(run) if r is None else r
    wl = getattr(run, "manifest", {}).get("config", {}).get("workload", {})
    every = float(wl.get("write_interval_ms", 100))
    slot = float(wl.get("read_interval_us", 500)) / 1e3

    v = per_write(run, w, r)
    ok = v[~v["censored"]]
    lo, hi = (float((ok[c] - ok["ack_ms"]).clip(lower=0).mean() / every)
              for c in ("lo_send_ms", "hi_send_ms"))

    sent = w[["t_start_ns", "warmup"]].rename(
        columns={"t_start_ns": "w_start", "warmup": "w_warmup"})
    m = pd.merge_asof(r[["t_start_ns"]], sent, left_on="t_start_ns",
                      right_on="w_start", direction="backward").dropna()
    m = m[~m["w_warmup"].astype(bool)]
    early = (m["t_start_ns"] - m["w_start"] < EARLY_MS * MS).sum()
    return {"stale_time_lo": lo, "stale_time_hi": hi,
            "stale_time": (lo + hi) / 2,
            "slots_early": float(early / (m["w_start"].nunique()
                                          * EARLY_MS / slot)),
            "never_fresh": int(v["censored"].sum())}


def ack_table(run: Run) -> pd.DataFrame:
    w = load_writes(run)
    w = w[~w["warmup"].astype(bool)]
    out = w[["seq", "ack_ms", "t_in_run_s"]].copy()
    out["version"], out["run_id"] = run.version, run.run_id
    out["w"], out["target"] = run.w, run.target
    return out
