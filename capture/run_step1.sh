#!/bin/bash
# The Step 1 collection plan: captured cells plus uncaptured controls.
#
#   capture/run_step1.sh            # 2 rounds, about 25 minutes
#   ROUNDS=1 capture/run_step1.sh   # a quick first look
#
# Captured cells (the component data):
#   wars-w1   rs-secondary-majority   C, B_i and the stale-read mixture
#   wars-w1   direct-2701x-majority   snapshot step on each secondary
#   wars-wmaj rs-primary-local        C against the majority ack
# Controls, same cells WITHOUT capture, alternated with the captured ones:
#   if tcpdump perturbs the system, ack and stale-rate distributions differ
#   between captured and uncaptured runs, and Step 0 can show it.
#
# Order alternates captured/uncaptured and reverses every other round so
# drift cannot pass for a capture effect. Requires the set to be running
# (scripts/start.sh unchained) with a star topology.
set -euo pipefail
cd "$(dirname "$0")/.."
ROUNDS=${ROUNDS:-2}

cells=(
  "wars-w1 rs-secondary-majority"
  "wars-w1 direct-27018-majority"
  "wars-w1 direct-27019-majority"
  "wars-w1 direct-27020-majority"
  "wars-wmaj rs-primary-local"
)
controls=(
  "wars-w1 rs-secondary-majority"
  "wars-wmaj rs-primary-local"
)

collect() {   # config target round
  python -m harness.collect --config "config/$1.yaml" --target "$2" \
    --round-index "$3" --calibrate
}

for r in $(seq 1 "$ROUNDS"); do
  order=("${cells[@]}")
  if (( r % 2 == 0 )); then
    order=(); for (( i=${#cells[@]}-1; i>=0; i-- )); do order+=("${cells[$i]}"); done
  fi
  k=0
  for cell in "${order[@]}"; do
    set -- $cell
    capture/capture.sh "$1__$2__r$r" -- python -m harness.collect \
      --config "config/$1.yaml" --target "$2" --round-index "$r" --calibrate
    # an uncaptured control after the first two captured cells of each round
    if (( k < ${#controls[@]} )); then
      set -- ${controls[$k]}
      echo "[plan] control (no capture): $1 $2 round $r"
      collect "$1" "$2" "$r"
    fi
    k=$((k + 1))
  done
done
python -m harness.runs build
echo "[plan] done. Next: python -m wars.step1 captures/* --decode"
