#!/bin/sh
# Compile-check the player's AGS scripts on macOS or Linux (seconds, no Windows needed), with
# AGS's own script compiler (tools/agscheck). Needs AGS_TEMPLATES and AGS_SRC (tools-env.sh).
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$here/tools-env.sh" ] && . "$here/tools-env.sh"
: "${AGS_TEMPLATES:?set AGS_TEMPLATES (see tools-env.example.sh)}"
: "${AGS_SRC:?set AGS_SRC (see tools-env.example.sh)}"
export AGS_SRC
proj="$(mktemp -d)"
trap 'rm -rf "$proj"' EXIT
"$here/.venv/bin/python" "$here/player/tools/make_project.py" "$AGS_TEMPLATES" "$proj/p" Osmo \
  "$here/player/src/PlayerGlobal.asc" --nibble-font --vmspec-header --src "$here/player/src" \
  --module Osmo --clip-slots 4 --define OSMO_GAME=osmo --define "OSMO_TITLE=Cosmic Osmo" > /dev/null
"$here/.venv/bin/python" "$here/tools/agscheck/check.py" "$proj/p"
"$here/.venv/bin/python" "$here/tools/agscheck/precedence.py" "$here"/player/src/*.asc && echo "precedence: ok"
