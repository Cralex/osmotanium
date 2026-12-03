# Copy to tools-env.sh (not committed) and set the paths for your machine. Only the developer
# tools on macOS or Linux use it (tools/check-player.sh, tools/runtest.sh); the player itself is
# built on Windows by player/build.ps1.

# AGS 3.5.1.22 editor's Templates folder (from the AGS 3.5.1.22 download)
export AGS_TEMPLATES="$HOME/ags/AGS-3.5.1.22/Templates"
# AGS 3.5.1.22 source tree (github.com/adventuregamestudio/ags, tag v.3.5.1.22): the script
# compiler that tools/agscheck builds from
export AGS_SRC="$HOME/ags/ags_3.5.1.22_source"
# the ScummVM to test with (2.6.1 is the oldest the player supports)
export SCUMMVM="/Applications/ScummVM.app/Contents/MacOS/scummvm"
