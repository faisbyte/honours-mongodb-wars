#!/usr/bin/env python3
"""Decode a packet capture of the replica set's own traffic into event tables.

Input: a capture folder written by capture/capture.sh:
    traffic.pcap      tcpdump of every TCP packet on ports 27017-27020
    portmap.log       repeated `lsof -F` snapshots: which process owns which
                      local TCP port, so an ephemeral port can be named
    rsconf.json       rs.conf(), for memberId -> host:port

Output, next to the input (parquet):
    messages      one row per wire-protocol message
    oplog         one row per oplog entry delivered to a node
    commit        one row per commit-point value carried by any message
    position      one row per optime a node reports (replSetUpdatePosition,
                  heartbeats)
    client        the harness's own writes and reads, from the wire

Every time is the pcap timestamp (one kernel clock, microsecond resolution)
of the packet that COMPLETED the message, in integer nanoseconds.

Timestamps are kept as Python ints / int64 throughout: a bson Timestamp
packed as t<<32|i is ~7.7e18 and would lose its low bits as a float.

Usage:
    python -m wars.pcap captures/<run>/
"""

from __future__ import annotations
from bson.codec_options import DatetimeConversion

import argparse
import json
import re
import struct
import sys
import zlib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import bson
import dpkt
import pandas as pd
from bson.codec_options import CodecOptions

try:
    import cramjam
except ImportError:  # snappy and zstd need it; zlib does not
    cramjam = None

OP_MSG, OP_COMPRESSED, OP_REPLY, OP_QUERY = 2013, 2012, 1, 2004
KNOWN_OPCODES = {OP_MSG, OP_COMPRESSED, OP_REPLY, OP_QUERY}
MAX_MSG = 48 * 1024 * 1024
CODEC = CodecOptions(tz_aware=False,
                     datetime_conversion=DatetimeConversion.DATETIME_AUTO)

COMMIT_KEYS = ("lastOpCommitted", "lastCommittedOpTime")
POSITION_KEYS = ("appliedOpTime", "durableOpTime", "writtenOpTime", "opTime")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def ts_int(x) -> int | None:
    """bson Timestamp, or an optime {ts, t}, -> t<<32|i."""
    if isinstance(x, dict):
        x = x.get("ts")
    if isinstance(x, bson.Timestamp):
        return (x.time << 32) | x.inc
    return None


def walk(obj, path=""):
    """Every (dotted path, key, value) in a decoded BSON document."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            yield p, k, v
            yield from walk(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, f"{path}[{i}]")


# --------------------------------------------------------------------------
# packets
# --------------------------------------------------------------------------

def _ip_of(buf: bytes, linktype: int):
    if linktype in (dpkt.pcap.DLT_NULL, dpkt.pcap.DLT_LOOP):
        lo = dpkt.loopback.Loopback(buf)
        return lo.data if isinstance(lo.data, (dpkt.ip.IP, dpkt.ip6.IP6)) else None
    if linktype == dpkt.pcap.DLT_EN10MB:
        eth = dpkt.ethernet.Ethernet(buf)
        return eth.data if isinstance(eth.data, (dpkt.ip.IP, dpkt.ip6.IP6)) else None
    if linktype == dpkt.pcap.DLT_LINUX_SLL:
        sll = dpkt.sll.SLL(buf)
        return sll.data if isinstance(sll.data, (dpkt.ip.IP, dpkt.ip6.IP6)) else None
    if linktype in (dpkt.pcap.DLT_RAW, 101, 12, 14):
        v = buf[0] >> 4
        return dpkt.ip.IP(buf) if v == 4 else dpkt.ip6.IP6(buf)
    raise SystemExit(f"[pcap] unsupported link type {linktype}")


def packets(path: Path):
    """(t_ns, sport, dport, seq, payload) for every TCP segment with data."""
    with path.open("rb") as fh:
        magic = fh.read(4)
        fh.seek(0)
        if magic == b"\x0a\x0d\x0d\x0a":
            reader = dpkt.pcapng.Reader(fh)
        else:
            reader = dpkt.pcap.Reader(fh)
        linktype = reader.datalink()
        for ts, buf in reader:
            ip = _ip_of(buf, linktype)
            if ip is None or not isinstance(ip.data, dpkt.tcp.TCP):
                continue
            tcp = ip.data
            if not tcp.data:
                continue
            # dpkt gives float seconds; pcap is microsecond, so round to the
            # microsecond and the integer is exact.
            t_ns = int(round(ts * 1e6)) * 1000
            yield t_ns, tcp.sport, tcp.dport, tcp.seq, bytes(tcp.data)


# --------------------------------------------------------------------------
# TCP reassembly into wire messages
# --------------------------------------------------------------------------

def _plausible_header(b: bytes) -> bool:
    if len(b) < 16:
        return False
    length, _, _, op = struct.unpack_from("<iiii", b, 0)
    return 16 <= length <= MAX_MSG and op in KNOWN_OPCODES


@dataclass
class Flow:
    """One direction of one TCP connection."""
    next_seq: int | None = None
    buf: bytearray = field(default_factory=bytearray)
    first_t: int | None = None          # arrival of the first byte in buf
    pending: dict = field(default_factory=dict)   # seq -> (t, data)
    resyncs: int = 0


class Reassembler:
    """Per-direction byte streams, cut into MongoDB messages.

    Handles segments that split or bundle messages, out-of-order arrival and
    retransmissions. A capture that starts mid-message is resynchronised on
    the first segment that begins with a plausible header.
    """

    MAX_PENDING = 512

    def __init__(self) -> None:
        self.flows: dict[tuple, Flow] = defaultdict(Flow)

    def feed(self, t_ns, sport, dport, seq, data):
        f = self.flows[(sport, dport)]
        if f.next_seq is None:
            if not _plausible_header(data):
                return               # mid-message; wait for a message start
            f.next_seq = seq
        d = (seq - f.next_seq) & 0xFFFFFFFF
        if d >= 0x80000000:          # starts before what we have: overlap
            skip = (f.next_seq - seq) & 0xFFFFFFFF
            if skip >= len(data):
                return               # pure retransmission
            data, seq = data[skip:], f.next_seq
            d = 0
        if d > 0:                    # a gap: hold until it is filled
            f.pending[seq] = (t_ns, data)
            if len(f.pending) > self.MAX_PENDING:
                self._resync(f)
            return
        yield from self._append(f, t_ns, data, sport, dport)
        while f.next_seq in f.pending:
            t2, d2 = f.pending.pop(f.next_seq)
            yield from self._append(f, t2, d2, sport, dport)

    def _resync(self, f: Flow) -> None:
        """Bytes were lost (capture drop). Restart on the next message start."""
        f.resyncs += 1
        f.buf.clear()
        f.first_t = None
        starts = sorted(s for s, (_, d) in f.pending.items()
                        if _plausible_header(d))
        f.next_seq = starts[0] if starts else None
        f.pending = {s: v for s, v in f.pending.items()
                     if starts and ((s - starts[0]) & 0xFFFFFFFF) < 0x80000000}

    def _append(self, f: Flow, t_ns, data, sport, dport):
        if not f.buf:
            f.first_t = t_ns
        f.buf += data
        f.next_seq = (f.next_seq + len(data)) & 0xFFFFFFFF
        while len(f.buf) >= 16:
            length = struct.unpack_from("<i", f.buf, 0)[0]
            if not _plausible_header(bytes(f.buf[:16])):
                f.resyncs += 1
                f.buf.clear()
                f.next_seq = None
                return
            if len(f.buf) < length:
                return
            msg = bytes(f.buf[:length])
            del f.buf[:length]
            yield {"t_ns": t_ns, "t_first_ns": f.first_t,
                   "sport": sport, "dport": dport, "raw": msg}
            f.first_t = t_ns if f.buf else None


# --------------------------------------------------------------------------
# message decoding
# --------------------------------------------------------------------------

def _decompress(cid: int, data: bytes, size: int) -> bytes:
    if cid == 0:
        return data
    if cid == 2:
        return zlib.decompress(data)
    if cramjam is None:
        raise RuntimeError("snappy/zstd compressed message: pip install cramjam")
    if cid == 1:
        return bytes(cramjam.snappy.decompress_raw(data))
    if cid == 3:
        return bytes(cramjam.zstd.decompress(data, output_len=size))
    raise RuntimeError(f"unknown compressor id {cid}")


def decode(raw: bytes) -> dict:
    """Header fields plus the command/reply body as a dict."""
    length, req_id, resp_to, op = struct.unpack_from("<iiii", raw, 0)
    body_bytes = raw[16:]
    compressed = None
    if op == OP_COMPRESSED:
        orig_op, size, cid = struct.unpack_from("<iiB", body_bytes, 0)
        body_bytes = _decompress(cid, body_bytes[9:], size)
        op, compressed = orig_op, cid
    out = {"length": length, "req_id": req_id, "resp_to": resp_to,
           "opcode": op, "compressor": compressed, "more_to_come": False,
           "body": None}
    if op == OP_MSG:
        flags = struct.unpack_from("<I", body_bytes, 0)[0]
        out["more_to_come"] = bool(flags & 0x2)
        end = len(body_bytes) - (4 if flags & 0x1 else 0)
        pos, body, seqs = 4, None, {}
        while pos < end:
            kind = body_bytes[pos]
            pos += 1
            if kind == 0:
                n = struct.unpack_from("<i", body_bytes, pos)[0]
                body = bson.decode(body_bytes[pos:pos + n], CODEC)
                pos += n
            elif kind == 1:
                n = struct.unpack_from("<i", body_bytes, pos)[0]
                sec = body_bytes[pos + 4:pos + n]
                nul = sec.index(b"\x00")
                ident = sec[:nul].decode()
                seqs[ident] = bson.decode_all(sec[nul + 1:], CODEC)
                pos += n
            else:
                raise RuntimeError(f"unknown OP_MSG section kind {kind}")
        if body is not None:
            body.update(seqs)
        out["body"] = body
    elif op == OP_REPLY:
        # flags(4) cursorId(8) startingFrom(4) numberReturned(4) docs
        docs = bson.decode_all(body_bytes[20:], CODEC)
        out["body"] = docs[0] if docs else None
    elif op == OP_QUERY:
        rest = body_bytes[4:]
        nul = rest.index(b"\x00")
        q = rest[nul + 1 + 8:]
        n = struct.unpack_from("<i", q, 0)[0]
        out["body"] = bson.decode(q[:n], CODEC)
    return out


# --------------------------------------------------------------------------
# naming endpoints
# --------------------------------------------------------------------------

_LSOF_NAME = re.compile(r"^n(?:\[?[\d.:a-f]*\]?|\*):(\d+)(?:->[\d.\[\]:a-f]*:(\d+))?")


def load_portmap(path: Path, node_ports: set[int]) -> dict[int, str]:
    """Local TCP port -> owning node ("27018") or "client", from repeated
    `lsof -nP -iTCP -F pcn` snapshots (one per ---- separated block)."""
    if not path.exists():
        return {}
    pid_listen: dict[str, int] = {}
    pid_ports: dict[str, set[int]] = defaultdict(set)
    pid = None
    for line in path.read_text().splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n") and pid is not None:
            m = _LSOF_NAME.match(line)
            if not m:
                continue
            local, remote = int(m.group(1)), m.group(2)
            if remote is None and local in node_ports:
                pid_listen[pid] = local          # a LISTEN socket
            elif remote is not None:
                pid_ports[pid].add(local)
    out: dict[int, str] = {}
    for p, ports in pid_ports.items():
        owner = str(pid_listen[p]) if p in pid_listen else "client"
        for lp in ports:
            if lp not in node_ports:
                out[lp] = owner
    return out


# --------------------------------------------------------------------------
# main pass
# --------------------------------------------------------------------------

def parse(capture_dir: Path, node_ports=(27017, 27018, 27019, 27020),
          probe_ns: str = "freshness.probe") -> dict[str, pd.DataFrame]:
    node_ports = set(node_ports)
    portmap = load_portmap(capture_dir / "portmap.log", node_ports)
    if not portmap:
        print("[pcap] WARNING no portmap.log: ephemeral ports cannot be "
              "named; components that need the sender will be missing",
              file=sys.stderr)
    probe_coll = probe_ns.split(".", 1)[1]

    def name(port: int) -> str:
        if port in node_ports:
            return str(port)
        return portmap.get(port, f"eph:{port}")

    # cmd of each outstanding request, per connection, for labelling replies.
    # Exhaust replies answer the previous REPLY's request id, so every reply
    # re-registers its own id under the same command.
    pending: dict[tuple, dict] = {}
    rows = {k: [] for k in ("messages", "oplog", "commit", "position",
                            "client")}
    errors = 0
    re_ = Reassembler()

    for t_ns, sport, dport, seq, data in packets(capture_dir / "traffic.pcap"):
        for m in re_.feed(t_ns, sport, dport, seq, data):
            try:
                d = decode(m["raw"])
            except Exception as exc:  # noqa: BLE001 - counted, not fatal
                errors += 1
                if errors <= 5:
                    print(f"[pcap] undecodable message: {exc}", file=sys.stderr)
                continue
            body = d["body"] or {}
            # Every connection has a node's listening port on one side, so a
            # message TO a listening port is a request (node-to-node traffic
            # included: the side that dialled is the client of that link).
            is_request = dport in node_ports and sport not in node_ports
            conn = (min(sport, dport), max(sport, dport))
            src, dst = name(sport), name(dport)
            if is_request:
                cmd = next(iter(body), None)
                pending[(conn, d["req_id"])] = {"cmd": cmd, "body": body}
                req = None
            else:
                req = pending.pop((conn, d["resp_to"]), None)
                cmd = req["cmd"] if req else None
                if req is not None:
                    pending[(conn, d["req_id"])] = req   # exhaust chains
            t = m["t_ns"]
            rows["messages"].append({
                "t_ns": t, "t_first_ns": m["t_first_ns"], "src": src,
                "dst": dst, "sport": sport, "dport": dport,
                "dir": "request" if is_request else "reply", "cmd": cmd,
                "req_id": d["req_id"], "resp_to": d["resp_to"],
                "more_to_come": d["more_to_come"], "bytes": d["length"],
                "compressor": d["compressor"]})

            # -- oplog entries carried by a reply
            cur = body.get("cursor") if isinstance(body, dict) else None
            if isinstance(cur, dict) and cur.get("ns") == "local.oplog.rs":
                for e in cur.get("nextBatch", cur.get("firstBatch", [])):
                    rows["oplog"].append({
                        "t_ns": t, "src": src, "dst": dst, "ts": ts_int(e.get("ts")),
                        "op": e.get("op"), "ns": e.get("ns")})

            # -- commit points and reported optimes, wherever they appear
            for p, k, v in walk(body):
                if k in COMMIT_KEYS and ts_int(v) is not None:
                    rows["commit"].append({"t_ns": t, "src": src, "dst": dst,
                                           "cmd": cmd, "dir": "request" if is_request else "reply",
                                           "path": p, "ts": ts_int(v)})
            if is_request and cmd == "replSetUpdatePosition":
                for ent in body.get("optimes", []):
                    for k in POSITION_KEYS:
                        if ts_int(ent.get(k)) is not None:
                            rows["position"].append({
                                "t_ns": t, "src": src, "dst": dst,
                                "via": "updatePosition",
                                "member": ent.get("memberId"),
                                "kind": k.replace("OpTime", ""),
                                "ts": ts_int(ent.get(k))})
            elif cmd == "replSetHeartbeat" and not is_request:
                for k in POSITION_KEYS:
                    if ts_int(body.get(k)) is not None:
                        rows["position"].append({
                            "t_ns": t, "src": src, "dst": dst,
                            "via": "heartbeat", "member": None,
                            "kind": k.replace("OpTime", ""),
                            "ts": ts_int(body.get(k))})

            # -- the harness's own probe writes and reads
            if is_request and cmd == "update" and body.get("update") == probe_coll:
                ups = body.get("updates") or []
                s = (ups[0].get("u", {}).get("$set", {}).get("seq")
                     if ups else None)
                rows["client"].append({
                    "t_ns": t, "node": dst, "src": src, "kind": "write",
                    "phase": "request", "req_id": d["req_id"], "seq": s,
                    "w": json.dumps(body.get("writeConcern"), default=str),
                    "read_concern": None, "op_ts": None})
            elif is_request and cmd == "find" and body.get("find") == probe_coll:
                rc = body.get("readConcern") or {}
                rows["client"].append({
                    "t_ns": t, "node": dst, "src": src, "kind": "read",
                    "phase": "request", "req_id": d["req_id"], "seq": None,
                    "w": None, "read_concern": rc.get("level"),
                    "op_ts": ts_int(rc.get("afterClusterTime"))})
            elif (not is_request and req is not None
                  and req["cmd"] in ("update", "find")
                  and req["body"].get(req["cmd"]) == probe_coll):
                s = None
                if req["cmd"] == "find":
                    batch = (body.get("cursor") or {}).get("firstBatch") or []
                    s = batch[0].get("seq") if batch else None
                rows["client"].append({
                    "t_ns": t, "node": src, "src": dst,
                    "kind": "write" if req["cmd"] == "update" else "read",
                    "phase": "reply", "req_id": d["resp_to"], "seq": s,
                    "w": None,
                    "read_concern": ((req["body"].get("readConcern") or {})
                                     .get("level")),
                    "op_ts": ts_int(body.get("operationTime"))})

    resyncs = sum(f.resyncs for f in re_.flows.values())
    out = {k: pd.DataFrame(v) for k, v in rows.items()}
    # Packed timestamps (~7.7e18) must go straight from Python ints to Int64.
    # A column holding ints and None is built as float64 by default, which
    # would silently drop the increment.
    for k in ("oplog", "commit", "position", "client"):
        for col in ("ts", "op_ts"):
            if col in out[k]:
                out[k][col] = pd.array([r[col] for r in rows[k]],
                                       dtype="Int64")
    out["_stats"] = pd.DataFrame([{
        "messages": len(out["messages"]), "undecodable": errors,
        "resyncs": resyncs,
        "unnamed_ports": int(out["messages"]["src"].str.startswith("eph:").sum()
                             if len(out["messages"]) else 0)}])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("capture_dir", type=Path)
    ap.add_argument("--probe-ns", default="freshness.probe")
    args = ap.parse_args()
    tables = parse(args.capture_dir, probe_ns=args.probe_ns)
    out = args.capture_dir / "decoded"
    out.mkdir(exist_ok=True)
    for k, df in tables.items():
        df.to_parquet(out / f"{k.lstrip('_')}.parquet", index=False)
        print(f"[pcap] {k}: {len(df):,} rows")
    print(tables["_stats"].to_string(index=False))


if __name__ == "__main__":
    main()
