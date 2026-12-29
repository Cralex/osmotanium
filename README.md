# Osmotanium

Play Cyan's HyperCard games in [ScummVM](https://www.scummvm.org), from your own copy.
Osmotanium converts the game on your disk image into data for a small card player that runs in
an engine ScummVM already supports (AGS). It plays two of them, with their sounds, music and
MacroMind Director animations: *Cosmic Osmo and the Worlds Beyond the Mackerel* (Cyan, 1989),
the floppy and both CD releases; and *Spelunx and the Caves of Mr. Seudo* (Cyan, 1991), the
black-and-white original, the colour version and the Japanese CD.

No game data is included, and none is ever uploaded: you convert your own copy.

> **How this was made.** The code, the automated testing and this documentation were done by
> an AI (Claude, Anthropic's model, working in Claude Code). The playtesting was done by a
> person, [Cralex](https://github.com/Cralex), who played the editions, reported what was
> wrong and checked the fixes. Osmotanium isn't affiliated with Cyan.

## Playing

You need ScummVM 2.6.1 or later and a disk image of one of these:

| Game | Edition | Player |
|---|---|---|
| Cosmic Osmo | Floppy (version 1.6, 1992) | `floppy` |
| Cosmic Osmo | CD (version 1.2, 1993) | `cd` |
| Cosmic Osmo | CD (1991, HyperCard 1.x stacks) | `cd1991` |
| Spelunx | 1.0 (1991, black and white, floppy) | `spelunx1` |
| Spelunx | 2.01 (1993, colour, a StuffIt archive) | `spelunx2` |
| Spelunx | 2.01J (1995, the Japanese CD, colour) | `spelunx2j` |

The converter tells the editions apart by their contents, and reads the usual image formats
whatever their names: a plain image (`.iso`, `.toast`, `.img`, `.hfs`, a dump of your own disc
or floppy), a raw CD dump with 2352-byte sectors (`.bin` or `.mdf`; choose the `.bin`, not the
`.cue`), a `.dmg` (compressed or not), a Disk Copy 4.2 floppy image, or any of these in a
MacBinary wrapper. A classic StuffIt archive (`.sit`, as Spelunx 2.01 came) is read as it
is; unpack other archives (`.zip`, `.7z`) first. On the Japanese Spelunx CD the game is still
inside its installer, and the converter unpacks it from there. Disk Copy 6 compressed images
aren't readable: use an uncompressed copy. Osmo's 1989 original floppy and 1990 CD haven't
been tried.

**The Japanese Spelunx needs the Osaka font** to draw its text, as KanjiTalk did. On a Mac, the
command-line converter finds macOS's own copy. Otherwise, give an `Osaka.ttf` with `--fonts`
(or, on the web converter, under *More options* → *Apple's fonts*). On a Mac, Font Book shows
where it is: select Osaka and choose *File → Show in Finder*.

### In your browser

The [web converter](https://cralex.github.io/osmotanium/) does everything: choose your disk
image, convert (a few minutes), save the zip and unzip it. It runs entirely in your browser;
the image never leaves your computer. Then [add the folder to ScummVM](#add-it-to-scummvm).

### On the command line

You need Python 3 (tested with 3.14 and 3.15). From the [latest release](https://github.com/Cralex/osmotanium/releases/latest),
download the source code and the player zip for your edition (the `-debug` players write a log
for bug reports). In the unpacked source folder:

```sh
python3 -m venv .venv && .venv/bin/pip install -r converter/requirements.txt
cd converter
../.venv/bin/python -m osmoconv.export "/path/to/Cosmic Osmo CD.iso" "../Cosmic Osmo (CD)"
```

(On Windows, the Python is `.venv\Scripts\python`.) This writes `osmo.dat`, `osmoimg.dat`,
`osmomov.dat` and `audio.vox` to the folder, and says which edition it found. Unzip the player
for that edition into the same folder: `Osmo.ags` and `acsetup.cfg` go next to `osmo.dat`.

Options: `--fonts` uses Apple's own fonts (see [Fonts](#fonts)). For the 1991 CD,
`--hypercard` with HyperCard or another edition's disk image, if you have one, gives
HyperCard's own Boing and Harpsichord sounds. `--fix-quirks` corrects the mistakes in Cyan's
scripts (and a few in the data) that the next section marks as fixable, instead of keeping the game exactly as it shipped.

### The latest changes

Between releases, `main` has the newest fixes, not yet playtested as a whole. Clone
the repository and convert as above, then take your edition's player from the
[snapshot](https://github.com/Cralex/osmotanium/releases/tag/snapshot) pre-release, which is
rebuilt from `main`. The converter and the player must share a data version (the converter's
`--version` shows its own); if they don't, the game says so when it starts. To go back to a
release, convert again with that release.

### Add it to ScummVM

In ScummVM, choose **Add Game…** and pick the game folder. ScummVM lists it as an unknown AGS
game ("Cosmic Osmo (CD)", "Cosmic Osmo (CD 1991)", "Cosmic Osmo (Floppy)", "Spelunx 1.0",
"Spelunx 2.01" or "Spelunx 2.01J"); that's expected, so play it anyway. Each edition has its own save folder, so keep each one in its own folder and
they won't share progress.

**Set pixel-perfect scaling.** Most of the pictures are black and white, built of 1-pixel
dither patterns, and at an uneven scale or with filtering they blur or show stripes. Select the
game, choose **Game Options… → Graphics**, tick **Override global graphic settings**, set
**Stretch mode** to **Pixel-perfect scaling** and untick **Filter graphics**.

## Keys

The game is played with the mouse. A few keys stand in for things the original offered through
the Mac's menus, the Finder or the keyboard:

- **H: help** (CD). Opens *Cosmic Osmo Help*, which the original only offered from its
  installer's welcome dialog or as a separate file on the CD. Its Quit button returns you to
  where you were (on the 1991 CD, which has no Quit, its Home and "Play Cosmic Osmo CD"
  buttons do).
- **H at the Cave Builder's lock** (Spelunx). Shows Cyan's *Builder Key*, the sheet that came on
  the game's disk pairing each letter with its picture (see [The Cave Builder's lock](#the-cave-builders-lock)).
- **A: about.** The game's own "About Cosmic Osmo…" box (version and copyright), which it put in
  the Mac's Apple menu. The 1991 CD has none (it ran inside HyperCard, without menus of its
  own), so there A does nothing.
- **Ctrl-Q: quit**, standing in for the Mac's Command-Q on every platform (on a Mac, Command-Q
  quits ScummVM itself). The CD shows its end credits first; their Quit button leaves the game.
- **Typing:** on the typewriters, the keyboard types, as on the Mac (clicking the keys works too).
  In Spelunx, click on a page of the notebook (Nemo's bookshelf) to write in it; the arrow keys
  move the insertion point. While you type, H, A and B type letters instead of their shortcuts.
- **Ctrl-N: start over.** Forgets everything the game has kept (see below), after asking. The
  game then quits; it starts afresh the next time you play.
- **B or F12: bookmark** for bug reports: saves a screenshot to the save folder (and, in the `player-` builds, notes the location in the log).
  On the typewriters B types a letter, so use F12 there.

Not available:

- **Child-proof Mode…** (floppy, File menu) hid the Mac's menu bar and window title bar so a child
  couldn't leave the game. ScummVM has no Mac menu bar to hide, so there's nothing to gain from it.

## Saving

There are no save slots, just as in the original: HyperCard wrote every change to the stacks
as you played, and each launch began with the intro but kept those changes. The port does the
same, writing them to the ScummVM save folder (as you change cards, every few seconds, and when
you quit with Ctrl-Q):

- **Osmo's floppy and every Spelunx:** everything is kept, as the game was installed on a hard
  disk.
- **Osmo's CDs:** only what the installer copied to the hard disk, "Copy of CO.Hard Disk", is kept:
  the easel painting, the arcades' high scores, the radio stations, the TV tapes and so on.
  The other stacks ran from the disc, which can't be written to.

What's kept: buttons and fields (where they are, shown or hidden, their icons and text),
paintings, and the pages Spelunx's notebook adds as you fill it. Variables aren't, as in
HyperCard. The file is `osmo-<player>.state` (`osmo-cd.state`, `osmo-spelunx2.state` and so on),
plus one file per painting,
written only when something changed; Ctrl-N deletes them.

Your progress carries over to new versions of Osmotanium: a new player, or a new conversion of
the same disk, picks up the kept state.

ScummVM and AGS also write files of their own to the save folder: AGS's restart point
(`ags.999`, at each launch) and, if ScummVM's autosave is on, autosaves (`ags.000`, about
12 MB). Loading an autosave is safe: it returns you to that moment, and the kept state follows
it. It only works with the same player build and the same converted data, so not after an
update; otherwise the game says so and quits. To avoid the autosave files, set ScummVM's
Autosave to Never (Options → Misc).

## Original behaviour that looks like a bug

The player runs Cyan's own HyperCard scripts, so it keeps their quirks. Each of these
comes from the game's scripts or artwork, not from the port. The ones marked **(fixable)** are
mistakes in the scripts (or, for the X and the professor, in the shipped data; for the boards
on Osmo, HyperCard's drawing order), which the converter corrects when given `--fix-quirks`;
the converter lists the fixes it made.

- **The floppy bass keeps playing after its song ends** (living room, CO.1). **(fixable)** The script
  loops the bass animation until you click; only a click stops it. The CD version stops
  it when the music ends.
- **Moving the match to the top-left corner blows up a bone** (doghouse, CD). **(fixable)** Bones that
  aren't laid out, or that the dog has eaten, are hidden in that corner, and the script
  doesn't check whether a bone is visible.
- **The match can't be put away with a click** (doghouse, CD). **(fixable)** The script only checks the
  mouse button after thousands of passes through a loop (two nested loops share a counter),
  so you have to hold the button down until it comes round: about 17 seconds here, and longer
  on the Macs of the time. Its cursor animation also stops after the first few frames for
  the same reason. Moving the match over a bone (or the top-left corner) ends it too.
- **The X is already painted on the doghouse wall** (floppy, CO.8). **(fixable)** The floppy was shipped
  with the X showing; on the CD it's hidden until you use the paint can.
- **The Mac is on again when you come back** (floppy, CO.5). The doorway, the phone and
  the close-ups all return to the room view with the Mac switched on.
- **The light switch flashes twice on one click** (CO.11). **(fixable)** It flashes while the button
  is held, and once more on release; a normal click is still held when the script starts.
- **The tape recorder starts with a recording on it** (floppy and 1991 CD; the 1993 CD's is
  blank). The 1991 CD's is a few snare and bongo hits. The difference is in the disk images
  themselves.
- **Turning a page shows the old page again before the new one fades in** (1991 CD, CO.15).
  **(fixable)**
  Its page-turn movie ends without movieNoUpdate, so HyperCard redraws the card before the
  dissolve; the 1993 CD added it, keeping the turned page on screen.
- **One baby Osmo's nose honks at two pitches** (1991 CD, CO.15's family page, the bottom-right
  baby). **(fixable)** Its script says `play nosehonk1 tempo c5` with the tempo's number missing, so the
  press plays the honk at its recorded pitch (middle C) and the release an octave higher. The 1993 CD
  added the tempo.
- **The professor's face goes blank for a moment when you beat him** (CD, CO.25). **(fixable)** Right after
  the coffee splash, one frame of his losing animation has his head and nose but no eyes or
  mouth.
- **The Morse key sounds like Osmo's nose** (CO.13). It plays the same sound.
- **Either fish in the microscope moves both** (CD, CO.25). Both fish play the same movie, which
  moves the left fish and then the right one.
- **The birds fly away before their song ends** (weathervane, CD). The song plays in the
  background while the shorter movie runs.
- **The throne room's violin and trumpet songs stop early** (CD, CO.21). **(fixable)** The disc has 7
  parts of each, but the music buttons' scripts stop after part 5 (on the 1991 CD, the
  right-hand button plays all 7).
- **The elevator car in the hole changes as it stops** (CO.25). That's its door sliding open,
  seen through the hole.
- **A board dragged onto Osmo goes over his hips but under his belly** (CD, CO.25). **(fixable)**
  The boards belong to the background, and Osmo's upper half is the card's picture, which
  HyperCard always draws over the background's parts. The fix draws the boards above it, and
  his speech bubbles, in the same pictures, above the boards.
- **A radio station goes quiet for a moment now and then** (CD, CO.22's radio). **(fixable)** A
  station starts its song at a random part, and the radio adds one before playing; when the
  random part is the last, it asks for one past the end, which doesn't exist, and is silent
  for that part's turn.
- **The background behind the secretary shifts slightly** (CO.7). The animation brings its
  own copy of that part of the picture, and the copy differs by a few pixels.
- **Ship Chip Lander's attract mode always shows the rocket** (CD arcade machine). The game
  itself flies the ship of the chip in the socket, but the demo between games is a recorded
  animation of the rocket, the first chip's ship.
- **Stepping back to the seed machine can play two transitions** (Spelunx, Arwen). **(fixable)** The views
  either side return to the card you left from. If that was the machine's own card while a
  plant grows, the machine's background then dissolves on to the card showing the plant.
- **The gas display jumps back when you touch the voltage slider** (Spelunx, Nemo). The arrows
  only choose a gas; the button at the display's left pumps it into the tube. Until then the
  slider turns the display back to the gas already in the tube.

## The Cave Builder's lock

Spelunx's Cave Builder is on the elevator's middle floor: drag the elevator's lever halfway down
and let go (the up and down buttons only go to the top and bottom). Its door is locked with three
random pictures. Set each letter below to the picture's letter, then press the button at the top
left. The pairs aren't the pictures' first letters; Cyan shipped them as a text file on the disk,
*Builder Key*, which H shows at the lock:

| | | | |
|---|---|---|---|
| A Lightbulb | H Lizard | O Telephone | V Lock |
| B Ball | I Moon | P Planet | W TV |
| C Train | J Alien (Osmo?) | Q Tiger | X Smiley |
| D Heart | K Teapot | R Ant | Y Cherry |
| E Flower | L Bee | S Sun | Z Umbrella |
| F Fish | M Pig | T Music note | |
| G Cave | N House | U Clown | |

## What the port can't do

- **The puppets don't talk along with you** (Spelunx, Tumnus). On a Mac with a microphone,
  their mouths move with the sound level it picks up. ScummVM offers no microphone input,
  so the puppets move only when you work their strings.

## Fonts

Text in the game's own fonts (Osmo's face, signs, slides) is drawn from the game's data. Text
in the Mac system fonts uses stand-ins shipped with the converter:

- **Chicago 12:** [ChiKareGo2](https://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3780) by Giles Booth (CC BY)
- **Geneva 9:** [FindersKeepers](http://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3809) by Giles Booth (CC BY)
- **Monaco 9:** [Monaco 9](https://fontstruct.com/fontstructions/show/1744750) by Techstar01, cloned from
  ["Monaco"](https://fontstruct.com/fontstructions/show/753435) by Jamie Place (CC BY-SA 3.0)
- **Geneva 12:** drawn for this project

Details and licences: [converter/osmoconv/fonts_data/CREDITS.md](converter/osmoconv/fonts_data/CREDITS.md).

**Using Apple's fonts from your own Mac software:** pass `--fonts` to the converter (or use
the web converter's *More options*) with a
System file, a font suitcase, a folder of them, or a classic Mac disk image that contains them.
Apple's fonts then take priority over the stand-ins:

```sh
python -m osmoconv.export "Cosmic Osmo CD.iso" out --fonts "System 7.1 Fonts.img"
```

The converter reads fonts stored as ordinary files: a System file (System 6 and 7.0 keep their
fonts in it), font suitcases in a System 7.1+ Fonts folder, or a bootable system disk. HFS disk
images, raw or in Disk Copy 4.2 format, work; so do MacBinary files and, on macOS, files with
resource forks. Fonts inside compressed installer archives (such as the System 7.5 install
disks) aren't readable.

## Reporting bugs

Check [the list above](#original-behaviour-that-looks-like-a-bug) first: some oddities are the
original game's. Otherwise, [open an issue](https://github.com/Cralex/osmotanium/issues) with:

- your edition and Osmotanium's version (the page footer, the release name, or the
  converter's `--version`);
- what you did and what happened. With a `-debug` player, press **B** (or **F12**) where it
  happens: it saves a screenshot and notes the place in the log. Attach the screenshot and
  `ags-osmo.log` from the game's save folder (ScummVM's Options → Paths shows where).

## Licence

Osmotanium is under the [MIT licence](LICENSE): anyone may use it, including the owners of the
games it plays, for their own releases. The stand-in fonts the converter ships keep their own
licences ([fonts_data/CREDITS.md](converter/osmoconv/fonts_data/CREDITS.md)). The games
themselves aren't part of it: they belong to their owners, and you convert your own copy.
Cosmic Osmo is Cyan's; Osmotanium isn't affiliated with Cyan.

# For developers

## The converter

`python -m osmoconv.export <disk image> <output folder> [--fonts <file or disk image>]...`
reads HFS disk images (the formats under [Playing](#playing)) and converts the stacks, scripts, pictures, icons,
cursors, fonts, sounds and Director movies. Two more commands help with investigating:
`python -m osmoconv survey <image>` summarises an image, and
`python -m osmoconv extract <image> <folder>` dumps every card as a PNG, the scripts as JSON,
the sounds as WAV and the movies' frames. `tools/show.py` prints one card's scripts.

**Games and editions** are listed in `games.py`, which tells them apart by the stacks on the
disk, and names the player each one needs. Spelunx's colour editions draw with HyperTint, a
colour add-on Cyan used, which the player reimplements (its design notes:
[docs/player-design.md](docs/player-design.md)). StuffIt and Compact Pro archives are unpacked
by `archives.py`.

**The earlier CD release** (files dated 1991, HyperCard 1.2.5 stacks, with the game in
"Cosmic Osmo (11kHz)" and "Cosmic Osmo (22kHz)" folders) converts too, from its 22 kHz copy,
and plays in its own player build, `player-cd1991`. Its movies' stock MacroMind sounds
(explosions, footsteps, birds, the machine gun and so on) are stored as scripts for the
synthesizer in its MacroMind Player 2.0 rather than as recordings; the converter runs them
as that player did (`synth.py`, with the waveform and note table read from the disk), and
like the original, the player stops one when the movie's score lets go of it. HyperCard
1.2.5 supplied the hand cursor and the Boing and Harpsichord sounds, which aren't on the disc:
the hand is the upside-down room's cursor turned over (it's the 1993 CD's hand), and the
sounds come from `--hypercard` (HyperCard, or another Cosmic Osmo edition's disk image), or
are stand-ins made by the converter. The floppy
edition this was tested with
is Cyan's 1992 version 1.6; the 1989 original hasn't been tried. Some copies of the floppy
image going around were saved after someone played them, which HyperCard does as you go: in
one, Osmo's ship door on the first card already starts open.

| Module | Does |
|---|---|
| `disk.py`, `rsrc.py` | HFS disk images (via `machfs`; unwrapping raw CD dumps, MacBinary, Disk Copy 4.2 and `.dmg`), Mac resource forks |
| `stack.py`, `woba.py` | HyperCard 2 stacks; their WOBA-compressed 1-bit pictures |
| `hypertalk.py`, `compiler.py`, `vmspec.py` | HyperTalk parsing; compiling to the player's bytecode; the shared instruction set |
| `director.py`, `dirrender.py` | MacroMind Director 3 movies: cast, bitmaps, score; compositing frames with 1-bit inks |
| `sound.py`, `notes.py` | `snd ` resources to WAV; HyperCard's `play` notes rendered at pitch |
| `synth.py` | the 1991 CD's MacroMind synthesizer sounds (scripts and the explosions' noise routine) |
| `fonts.py`, `pict.py` | Bitmap fonts (the game's, Apple's or the stand-ins); 1-bit PICTs |
| `games.py` | The games and editions, and which one a disk holds |
| `export.py`, `clib.py` | Writing the player's data files and `audio.vox` |

Format reference for Director: ScummVM's Director engine (`engines/director`). How the player
works: [docs/player-design.md](docs/player-design.md).

## Building the player

The AGS 3.5.1 editor is a 32-bit Windows .NET program, so the player is built on Windows 10 or
11: an x64 PC, or a virtual machine. On a Mac with Apple Silicon, Windows 11 for ARM in a VM
(UTM, for example) works. `player/build.ps1` does everything: it downloads and checksum-verifies
AGS 3.5.1.22 (the last 3.5.1 release before ScummVM 2.6.1), generates the project with
`player/tools/make_project.py` and compiles it headlessly (`AGSEditor.exe /compile`). The editor
needs a desktop session, so run it from a logged-in Windows session.

Install Git, Python 3 and the 32-bit Visual C++ runtime
(`winget install --id Microsoft.VCRedist.2015+.x86 --exact`), then:

```powershell
git clone https://github.com/Cralex/osmotanium.git
cd osmotanium
powershell -ExecutionPolicy Bypass -File player\build.ps1 -Target player-cd
```

The game lands in `build\out\<target>\Data` (`Osmo.ags`, `acsetup.cfg`). If the editor stalls
on a dialog, the script saves a screenshot of the desktop to `build/`.

Targets: `player-<edition>` for `cd`, `cd1991`, `floppy`, `spelunx1`, `spelunx2` and
`spelunx2j` (the game, writing a
debug log to the save folder); `release-<edition>` (no log, and AGS's debug mode off: for
playing, and for slower ScummVM platforms); `test` (runtime checks of the AGS features the
player relies on). The player is the same for every game and edition; each build carries its
game, and its edition's title, ids and save folder, and refuses another game's data.

**GitHub Actions** builds the test players whenever a push changes the player (and
publishes them as the `snapshot` pre-release), every player for a version tag (as a draft
release: [docs/releasing.md](docs/releasing.md)), and on
demand (the *Build player* workflow: every target in parallel, one target, or `release` for the
release players). `tools/cibuild.sh [target]` runs it, waits and downloads the players to `build/vm/<target>/Data`; if a build
fails, its `diagnostics-<target>` artifact holds the screenshot and the generated project.

### Developer tools (macOS or Linux)

Copy `tools-env.example.sh` to `tools-env.sh` and set its paths first.

- `tools/check-player.sh` compile-checks the player's scripts in seconds with AGS's own script
  compiler, built from the AGS source by `tools/agscheck/build.sh`.
- `tools/play.sh` lists the play folders (`build/play-<edition>`) with their game and edition,
  and opens the one you pick in ScummVM, with your usual save folder and pixel-perfect scaling.
  `tools/play.sh setup <disk image> [--fonts ...]` converts a disk into its play folder with the
  player from `build/vm` (add `release` before the image for the release player), and
  `tools/play.sh refresh` sets every folder up again the same way after changes. With
  `--fix-quirks` the folder is `build/play-<edition>-fixed`, beside the faithful one.
- `tools/runtest.sh <folder> [seconds]` runs the player in ScummVM from `<folder>/game` (the
  player plus converted data) with a script of test steps in `osmo.autotest` (`wait`, `click`,
  `go <stack> <card id>`, `shot`, `key`, `global`, `quit`...: see `player/src/PlayerGlobal.asc`),
  keeping its screenshots and log in `<folder>/saves`.
- `tools/build-web.sh` and `tools/webtest.py` assemble the web converter and test it in
  headless Chrome against a native conversion: see [docs/releasing.md](docs/releasing.md),
  which also covers versions and making a release.
