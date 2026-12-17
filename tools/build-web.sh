#!/bin/sh
# Assemble the web converter: tools/build-web.sh <player zips> <out>
#
# <player zips> holds the release's osmotanium-<label>-<edition>[-debug].zip files
# (tools/package-players.sh). <out> gets the page (web/), the converter package, the wheels it
# needs from PyPI, the players and site.json, which tells the worker what's where. The players
# and the converter must come from the same commit (the release's tag).
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
players="$1"; out="$2"
: "${players:?player zips folder}" "${out:?output folder}"
PYODIDE=314.0.8         # Python 3.14; the worker loads it from jsDelivr
python="${PYTHON:-python3}"
[ -x "$here/.venv/bin/python" ] && [ -z "$PYTHON" ] && python="$here/.venv/bin/python"

rm -rf "$out"
mkdir -p "$out/players" "$out/wheels"
out="$(cd "$out" && pwd)"
cp "$here/web/index.html" "$here/web/worker.js" "$here/web/convert.py" "$out/"
(cd "$here/converter" && zip -q -r -X "$out/osmoconv.zip" osmoconv -x '*/__pycache__/*' '*.pyc')
# the converter's own requirements, as pure-Python wheels (Pillow comes with Pyodide)
"$python" -m pip download --quiet --no-deps --only-binary :all: --dest "$out/wheels" \
  "machfs==1.3" "macresources==1.2"
n=0
for z in "$players"/osmotanium-*.zip; do
  [ -f "$z" ] || continue
  cp "$z" "$out/players/"
  n=$((n + 1))
done
[ "$n" -gt 0 ] || { echo "no player zips in $players" >&2; exit 1; }
(cd "$here/converter" && "$python" - "$out" "$PYODIDE" <<'EOF'
import json, os, re, sys
from osmoconv import games, version
out, pyodide = sys.argv[1], sys.argv[2]
players = {}
for name in sorted(os.listdir(os.path.join(out, 'players'))):
    ids = '|'.join(sorted((re.escape(e.id) for e in games.EDITIONS), key=len, reverse=True))
    m = re.fullmatch(rf'osmotanium-.+?-({ids})(-debug)?\.zip', name)
    if m:
        players[m.group(1) + (m.group(2) or '')] = f'players/{name}'
site = {
    'version': version.describe(),
    'data_version': version.DATA_VERSION,
    'pyodide': pyodide,
    'converter': 'osmoconv.zip',
    'wheels': sorted(f'wheels/{w}' for w in os.listdir(os.path.join(out, 'wheels'))),
    'players': players,
}
json.dump(site, open(os.path.join(out, 'site.json'), 'w'), indent=1)
print(json.dumps(site, indent=1))
EOF
)
