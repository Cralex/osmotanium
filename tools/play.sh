#!/bin/sh
# Play a converted game for testing: tools/play.sh [folder or edition]
#
#   tools/play.sh                     list the play folders (build/play-*) and pick one
#   tools/play.sh spelunx1            play build/play-spelunx1 (or give any folder)
#   tools/play.sh setup [release] <disk image> [converter options: --fonts, --hypercard,
#                                     --fix-quirks]
#                                     convert the image into build/play-<edition>[-release]
#                                     (-fixed with --fix-quirks) and put in the player from
#                                     build/vm (tools/cibuild.sh)
#   tools/play.sh refresh             set up every play folder again the same way (after
#                                     converter changes or new players)
#
# Games open in ScummVM with your usual settings and save folder (so the log, bookmarks and
# kept progress land where they do when you play). ScummVM comes from $SCUMMVM (tools-env.sh).
set -eu
here="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$here/tools-env.sh" ] && . "$here/tools-env.sh"
scummvm="${SCUMMVM:-scummvm}"
py="$here/.venv/bin/python"
[ -x "$py" ] || py=python3

# "game, edition, data version" from a folder's osmo.dat
describe() {
  "$py" -I - "$1/osmo.dat" <<'EOF'
import struct, sys
try:
    b = open(sys.argv[1], 'rb').read(400)
    ver = struct.unpack_from('<i', b, 4)[0]
    pos, s = 8, []
    for _ in range(4 if ver >= 6 else 1):
        n = struct.unpack_from('<i', b, pos)[0]
        s.append(b[pos + 4:pos + 3 + n].decode('cp1252'))
        pos += 4 + n
    fixed = ', quirks fixed' if s[0].endswith('quirks fixed') else ''
    print(f'{s[2]}, {s[3]}, data {ver}{fixed}' if ver >= 6 else f'Cosmic Osmo (old data {ver}: set up again)')
except Exception:
    print('no game data')
EOF
}

# a path made absolute, anything else as it is
absolute() {
  if [ -e "$1" ]; then echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; else echo "$1"; fi
}

# setup <player|release> <disk image> [converter options...]
setup() {
  kind="$1"; shift
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  : > "$tmp/source"
  echo "$kind" >> "$tmp/source"
  for a in "$@"; do absolute "$a" >> "$tmp/source"; done
  # the image and options, one per line (paths may hold spaces)
  set --
  while IFS= read -r a; do set -- "$@" "$a"; done <<EOF2
$(sed 1d "$tmp/source")
EOF2
  img="$1"; shift
  PYTHONPATH="$here/converter" "$py" -m osmoconv.export "$img" "$tmp/data" "$@" > "$tmp/log" 2>&1 || true
  grep -E '^(game|edition|unsupported|fixed|fix-quirks)' "$tmp/log" || true
  ed=$(sed -n 's/^edition: \([a-z0-9]*\).*/\1/p' "$tmp/log")
  [ -n "$ed" ] && [ -f "$tmp/data/osmo.dat" ] || { echo "conversion failed:"; tail -5 "$tmp/log"; return 1; }
  dir="$here/build/play-$ed"; [ "$kind" = release ] && dir="$dir-release"
  case " $* " in *" --fix-quirks "*) dir="$dir-fixed" ;; esac
  ags="$here/build/vm/$kind-$ed/Data"
  [ -f "$ags/Osmo.ags" ] || { echo "no $kind-$ed player in build/vm: run tools/cibuild.sh $kind-$ed"; return 1; }
  mkdir -p "$dir"
  # remove before copying: old run folders may share these files through hard links
  for f in osmo.dat osmoimg.dat osmomov.dat audio.vox; do rm -f "$dir/$f"; cp "$tmp/data/$f" "$dir/"; done
  for f in Osmo.ags acsetup.cfg; do rm -f "$dir/$f"; cp "$ags/$f" "$dir/"; done
  # colour pictures (Spelunx 2.01): a folder of BMP files beside the game
  rm -rf "$dir/colour"
  [ -d "$tmp/data/colour" ] && cp -R "$tmp/data/colour" "$dir/colour"
  cp "$tmp/source" "$dir/.source"
  echo "${dir#$here/}: $(describe "$dir")"
}

case "${1:-}" in
  setup)
    shift
    kind=player
    [ "${1:-}" = release ] && { kind=release; shift; }
    [ $# -ge 1 ] || { echo "usage: tools/play.sh setup [release] <disk image> [converter options]" >&2; exit 2; }
    setup "$kind" "$@"; exit ;;
  refresh)
    for d in "$here"/build/play-*/; do
      [ -f "$d.source" ] || { echo "${d#$here/}: no .source, skipped"; continue; }
      set --
      while IFS= read -r a; do set -- "$@" "$a"; done < "$d.source"
      (setup "$@") || true
    done
    exit 0 ;;
  '')
    i=0
    for d in "$here"/build/play-*/; do
      [ -f "$d/Osmo.ags" ] || continue
      i=$((i + 1))
      eval "dir_$i=\"\$d\""
      printf '%2d  %-24s %s\n' "$i" "$(basename "$d")" "$(describe "$d")"
    done
    [ $i -gt 0 ] || { echo "no play folders: tools/play.sh setup <disk image>"; exit 1; }
    printf 'play which? '
    read n
    case "$n" in ''|*[!0-9]*) exit 0 ;; esac
    [ "$n" -ge 1 ] && [ "$n" -le $i ] || exit 0
    eval "dir=\"\$dir_$n\"" ;;
  *)
    if [ -d "$1" ]; then dir="$1"; else dir="$here/build/play-${1#play-}"; fi ;;
esac

[ -f "$dir/osmo.dat" ] || { echo "no game in $dir" >&2; exit 1; }
dir="$(cd "$dir" && pwd)"
echo "$(basename "$dir"): $(describe "$dir")"
# pixel-perfect: whole-number scaling, unfiltered (1-bit pictures blur or wobble otherwise)
exec "$scummvm" --path="$dir" --auto-detect --stretch-mode=pixel-perfect --no-filtering --no-aspect-ratio
