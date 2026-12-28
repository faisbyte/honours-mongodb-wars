#!/bin/bash
# The journal test: majority reads on a secondary after w:1 writes, with the
# primary's journalCommitInterval at 1 ms against the default 100 ms.
# The prediction it tests is results/journal_test/PREDICTION.md.
#
#   scripts/start.sh unchained
#   QUICK=1 capture/run_journal_test.sh     # 2 minute rehearsal, nothing kept
#   capture/run_journal_test.sh             # the test, about 35 minutes
#
# CAPTURE=0 leaves out the two packet captures (no sudo needed), but then
# nothing shows directly whether the primary rejoined the majority.
# PYTHON=... picks the interpreter (default: .venv/bin/python if present).
#
# Only the primary (27017) is changed, at runtime. The value it had is put
# back when the script ends, fails or is interrupted. If the machine dies
# first, restarting mongod restores the default, as the setting is not saved.
#
# The captures come first, so the sudo password is asked for near the start.
# Then 6 pairs of runs, the order within a pair swapped every time.
# Everything the check needs is listed in results/journal_test/<stamp>/runs.csv.
set -euo pipefail
cd "$(dirname "$0")/.."

PRIMARY=27017
SECONDARIES="27018 27019 27020"
TARGET=rs-secondary-majority
PAIRS=6
QUICK=${QUICK:-0}
CAPTURE=${CAPTURE:-1}
if [ -z "${PYTHON:-}" ]; then
  if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; else PYTHON=python; fi
fi

die() { echo "[journal] $*" >&2; exit 1; }
ms() { mongosh --port "$1" --quiet --eval "$2"; }
get_jci() { ms "$1" 'print(db.adminCommand({getParameter: 1, journalCommitInterval: 1}).journalCommitInterval)'; }

# ------------------------------------------------- checks, nothing changed yet
command -v mongosh > /dev/null || die "mongosh not found"
"$PYTHON" -c 'import pymongo, yaml, pandas, scipy, dpkt, cramjam' \
  || die "$PYTHON lacks packages: pip install -r requirements.txt"

if [ "$QUICK" != 1 ]; then
  for f in PREDICTION.md prediction.json; do
    git ls-files --error-unmatch "results/journal_test/$f" > /dev/null 2>&1 \
      && git diff --quiet HEAD -- "results/journal_test/$f" \
      || die "results/journal_test/$f must be committed and unchanged first"
  done
fi

[ "$(ms $PRIMARY 'print(db.hello().isWritablePrimary)' 2> /dev/null)" = "true" ] \
  || die "$PRIMARY is not a running primary. Run scripts/start.sh unchained"
ORIGINAL=$(get_jci $PRIMARY)
[ "$ORIGINAL" = 100 ] \
  || die "$PRIMARY has journalCommitInterval $ORIGINAL, expected 100. Set it back first"
for p in $SECONDARIES; do
  v=$(get_jci "$p")
  [ "$v" = 100 ] || die "secondary $p has journalCommitInterval $v, expected 100"
done
if command -v pmset > /dev/null; then
  pmset -g batt | grep -q "AC Power" || die "plug the Mac in: earlier runs were on AC"
fi
# Keep a Mac awake until this script ends.
if command -v caffeinate > /dev/null; then caffeinate -i -w $$ & fi

# ----------------------------------------------------------------- setting
restore() {
  rc=$?
  trap - EXIT
  ms $PRIMARY "db.adminCommand({setParameter: 1, journalCommitInterval: $ORIGINAL}).ok" > /dev/null || true
  now=$(get_jci $PRIMARY || true)
  if [ "$now" = "$ORIGINAL" ]; then
    echo "[journal] journalCommitInterval on $PRIMARY is back to $now"
  else
    echo "[journal] WARNING could not restore journalCommitInterval on $PRIMARY" \
         "(now: ${now:-unknown}). Restart it with scripts/stop.sh and start.sh" >&2
    [ "$rc" != 0 ] || rc=1
  fi
  exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

set_jci() {   # value in ms: set it, then check the flush thread follows it
  ms $PRIMARY "db.adminCommand({setParameter: 1, journalCommitInterval: $1}).ok" > /dev/null
  [ "$(get_jci $PRIMARY)" = "$1" ] || die "setting did not take"
  sleep 3
  rate=$(ms $PRIMARY '
    const n = () => Number(db.serverStatus().wiredTiger.log["log flush operations"]);
    const a = n(), t = Date.now(); sleep(2000);
    print(Math.round((n() - a) * 1000 / (Date.now() - t)))')
  echo "[journal] interval $1 ms on $PRIMARY: $rate flush rounds a second"
  if [ "$1" = 1 ]; then
    [ "$rate" -gt 200 ] || die "expected several hundred rounds a second at 1 ms"
  else
    [ "$rate" -lt 20 ] || die "expected about 10 rounds a second at 100 ms"
  fi
}

# -------------------------------------------------------------------- runs
if [ "$QUICK" = 1 ]; then
  SCRATCH=$(mktemp -d)
  SESSION=$SCRATCH; OUT=$SCRATCH/measurements; PAIRS=1; CAPTURE=0
  mkdir "$OUT"
  for v in 1 100; do
    sed 's/duration_s: 120 /duration_s: 20 /' "config/jci$v-w1.yaml" > "$SCRATCH/jci$v-w1.yaml"
  done
  CONFIGS=$SCRATCH
else
  SESSION=results/journal_test/$(date -u +%Y%m%dT%H%M%SZ); OUT=measurements; CONFIGS=config
  mkdir -p "$SESSION"
fi
echo "kind,pair,interval_ms,run_dir,capture_dir" > "$SESSION/runs.csv"

newest() { ls -d "$1"/*__"$2" | tail -1; }   # names start with a UTC stamp

pair_run() {   # pair interval
  echo "[journal] pair $1 of $PAIRS, $2 ms"
  set_jci "$2"
  "$PYTHON" -m harness.collect --config "$CONFIGS/jci$2-w1.yaml" \
    --target $TARGET --round-index "$1" --calibrate --out "$OUT"
  echo "pair,$1,$2,$(newest "$OUT" "jci$2-w1__${TARGET}__r$1")," >> "$SESSION/runs.csv"
}

captured_run() {   # interval. Round 0, so it cannot be taken for a pair
  echo "[journal] captured run, $1 ms"
  set_jci "$1"
  capture/capture.sh "jci$1-w1__${TARGET}__r0" -- "$PYTHON" -m harness.collect \
    --config "$CONFIGS/jci$1-w1.yaml" --target $TARGET --round-index 0 --calibrate
  echo "capture,0,$1,$(newest measurements "jci$1-w1__${TARGET}__r0"),$(newest captures "jci$1-w1__${TARGET}__r0")" \
    >> "$SESSION/runs.csv"
}

if [ "$CAPTURE" = 1 ]; then captured_run 100; captured_run 1; fi
for k in $(seq 1 $PAIRS); do
  if (( k % 2 )); then pair_run "$k" 100; pair_run "$k" 1
  else pair_run "$k" 1; pair_run "$k" 100; fi
done

if [ "$QUICK" = 1 ]; then
  "$PYTHON" -m wars.journal_test check "$SESSION"
  rm -rf "$SCRATCH"
  echo "[journal] rehearsal worked. Its numbers are too few to mean anything."
  exit 0
fi

"$PYTHON" -m harness.runs build
if [ "$CAPTURE" = 1 ]; then
  for c in $(awk -F, '$1 == "capture" {print $5}' "$SESSION/runs.csv"); do
    "$PYTHON" -c 'import sys, pathlib; from wars.step1 import decode; decode(pathlib.Path(sys.argv[1]))' "$c"
  done
fi
"$PYTHON" -m wars.journal_test check "$SESSION"
echo "[journal] done. Outcome: $SESSION/OUTCOME.md. Commit it with the new"
echo "[journal] measurements/, captures/ and runs/VALID.csv."
