# Fonts shipped with the converter

The game's fields use the classic Mac system fonts Chicago, Geneva and Monaco, which Apple
doesn't allow anyone to redistribute. The converter uses the stand-ins below unless the player
supplies Apple's own fonts with `--fonts` (see the main README).

| File | Stands in for | Font | Author | Licence | Source |
|---|---|---|---|---|---|
| `chikarego2.json` | Chicago 12 (and 24, drawn double) | ChiKareGo2 | Giles Booth | [Creative Commons Attribution](https://creativecommons.org/licenses/by/4.0/) | [BitFontMaker2 gallery #3780](https://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3780), [author's post](http://www.suppertime.co.uk/blogmywiki/2017/04/chicago/) |
| `finderskeepers.json` | Geneva 9 | FindersKeepers | Giles Booth | [Creative Commons Attribution](https://creativecommons.org/licenses/by/4.0/) | [BitFontMaker2 gallery #3809](http://www.pentacom.jp/pentacom/bitfontmaker2/gallery/?id=3809), [author's post](http://www.suppertime.co.uk/blogmywiki/2017/04/finderskeepers/) |
| `geneva12.txt` | Geneva 12 | Geneva 12 stand-in | Cosmic Osmo for ScummVM | Same as this project | Drawn for this project |
| `monaco-9/monaco-9.ttf` | Monaco 9 | Monaco 9 | Techstar01, cloned from ["Monaco"](https://fontstruct.com/fontstructions/show/753435) by Jamie Place | [Creative Commons Attribution Share Alike 3.0](http://creativecommons.org/licenses/by-sa/3.0/) | [FontStruct #1744750](https://fontstruct.com/fontstructions/show/1744750) |

Both BitFontMaker2 gallery pages state "Creative Commons Attribution" without a version; the
link above points to the current one. The Monaco 9 font is the unchanged FontStruct download,
kept with the `readme.txt` and `license.txt` it came with, as its licence requires. The
converter renders it at 16 points, where each of its squares is one pixel.

**Changes:** ChiKareGo2 and FindersKeepers are stored as the glyph bitmaps from their gallery
pages (16 rows of bit masks per character), unchanged. The converter trims each glyph to its
ink and spaces it as Apple's font does: ChiKareGo2 gets 1 pixel each side of a letter and a
4-pixel space, FindersKeepers 1 pixel to the right and a 3-pixel space.

Chicago, Geneva and Monaco are trademarks of Apple Inc. These fonts are independent
recreations and stand-ins, not Apple's fonts.
