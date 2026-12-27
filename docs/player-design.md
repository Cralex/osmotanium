# Osmo player design

The player is an original AGS 3.5.1 game that runs Cosmic Osmo from data produced by the
converter. It contains no Cyan content. Everything game-specific is loaded at run time
from files the converter writes next to the game.

## Converter output (next to `osmo.ags`)

| File | Contents |
|---|---|
| `osmo.dat` | Objects (stacks, backgrounds, cards, buttons, fields), their properties, compiled scripts, string table |
| `osmoimg.dat` | All 1-bit images (card and background pictures with masks, icons, movie cast members) plus an index; read with `File.Seek` |
| `osmomov.dat` | Director movies: each frame's tempo, sounds and sprites (cast image, position, ink) |
| `audio.vox` | Every sound as a WAV clip (`au%06X.wav`), filling numbered clip slots the player defines |

Both `.dat` files are binary: little-endian 32-bit ints (`File.ReadRawInt`) and strings in
AGS's `File.WriteString` layout (int32 length including the terminator, bytes, NUL), read
with `File.ReadStringBack`. Text is converted from Mac Roman to Windows-1252.

### Images as text rows

ScummVM 2.6.1's AGS engine crashes or hangs on 1- and 8-bit BMPs, 8- and 24-bit PCX and RLE
TGA, and 24-bit BMPs would make a conversion take more than 300 MB. Instead, each image row is
stored as a string of `A`..`P` characters, one per 4 pixels (the 4-bit pattern), and drawn
with `DrawingSurface.DrawString` in a 16-glyph WFN font whose glyphs are those 4x1 patterns
(`player/tools/wfn.py`). This was verified pixel-exact, at under 20 ms per full card, in ScummVM 2.6.1.
Images with transparency carry two row sets: black pixels and opaque-white pixels.

## Script execution

HyperTalk is parsed by `converter/osmoconv/hypertalk.py` and compiled to bytecode for a
stack machine whose values are strings (HyperTalk is untyped). The instruction set and the
built-in command and function numbering live in `converter/osmoconv/vmspec.py`, which also
generates the player's AGS header, so the converter and player can't drift apart.

* Variables are resolved at compile time: locals (including parameters and `it`) are frame
  slots; globals are numbered game-wide by name.
* Messages follow HyperCard's path: button or field → card → background → stack → player
  built-ins. Handlers are looked up by (object, message number). A handler called from
  another starts at `me` but keeps `the target` (only `send ... to` changes it).
* A message nothing handles on its static path goes through the current card's path (HyperCard's
  dynamic path) only when it was sent from outside that path: a part, card or background of
  another card, or a stack neither current nor in use.
* `repeat with` leaves its variable at the last value the loop ran with, as HyperCard does.
* Blocking commands (`wait`, `play` followed by `wait until the sound is "done"`,
  `playMovie`, visual effects) run AGS `Wait()` loops, so rendering and audio continue.
* Values are strings; whole numbers are worked out exactly as ints, the rest as AGS floats
  (which keep about 7 digits, too few for `the seconds`). Sums, differences and comparisons
  of whole numbers up to 12 digits are exact too: `the seconds` counts from 1904, as on the
  Mac, because the stacks hold Cyan's own readings (Spelunx's terrarium and seed machine),
  and that count passed 2^31 in 1972.
* `the numberFormat` applies when a number is put into a field, the way HyperCard 2 formats
  a number for display; it resets when the handlers finish.
* `do` runs a message, or one of a few statements built at run time: `put` between fields,
  lines of fields and the handler's variables, and `set` of an object's icon, hilite,
  visibility, location or name.
* AGS 3.5's compiler ranks `*` above `/` and `/` above `%`, so `a / b * c` is `a / (b * c)`.
  `tools/check-player.sh` flags such chains in the player.
* A part script with no handlers is kept as text for `the script of` (Spelunx's plant buttons
  hold a `set icon of ...` line that a handler runs with `do`).
* Object state (button icons, visibility, hilites, field text, paintings) lives in player
  arrays. What HyperCard would have written back to the stacks is kept between sessions (see
  below); globals aren't, as in HyperCard.

## Typing and new cards

HyperCard's browse tool types into an unlocked field. In the Spelunx editions a click in one
puts the insertion point there (no mouse messages go to it; `openField`, and `closeField` or
`exitField` when another click closes it). Keys go to the field as `keyDown` (Return as
`returnInField`) and are typed when the path doesn't handle them; `type`, `select [after |
before] text of` a field, `the selectedLoc` (the insertion point's left and the bottom of its
line) and `the selectedText` work on it. That is all the notebook (Nemo) needs: its pages' keyDown
handlers move the last word over, or refuse a letter, when the insertion point runs off the
page. Cosmic Osmo's unlocked fields are filled by its scripts, so it doesn't type into them.

`doMenu "New Card"` adds a card after the current one. The converter leaves 50 blank cards
(F_SPARE) of each background whose scripts make cards after the stack's own, outside the stack's
card count, with ids after the stack's; a new card is the next of them. The kept state lists
the new cards with the card each follows. When none is left the script stays on its card, as
when HyperCard couldn't add one (a full disk).

## Rendering

A background field with HyperCard 2's shared text shows one text on every card; others keep
a text per card. Fields have a scroll (pixels, not kept between sessions).

Layer order matches HyperCard: background picture, background buttons and fields, card
picture (masked), card buttons and fields. `lock screen` defers drawing, and `visual effect` and
`unlock screen with` run transitions from the old frame to the new one.

## Director movies

The converter flattens each movie's score into per-frame sprite lists (cast member, position,
ink) and stores cast bitmaps in `osmoimg.dat`. The player draws frames over the card. Copy,
matte, mask and transparent inks are image draws; reverse and ghost inks use per-pixel
surface operations. A frame's tempo is its frames per second, or a pause (`-n`: n seconds on
that frame, as VideoWorks' tempos 196-255 are). A movie played without `movieNoClear` starts
on its stage colour, white or black (Spelunx's intro).

Movies come from movie files, named as the file, and from stacks: Spelunx keeps its movies in
the `Spelunx` stack's resources, each numbered by its score's resource id, and plays them with
`playMovie name, movieResource, id`. The converter names those `#<id>`. `playMovie movieClose` only closes the open movie (the warp's closeStack).

## Picture windows

HyperCard 2's `picture` command opens a PICT resource in a window over the card (Spelunx's
toaster-card viewer, ocean and building views, puppets and planets). The converter writes each
PICT with its name. The player draws open windows over the card with a one-pixel frame,
showing the picture from the window's scroll; `rect`, `loc` and `scroll` of `window <name>`
work, as do `show`, `hide` and `close window`, `there is a window` and `the windows`. Window
rects are taken as card coordinates: the compact Macs Spelunx targets showed the card window
at the screen's top-left, and `the card window` is the screen's 512x342. A click in a window
sends `mouseDownInPicture name, loc`. A change to a window redraws only its area.

`xMap h, v` opens the cave map (PICT "Map") the same way, as a HyperCard palette: a title bar
to drag it by (sending `moveMap`), a close box, and a `room` property that inverts a 6-pixel dot
at a point of the map. The converter draws pictures of either PICT version: bitmaps, 1-bit
PixMaps, rectangles, ovals, lines, and text in Apple's bitmap fonts (and, for the Japanese edition, Osaka, as the telescope's planet names are). A picture made only of
shapes and text also keeps them, and `xZoom` draws those at its scale, as QuickDraw draws a
picture stretched.

## Add-on commands (XCMDs)

Cyan's add-on commands are native 68000 code, so each one the game needs is reimplemented in
the player from its disassembly: `Elevator`, `xLine`, `xSCL` (ShipChip), `xRG` (RubberGut),
`NumToIcon`, `Animate`, `XCursor`/`SetCursor2`, Spelunx's `xToaster`, its animation studio's
`xClip`, `xCIcon3` and `xMCStamper`, its drawing studio's `xColor`, `xLine` (with the pen size,
pattern and colour `xColor` sets, clipped to the drawing area) and `xPaintPlayer`, the
telescope's `xZoom` and the cave map's `xMap`, and MacroMind's `PlayMovie`, `ClipMovie` and
`GetFrameMovie`. An add-on that draws on the screen draws over the card as shown; the next
full redraw (a card change, `unlock screen`) clears it, as HyperCard's did. Startup checks (`xWindowFrame`, `xVirtual`, `xDepth`, `SetMode`...) are no-ops.

## Colour (Spelunx 2.01, HyperTint)

Spelunx 2.01 colours HyperCard's black-and-white cards with Symplex Systems' HyperTint. Its
colour pictures form a layer over the card whose white shows the card through (`htLock bw`
turns that round: the card's black over the colour). `htChangePict` replaces the layer,
`htAddPict` draws a picture (or a colour icon, or part of TempBuf1, an offscreen copy) into it
or into TempBuf1. From HTAddPict's code: it clips to the rectangle; without `scale` it draws
the picture at its own size, its top-left at the rectangle's, moved up and left by a source
rectangle's top-left (the plant machine's and the toaster counter's strips), and never centres
it (Arwen's switches light the room with pictures a few pixels smaller than their buttons; the
maturity meter shows a growing part of its bar). srcCopy replaces only where the picture lands,
its white included (white shows the card); with `scale` the part is stretched to the rectangle,
a part running off its picture keeping its scale, and `noerase` keeps what the rest of the
rectangle showed (the telescope). A picture, named or numbered, comes from the current stack or a stack in use, as the Resource
Manager would find it (none: nothing is drawn; the Start card's "black" is Nemo's, out of reach).
`htChangePict` erases the colour picture to white and draws the new one at its own size at the
top-left (from its code). `HTTB1TS dest, src` copies part of
TempBuf1 to the screen only (from its code: a CopyBits into a port over the card window) (the telescope's planet frames, Tumnus's x-ray view): the colour
picture is unchanged, so a redraw there shows it again, and the x-ray viewer leaves no trail. HTLock's keywords (from its code) set flags in HyperTint's globals: true/on and false/off
count holds, forceFalse/forceOff clears them, BW/NoBW, Color/NoColor, VBL, colorMap and GoodClip
flags; BW makes HyperTint draw the screen from its other buffer, which the game uses where the
card's black must show over the colour (the Builder's lock, the planet device). `htLock true` holds the screen; `htLock false`/`forcefalse`
shows it through the effects `htVisual` queued. From HTVisual's code, its arguments are effect,
colour, rectangle, speed (0-300, 2 by default) and increment (pixels a step, 32 by default):
a wipe, scroll or pan across a rectangle takes its width / increment steps, each lasting at
least speed ticks (HyperTint's effect loop waits for them from the start of a step). The
tdfBlend fades are tables in HyperTint's main code (TDF1-TDF13): each frame redraws the cells of
a 3x3, 4x4 or 8x4 pattern, copying the new picture's pixel or moving it 1/8, 1/4, 1/2, 3/4 or 7/8
of the way there (tdfBlend7, a move's fade, is a 3-frame ordered dissolve; tdfBlend2 three
whole-screen blends). The player shows each frame as a blend of the share it has brought in,
held for its drawing time at speed 0 on a 25 MHz 68040 (about 5 ticks for a whole-screen
blend, 2 for a copy: an estimate, the one part not in the code) or the speed if longer. Effects on different rectangles play together; a second effect on the same
rectangle is dropped. HyperCard sends `go` through the message path before going, and the
stack's `on go` picks each move's effect (pan towards a turn, a blend otherwise).
The Cave Builder's map (`xRectToClip`, a half-size copy of the screen) is in colour here: from
its code, a ditherCopy CopyBits into an offscreen world at the screen's depth, which averages
the four pixels each new one replaces, and the map's room dot inverts colours.
`xcToaster` (the colour toast game) is reimplemented from its code; `xCIcon3` and
`xMCStamper` draw colour icons (`cicn`), and `deCurse "override"` sets a colour cursor
(`crsr`) that stays until the next.

## Kept state

HyperCard saved changes to stacks as they happened. The player writes what differs from the
converted data to `osmo-<edition>.state` in the save folder (plus a run-length file per
painting) and applies it at startup. Objects are keyed by stack name and HyperCard ids, so a new
conversion of the same disk still matches. On the CD only CO.Hard Disk is writable (the other
stacks are marked read-only by the converter, and their paint changes are dropped on leaving a
card, as on the disc).

A ScummVM save or autosave is AGS's snapshot of the whole engine. After a restore the player
checks that the data files match the save, reopens them (open files aren't saved), ends any
script caught running and redraws.

## ScummVM 2.6.1 runtime facts

- `File.Open("$INSTALLDIR$/…")` reads the converter's files from the game folder.
- 1- and 8-bit BMPs crash 2.6.1 (current ScummVM handles them); images are stored as text rows
  instead (above).
- A converter-written `audio.vox` (CLIB v30, clips named `au%06X.wav`) replaces the editor's
  one, and its WAV clips play.
- Per-pixel `DrawingSurface` reads and writes work (needed for XOR inks).
- `SetMultitaskingMode(1)` is needed or the game pauses when its window is unfocused.
- Current ScummVM ignores `eFileAppend` (writes from the start), so don't rely on appending.
- AGS's `RestartGame` crashed with this player, so "start over" quits instead.
