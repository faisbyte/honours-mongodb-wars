"""Synthetic capture: known messages at known times, decoded end to end.

Builds a pcap (DLT_NULL, as tcpdump writes on macOS lo0) containing one probe
write and the replication traffic that follows it, with the awkward parts
real captures have: a message split over two segments, a retransmitted
segment, segments out of order, two messages in one segment, a zlib
OP_COMPRESSED message, an exhaust reply chain, and a capture that starts in
the middle of a message. Then checks every component comes out at the time it
was put in.

    python -m pytest tests/test_pcap.py -q      (or: python tests/test_pcap.py)
"""

from __future__ import annotations

import json
import socket
import struct
import sys
import tempfile
import zlib
from pathlib import Path

import bson
import dpkt
from bson import Timestamp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wars import components, pcap  # noqa: E402

T = Timestamp(1_800_000_000, 7)          # the write's oplog ts
OLD = Timestamp(1_800_000_000, 6)        # the commit point before it
P, S1, S2, S3 = 27017, 27018, 27019, 27020
CLIENT_W, CLIENT_R = 50000, 50001        # harness writer / reader
FETCH = {S1: 51018, S2: 51019, S3: 51020}    # each secondary's oplog fetcher
REPORT = {S1: 52018, S2: 52019, S3: 52020}   # each secondary's reporter
BASE = 1_800_000_000.0                   # pcap seconds at t = 0
_rid = iter(range(1000, 10_000))


def op_msg(doc: dict, req_id: int, resp_to: int = 0, flags: int = 0) -> bytes:
    body = struct.pack("<I", flags) + b"\x00" + bson.encode(doc)
    return struct.pack("<iiii", 16 + len(body), req_id, resp_to, 2013) + body


def op_compressed_zlib(doc: dict, req_id: int, resp_to: int = 0) -> bytes:
    inner = struct.pack("<I", 0) + b"\x00" + bson.encode(doc)
    comp = zlib.compress(inner)
    body = struct.pack("<iiB", 2013, len(inner), 2) + comp
    return struct.pack("<iiii", 16 + len(body), req_id, resp_to, 2012) + body


class Cap:
    def __init__(self):
        self.pkts = []                   # (t_ms, sport, dport, seq, data)
        self.seq = {}

    def send(self, t_ms, sport, dport, data, split=None):
        s = self.seq.setdefault((sport, dport), 1000)
        if split:
            self.pkts.append((t_ms - 0.01, sport, dport, s, data[:split]))
            self.pkts.append((t_ms, sport, dport, s + split, data[split:]))
        else:
            self.pkts.append((t_ms, sport, dport, s, data))
        self.seq[(sport, dport)] = s + len(data)

    def write(self, path: Path):
        with path.open("wb") as fh:
            w = dpkt.pcap.Writer(fh, linktype=dpkt.pcap.DLT_NULL)
            for t_ms, sp, dp, sq, data in sorted(self.pkts, key=lambda p: p[0]):
                tcp = dpkt.tcp.TCP(sport=sp, dport=dp, seq=sq,
                                   flags=dpkt.tcp.TH_ACK | dpkt.tcp.TH_PUSH,
                                   data=data)
                ip = dpkt.ip.IP(src=socket.inet_aton("127.0.0.1"),
                                dst=socket.inet_aton("127.0.0.1"),
                                p=dpkt.ip.IP_PROTO_TCP, data=tcp)
                ip.len = len(bytes(ip))
                lo = struct.pack("<I", socket.AF_INET) + bytes(ip)
                w.writepkt(lo, ts=BASE + t_ms / 1000)


def build(d: Path):
    c = Cap()
    # Capture starts mid-message on the fetcher link: junk that must be skipped.
    c.pkts.append((-5.0, P, FETCH[S1], 900, b"\x01\x02\x03" * 10))

    # oplog fetcher getMore requests (exhaust) from each secondary
    for s in (S1, S2, S3):
        c.send(-2.0, FETCH[s], P, op_msg({"getMore": 1, "collection": "oplog.rs",
                                           "$db": "local"}, 100 + s), )
    # the write
    w_rid = next(_rid)
    c.send(0.0, CLIENT_W, P, op_msg({"update": "probe", "$db": "freshness",
                                     "updates": [{"q": {"_id": "probe-1"},
                                                  "u": {"$set": {"seq": 5}}}],
                                     "writeConcern": {"w": 1}}, w_rid))
    c.send(0.6, P, CLIENT_W, op_msg({"n": 1, "ok": 1.0, "operationTime": T},
                                    next(_rid), w_rid))

    # oplog delivery: S1 split over two segments, S2 in one, S3 later
    def batch(s, rid, resp, commit):
        return op_msg({"cursor": {"ns": "local.oplog.rs", "id": 1,
                                  "nextBatch": [{"ts": T, "t": 1, "op": "u",
                                                 "ns": "freshness.probe"}]},
                       "ok": 1.0, "$oplogQueryData": {"lastOpCommitted":
                                                      {"ts": commit, "t": 1}}},
                      rid, resp, flags=0x2)
    rid1 = next(_rid)
    c.send(0.30, P, FETCH[S1], batch(S1, rid1, 100 + S1, OLD), split=40)
    c.send(0.35, P, FETCH[S2], batch(S2, next(_rid), 100 + S2, OLD))
    c.send(0.50, P, FETCH[S3], batch(S3, next(_rid), 100 + S3, OLD))
    # a retransmission of S1's first segment, after the fact
    first = [p for p in c.pkts if p[1] == P and p[2] == FETCH[S1] and p[3] == 1000][0]
    c.pkts.append((0.32, *first[1:]))

    # position reports: applied, then durable after the flush
    def upd(s, kind):
        return op_msg({"replSetUpdatePosition": 1, "$db": "admin",
                       "optimes": [{"memberId": s - P, kind: {"ts": T, "t": 1},
                                    "cfgver": 1}]}, next(_rid))
    c.send(0.80, REPORT[S1], P, upd(S1, "appliedOpTime"))
    c.send(0.85, REPORT[S2], P, upd(S2, "appliedOpTime"))
    c.send(1.00, REPORT[S3], P, upd(S3, "appliedOpTime"))
    c.send(8.70, REPORT[S1], P, upd(S1, "durableOpTime"))
    # S2's durable report is zlib compressed
    c.send(8.90, REPORT[S2], P, op_compressed_zlib(
        {"replSetUpdatePosition": 1, "$db": "admin",
         "optimes": [{"memberId": 2, "durableOpTime": {"ts": T, "t": 1}}]},
        next(_rid)))
    c.send(12.5, REPORT[S3], P, upd(S3, "durableOpTime"))

    # commit point goes out on the exhaust stream (resp_to = previous reply)
    empty = lambda rid, resp, commit: op_msg(  # noqa: E731
        {"cursor": {"ns": "local.oplog.rs", "id": 1, "nextBatch": []},
         "ok": 1.0, "$oplogQueryData": {"lastOpCommitted": {"ts": commit, "t": 1}}},
        rid, resp, flags=0x2)
    c.send(9.10, P, FETCH[S1], empty(next(_rid), rid1, T))
    c.send(9.20, P, FETCH[S2], empty(next(_rid), 0, T))
    c.send(9.40, P, FETCH[S3], empty(next(_rid), 0, T))

    # two majority reads on S1: stale at 9.0, fresh at 9.6. The stale
    # request and its reply share one segment with nothing else; the fresh
    # request arrives in one segment with an unrelated ping (bundling).
    def find(rid):
        return op_msg({"find": "probe", "$db": "freshness", "filter": {},
                       "readConcern": {"level": "majority"}}, rid)

    def frep(rid, resp, s):
        return op_msg({"cursor": {"firstBatch": [{"_id": "probe-1", "seq": s}],
                                  "id": 0, "ns": "freshness.probe"},
                       "ok": 1.0, "operationTime": T}, rid, resp)
    r1, r2 = next(_rid), next(_rid)
    c.send(9.00, CLIENT_R, S1, find(r1))
    c.send(9.15, S1, CLIENT_R, frep(next(_rid), r1, 4))
    c.send(9.60, CLIENT_R, S1,
           find(r2) + op_msg({"ping": 1, "$db": "admin"}, next(_rid)))
    c.send(9.75, S1, CLIENT_R, frep(next(_rid), r2, 5))

    c.write(d / "traffic.pcap")

    # lsof -F: pid 11 is the mongod on S1, which owns its fetcher and reporter
    lines = []
    for pid, (port, owned) in {
            10: (P, []), 11: (S1, [FETCH[S1], REPORT[S1]]),
            12: (S2, [FETCH[S2], REPORT[S2]]), 13: (S3, [FETCH[S3], REPORT[S3]]),
            99: (None, [CLIENT_W, CLIENT_R])}.items():
        lines += [f"p{pid}", "cmongod" if port else "cpython3.12"]
        if port:
            lines += ["f20", f"n127.0.0.1:{port}"]
        for lp in owned:
            lines += ["f30", f"n127.0.0.1:{lp}->127.0.0.1:{P}"]
    (d / "portmap.log").write_text("\n".join(lines) + "\n----\n")
    (d / "rsconf.json").write_text(json.dumps({"members": [
        {"_id": i, "host": f"127.0.0.1:{P + i}"} for i in range(4)]}))


def test_end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        build(d)
        tables = pcap.parse(d)
        st = tables["_stats"].iloc[0]
        assert st["undecodable"] == 0, st
        assert st["unnamed_ports"] == 0, st
        out = d / "decoded"
        out.mkdir()
        for k, df in tables.items():
            df.to_parquet(out / f"{k.lstrip('_')}.parquet", index=False)

        df = components.per_write(d)
        assert len(df) == 1
        r = df.iloc[0]
        near = lambda a, b: abs(a - b) < 1e-6  # noqa: E731
        assert df.attrs["primary"] == "27017"
        assert near(r["ack"], 0.6)
        assert near(r["F_27018"], 0.30)   # completed by the second segment
        assert near(r["F_27019"], 0.35)
        assert near(r["F_27020"], 0.50)
        assert near(r["Ra_27018"], 0.80)
        assert near(r["Rd_27018"], 8.70)
        assert near(r["Rd_27019"], 8.90)   # the zlib-compressed report
        assert near(r["Rd_27020"], 12.5)
        assert near(r["d2"], 8.90)
        assert near(r["C"], 9.10)
        assert near(r["slack"], 0.20)
        assert near(r["B_27018"], 9.10)
        assert near(r["B_27020"], 9.40)
        assert near(r["Vhi_27018"], 9.75)  # fresh read's reply
        assert near(r["Vlo_27018"], 9.00)  # stale read's request
        msgs = tables["messages"]
        assert (msgs["cmd"] == "ping").sum() == 1      # bundled message found
        assert msgs["compressor"].eq(2).sum() == 1
        # exhaust chain: the commit-only reply is labelled as a getMore reply
        com = tables["commit"]
        assert set(com.loc[com["dst"] == "27018", "cmd"]) == {"getMore"}
    print("ok")


if __name__ == "__main__":
    test_end_to_end()
