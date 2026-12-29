#!/bin/bash
# The journal test: majority reads on a secondary after w:1 writes, with the
# primary's journalCommitInterval at 1 ms against the default 100 ms.
# The prediction it tests is results/journal_test/PREDICTION.md.
#
#   scripts/start.sh unchained
#   QUICK=1 capture/run_journal_test.sh     # 2 minute rehearsal, nothing kept
#   capture/run_journal_test.sh             # the test, about 35 minutes
#
# PLAN=captured runs the follow-up instead, results/captured_pairs/PLAN.md:
# 6 pairs with every run captured, pairs with too many skipped reads repeated.
#
#   PLAN=captured QUICK=1 capture/run_journal_test.sh   # 3 minute rehearsal
#   PLAN=captured capture/run_journal_test.sh           # about 35 minutes
#
# PLAN=capture_effect tests whether packet capture changes the effect,
# results/capture_effect/PLAN.md: 12 blocks of a captured and an uncaptured
# pair. The sudo password is asked for first and kept alive until the end.
#
#   PLAN=capture_effect QUICK=1 capture/run_journal_test.sh   # 5 minute rehearsal
#   PLAN=capture_effect capture/run_journal_test.sh           # about 2 hours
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
PLAN=${PLAN:-journal}
case "$PLAN" in
  journal)  RESULTS=results/journal_test;   DOC=PREDICTION.md; MODULE=wars.journal_test ;;
  captured) RESULTS=results/captured_pairs; DOC=PLAN.md;       MODULE=wars.captured_pairs ;;
  capture_effect) RESULTS=results/capture_effect; DOC=PLAN.md; MODULE=wars.capture_effect ;;
  *) echo "PLAN must be journal, captured or capture_effect" >&2; exit 2 ;;
esac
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
  for f in "$DOC" prediction.json; do
    git ls-files --error-unmatch "$RESULTS/$f" > /dev/null 2>&1 \
      && git diff --quiet HEAD -- "$RESULTS/$f" \
      || die "$RESULTS/$f must be committed and unchanged first"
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
  [ -z "${KEEP:-}" ] || kill "$KEEP" 2> /dev/null || true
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
  SESSION=$RESULTS/$(date -u +%Y%m%dT%H%M%SZ); OUT=measurements; CONFIGS=config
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

decode() {
  "$PYTHON" -c 'import sys, pathlib; from wars.step1 import decode; decode(pathlib.Path(sys.argv[1]))' "$1"
}

precheck() {
  echo "[journal] 20 s check: are reads being skipped just after writes?"
  PRE=$(mktemp -d)
  sed 's/duration_s: 120 /duration_s: 20 /' config/jci100-w1.yaml > "$PRE/jci100-w1.yaml"
  "$PYTHON" -m harness.collect --config "$PRE/jci100-w1.yaml" --target $TARGET \
    --round-index 0 --calibrate --out "$PRE" > "$PRE/log" || { cat "$PRE/log"; die "check run failed"; }
  "$PYTHON" -m wars.captured_pairs quality "$(newest "$PRE" "jci100-w1__${TARGET}__r0")" \
    || die "this run would not count. Close other apps and try again"
  rm -rf "$PRE"
}

if [ "$PLAN" = captured ]; then
  CAPS=captures; WANT=6; MOST=10
  if [ "$QUICK" = 1 ]; then CAPS=$SCRATCH/captures; mkdir "$CAPS"; WANT=1; MOST=1; fi

  precheck

  one() {   # attempt interval. Sets OK=0 if the run does not count
    echo "[journal] attempt $1, $2 ms, captured"
    set_jci "$2"
    CAPTURES_DIR=$CAPS capture/capture.sh "jci$2-w1__${TARGET}__r$1" -- "$PYTHON" \
      -m harness.collect --config "$CONFIGS/jci$2-w1.yaml" --target $TARGET \
      --round-index "$1" --calibrate --out "$OUT"
    run=$(newest "$OUT" "jci$2-w1__${TARGET}__r$1")
    echo "pair,$1,$2,$run,$(newest "$CAPS" "jci$2-w1__${TARGET}__r$1")" >> "$SESSION/runs.csv"
    "$PYTHON" -m wars.captured_pairs quality "$run" || OK=0
  }
  good=0; k=0
  while [ $good -lt $WANT ] && [ $k -lt $MOST ]; do
    k=$((k + 1)); OK=1
    if (( good % 2 == 0 )); then one $k 100; one $k 1; else one $k 1; one $k 100; fi
    good=$((good + OK))
    echo "[journal] good pairs so far: $good of $WANT"
  done
  for c in $(awk -F, '$1 == "pair" {print $5}' "$SESSION/runs.csv"); do decode "$c"; done
  if [ "$QUICK" = 1 ]; then
    "$PYTHON" -m $MODULE check "$SESSION"
    rm -rf "$SCRATCH"
    echo "[journal] rehearsal worked. Its numbers are too few to mean anything."
    exit 0
  fi
  "$PYTHON" -m harness.runs build
  "$PYTHON" -m $MODULE check "$SESSION"
  echo "[journal] done. Outcome: $SESSION/OUTCOME.md"
  exit 0
fi

if [ "$PLAN" = capture_effect ]; then
  CAPS=captures; BLOCKS=12; REPEATS=6
  if [ "$QUICK" = 1 ]; then CAPS=$SCRATCH/captures; mkdir "$CAPS"; BLOCKS=1; REPEATS=0; fi
  echo "kind,block,pair,interval_ms,run_dir,capture_dir" > "$SESSION/runs.csv"

  # Two uncaptured pairs in a row take longer than sudo remembers a password.
  SUDO=${CAPTURE_SUDO-sudo}
  if [ -n "$SUDO" ]; then
    $SUDO -v || die "the captures need sudo"
    ( while sleep 60 && kill -0 $$ 2> /dev/null && $SUDO -n -v; do :; done ) 2> /dev/null &
    KEEP=$!
  fi
  precheck

  one() {   # kind block pair interval. Sets OK=0 if the run does not count
    echo "[journal] block $2 of $BLOCKS, pair $3, $4 ms, $1"
    set_jci "$4"
    cap=
    if [ "$1" = captured ]; then
      CAPTURES_DIR=$CAPS capture/capture.sh "jci$4-w1__${TARGET}__r$3" -- "$PYTHON" \
        -m harness.collect --config "$CONFIGS/jci$4-w1.yaml" --target $TARGET \
        --round-index "$3" --calibrate --out "$OUT"
      cap=$(newest "$CAPS" "jci$4-w1__${TARGET}__r$3")
    else
      sleep 5                    # as long as capture.sh takes before a run
      "$PYTHON" -m harness.collect --config "$CONFIGS/jci$4-w1.yaml" --target $TARGET \
        --round-index "$3" --calibrate --out "$OUT"
      sleep 3                    # and after it
    fi
    run=$(newest "$OUT" "jci$4-w1__${TARGET}__r$3")
    echo "$1,$2,$3,$4,$run,$cap" >> "$SESSION/runs.csv"
    "$PYTHON" -m wars.captured_pairs quality "$run" || OK=0
  }
  pair=0; left=$REPEATS; stopped=0
  for b in $(seq 1 $BLOCKS); do
    case "$b" in
      1|8|9)  kinds="captured uncaptured"; order="100 1" ;;
      2|7|10) kinds="uncaptured captured"; order="1 100" ;;
      3|6|11) kinds="uncaptured captured"; order="100 1" ;;
      *)      kinds="captured uncaptured"; order="1 100" ;;
    esac
    for kind in $kinds; do
      while :; do
        pair=$((pair + 1)); OK=1
        for v in $order; do one "$kind" "$b" $pair "$v"; done
        [ $OK = 1 ] && break
        if [ $left = 0 ]; then stopped=1; break 3; fi
        left=$((left - 1))
        echo "[journal] this pair does not count, repeating it ($left repeats left)"
      done
    done
    echo "[journal] blocks done: $b of $BLOCKS"
  done
  [ $stopped = 0 ] || echo "[journal] no repeats left, stopping early"
  ms $PRIMARY "db.adminCommand({setParameter: 1, journalCommitInterval: $ORIGINAL}).ok" > /dev/null
  for c in $(awk -F, '$1 == "captured" {print $6}' "$SESSION/runs.csv"); do decode "$c"; done
  if [ "$QUICK" = 1 ]; then
    "$PYTHON" -m $MODULE check "$SESSION"
    rm -rf "$SCRATCH"
    [ $stopped = 0 ] || die "the rehearsal ran, but a run would not count"
    echo "[journal] rehearsal worked. Its numbers are too few to mean anything."
    exit 0
  fi
  "$PYTHON" -m harness.runs build
  "$PYTHON" -m $MODULE check "$SESSION"
  echo "[journal] done. Outcome: $SESSION/OUTCOME.md"
  exit 0
fi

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
    decode "$c"
  done
fi
"$PYTHON" -m wars.journal_test check "$SESSION"
echo "[journal] done. Outcome: $SESSION/OUTCOME.md. Commit it with the new"
echo "[journal] measurements/, captures/ and runs/VALID.csv."
