#!/bin/sh
# Build players on GitHub Actions and download them: tools/cibuild.sh [target]
#
# Runs the "Build player" workflow on the pushed main branch: every game target, one
# (player-cd, player-floppy, player-cd1991, player-spelunx1, or release-<the same>), or
# "release" for all the release ones;
# waits for it, and puts each result in build/vm/<target>/Data (Osmo.ags, acsetup.cfg).
# Push your changes first: the workflow builds what's on GitHub. Needs the GitHub CLI (gh).
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
target="${1:-}"
case "$target" in
  ''|release|player-cd|player-floppy|player-cd1991|player-spelunx1|player-spelunx2|player-spelunx2j|release-cd|release-floppy|release-cd1991|release-spelunx1|release-spelunx2|release-spelunx2j) ;;
  *) echo "unknown target '$target' (player-<edition> or release-<edition> for cd, floppy, cd1991, spelunx1, spelunx2, spelunx2j; or release)" >&2; exit 2 ;;
esac
gh workflow run "Build player" -f target="$target" >/dev/null
sleep 8
run=$(gh run list --workflow "Build player" --event workflow_dispatch -L 1 --json databaseId -q '.[0].databaseId')
echo "run $run"
gh run watch "$run" --exit-status >/dev/null
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
gh run download "$run" -D "$tmp" >/dev/null
for d in "$tmp"/player-*; do
  t="${d##*/player-}"
  rm -rf "$here/build/vm/$t"
  mkdir -p "$here/build/vm/$t"
  cp -R "$d/$t/Data" "$here/build/vm/$t/"
  echo "build/vm/$t/Data"
done
