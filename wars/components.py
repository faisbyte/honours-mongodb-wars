#!/usr/bin/env python3
"""Per-write component timings from a decoded capture.

For every probe write the harness sent (t = 0 at the moment its update
request left the client), and for every secondary i:

    F_i        oplog entry delivered to i (getMore reply carrying ts >= T)
    Ra_i       i reports it APPLIED the entry (replSetUpdatePosition)
    Rw_i       i reports it WROTE the entry (8.0+: writtenOpTime)
    Rd_i       i reports it DURABLE (journaled) the entry
    B_i        a commit point >= T first reaches i (any message)
    V_i        first majority read served by i that returned this write
               (upper bound; lower bound = last stale read's request)

and once per write:

    ack        the write's reply leaving the primary
    C          the primary first sends out a commit point >= T
    d2         second-earliest Rd_i: when a majority of 4 (primary + 2
               secondaries) could first be durable, assuming the primary's
               own flush is not the slowest
    slack      C - d2: time the primary took to advance and send the commit
               point after the deciding durable report arrived. Large slack
               means a missing component (primary flush, queueing)

R* are the times the REPORTS reach the primary, not the times the work was
done on i: each includes the trip back and any wait behind an earlier
in-flight replSetUpdatePosition (SERVER-83182).

Usage:
    python -m wars.components captures/<run>/      (after python -m wars.pcap)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

MS = 1e6


def load(capture_dir: Path) -> dict[str, pd.DataFrame]:
    dec = capture_dir / "decoded"
    return {p.stem: pd.read_parquet(p) for p in dec.glob("*.parquet")}


def member_ports(capture_dir: Path) -> dict[int, str]:
    """memberId -> "27018", from rs.conf()."""
    f = capture_dir / "rsconf.json"
    if not f.exists():
        return {}
    conf = json.loads(f.read_text())
    return {int(m["_id"]): m["host"].rsplit(":", 1)[1] for m in conf["members"]}


def _first_at_or_after(events: pd.DataFrame, writes: pd.DataFrame,
                       ts_col: str = "ts") -> pd.Series:
    """For each write (op_ts T), the earliest event time with ts >= T.
    Nothing can carry ts >= T before the write exists. Vectorised: an event
    with ts >= T stays relevant for every earlier write too, so take the
    running minimum of t over events sorted by ts descending."""
    if events.empty:
        return pd.Series(pd.NA, index=writes.index, dtype="Int64")
    e = events[[ts_col, "t_ns"]].dropna().astype({ts_col: "int64",
                                                  "t_ns": "int64"})
    # Earliest time per ts value, then a running minimum from the largest ts
    # down: tmin[k] = earliest time any event with ts >= keys[k] was seen.
    g = e.groupby(ts_col)["t_ns"].min().sort_index()
    keys = g.index.to_numpy()
    tmin = g.to_numpy()[::-1].copy()
    tmin = np.minimum.accumulate(tmin)[::-1]
    T = writes["op_ts"].astype("int64").to_numpy()
    idx = np.searchsorted(keys, T, side="left")
    # Epoch nanoseconds (~1.8e18) do not fit a float exactly, so results stay
    # integer (nullable Int64) until they are made relative to the send.
    out = pd.array([pd.NA] * len(T), dtype="Int64")
    ok = idx < len(keys)
    out[ok] = tmin[idx[ok]].astype("int64")
    return pd.Series(out, index=writes.index)


def probe_writes(client: pd.DataFrame) -> pd.DataFrame:
    w = client[client["kind"] == "write"]
    req = w[w["phase"] == "request"][["req_id", "t_ns", "seq", "node", "w"]]
    rep = w[w["phase"] == "reply"][["req_id", "t_ns", "op_ts"]]
    out = req.merge(rep, on="req_id", suffixes=("_send", "_ack"))
    out = out.rename(columns={"t_ns_send": "t_send", "t_ns_ack": "t_ack"})
    out = out.dropna(subset=["op_ts", "seq"]).sort_values("t_send")
    out["seq"] = out["seq"].astype(int)
    return out.reset_index(drop=True)


def read_visibility(client: pd.DataFrame, writes: pd.DataFrame, node: str,
                    level: str) -> tuple[pd.Series, pd.Series]:
    """Upper and lower bound of when `node` first served this write to a
    read at `level`, from the probe reads seen on the wire."""
    r = client[(client["kind"] == "read") & (client["node"] == node)]
    req = r[(r["phase"] == "request") & (r["read_concern"] == level)]
    rep = r[r["phase"] == "reply"]
    pairs = req[["req_id", "t_ns"]].merge(
        rep[["req_id", "t_ns", "seq"]], on="req_id", suffixes=("_req", "_rep"))
    pairs = pairs.dropna(subset=["seq"])
    if pairs.empty:
        na = pd.Series(pd.NA, index=writes.index, dtype="Int64")
        return na, na
    pairs = pairs.sort_values("t_ns_req")
    hi, lo = [], []
    seq = pairs["seq"].to_numpy()
    treq = pairs["t_ns_req"].to_numpy()
    trep = pairs["t_ns_rep"].to_numpy()
    for w in writes[["t_send", "seq"]].astype("int64").to_dict("records"):
        after = treq >= w["t_send"]
        fresh = after & (seq >= w["seq"])
        if not fresh.any():
            hi.append(pd.NA); lo.append(pd.NA)
            continue
        k = int(np.argmax(fresh))
        hi.append(int(trep[k]))
        stale = after & (seq < w["seq"]) & (treq < treq[k])
        lo.append(int(treq[stale].max()) if stale.any() else int(w["t_send"]))
    return (pd.Series(hi, index=writes.index, dtype="Int64"),
            pd.Series(lo, index=writes.index, dtype="Int64"))


def per_write(capture_dir: Path) -> pd.DataFrame:
    t = load(capture_dir)
    members = member_ports(capture_dir)
    port_member = {v: k for k, v in members.items()}
    writes = probe_writes(t["client"])
    if writes.empty:
        raise SystemExit("[components] no probe writes found on the wire")
    primary = writes["node"].mode().iloc[0]
    nodes = sorted(set(members.values()) or set(t["messages"]["dst"])
                   - {"client"})
    secondaries = [n for n in nodes if n != primary and not n.startswith("eph")]

    out = writes[["seq", "op_ts", "w"]].copy()
    t0 = writes["t_send"].astype("int64")
    # Subtract in integers, then convert: the differences are small.
    rel = lambda s: (s.astype("Int64") - t0).astype("float64") / MS  # noqa: E731
    out["t_in_capture_s"] = (t0 - t0.iloc[0]) / 1e9
    out["ack"] = rel(writes["t_ack"])

    commit, oplog, pos = t["commit"], t["oplog"], t["position"]
    out["C"] = rel(_first_at_or_after(commit[commit["src"] == primary], writes))
    for n in secondaries:
        out[f"F_{n}"] = rel(_first_at_or_after(oplog[oplog["dst"] == n], writes))
        mine = pos[(pos["src"] == n) & (pos["via"] == "updatePosition")]
        if n in port_member:
            mine = mine[mine["member"] == port_member[n]]
        for kind, col in (("applied", "Ra"), ("written", "Rw"),
                          ("durable", "Rd")):
            out[f"{col}_{n}"] = rel(_first_at_or_after(
                mine[mine["kind"] == kind], writes))
        out[f"B_{n}"] = rel(_first_at_or_after(commit[commit["dst"] == n],
                                               writes))
        hi, lo = read_visibility(t["client"], writes, n, "majority")
        out[f"Vhi_{n}"], out[f"Vlo_{n}"] = rel(hi), rel(lo)
        hi, lo = read_visibility(t["client"], writes, n, "local")
        out[f"Lhi_{n}"], out[f"Llo_{n}"] = rel(hi), rel(lo)

    rd = out[[f"Rd_{n}" for n in secondaries]].to_numpy()
    with np.errstate(all="ignore"):
        srt = np.sort(rd, axis=1)
    out["d2"] = srt[:, 1] if srt.shape[1] >= 2 else np.nan
    out["slack"] = out["C"] - out["d2"]
    out.attrs.update(primary=primary, secondaries=secondaries)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dir", type=Path)
    args = ap.parse_args()
    df = per_write(args.capture_dir)
    df.to_csv(args.capture_dir / "decoded" / "components.csv", index=False)
    print(f"primary {df.attrs['primary']}, secondaries {df.attrs['secondaries']}")
    print(df.drop(columns=["op_ts", "w"]).describe(percentiles=[.5, .9, .99])
          .T.round(3).to_string())


if __name__ == "__main__":
    main()
