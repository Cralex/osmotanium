#!/bin/sh
# Run an automated player test: tools/runtest.sh <run folder> [seconds]
#
# The folder holds game/ (the player, converted data and osmo.autotest) and scummvm.ini.
# Screenshots and the log go to <folder>/saves (ags-NAME.bmp, ags-osmo.log), not to the
# ScummVM save folder used for playing. ScummVM is killed after the time limit (default 120 s),
# since a hung ScummVM ignores `timeout`.
set -u
dir=$(cd "$1" && pwd)
limit=${2:-120}
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$here/tools-env.sh" ] && . "$here/tools-env.sh"
scummvm="${SCUMMVM:-scummvm}"
ini="$dir/scummvm.ini"
[ -f "$ini" ] || printf '[scummvm]\nupdates_check=0\nstretch_mode=pixel-perfect\nfiltering=false\n' > "$ini"
grep -v '^savepath=' "$ini" > "$ini.tmp"
awk -v p="savepath=$dir/saves" '{print} /^\[scummvm\]$/{print p}' "$ini.tmp" > "$ini"
rm -f "$ini.tmp"
mkdir -p "$dir/saves"
rm -f "$dir/saves"/ags-*.bmp "$dir/saves/ags-osmo.log"
"$scummvm" --config="$ini" --path="$dir/game" --auto-detect > "$dir/run.txt" 2>&1 &
pid=$!
i=0
while kill -0 $pid 2>/dev/null && [ $i -lt "$limit" ]; do sleep 1; i=$((i + 1)); done
if kill -0 $pid 2>/dev/null; then kill -9 $pid; echo "killed after $limit s"; fi
ls "$dir/saves"
