"""The games Osmotanium knows, and how to tell them and their editions apart on a disk.

identify(files) finds the game and edition on a disk's files (disk.read_volume) and returns an
Edition; keep() leaves out the stacks that aren't part of the game (HyperCard's Home stack, an
installer). Each edition has its own player build (player/build.ps1), named by
its id: the release zips are osmotanium-<version>-<id>.zip.
"""
import struct
from dataclasses import dataclass

from . import rsrc


@dataclass(frozen=True)
class Edition:
    game: str        # 'osmo', 'spelunx': the player checks the data is for its own game
    title: str       # the game's name, as the player says it
    id: str          # the player to use (build target player-<id>, release zip -<id>)
    folder: str      # the game folder's name, also the player's title in ScummVM
    start: str = ''  # the stack the game starts in, when the disk has no application to start
    colour: bool = False    # in colour (HyperTint pictures, colour icons, cursors and movies)
    japanese: bool = False  # its text is in Japanese (Shift-JIS), drawn in Osaka


OSMO_FLOPPY = Edition('osmo', 'Cosmic Osmo', 'floppy', 'Cosmic Osmo (Floppy)')
OSMO_CD = Edition('osmo', 'Cosmic Osmo', 'cd', 'Cosmic Osmo (CD)')
OSMO_CD1991 = Edition('osmo', 'Cosmic Osmo', 'cd1991', 'Cosmic Osmo (CD 1991)')
SPELUNX_1 = Edition('spelunx', 'Spelunx', 'spelunx1', 'Spelunx 1.0', start='Spelunx')
SPELUNX_2 = Edition('spelunx', 'Spelunx', 'spelunx2', 'Spelunx 2.01', start='Spelunx', colour=True)
# Brøderbund Japan's CD (1995; licensed to INTERPROG, translated by G FLOPS): 2.01 in Japanese
SPELUNX_2J = Edition('spelunx', 'Spelunx', 'spelunx2j', 'Spelunx 2.01J', start='Spelunx', colour=True,
                     japanese=True)

EDITIONS = (OSMO_FLOPPY, OSMO_CD, OSMO_CD1991, SPELUNX_1, SPELUNX_2, SPELUNX_2J)
SUPPORTED = (OSMO_FLOPPY, OSMO_CD, OSMO_CD1991, SPELUNX_1, SPELUNX_2, SPELUNX_2J)   # the ones with players


def _stacks(files):
    return [f for f in files if f.data[4:8] == b'STAK']


def _vers(f):
    """A file's 'vers' resource as (major, minor, region code), or None."""
    if not f.rsrc:
        return None
    try:
        v = rsrc.parse(f.rsrc).get('vers', {})
    except Exception:
        return None
    for r in v.values():
        if len(r.data) >= 6:
            return r.data[0], r.data[1], struct.unpack('>H', r.data[4:6])[0]
    return None


def identify(files):
    """The Edition on a disk's files; ValueError when it isn't a game Osmotanium knows."""
    stacks = _stacks(files)
    names = {f.name for f in stacks}
    if names & {'SeudoRes', 'Spelunx-Nemo', 'Spelunx-Arwen', 'Spelunx-Tumnus'}:
        res = next((f for f in stacks if f.name == 'SeudoRes'), None)
        v = _vers(res) if res else None
        if v and v[0] >= 2:
            return SPELUNX_2J if v[2] == 14 else SPELUNX_2     # region 14: Japan
        return SPELUNX_1
    if any(n.startswith('CO.') for n in names) or 'Cosmic Osmo' in names:
        # HyperCard 1.x stacks (format 1-8): the first CD release
        if any(struct.unpack('>I', f.data[16:20])[0] < 9 for f in stacks):
            return OSMO_CD1991
        # the CD's own stacks (its hard disk part, the intro, the help) aren't on the floppy
        return OSMO_CD if 'CO.Hard Disk' in names else OSMO_FLOPPY
    raise ValueError("this disk doesn't hold a game Osmotanium knows (Cosmic Osmo or Spelunx)")


def keep(edition, files):
    """The files that belong to the game. For Spelunx, not HyperCard's Home stack or the
    installer stack at the top of the disk (" Spelunx "), whose work is done by the port: it
    sets up HyperCard and goes to the game's "Spelunx" stack. A copy of HyperCard stays: its
    resources (Boing, Harpsichord, icons, cursors) are the ones scripts get from HyperCard."""
    if edition.game != 'spelunx':
        return files
    return [f for f in files
            if not (f.data[4:8] == b'STAK' and (f.name == 'Home' or f.name != f.name.strip()))]


def edition_by_id(ed_id):
    return next(e for e in EDITIONS if e.id == ed_id)
