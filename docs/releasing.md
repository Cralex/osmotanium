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
   a **draft** release with them: `osmotanium-1.0.0-<edition>.zip` (cd, cd1991, floppy) and
   the `-debug` ones that write a log.
4. Try the zips, write the notes and publish the draft.
5. Set `VERSION` to the next version with `-dev` (`1.0.1-dev`), commit and push.
