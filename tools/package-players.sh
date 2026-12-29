#!/bin/sh
# Zip built players for a GitHub release: tools/package-players.sh <artifacts> <label> <out>
#
# <artifacts> holds the "Build player" workflow's artifacts (player-<target>/<target>/Data).
# Writes <out>/osmotanium-<label>-<edition>.zip for the release players and
# osmotanium-<label>-<edition>-debug.zip for the ones that write a debug log. Each holds
# Osmo.ags, acsetup.cfg, LICENSE and a short README.txt. The workflow's audio.vox is a
# placeholder (the converter writes the real one), so it stays out.
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
in="$1"; label="$2"; out="$3"
: "${in:?artifacts folder}" "${label:?label}" "${out:?output folder}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
version=$(cd "$here/converter" && python3 -c 'from osmoconv import version as v; print(f"{v.describe()} (data version {v.DATA_VERSION})")')
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
n=0
for d in "$in"/player-*/*/Data; do
  [ -d "$d" ] || continue
  target="$(basename "$(dirname "$d")")"
  case "$target" in
    release-*) edition="${target#release-}"; name="$edition" ;;
    player-*) edition="${target#player-}"; name="$edition-debug" ;;
    *) continue ;;
  esac
  game="Cosmic Osmo"
  case "$edition" in
    spelunx1) game="Spelunx"; what="Spelunx 1.0 (1991)" ;;
    spelunx2) game="Spelunx"; what="Spelunx 2.01 (1993, colour; its StuffIt archive converts as it is)" ;;
    spelunx2j) game="Spelunx"; what="Spelunx 2.01J (1995, the Japanese CD; colour)" ;;
    cd) what="the 1993 CD (version 1.2, .iso images)" ;;
    cd1991) what="the 1991 CD (HyperCard 1.x stacks, .toast images)" ;;
    floppy) what="the floppy (.img images)" ;;
    *) what="$edition" ;;
  esac
  log=""
  case "$name" in *-debug) log="

This build writes a debug log (ags-osmo.log) to its save folder: attach it to bug reports." ;; esac
  z="$tmp/$name"
  mkdir -p "$z"
  cp "$d/Osmo.ags" "$d/acsetup.cfg" "$here/LICENSE" "$z/"
  cat > "$z/README.txt" <<EOF
Osmotanium $version: the $game player for $what.

Convert your own disk image with the converter of the same version, put Osmo.ags and
acsetup.cfg in the folder it wrote (next to osmo.dat), and add that folder to ScummVM.$log

https://github.com/Cralex/osmotanium
EOF
  rm -f "$out/osmotanium-$label-$name.zip"
  (cd "$z" && zip -q -X "$out/osmotanium-$label-$name.zip" Osmo.ags acsetup.cfg LICENSE README.txt)
  echo "$out/osmotanium-$label-$name.zip"
  n=$((n + 1))
done
[ "$n" -gt 0 ] || { echo "no players found in $in" >&2; exit 1; }
