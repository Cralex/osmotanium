#!/bin/sh
# Build agscheck from the AGS 3.5.1.22 source tree ($AGS_SRC, see tools-env.example.sh).
set -e
AGS="${AGS_SRC:?set AGS_SRC to the AGS 3.5.1.22 source tree}"
cd "$(dirname "$0")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
# fmem.cpp includes the Windows-only <io.h>, which it does not need
sed '/#include <io.h>/d; s/<Stdarg.h>/<stdarg.h>/' "$AGS/Compiler/fmem.cpp" > "$tmp/fmem.cpp"
clang -c -w -I"$AGS"/Common -o "$tmp/string_compat.o" "$AGS/Common/util/string_compat.c"
clang++ -std=c++11 -O1 -w -fms-extensions -o agscheck main.cpp "$tmp/fmem.cpp" \
  "$AGS"/Compiler/script/*.cpp \
  "$AGS"/Common/script/cc_error.cpp "$AGS"/Common/script/cc_options.cpp "$AGS"/Common/script/cc_script.cpp \
  "$AGS"/Common/util/string.cpp "$AGS"/Common/util/string_utils.cpp "$AGS"/Common/util/stream.cpp \
  "$AGS"/Common/util/datastream.cpp \
  "$tmp/string_compat.o" \
  -I"$AGS"/Compiler -I"$AGS"/Compiler/script -I"$AGS"/Common -I"$AGS"/Common/libinclude "$@"
echo built "$(pwd)/agscheck"
