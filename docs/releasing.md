# Releasing

Stable releases are what the web converter and the published players follow. Between releases,
main is the snapshot: run the converter from a checkout, with the players from the `snapshot`
pre-release, which every push to main that changes the player rebuilds.

## Versions

[`converter/osmoconv/version.py`](../converter/osmoconv/version.py) holds both numbers:

- `VERSION`: the release (`1.0.0`), or the next one with `-dev` between releases. A `-dev`
  converter or player adds its git commit (`1.0.0-dev+3a319c9`).
- `DATA_VERSION`: the format of the converted files. Raise it whenever the player can't read
  the old files any more. A player only reads its own data version, and says which versions
  met when they differ.

Players and converters of the same data version work together, so a release that keeps it
doesn't make anyone convert again. Progress (the kept state in the save folder) carries over
either way; ScummVM's own saves only load with the same player and data.

## Making a release

1. On main, set `VERSION` to the release (`1.0.0`), commit and push.
2. Tag it and push the tag: `git tag v1.0.0 && git push origin v1.0.0`.
3. The *Build player* workflow builds every player, checks the tag against `VERSION` and makes
   a **draft** release with them: `osmotanium-1.0.0-<edition>.zip` (cd, cd1991, floppy, spelunx1, spelunx2, spelunx2j) and
   the `-debug` ones that write a log.
4. Try the zips, and the web converter with them (below), write the notes and publish the
   draft. Publishing it starts the *Web converter* workflow, which puts the page, the converter
   and these players on GitHub Pages, all from the tag.
5. Set `VERSION` to the next version with `-dev` (`1.0.1-dev`), commit and push.

## Release candidates

Before a release, tag candidates: set `VERSION` to `1.0.0-rc.1`, tag `v1.0.0-rc.1`, and set
`VERSION` back to `1.0.0-dev` afterwards. A candidate's draft is a pre-release, so publishing it
doesn't touch the web converter. Fix what testing finds on main and tag `rc.2`, and so on; when a
candidate passes, release the same commit's code as `1.0.0`.

To get the candidate as a player would, build its web converter (below) and open it in a
browser: `python3 tools/webtest.py <site> --serve`. Then test, for each edition you have:

- **Converting:** on the page (with and without the debug player) and on the command line; the
  converter names the edition, and the zip unpacks to a folder ScummVM adds.
- **Starting:** the intro plays; earlier progress in the same save folder carries over.
- **The usual tour:** movies with sound, the phones, the typewriters, the arcade machines, music
  and paintings; on the CD, H (help), A (about) and Ctrl-Q's end credits.
- **Keeping progress:** change things, quit, start again: they're kept. Ctrl-N starts over.
- **Mixing versions:** a candidate player with older data says which versions met.
- **Release players:** no `ags-osmo.log` appears; the `-debug` ones write it, and B or F12
  bookmarks the place.


[`web/`](../web) is the page: it runs the converter in the browser with
[Pyodide](https://pyodide.org) (loaded from jsDelivr), in a worker, and zips the converted data
with the release's player for the edition it found. `tools/build-web.sh <player zips> <out>`
assembles the site; the *Web converter* workflow runs it on every published release (never for
main or pre-releases), and on demand for a given tag.

It deploys from the release's tag, so the repository needs, once: Settings → Pages → Source:
GitHub Actions, and in Settings → Environments → `github-pages`, a deployment tag rule `v*`
(by default only the default branch may deploy, and the deploy is refused).

To try a site before publishing (macOS, with Google Chrome):

```sh
gh release download v1.0.0 --pattern 'osmotanium-*.zip' --dir /tmp/players
tools/build-web.sh /tmp/players /tmp/site
python3 tools/webtest.py /tmp/site "Cosmic Osmo CD.iso" --compare out/cd
```

`webtest.py` serves the site, converts the image in headless Chrome and compares the files with
a native conversion (`--compare`); `--debug` takes the debug player, `--save` keeps the zip, and
`--font` gives a font file (the Japanese Spelunx needs `Osaka.ttf`; give the native conversion
the same one).
The browser's output should be identical to the native converter's: if it isn't, something
depends on the Python or library version (Pyodide's Python and Pillow lag behind).
