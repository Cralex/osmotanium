"""Optional fixes for quirks in Cyan's own scripts and data (export --fix-quirks).

By default the converter keeps the games as they shipped, quirks included (README, "Original
behaviour that looks like a bug"). With --fix-quirks it corrects the ones that are mistakes in
the scripts, plus a few in the shipped data and CO.25's boards (drawn above the card picture).
Each fix names the stack it is in and the exact text (or object) it replaces, so it applies to whichever releases have that text and leaves
the others alone; the converter reports what it changed.
"""
from dataclasses import dataclass


@dataclass
class ScriptFix:
    name: str
    stack: str
    old: str
    new: str
    where: str = ''     # only in this object and its parts ("card 21435"), if given


@dataclass
class VisibleFix:
    name: str
    stack: str
    where: str          # the object's place after the stack name, as "card 13468 button 4"
    visible: bool


@dataclass
class AboveCardFix:
    name: str
    stack: str
    where: str          # a background part, as "bkgd 51910 field 10": drawn above the card picture


@dataclass
class CardTopFix:
    name: str
    stack: str
    where: str          # a card, as "card 48029"
    rect: tuple         # the part of its picture drawn again above the lifted parts


@dataclass
class MovieFix:
    name: str
    movie: str
    frame: int          # 1-based frame to repair
    channel: int        # sprite channel (0-based) to copy
    from_frame: int     # the frame to copy it from


FIXES = [
    # 1993 CD, CO.21: the violins and trumpets have 7 parts, the drums 5; both music buttons'
    # loops stop after part 5 for all three (the 1991 CD's right-hand button already goes to 7)
    ScriptFix('throne room violins play all 7 parts', 'CO.21',
              'play "CastleViolins 1"\nput 1 into x\nrepeat until x = 5',
              'play "CastleViolins 1"\nput 1 into x\nrepeat until x = 7'),
    ScriptFix('throne room trumpets play all 7 parts', 'CO.21',
              'play "CastleTrumpet 1"\nput 1 into x\nrepeat until x = 5',
              'play "CastleTrumpet 1"\nput 1 into x\nrepeat until x = 7'),
    # CD, CO.22's radio: a station starts at a random part from 1 to its count, and the idle
    # handler adds one before playing, so starting on the last part asks for one past the end
    # (silence) before it wraps
    ScriptFix('radio never asks for a part past the end', 'CO.22',
              'add 1 to last word of MUSIC\nplay MUSIC\nif last word of MUSIC >= MSTOP then put 0 into last word of MUSIC',
              'add 1 to last word of MUSIC\nif last word of MUSIC > MSTOP then put 1 into last word of MUSIC\n'
              'play MUSIC\nif last word of MUSIC >= MSTOP then put 0 into last word of MUSIC'),
    # CD, the doghouse's match: the bone loop reused the cursor loop's counter, so the mouse
    # was only checked after thousands of passes; and hidden bones (kept at the top-left
    # corner) could be lit
    ScriptFix('the match puts away with a click and skips hidden bones', 'CO.Hard Disk',
              'repeat with x = 1 to 5\nput "Bone" & x into BoneNum\n'
              'if the mouseLoc is within the rect of bg Button BoneNum then',
              'repeat with y = 1 to 5\nput "Bone" & y into BoneNum\n'
              'if the visible of bg button BoneNum and the mouseLoc is within the rect of bg Button BoneNum then'),
    # CD, CO.11's light switch: a normal click is still held when the script starts, so it
    # flashed in the hold loop and again on release. Wait a moment for a click to end first
    ScriptFix('the light switch flashes once on a click', 'CO.11',
              'on mouseDown\nrepeat until the mouse is up\nvisual dissolve very fast to black\n',
              'on mouseDown\nput the ticks into startTicks\n'
              'repeat until the mouse is up or the ticks - startTicks > 15\nend repeat\n'
              'repeat until the mouse is up\nvisual dissolve very fast to black\n'),
    # floppy, CO.1: the bass animation looped until a click; stop it when the music ends, as
    # the CD does
    ScriptFix('the floppy bass stops with its song', 'CO.1',
              'playmovie "bass", movienoclear, movieclick, movietempo, 60, movieloop, movienosound',
              'repeat until the sound is "done"\n'
              'playmovie "bass", movienoclear, movieclick, movietempo, 60, movienosound\n'
              'if the mouseclick then exit repeat\nend repeat'),
    # 1991 CD, CO.15: the page-turn movie ended without vwNoUpdate, so the card was redrawn
    # with the old page before the dissolve (the 1993 CD added it)
    ScriptFix('a turned page stays turned', 'CO.15',
              'playMovie vwnoclear, vwlocation, 368,187, vwbackground',
              'playMovie vwnoupdate, vwnoclear, vwlocation, 368,187, vwbackground'),
    ScriptFix('a turned page stays turned (right page)', 'CO.15',
              'playMovie vwnoclear, vwlocation, 853,187, vwbackground',
              'playMovie vwnoupdate, vwnoclear, vwlocation, 853,187, vwbackground'),
    # 1991 CD, CO.15: the baby's honk was missing its tempo (the 1993 CD's)
    ScriptFix("the baby's nose honks at one pitch", 'CO.15',
              'play nosehonk1 tempo c5', 'play nosehonk1 tempo 500 c5'),
    # Spelunx 2.01 (and 2.01J), Arwen: the views either side of the seed machine pop back to
    # the card you left, and the machine's idle then moves on to the card showing the plant:
    # two transitions. Run that check at once, while HyperTint still holds the screen
    ScriptFix('one transition back to the seed machine', 'Spelunx-Arwen',
              'pop card into it\nhtlock true\ndo "go " & it\nww',
              'pop card into it\nhtlock true\ndo "go " & it\nsend idle to this card\nww', 'card 21435'),
    # Spelunx 1.0: the same, with a scroll and then a dissolve
    ScriptFix('one transition back to the seed machine (1.0, left)', 'Spelunx-Arwen',
              'visual scroll right\npop card\nww',
              'lock screen\npop card\nsend idle to this card\nunlock screen with scroll right\nww', 'card 21435'),
    ScriptFix('one transition back to the seed machine (1.0, right)', 'Spelunx-Arwen',
              'visual scroll left\npop card\nww',
              'lock screen\npop card\nsend idle to this card\nunlock screen with scroll left\nww', 'card 21435'),
]

DATA_FIXES = [
    # floppy, CO.8: shipped with the X painted on the doghouse wall and the paint can gone, as
    # after playing; the CD ships them the other way round
    VisibleFix('the doghouse wall starts without the X', 'CO.8', 'card 13468 button 4', False),
    VisibleFix('the paint can starts in the doghouse', 'CO.8', 'bkgd 13238 button 6', True),
    # CD, CO.25's basement: the two boards are background fields, and Osmo's upper half is the
    # card picture, which HyperCard draws over every background part; a board dragged onto him
    # went over his legs but under his belly. Draw them above the card picture
    AboveCardFix('a board dragged onto Osmo goes over all of him', 'CO.25', 'bkgd 51910 field 10'),
    AboveCardFix('a board dragged onto Osmo goes over all of him (second board)', 'CO.25', 'bkgd 51910 field 9'),
    # ... but under his speech bubbles, which are in the same card pictures as his upper half:
    # each bubble's rectangle (tail included, nothing of Osmo; from the cards' masks) is drawn
    # again above the boards
    CardTopFix("Osmo's speech bubbles stay above the boards", 'CO.25', 'card 48029', (149, 84, 424, 186)),
    CardTopFix("Osmo's speech bubbles stay above the boards (alarm)", 'CO.25', 'card 45134', (149, 84, 456, 171)),
    CardTopFix("Osmo's speech bubbles stay above the boards (hammer)", 'CO.25', 'card 46267', (146, 65, 386, 149)),
]

MOVIE_FIXES = [
    # CD, CO.25: one frame of the professor's losing animation lost its face sprite
    MovieFix("the professor's face stays on when he loses", 'vwOsmostienLoseBell', 126, 7, 127),
]


def apply_scripts(objs, stack_name, flag_visible, flag_above_card):
    """Apply the script and data fixes to the converter's objects; returns report lines."""
    report = []
    for fx in FIXES:
        n = 0
        for o in objs:
            if o.stack is None or o.stack < 0 or stack_name(o.stack) != fx.stack or fx.old not in o.script:
                continue
            if fx.where and not (o.where == f'{fx.stack} {fx.where}' or o.where.startswith(f'{fx.stack} {fx.where} ')):
                continue
            n += o.script.count(fx.old)
            o.script = o.script.replace(fx.old, fx.new)
        if n:
            report.append(f'fixed: {fx.name} ({n})')
    for fx in DATA_FIXES:
        for o in objs:
            if not (o.stack is not None and o.stack >= 0 and o.where == f'{fx.stack} {fx.where}'
                    and stack_name(o.stack) == fx.stack):
                continue
            if isinstance(fx, AboveCardFix):
                o.flags |= flag_above_card
                report.append(f'fixed: {fx.name}')
            elif isinstance(fx, CardTopFix):
                o.flags |= flag_above_card
                o.rect = fx.rect
                report.append(f'fixed: {fx.name}')
            else:
                was = bool(o.flags & flag_visible)
                if was != fx.visible:
                    o.flags = (o.flags | flag_visible) if fx.visible else (o.flags & ~flag_visible)
                    report.append(f'fixed: {fx.name}')
    return report


def apply_movie(name, movie):
    """Repair a parsed movie's frames; returns report lines."""
    import copy
    report = []
    for fx in MOVIE_FIXES:
        if name.lower() != fx.movie.lower() or len(movie.frames) < max(fx.frame, fx.from_frame):
            continue
        dst = movie.frames[fx.frame - 1].sprites
        src = movie.frames[fx.from_frame - 1].sprites
        if fx.channel < len(dst) and fx.channel < len(src) and not (dst[fx.channel].active and dst[fx.channel].cast):
            dst[fx.channel] = copy.deepcopy(src[fx.channel])
            report.append(f'fixed: {fx.name}')
    return report
