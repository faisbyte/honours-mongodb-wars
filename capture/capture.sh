#!/bin/bash
# Packet-capture one harness run on the local replica set (macOS, lo0).
#
# Usage:
#   capture/capture.sh <label> -- <command...>
#   capture/capture.sh w1-rs-maj -- python -m harness.collect \
#       --config config/wars-w1.yaml --target rs-secondary-majority
#
# Writes captures/<UTC stamp>__<label>/ (CAPTURES_DIR=... to put it elsewhere):
#   traffic.pcap        every TCP packet on ports 27017-27020, all nodes and
#                       the harness, one kernel clock, microsecond stamps
#   portmap.log         lsof snapshots every 5 s: which process owns which
#                       local port, so wars.pcap can name ephemeral ports
#   rsconf.json         rs.conf(), for memberId -> port
#   rsstatus_*.json     rs.status() before and after (sync sources, optimes)
#   nodes.jsonl         per node: version and net options (compressors)
#   tcpdump.log         tcpdump's own report, including PACKETS DROPPED.
#                       A capture with drops is still usable, but check it.
#   command.log         the command's output (it names the run folder)
#
# tcpdump needs root on macOS. Either type your password at the sudo prompt,
# or install Wireshark's ChmodBPF so /dev/bpf* is readable without sudo and
# set CAPTURE_SUDO= (empty).
set -euo pipefail

if [ $# -lt 3 ] || [ "$2" != "--" ]; then
  echo "usage: $0 <label> -- <command...>" >&2; exit 2
fi
LABEL=$1; shift 2
SUDO=${CAPTURE_SUDO-sudo}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="${CAPTURES_DIR:-captures}/${STAMP}__${LABEL}"
mkdir -p "$OUT"
echo "[capture] $OUT"

ms() { mongosh --port "$1" --quiet --eval "$2"; }
ms 27017 'JSON.stringify(rs.conf())' > "$OUT/rsconf.json"
ms 27017 'EJSON.stringify(rs.status())' > "$OUT/rsstatus_before.json"
for p in 27017 27018 27019 27020; do
  ms $p "JSON.stringify({port: $p, version: db.version(),
         net: db.adminCommand({getCmdLineOpts: 1}).parsed.net || {}})" >> "$OUT/nodes.jsonl"
done

# lsof is slow and uses CPU, so it is limited to the replica set's ports and
# run every 5 s. Every connection the run uses is long-lived, so this is
# enough to name them all; a port that is never named shows up in the
# decoder's unnamed_ports count.
( while true; do lsof -nP -iTCP:27017-27020 -F pcn 2>/dev/null; echo "----"; sleep 5; done ) \
  > "$OUT/portmap.log" &
LSOF_PID=$!

[ -n "$SUDO" ] && $SUDO -v
$SUDO tcpdump -i lo0 -n -s 0 -B 262144 -w "$OUT/traffic.pcap" \
  'tcp and portrange 27017-27020' 2> "$OUT/tcpdump.log" &
TCPDUMP_PID=$!

cleanup() {
  $SUDO kill -INT "$TCPDUMP_PID" 2>/dev/null || true
  wait "$TCPDUMP_PID" 2>/dev/null || true
  kill "$LSOF_PID" 2>/dev/null || true
  [ -n "$SUDO" ] && $SUDO chown "$(id -u):$(id -g)" "$OUT/traffic.pcap" 2>/dev/null || true
}
trap cleanup EXIT

sleep 2                                    # let tcpdump attach
set +e
"$@" 2>&1 | tee "$OUT/command.log"
RC=${PIPESTATUS[0]}
set -e
sleep 2                                    # catch the tail of replication
ms 27017 'EJSON.stringify(rs.status())' > "$OUT/rsstatus_after.json"
cleanup
trap - EXIT

echo "[capture] tcpdump says:"; cat "$OUT/tcpdump.log"
echo "[capture] $(du -h "$OUT/traffic.pcap" | cut -f1) -> $OUT (command exit $RC)"
exit "$RC"
