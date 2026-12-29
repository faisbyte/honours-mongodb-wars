#!/bin/bash
# Copy the raw files that are not in git to another disk, and check the copy.
#
#   scripts/backup_raw.sh /Volumes/<drive>/honours-mongodb-wars-raw
#   CHECK_ONLY=1 scripts/backup_raw.sh <same folder>    # check again, no copying
#
# What is copied is raw/SHA256SUMS: every raw file with its checksum. Folders
# keep their names, so copying the backup over a clone puts them back in place.
# Nothing is deleted, here or there. Safe to run again: it only fills gaps.
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# = 1 ] || { echo "usage: $0 <folder on another disk>" >&2; exit 2; }
die() { echo "[backup] $*" >&2; exit 1; }
SUMS=${SUMS:-$PWD/raw/SHA256SUMS}
DEST=$1
[ -s "$SUMS" ] || die "no checksum list at $SUMS"
disk() { df -P "$1" | awk 'NR == 2 {print $1}'; }
[ -d "$(dirname "$DEST")" ] || die "$(dirname "$DEST") is not there. Is the drive plugged in?"

if [ "${CHECK_ONLY:-0}" != 1 ]; then
  [ "$(disk "$(dirname "$DEST")")" != "$(disk .)" ] || [ "${SAME_DISK_OK:-0}" = 1 ] \
    || die "$DEST is on this Mac's own disk, so it would not be a backup"
  mkdir -p "$DEST"
  list=$(mktemp); trap 'rm -f "$list"' EXIT
  cut -c67- "$SUMS" > "$list"
  need=$(tr '\n' '\0' < "$list" | xargs -0 stat -f %z | awk '{s += $1} END {printf "%d", s / 1024}')
  free=$(df -Pk "$DEST" | awk 'NR == 2 {print $4}')
  have=$(du -sk "$DEST" | cut -f1)
  [ $((free + have)) -gt "$need" ] || die "needs $((need / 1024)) MB, only $((free / 1024)) MB free"
  echo "[backup] copying $(wc -l < "$list" | tr -d ' ') files, $((need / 1024)) MB, to $DEST"
  rsync -rt --files-from="$list" ./ "$DEST/"
  cp "$SUMS" "$DEST/SHA256SUMS"
fi

echo "[backup] checking every file in the copy against its checksum"
[ -d "$DEST" ] || die "$DEST is not there"
want=$(wc -l < "$SUMS" | tr -d ' ')
report=$(cd "$DEST" && shasum -a 256 -c "$SUMS" 2> /dev/null || true)
good=$(grep -c ': OK$' <<< "$report" || true)
if [ "$good" != "$want" ]; then       # only a full count of OKs is a pass
  grep -v ': OK$' <<< "$report" >&2 || true
  die "THE COPY IS NOT GOOD: only $good of $want files match"
fi
echo "[backup] all $want files in the copy match"
