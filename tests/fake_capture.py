"""Write a fake capture folder with many writes, to dry-run Step 1.

Component times are drawn from made-up distributions (durable reports on a
~4 ms flush grid, shared between secondaries for some writes so the
independence plot has something to show). The numbers mean nothing; the
point is that pcap -> components -> plots runs end to end before you spend a
real capture.

    python tests/fake_capture.py /tmp/fakecap --writes 400
    python -m wars.step1 /tmp/fakecap --decode
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from bson import Timestamp

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pcap as tp  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--writes", type=int, default=400)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    c = tp.Cap()
    secs = (tp.S1, tp.S2, tp.S3)
    for s in secs:
        c.send(-2.0, tp.FETCH[s], tp.P, tp.op_msg(
            {"getMore": 1, "collection": "oplog.rs", "$db": "local"}, 100 + s))
    prev = {s: 100 + s for s in secs}
    for k in range(a.writes):
        t0 = 100.0 * k
        T = Timestamp(1_800_000_000 + k // 50, 1 + k % 50)
        rid = next(tp._rid)
        c.send(t0, tp.CLIENT_W, tp.P, tp.op_msg(
            {"update": "probe", "$db": "freshness",
             "updates": [{"q": {"_id": "probe-1"}, "u": {"$set": {"seq": k}}}],
             "writeConcern": {"w": 1}}, rid))
        c.send(t0 + rng.normal(0.58, 0.05), tp.P, tp.CLIENT_W,
               tp.op_msg({"ok": 1.0, "operationTime": T}, next(tp._rid), rid))
        shared = rng.random() < 0.6          # one flush tick for all
        tick = rng.choice([5.0, 9.0, 13.0], p=[0.08, 0.72, 0.20])
        d = {}
        for s in secs:
            f = t0 + rng.normal(0.35, 0.05)
            r = next(tp._rid)
            c.send(f, tp.P, tp.FETCH[s], tp.op_msg(
                {"cursor": {"ns": "local.oplog.rs", "id": 1,
                            "nextBatch": [{"ts": T, "op": "u",
                                           "ns": "freshness.probe"}]},
                 "ok": 1.0}, r, prev[s], flags=0x2))
            prev[s] = r
            c.send(f + rng.normal(0.4, 0.05), tp.REPORT[s], tp.P, tp.op_msg(
                {"replSetUpdatePosition": 1, "$db": "admin",
                 "optimes": [{"memberId": s - tp.P,
                              "appliedOpTime": {"ts": T, "t": 1}}]},
                next(tp._rid)))
            own = tick if shared else rng.choice([5.0, 9.0, 13.0],
                                                 p=[0.08, 0.72, 0.20])
            d[s] = t0 + own + rng.normal(-0.3, 0.08)
            c.send(d[s], tp.REPORT[s], tp.P, tp.op_msg(
                {"replSetUpdatePosition": 1, "$db": "admin",
                 "optimes": [{"memberId": s - tp.P,
                              "durableOpTime": {"ts": T, "t": 1}}]},
                next(tp._rid)))
        commit = sorted(d.values())[1] + abs(rng.normal(0.15, 0.03))
        for s in secs:
            r = next(tp._rid)
            c.send(commit + rng.normal(0.05, 0.01), tp.P, tp.FETCH[s], tp.op_msg(
                {"cursor": {"ns": "local.oplog.rs", "id": 1, "nextBatch": []},
                 "ok": 1.0, "$oplogQueryData": {"lastOpCommitted":
                                                {"ts": T, "t": 1}}},
                r, prev[s], flags=0x2))
            prev[s] = r
    tmp_pkts = c.pkts
    c.pkts = sorted(tmp_pkts, key=lambda p: p[0])
    c.write(a.out / "traffic.pcap")
    # reuse the port map and rs.conf from the unit test
    tmpdir = a.out / ".tmp"
    tmpdir.mkdir(exist_ok=True)
    tp.build(tmpdir)
    (a.out / "portmap.log").write_text((tmpdir / "portmap.log").read_text())
    (a.out / "rsconf.json").write_text(json.dumps(json.loads(
        (tmpdir / "rsconf.json").read_text())))
    for f in tmpdir.iterdir():
        f.unlink()
    tmpdir.rmdir()
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
