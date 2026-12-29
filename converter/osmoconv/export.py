"""Convert a game's disk image (Cosmic Osmo, Spelunx: games.py) into the player's data files.

python -m osmoconv.export <disk image> <output dir> [--fonts <file or disk image>]...
                         [--hypercard <file or disk image>]... [--fix-quirks]
       python -m osmoconv.export --version

--fonts adds Apple's bitmap fonts (Chicago, Geneva, Monaco...) from the player's own copy: a
System file or font suitcase (its resource fork is read), or a classic Mac disk image holding
them. Without it, stand-ins shipped with the converter are used (fonts_data/CREDITS.md).

--fix-quirks corrects the mistakes in Cyan's scripts the README lists as original behaviour, plus
the floppy's painted X and the professor's blank frame (quirks.py). Without it, the game is
converted as it shipped.

--hypercard gives HyperCard's own sounds (Boing, Harpsichord) to a disk that lacks them (the
first CD release played them from HyperCard 1.2.5): HyperCard itself, or another Cosmic Osmo
edition's disk image (its application carries copies). Without it, stand-ins are made.

Writes osmo.dat (objects, scripts, tables), osmoimg.dat (1-bit images as text rows) and
audio.vox (sounds). Formats: docs/player-design.md. Integers are little-endian int32;
strings use AGS File.WriteString layout (int32 length incl. NUL, bytes, NUL) in Windows-1252.
"""
import re
import os
import struct
import sys
from dataclasses import dataclass, field

from . import fonts as macfonts
from . import pict as macpict
from . import games
from . import version as osmover
from . import quirks
from . import clib, compiler, director, dirrender, disk, notes, rsrc, sound, stack as hcstack, synth, vmspec

MAGIC = 0x4F4D534F      # 'OSMO'
NO_REF = -32768         # a movie frame without a sprite
DATA_VERSION = osmover.DATA_VERSION
KIND = {k: i for i, k in enumerate(vmspec.OBJ_KINDS)}

# a line starting a handler: a part script without one is data
HANDLER_LINE = re.compile(r'^\s*(on|function)\s', re.I | re.M)

# object flags
F_VISIBLE, F_HILITE, F_AUTOHILITE, F_SHOWNAME, F_ENABLED, F_SHAREDHILITE, F_LOCKTEXT, F_SHOWPICT = (
    1, 2, 4, 8, 16, 32, 64, 128)
F_READONLY = 256      # stack: on a locked disk (the CD), paint changes are lost on leaving a card
F_SPARE = 512         # part: a spare slot after its layer's parts, for "Paste Button";
                      # card: a blank card after the stack's cards, for "New Card"
F_SHAREDTEXT = 1024   # background field: one text on every card (HyperCard 2's sharedText)
F_ABOVECARD = 2048    # background part drawn above the card picture; card: its rect's part of
                      # its picture drawn again above those (--fix-quirks only)
SPARE_PARTS = 40      # spares for a background whose scripts paste buttons
SPARE_CARDS = 50      # blank cards for a background whose scripts make new cards (the notebook)
NFIELDS = 24


# The player's character set: Windows-1252, converted from Mac Roman. The Japanese edition's text
# is Shift-JIS (as KanjiTalk's MacJapanese): it is read as Mac Roman, so its bytes come back
# unchanged here (and its scripts' Mac Roman operators, the bytes for ≠ ≤ ≥ ¬, read as they did
# in HyperCard), and the player draws the bytes in Osaka.
TEXT_OUT = 'cp1252'


def cp1252(text):
    if TEXT_OUT == 'mac_roman':
        return text.encode('mac_roman', errors='replace')
    return text.encode('cp1252', errors='replace')


class Writer:
    def __init__(self):
        self.buf = bytearray()

    def int(self, v):
        self.buf += struct.pack('<i', int(v))

    def ints(self, vs):
        for v in vs:
            self.int(v)

    def str(self, s):
        b = cp1252(s) if isinstance(s, str) else s
        self.buf += struct.pack('<i', len(b) + 1) + b + b'\0'


# ---------------------------------------------------------------- images

def rows_from_bits(get, w, h):
    """Encode a 1-bit image as text rows. get(x, y) -> bool. Trailing blank nibbles are trimmed."""
    out = []
    for y in range(h):
        chars = []
        for x in range(0, w, 4):
            n = 0
            for b in range(4):
                n <<= 1
                if x + b < w and get(x + b, y):
                    n |= 1
            chars.append(chr(65 + n))
        out.append(''.join(chars).rstrip('A'))
    return out


@dataclass
class Image:
    w: int
    h: int
    sets: list      # list of row lists (set 0: black pixels, set 1: opaque white pixels, ...)
    bmp: bytes = b''   # a colour image (data 14): a 24-bit BMP, magenta transparent


def color_image(w, h, rows, white_clear=True, exact=False):
    """A colour Image: rows of (r, g, b), or None for transparent. White is transparent too when
    white_clear (QuickDraw's transparent mode; drawn opaque, the player fills white first)."""
    pad = (4 - (w * 3) % 4) % 4
    body = bytearray()
    for y in range(h - 1, -1, -1):                       # BMP rows run bottom up, BGR
        for c in rows[y]:
            if c is None or (white_clear and c == (255, 255, 255)):
                body += b'\xff\x00\xff'
            elif c == (255, 0, 255):
                body += b'\xff\x01\xff'                  # a real magenta isn't the key
            else:
                body += bytes((c[2], c[1], c[0]))
        body += b'\x00' * pad
    head = b'BM' + struct.pack('<IHHI', 54 + len(body), 0, 0, 54)
    info = struct.pack('<IiiHHIIiiII', 40, w, h, 1, 24, 0, len(body), 2835, 2835, 0, 0)
    img = Image(w, h, [], bytes(head + info + body))
    img.exact = exact
    return img


def cast_color_image(m, ink, movie):
    """A colour cast member as drawn with ink: an exact colour Image (drawn as stored), the
    pixels ink leaves clear None. Copy: none; matte: the white reachable from the edges; mask:
    outside the next member's mask; transparent and the others: all white."""
    w, h = m.size
    pal = m.palette
    px = m.cpixels
    clear = [False] * (w * h)
    if ink in (0, 4):
        pass
    elif ink == 8:
        opaque = dirrender._matte(m)
        clear = [not o for o in opaque]
    elif ink == 9 and dirrender.mask_of(m, movie) is not None:
        mp = dirrender.mask_of(m, movie)
        clear = [not v for v in mp]
    else:
        clear = [pal[px[i]] == (255, 255, 255) for i in range(w * h)]
    rows = [[None if clear[y * w + x] else pal[px[y * w + x]] for x in range(w)] for y in range(h)]
    return color_image(w, h, rows, white_clear=False, exact=True)


class ImageStore:
    def __init__(self):
        self.images = []
        self.dedupe = {}

    def add(self, img):
        key = (img.w, img.h, tuple(tuple(s) for s in img.sets), img.bmp, getattr(img, 'exact', False))
        if key in self.dedupe:
            return self.dedupe[key]
        self.images.append(img)
        self.dedupe[key] = len(self.images) - 1
        return self.dedupe[key]

    def write(self):
        body = Writer()
        offsets = []
        ncolor = 0
        for img in self.images:
            offsets.append(len(body.buf))
            if img.bmp:
                # a colour image: its BMP is colour/c<n>.bmp beside the game (see write_colour)
                body.ints([img.w, img.h, -2 if getattr(img, 'exact', False) else -1, ncolor])
                ncolor += 1
                continue
            body.ints([img.w, img.h, len(img.sets)])
            for rows in img.sets:
                for r in rows:
                    body.str(r)
        head = Writer()
        head.ints([MAGIC, DATA_VERSION, len(self.images)])
        base = len(head.buf) + 4 * len(self.images)
        head.ints(base + o for o in offsets)
        return bytes(head.buf + body.buf)

    def write_colour(self, out_dir):
        """The colour images as colour/c<n>.bmp (ScummVM's AGS loads only 24-bit BMP files with
        DynamicSprite.CreateFromFile, and only loose ones)."""
        folder = os.path.join(out_dir, 'colour')
        if os.path.isdir(folder):
            for n in os.listdir(folder):
                if n.startswith('c') and n.endswith('.bmp'):
                    os.remove(os.path.join(folder, n))
        k = 0
        for img in self.images:
            if img.bmp:
                os.makedirs(folder, exist_ok=True)
                with open(os.path.join(folder, f'c{k}.bmp'), 'wb') as f:
                    f.write(img.bmp)
                k += 1


def bitmap_image(st, bmap_id, with_white):
    """HyperCard layer picture -> Image (set 0 black; set 1 opaque white if with_white)."""
    img, mask = st.bitmap(bmap_id)
    w, h = img.width, img.height
    def bit(rows, x, y):
        return (rows[y][x >> 3] >> (7 - (x & 7))) & 1
    sets = [rows_from_bits(lambda x, y: bit(img.rows, x, y), w, h)]
    if with_white:
        sets.append(rows_from_bits(lambda x, y: bit(mask.rows, x, y) and not bit(img.rows, x, y), w, h))
    return Image(w, h, sets)


def cursor_image(data):
    """CURS resource: 16x16 picture, 16x16 mask, hotspot (v, h). Black where the picture is
    set; white where only the mask is; transparent elsewhere."""
    def bit(base, x, y):
        return (data[base + y * 2 + (x >> 3)] >> (7 - (x & 7))) & 1
    black = rows_from_bits(lambda x, y: bit(0, x, y), 16, 16)
    white = rows_from_bits(lambda x, y: bit(32, x, y) and not bit(0, x, y), 16, 16)
    v, h = struct.unpack('>hh', data[64:68])
    return Image(16, 16, [black, white]), h, v


# A pointing hand of our own, for a disk without one: the first CD release ran in HyperCard
# 1.2.5, whose browse hand isn't on the disk. '#' black, '.' white, ' ' clear; hotspot (5, 1).
FALLBACK_HAND = [
    '     ##         ',
    '    #..#        ',
    '    #..#        ',
    '    #..#        ',
    '    #..###      ',
    '    #..#..##    ',
    ' ## #..#..#.#   ',
    '#..##.....#..#  ',
    '#...#........#  ',
    ' #...........#  ',
    '  #..........#  ',
    '  #.........#   ',
    '   #........#   ',
    '    #......#    ',
    '    #......#    ',
    '    ########    ',
]


UPSIDE_DOWN_HAND = 18335


def rotate_cursor(data):
    """CURS data turned 180 degrees (picture, mask and hotspot)."""
    def turn(plane):
        rows = [int.from_bytes(plane[y * 2:y * 2 + 2], 'big') for y in range(16)]
        return b''.join(int(f'{r:016b}'[::-1], 2).to_bytes(2, 'big') for r in reversed(rows))
    v, h = struct.unpack('>hh', data[64:68])
    return turn(data[:32]) + turn(data[32:64]) + struct.pack('>hh', 15 - v, 15 - h)


def fallback_hand():
    """FALLBACK_HAND as CURS resource data (picture, mask, hotspot v, h)."""
    pic, mask = bytearray(32), bytearray(32)
    for y, row in enumerate(FALLBACK_HAND):
        for x, c in enumerate(row):
            if c != ' ':
                mask[y * 2 + (x >> 3)] |= 0x80 >> (x & 7)
            if c == '#':
                pic[y * 2 + (x >> 3)] |= 0x80 >> (x & 7)
    return bytes(pic + mask) + struct.pack('>hh', 1, 5)


SUSTAIN_SECONDS = 10


def sustained(snd):
    """A movie's cast sound with loop points, as Director 3 plays it while the score holds it
    (ScummVM: before Director 4, a sound with loop bounds loops): the sound up to the loop's
    end, then the loop again and again, for up to SUSTAIN_SECONDS. The player stops it when
    the score lets go. Bounds that are reversed or run past the end loop the whole sound.
    None if the sound has no loop points."""
    if not snd.loop or snd.loop == (0, 0):
        return None
    fb = snd.width * snd.channels
    n = len(snd.pcm) // fb
    start, end = snd.loop
    if end <= start or end > n:
        start, end = 0, n
    if end - start < 1:
        return None
    total = SUSTAIN_SECONDS * snd.rate
    pcm = bytearray(snd.pcm[:end * fb])
    seg = snd.pcm[start * fb:end * fb]
    while len(pcm) < total * fb:
        pcm += seg
    return sound.Sound(snd.rate, snd.channels, snd.width, bytes(pcm[:total * fb]))


def standin_sound(name):
    """Our own Boing and Harpsichord for a disk without HyperCard's (recorded at middle C):
    a springy tone that wobbles and fades, and a plucked string (Karplus-Strong)."""
    import math
    import random
    rate = 22254
    pcm = bytearray()
    if name.lower() == 'boing':
        n = int(rate * 0.6)
        ph = 0.0
        for i in range(n):
            t = i / rate
            f = 261.63 * (1 + 0.35 * math.exp(-t * 6) * math.sin(2 * math.pi * 14 * t))
            ph += 2 * math.pi * f / rate
            pcm.append(128 + int(100 * math.exp(-t * 5) * math.sin(ph)))
    else:
        rnd = random.Random(1)
        period = round(rate / 261.63)
        buf = [rnd.uniform(-1, 1) for _ in range(period)]
        for i in range(int(rate * 0.9)):
            v = buf[i % period]
            buf[i % period] = 0.497 * (v + buf[(i + 1) % period])
            pcm.append(128 + int(100 * v))
    return sound.Sound(rate, 1, 1, bytes(pcm), base_note=60)


def vector_text(ops):
    """A picture of shapes and text as lines the player draws at any size (data 12): F,top,left,
    w,h; R or O,verb,t,l,b,r,black; T,family,size,h,v,black,text. Empty if it holds bitmaps."""
    if any(o[0] == 'bitmap' for o in ops) or not any(o[0] == 'shape' for o in ops):
        return ''
    out = []
    for o in ops:
        if o[0] == 'frame':
            out.append('F,%d,%d,%d,%d' % o[1:])
        elif o[0] == 'shape':
            out.append('%s,%d,%d,%d,%d,%d,%d' % ('R' if o[1] == 'rect' else 'O', o[2], o[3], o[4], o[5], o[6], o[7]))
        else:
            text = o[6].decode('mac_roman').replace('\n', ' ').replace('\r', ' ')
            out.append('T,%d,%d,%d,%d,%d,%s' % (o[1], o[2], o[3], o[4], o[5], text))
    return '\n'.join(out)


def icon_image(data):
    """ICON resource: 32x32, 1 bit per pixel. HyperCard draws an icon opaque inside its outline
    (white enclosed by black stays white) and transparent outside, so set 1 is the enclosed
    white, found by flooding the transparent area in from the edges."""
    def bit(x, y):
        return (data[y * 4 + (x >> 3)] >> (7 - (x & 7))) & 1
    outside = [[False] * 32 for _ in range(32)]
    stack = [(x, y) for x in range(32) for y in (0, 31)] + [(x, y) for y in range(32) for x in (0, 31)]
    while stack:
        x, y = stack.pop()
        if outside[y][x] or bit(x, y):
            continue
        outside[y][x] = True
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < 32 and 0 <= ny < 32 and not outside[ny][nx]:
                stack.append((nx, ny))
    return Image(32, 32, [rows_from_bits(bit, 32, 32),
                          rows_from_bits(lambda x, y: not bit(x, y) and not outside[y][x], 32, 32)])


# ---------------------------------------------------------------- movies

# How a sprite is drawn by the player (MOVIE_* in Osmo.asc)
DRAW_OPAQUE, DRAW_BLACK, DRAW_GHOST, DRAW_REVERSE = range(4)
# Director QuickDraw shape sprites: 2 rect, 3 round rect, 4 oval, 5/6 lines, 12-14 outlined shapes
SHAPE_TYPES = (2, 3, 4, 5, 6, 12, 13, 14, 15)
# Floppy and 1991 CD movies use MacroMind's sound library: score sound type n (a menu in the
# Sound menu, 1-22) is CSND bank 512 + n, and the value is the slot in it.
CSND_FIRST_TYPE, CSND_LAST_TYPE = 1, 22


def cast_image(m, ink, movie):
    """Image for a cast bitmap as drawn with ink: (Image, draw mode)."""
    w, h = m.size
    px = m.pixels
    black = rows_from_bits(lambda x, y: px[y * w + x], w, h)
    if ink in (0, 4):                     # copy: whole rectangle opaque
        white = rows_from_bits(lambda x, y: not px[y * w + x], w, h)
        return Image(w, h, [black, white]), DRAW_OPAQUE
    if ink == 8:                          # matte: white inside the outline is opaque
        opaque = dirrender._matte(m)
        white = rows_from_bits(lambda x, y: opaque[y * w + x] and not px[y * w + x], w, h)
        return Image(w, h, [black, white]), DRAW_OPAQUE
    if ink == 9:                          # mask: next cast member is the mask
        mp = dirrender.mask_of(m, movie)
        if mp is not None:
            black = rows_from_bits(lambda x, y: px[y * w + x] and mp[y * w + x], w, h)
            white = rows_from_bits(lambda x, y: mp[y * w + x] and not px[y * w + x], w, h)
            return Image(w, h, [black, white]), DRAW_OPAQUE
        return Image(w, h, [black]), DRAW_BLACK
    if ink in (2, 6):
        return Image(w, h, [black]), DRAW_REVERSE
    if ink in (3, 7):
        return Image(w, h, [black]), DRAW_GHOST
    return Image(w, h, [black]), DRAW_BLACK


# ---------------------------------------------------------------- objects

@dataclass
class Obj:
    kind: str
    owner: int = -1
    stack: int = -1
    id: int = 0
    number: int = 0
    name: str = ''
    contents: str = ''
    script: str = ''
    where: str = ''
    rect: tuple = (0, 0, 0, 0)
    flags: int = F_VISIBLE | F_ENABLED | F_SHOWPICT
    style: int = 0
    icon: int = 0
    text: tuple = (0, 0, 0, 0)       # font, size, style, align
    image: int = -1
    link: int = -1                    # card: its bkgd; bkgd: -1
    parts: list = field(default_factory=list)
    spares: list = field(default_factory=list)   # after the parts, outside their count
    cards: list = field(default_factory=list)
    spare_cards: list = field(default_factory=list)   # after the cards, outside their count
    handlers: list = field(default_factory=list)


def part_flags(p):
    f = 0
    if p.visible:
        f |= F_VISIBLE
    if p.flags2 & 0x40:
        f |= F_HILITE
    if p.flags2 & 0x20:
        f |= F_AUTOHILITE
    if p.flags2 & 0x80:
        f |= F_SHOWNAME
    if p.kind == 'button':
        if not (p.flags & 0x01):
            f |= F_ENABLED
        if not (p.flags2 & 0x10):
            f |= F_SHAREDHILITE
    else:
        f |= F_ENABLED
        if p.flags & 0x01:
            f |= F_LOCKTEXT
        if p.flags & 0x08:
            f |= F_SHAREDTEXT
    return f


class Exporter:
    def __init__(self, image_path, font_paths=(), hypercard_paths=(), fix_quirks=False):
        self.fix_quirks = fix_quirks
        self.quirk_report = []
        self.files = disk.read_volume(image_path)
        # The first CD release has the game twice, with 11 kHz sound (VideoWorks movies) and
        # 22 kHz; its launcher picks 22 kHz on any Mac with over 1 MB free, so use that one.
        if any(f.path[0].endswith('(22kHz)') for f in self.files):
            self.files = [f for f in self.files if not f.path[0].endswith('(11kHz)')]
        self.ed = games.identify(self.files)     # which game and edition (games.py)
        global TEXT_OUT
        TEXT_OUT = 'mac_roman' if self.ed.japanese else 'cp1252'
        # a launcher stack left out (Spelunx's " Spelunx ", the Japanese " スペランクス"): scripts
        # that start using it get the stack the game starts in (data 16)
        kept = games.keep(self.ed, self.files)
        self.stack_aliases = [f.name.strip() for f in self.files
                              if f.data[4:8] == b'STAK' and f not in kept and f.name.strip() != 'Home']
        self.files = kept
        self.font_paths = list(font_paths)
        macpict.OSAKA = macfonts.find_osaka(self.font_paths) if self.ed.japanese else None
        self.hypercard_paths = list(hypercard_paths)
        self.objs = []
        self.images = ImageStore()
        self.code = compiler.Code()
        self.sounds = []          # (stack handle or -1, name, slot)
        self.clips = []           # WAV bytes, slot = index + 1
        self.icons = []           # (stack handle or -1, id, name, image index)
        self.cursors = []         # (stack handle or -1, id, name, image index, hot x, hot y)
        self.bkgd_contents = []   # (card handle, field handle, text)
        self.text_runs = []       # (card handle or -1, field handle, text, "pos:style;...") styled text
        self.card_order = []      # flattened per-stack card lists
        self.app_stack = -1       # the application's own stack: where the game starts
        self.hc1 = False          # HyperCard 1.x stacks (the 1991 CD)
        self.movies = []          # (name, frames) frames: [(tempo, snd1, snd2, [(img, l, t, w, h, mode)])]
        self.csnd_slots = {}      # (bank resource id, slot index) -> clip slot (negative: held)
        self.voices = {}          # (stack handle or -1, lower-case name) -> decoded Sound
        self.tunes = {}           # (voice key, tempo, notes) -> clip slot
        self.movie_refs = {}      # movie name -> (x, y) registration point used by movieLocation
        self.movie_stage = {}      # movie name -> 1 when its stage is black
        self.compiling_stack = -1
        self.code.clip_for_notes = self.render_tune
        self.code.clips_for_any_voice = self.render_tune_any_voice
        self.pitch_voices = set()
        self.code.want_pitches = lambda v: self.pitch_voices.add(v.lower())
        self.compiling_script = ''
        self.compiling_name = ''
        self.hc_patterns = ''     # HyperCard's PAT# 128 as hex, 16 digits per pattern
        self.stack_patterns = []  # (stack, its own 40 patterns as hex): the ones HyperCard paints with
        self.fonts = {}           # (stack handle or -1, family, size) -> font record (see font_record)
        self.cicns = []           # (stack handle or -1, cicn id, image): colour icons (Spelunx 2.01)
        self.dbcs = []            # (size, Shift-JIS code, image, offset, advance): Osaka's two-byte glyphs
        self.dbcs_sizes = []      # (size, ascent, descent) of those
        self.picts = []           # (stack handle or -1, PICT id, name, image): pictures add-ons and picture windows draw
        self.stack_scripts = {}   # stack handle -> all its scripts, lower case

    def new(self, obj):
        self.objs.append(obj)
        return len(self.objs) - 1

    def run(self):
        stacks = [f for f in self.files if f.data[4:8] == b'STAK']
        for f in stacks:
            self.add_stack(f)
        if self.app_stack < 0 and self.ed.start:     # no application: the game's own first stack
            self.app_stack = next(h for h, o in enumerate(self.objs)
                                  if o.kind == 'stack' and o.name == self.ed.start)
        self.add_resources()
        self.add_hypercard_sounds()
        if not any(name.lower() == 'hand' for _sh, _cid, name, *_ in self.cursors):
            # the upside-down room's cursor (CO.2, CO.3) is the 1993 CD's hand turned over:
            # turned back, it's the hand the first CD release lacks; else one of our own
            flipped = next((r.data for f in self.files if f.rsrc
                            for i, r in rsrc.parse(f.rsrc).get('CURS', {}).items()
                            if i == UPSIDE_DOWN_HAND and len(r.data) >= 68), None)
            data = rotate_cursor(flipped) if flipped else fallback_hand()
            img, hx, hy = cursor_image(data)
            self.cursors.append((-1, 0, 'Hand', self.images.add(img), hx, hy))
        self.add_csnd()
        self.add_dial_tones()
        self.add_system_fonts()
        if self.ed.japanese:
            self.add_osaka()
        for f in self.files:
            if f.type in (b'VWMD', b'VWPR'):    # Director movie / its "protected" form
                self.add_movie(f.name, f.rsrc)
        # Movies stored in a stack (Spelunx: playMovie "SX", movieResource, 1024): named #<id>,
        # the player's name for "movieResource <id>". The first stack with an id has it.
        named = {n for n, _ in self.movies}
        for f in stacks:
            if f.rsrc and b'VWCF' in f.rsrc:
                for rid in director.movie_ids(f.rsrc):
                    if f'#{rid}' not in named:
                        self.add_movie(f'#{rid}', f.rsrc, rid)
                        named.add(f'#{rid}')
        if self.fix_quirks:
            self.quirk_report += quirks.apply_scripts(self.objs, lambda h: self.objs[h].name, F_VISIBLE, F_ABOVECARD)
        # compile scripts once all objects exist
        for o in self.objs:
            if o.stack is not None:
                self.stack_scripts[o.stack] = self.stack_scripts.get(o.stack, '') + '\n' + o.script.lower()
        for h, o in enumerate(self.objs):
            if o.script.strip():
                self.compiling_stack = o.stack
                self.compiling_script = o.script.lower()
                self.compiling_name = o.name.lower()
                o.handlers = compiler.compile_script(self.code, o.script, o.where)
        self.add_do_notes()
        self.add_pitch_clips()

    def add_stack(self, f):
        st = hcstack.parse(f.data)
        self.hc1 = self.hc1 or st.hc1
        self.cur_stack = st
        # The application file is itself a stack, often with the same name as a stack in the
        # data folder ("Cosmic Osmo"); scripts mean the data-folder one, so rename the app's.
        name = f.name + ' (application)' if f.type == b'APPL' else f.name
        sh = self.new(Obj('stack', name=name, script=st.script, where=f'{name} stack'))
        # the game starts in the application; the first CD release has none, and starts in the
        # "Cosmic Osmo" stack at the top of the disc instead
        if f.type == b'APPL' or (len(f.path) == 1 and f.name == 'Cosmic Osmo' and self.app_stack < 0):
            self.app_stack = sh
        stack_obj = self.objs[sh]
        # each stack saves its pattern palette in its header, and HyperCard paints with that one
        # (the painting room's middle gray, pattern 14, is a checkerboard there, not PAT#'s lines)
        pats = f.data[0x2C0:0x2C0 + 320]
        if len(pats) == 320:
            self.stack_patterns.append((sh, pats.hex().upper()))
        stack_obj.stack = sh
        # The CD's stacks run from the disc, which HyperCard can't write: it drops changes to a
        # card's picture when you leave it (CO.25's chalkboard is erased that way). The installer
        # copies CO.Hard Disk to the hard disk; the floppy edition is installed whole.
        if any(g.name == 'Cosmic Osmo Help' for g in self.files) and f.name != 'CO.Hard Disk':
            stack_obj.flags |= F_READONLY
        bkgd_handles = {}
        for i, (bid, b) in enumerate(st.bkgds.items(), 1):
            bh = self.new(Obj('bkgd', owner=sh, stack=sh, id=bid, number=i, name=b.name,
                              script=b.script, where=f'{f.name} bkgd {bid}'))
            bo = self.objs[bh]
            if not (b.flags & 0x2000):
                bo.flags |= F_SHOWPICT
            else:
                bo.flags &= ~F_SHOWPICT
            if b.bitmap_id in st.bitmaps:
                bo.image = self.images.add(bitmap_image(st, b.bitmap_id, False))
            bo.parts = self.add_parts(b, bh, sh, f.name)
            bkgd_handles[bid] = bh
            # HyperCard scripts add buttons with doMenu "Paste Button" (the circles on CO.13's
            # wall, the library's books): the player fills these spares
            cards_of_b = [c for c in st.cards.values() if c.bkgd_id == bid]
            scripts = [b.script] + [q.script for q in b.parts] + [c.script for c in cards_of_b] + \
                [q.script for c in cards_of_b for q in c.parts]
            if any('paste button' in t.lower() for t in scripts):
                for _ in range(SPARE_PARTS):
                    bo.spares.append(self.new(Obj('button', owner=bh, stack=sh, flags=F_SPARE,
                                                  where=f'{f.name} bkgd {bid} spare')))
        for n, cid in enumerate(st.card_order, 1):
            c = st.cards[cid]
            ch = self.new(Obj('card', owner=bkgd_handles[c.bkgd_id], stack=sh, id=cid, number=n,
                              name=c.name, script=c.script, where=f'{f.name} card {cid}',
                              link=bkgd_handles[c.bkgd_id]))
            co = self.objs[ch]
            if c.flags & 0x2000:
                co.flags &= ~F_SHOWPICT
            if c.bitmap_id in st.bitmaps:
                co.image = self.images.add(bitmap_image(st, c.bitmap_id, True))
            co.parts = self.add_parts(c, ch, sh, f.name)
            stack_obj.cards.append(ch)
            # background field text stored on this card (positive part ids)
            bo = self.objs[bkgd_handles[c.bkgd_id]]
            for pid, text in c.contents.items():
                if pid > 0:     # positive: a background field's text on this card
                    for ph in bo.parts:
                        if self.objs[ph].id == pid and self.objs[ph].kind == 'field':
                            self.bkgd_contents.append((ch, ph, text))
                            if pid in c.runs:
                                self.text_runs.append((ch, ph, text, self.runs_str(st, c.runs[pid])))
        # Scripts that make cards with doMenu "New Card" (Spelunx's notebook, a blank page
        # spread when you turn past the last one with writing on it): the player takes these
        # blank cards of that background in turn. HyperCard numbers cards and backgrounds from
        # one series; these take ids after the stack's.
        next_id = max(list(st.cards) + list(st.bkgds) + [0]) + 1
        for bid, b in st.bkgds.items():
            cards_of_b = [c for c in st.cards.values() if c.bkgd_id == bid]
            scripts = [b.script] + [q.script for q in b.parts] + [c.script for c in cards_of_b] + \
                [q.script for c in cards_of_b for q in c.parts]
            if not any(re.search(r'domenu\s+"new card"', t.lower()) for t in scripts):
                continue
            for _ in range(SPARE_CARDS):
                ch = self.new(Obj('card', owner=bkgd_handles[bid], stack=sh, id=next_id,
                                  where=f'{f.name} card {next_id} (new card)', link=bkgd_handles[bid],
                                  flags=F_VISIBLE | F_ENABLED | F_SHOWPICT | F_SPARE))
                stack_obj.spare_cards.append(ch)
                next_id += 1
        # stack-level resources (icons, sounds) belong to this stack
        self.add_rsrc(f.rsrc, sh)

    def add_parts(self, layer, owner, sh, stack_name):
        handles = []
        nb = nf = 0
        for p in layer.parts:
            if p.kind == 'button':
                nb += 1
                num = nb
            else:
                nf += 1
                num = nf
            ph = self.new(Obj(p.kind, owner=owner, stack=sh, id=p.id, number=num, name=p.name,
                              script=p.script,
                              where=f'{stack_name} {layer.kind.lower()} {layer.id} {p.kind} {p.id}',
                              rect=p.rect, flags=part_flags(p), style=p.style, icon=p.icon,
                              text=(p.text_font, p.text_size, p.text_style,
                                    (p.text_align & 0xFF) | (max(0, p.text_height) << 8)),
                              # a card's own parts are stored under negative ids
                              contents=layer.contents.get(-p.id, '') if layer.kind == 'CARD' else layer.contents.get(p.id, '')))
            handles.append(ph)
            rid = -p.id if layer.kind == 'CARD' else p.id
            if p.kind == 'field' and rid in layer.runs:
                self.text_runs.append((-1, ph, self.objs[ph].contents, self.runs_str(self.cur_stack, layer.runs[rid])))
        return handles

    @staticmethod
    def runs_str(st, runs):
        """Styled field text's runs as "position:style;..." (HyperCard style bits, -1: the field's).
        Fonts and sizes in runs aren't used by the game (its one styled field, in the help stack,
        only makes words bold or underlined)."""
        return ';'.join(f'{pos}:{st.styles.get(sid, (-1, -1, -1))[1]}' for pos, sid in runs)

    def font_record(self, f, by_byte=False):
        """[ascent, descent, leading, kern_max, first, last, (img, offset, advance) per char],
        indexed by the player's character set (Windows-1252; glyphs are keyed by Unicode), or,
        by_byte, by the font's own keys (Osaka's one-byte Shift-JIS characters)."""
        by_code = {}
        glyphs = dict(f.glyphs)
        if by_byte:
            by_code = glyphs
            glyphs = {}
        # typographic quotes and dashes a font lacks: use the plain ones
        for u, plain in ((0x2018, 0x27), (0x2019, 0x27), (0x201C, 0x22), (0x201D, 0x22),
                         (0x2013, 0x2D), (0x2014, 0x2D)):
            if u not in glyphs and plain in glyphs:
                glyphs[u] = glyphs[plain]
        for u, g in glyphs.items():
            try:
                b = chr(u).encode('cp1252')
            except (UnicodeEncodeError, ValueError):
                continue
            by_code.setdefault(b[0], g)
        first, last = min(by_code), max(by_code)
        rec = [f.ascent, f.descent, f.leading, f.kern_max, first, last]
        for c in range(first, last + 1):
            g = by_code.get(c)
            if g is None:
                rec += [-1, 0, 0]
                continue
            img = -1
            if g.width > 0:
                gh = len(g.rows)      # the strike's height (ascent + descent)
                img = self.images.add(Image(g.width, gh, [rows_from_bits(lambda x, y, g=g: g.rows[y][x], g.width, gh)]))
            rec += [img, g.offset, g.advance]
        return rec

    def add_rsrc(self, fork, sh):
        res = rsrc.parse(fork)
        for (fam, size), f in macfonts.fonts_in(res).items():
            if (sh, fam, size) not in self.fonts:
                self.fonts[(sh, fam, size)] = self.font_record(f)
        for rid, r in res.get('PICT', {}).items():
            if self.ed.colour:
                # Spelunx 2.01 is in colour: its pictures are kept in colour (HyperTint draws
                # them over the black and white card)
                cdec = macpict.decode_rgb(r.data, self.system_strikes())
                if cdec is not None:
                    cw, ch, crows = cdec
                    self.picts.append((sh, rid, r.name or '', self.images.add(color_image(cw, ch, crows)), ''))
                    continue
            ops = []
            dec = macpict.decode(r.data, self.system_strikes(), ops)
            if dec is not None:
                w, h, rows = dec
                img = Image(w, h, [rows_from_bits(lambda x, y: rows[y][x], w, h),
                                   rows_from_bits(lambda x, y: not rows[y][x], w, h)])
                self.picts.append((sh, rid, r.name or '', self.images.add(img), vector_text(ops)))
        pat = res.get('PAT#', {}).get(128)
        if pat is not None and not self.hc_patterns:
            # HyperCard's paint patterns (1-based; 1 white, 12 black), for "set pattern to n"
            n = int.from_bytes(pat.data[:2], 'big')
            self.hc_patterns = pat.data[2:2 + 8 * n].hex().upper()
        if self.ed.colour:
            # colour icons, for xcIcon3 and xMCStamper on a colour screen (data 15)
            for r in res.get('cicn', {}).values():
                dec = macpict.decode_cicn(r.data)
                if dec is not None:
                    cw, ch, crows = dec
                    self.cicns.append((sh, r.id, self.images.add(color_image(cw, ch, crows, white_clear=False, exact=True))))
            # colour cursors, for deCurse: searched before any CURS, by id from every stack
            for r in sorted(res.get('crsr', {}).values(), key=lambda r: r.id):
                dec = macpict.decode_crsr(r.data)
                if dec is not None:
                    crows, hx, hy = dec
                    img = self.images.add(color_image(16, 16, crows, white_clear=False, exact=True))
                    self.cursors.insert(0, (-1, r.id, r.name, img, hx, hy))
        for r in res.get('ICON', {}).values():
            if len(r.data) >= 128:
                self.icons.append((sh, r.id, r.name, self.images.add(icon_image(r.data))))
        for r in res.get('CURS', {}).values():
            if len(r.data) >= 68:
                img, hx, hy = cursor_image(r.data)
                self.cursors.append((sh, r.id, r.name, self.images.add(img), hx, hy))
        for r in res.get('snd ', {}).values():
            self.add_snd(sh, r.name, r.data)

    def add_snd(self, sh, name, data):
        """One 'snd ' resource as a clip, named for "play", and as a voice for notes."""
        try:
            snd = sound.decode(data)
        except (ValueError, NotImplementedError):
            return
        self.add_voice(sh, name, snd)

    def add_voice(self, sh, name, snd):
        # "play name" without notes plays one middle C (note 60), relative to the note the
        # sound says it was recorded at: CO.26's jazz loops (recorded as note 72) play an
        # octave down, at about 130 beats a minute
        plain = snd
        if 36 <= snd.base_note <= 96 and snd.base_note != 60:
            plain = sound.Sound(round(snd.rate * 2 ** ((60 - snd.base_note) / 12)), snd.channels,
                                snd.width, snd.pcm)
        self.clips.append(plain.wav_bytes())
        self.sounds.append((sh, name, len(self.clips)))
        self.voices.setdefault((sh, name.lower()), snd)

    def add_hypercard_sounds(self):
        """HyperCard's own sounds, Boing and Harpsichord: the 1993 CD's and the floppy's
        applications carry copies, but the first CD release played them from HyperCard 1.2.5,
        which isn't on the disk. Taken from --hypercard (HyperCard, or another Cosmic Osmo
        edition) when given, else made here (stand-ins of our own)."""
        have = {name.lower() for _sh, name, _slot in self.sounds}
        maps = [m for path in self.hypercard_paths for m in disk.resource_maps(path)]
        for name in ('Boing', 'Harpsichord'):
            if name.lower() in have:
                continue
            found = next((r for m in maps for r in m.get('snd ', {}).values()
                          if r.name.lower() == name.lower()), None)
            if found is not None:
                self.add_snd(-1, name, found.data)
                print(f'{name}: from --hypercard')
            else:
                self.add_voice(-1, name, standin_sound(name))
                print(f'{name}: stand-in (give --hypercard for HyperCard\'s own)')

    def add_resources(self):
        """Resources outside stacks: the application's own (sounds, icons)."""
        for f in self.files:
            if f.type == b'APPL' and f.data[4:8] == b'STAK':
                continue    # already added as a stack
            if f.type == b'APPL':
                self.add_rsrc(f.rsrc, -1)
            elif f.type == b'rsrc' and f.data[4:8] != b'STAK':
                # a resource file the scripts open (the first CD release's CO.Resources): it's
                # in HyperCard's search path, so its icons and cursors come before any other
                # stack's with the same id (the player takes the first for a stack without
                # its own; CO.8's icon 18544 is not the library's book)
                ni, nc = len(self.icons), len(self.cursors)
                self.add_rsrc(f.rsrc, -1)
                self.icons = self.icons[ni:] + self.icons[:ni]
                self.cursors = self.cursors[nc:] + self.cursors[:nc]

    def render_tune(self, voice, tempo, note_text):
        """play "voice" tempo n notes -> clip slot of the pre-rendered tune (None: play as is)."""
        # only literal tunes can be rendered ahead of time
        if tempo is not None and not tempo.replace('.', '', 1).isdigit():
            return None
        words = note_text.split()
        if not words or not all(notes.NOTE_RE.match(w) or w.isdigit() for w in words):
            return None
        name = voice.lower()
        key = None
        for k in ((self.compiling_stack, name), (-1, name)):
            if k in self.voices:
                key = k
                break
        if key is None:
            key = next((k for k in self.voices if k[1] == name), None)
        if key is None:
            return None
        tk = (key, tempo, ' '.join(note_text.lower().split()))
        if tk not in self.tunes:
            pcm = notes.render(self.voices[key], note_text, tempo)
            if pcm is None:
                return None
            self.clips.append(pcm.wav_bytes())
            self.tunes[tk] = len(self.clips)
        return self.tunes[tk]

    def render_tune_any_voice(self, tempo, note_text):
        """A tune whose voice is computed: render it for each voice the script names (or, if
        it names none, each voice its stack's scripts name). Returns [(voice, clip slot)]."""
        names = sorted({n for (_, n) in self.voices})
        def named_in(text):
            return [n for n in names if re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', text)]
        cands = named_in(self.compiling_script)
        if self.compiling_name in names and self.compiling_name not in cands:
            cands.append(self.compiling_name)     # "put the short name of me into instru"
        if not cands:
            cands = named_in(self.stack_scripts.get(self.compiling_stack, ''))
        table = []
        for n in cands:
            slot = self.render_tune(n, tempo, note_text)
            if slot is None:
                return None     # the notes can't be rendered at all
            table.append((n, slot))
        return table

    def add_do_notes(self):
        """Single notes for `do` of a "play voice tempo n notes" line built at run time (CO.13's
        tape recorder records such lines into a field). The player queues one clip per note, named
        __note:voice:tempo:note. Rendered: notes of "play" lines in field contents, and for scripts
        that build such lines, each voice they name x each tempo x each lone note they contain."""
        names = sorted({n for (_, n) in self.voices})
        wanted = set()
        line_re = re.compile(r'^\s*play\s+"?([a-z0-9 ]+?)"?\s+tempo\s+(\d+)\s+(.*)$', re.I)
        for o in self.objs:
            for line in o.contents.splitlines():
                m = line_re.match(line)
                if m:
                    for n in m.group(3).split():
                        wanted.add((m.group(1).lower(), m.group(2), n.lower()))
            sc = o.script.lower()
            # a note computed from a number: "play jingle 47 + pitch" (pitch: a button's number)
            for v, t, b in re.findall(r'play\s+"?([a-z0-9]+)"?\s+(?:tempo\s+(\d+)\s+)?(\d+)\s*\+', sc):
                for k in range(1, 41):
                    wanted.add((v, t or '200', str(int(b) + k)))
            if '"play "' not in sc:
                continue
            voices = [n for n in names if re.search(r'(?<![a-z0-9])' + re.escape(n) + r'(?![a-z0-9])', sc)]
            if o.name.lower() in names:
                voices.append(o.name.lower())    # "put the short name of me into instru"
            tempos = set(re.findall(r'tempo (\d+)', sc))
            lone = set()
            for lit in re.findall(r'"([^"]*)"', sc):
                for t in re.findall(r'(?:^|tempo \d+)\s*([a-g][#b]?\d?)\s*$', lit):
                    lone.add(t)
            for v in voices:
                for t in tempos:
                    for n in lone:
                        wanted.add((v, t, n))
        for v, t, n in sorted(wanted):
            if not (notes.NOTE_RE.match(n) or n.isdigit()):
                continue
            slot = self.render_tune(v, t, n)
            if slot is not None:
                self.sounds.append((-1, f'__note:{v}:{t}:{n}', slot))

    def add_pitch_clips(self):
        """Voices played at notes or tempos computed at run time (CO.25's babies and cutout,
        CO.1's and CO.9's boings, CO.11's harpsichord elevator up to note 105): the voice at each
        MIDI note 24-120, at its natural length up to 2 seconds (a quarter note at tempo 30), named
        __pitch:voice:note. The player stops one when its note's time is up."""
        done = {}
        for key, voice in sorted(self.voices.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            sh, name = key
            if name not in self.pitch_voices or voice.width != 1 or voice.channels != 1:
                continue
            for midi in range(24, 121):
                dk = (bytes(voice.pcm), voice.rate, voice.base_note, midi)
                if dk not in done:
                    step = (2 ** ((midi - voice.base_note) / 12.0)) * voice.rate / notes.OUT_RATE
                    n = len(voice.pcm) / step
                    n = min(n, 2 * notes.OUT_RATE)
                    pcm = notes.render(voice, str(midi), notes.OUT_RATE * 60.0 / max(n, 1))
                    if pcm is None:
                        break
                    self.clips.append(pcm.wav_bytes())
                    done[dk] = len(self.clips)
                self.sounds.append((sh, f'__pitch:{name}:{midi}', done[dk]))

    def system_strikes(self):
        """Apple's bitmap fonts from --fonts, {(family id, size): Font} (also for pictures' text)."""
        if getattr(self, '_strikes', None) is None:
            self._strikes = {}
            for path in self.font_paths:
                for res in disk.resource_maps(path):
                    for key, f in macfonts.fonts_in(res, standard_names=True).items():
                        self._strikes.setdefault(key, f)
        return self._strikes

    def add_system_fonts(self):
        """Chicago, Geneva, Monaco...: Apple's from --fonts if given, else the stand-ins."""
        supplied = self.system_strikes()
        print(f'fonts: {len(supplied)} supplied strikes'
              + (f' ({", ".join(f"{fam}/{size}" for fam, size in sorted(supplied))})' if supplied else ''))
        for (fam, size), f in list(supplied.items()) + list(macfonts.builtin_fonts().items()):
            if (-1, fam, size) not in self.fonts:
                self.fonts[(-1, fam, size)] = self.font_record(f)

    def add_osaka(self):
        """The Japanese edition's text is drawn in Osaka, as on KanjiTalk: its one-byte characters
        as the font (family 16384) at each size the stacks use, and the two-byte characters the
        stacks hold as glyphs by Shift-JIS code (any field's two-byte text is drawn with them, as
        KanjiTalk drew Japanese text in a Roman font with the system's Japanese font)."""
        path = macfonts.find_osaka(self.font_paths)
        if path is None:
            raise ValueError('the Japanese edition needs the Osaka font to draw its text: give '
                             'Osaka.ttf with --fonts, or on the web converter as one of Apple\'s '
                             'fonts (macOS has it: Font Book\'s File > Show in Finder shows where; '
                             'the command-line converter finds it by itself on a Mac)')
        chars = set()
        sizes = {9, 12}
        for o in self.objs:
            for t in (o.contents, o.name, o.script):
                if t:
                    chars.update(t.encode('mac_roman', errors='replace').decode('cp932', errors='ignore'))
            if o.kind in ('button', 'field') and o.text[1] > 0:
                sizes.add(o.text[1])
        for _ch, _ph, text in self.bkgd_contents:     # background fields' text on each card
            chars.update(text.encode('mac_roman', errors='replace').decode('cp932', errors='ignore'))
        fonts = macfonts.osaka_fonts(path, sorted(sizes), sorted(chars))
        for size, (single, double) in fonts.items():
            if (-1, macfonts.OSAKA, size) not in self.fonts:
                self.fonts[(-1, macfonts.OSAKA, size)] = self.font_record(single, by_byte=True)
            self.dbcs_sizes.append((size, single.ascent, single.descent))
            for code, g in sorted(double.items()):
                img = -1
                if g.width > 0:
                    gh = len(g.rows)
                    img = self.images.add(Image(g.width, gh, [rows_from_bits(lambda x, y, g=g: g.rows[y][x], g.width, gh)]))
                self.dbcs.append((size, code, img, g.offset, g.advance))
        print(f'Osaka ({path}): sizes {sorted(sizes)}, {len(fonts[9][1])} two-byte characters')

    def add_dial_tones(self):
        """Touch tones for HyperCard's `dial` command, synthesized here (named __dtmf_<key>)."""
        import math
        low = {'1': 697, '2': 697, '3': 697, '4': 770, '5': 770, '6': 770, '7': 852, '8': 852,
               '9': 852, '*': 941, '0': 941, '#': 941}
        high = {'1': 1209, '2': 1336, '3': 1477, '4': 1209, '5': 1336, '6': 1477, '7': 1209,
                '8': 1336, '9': 1477, '*': 1209, '0': 1336, '#': 1477}
        rate = 22050
        for key in low:
            pcm = bytearray()
            for i in range(int(rate * 0.16)):
                t = i / rate
                v = 0.5 * math.sin(2 * math.pi * low[key] * t) + 0.5 * math.sin(2 * math.pi * high[key] * t)
                pcm.append(128 + int(90 * v))
            pcm += b'\x80' * int(rate * 0.06)       # gap between digits
            self.clips.append(sound.Sound(rate, 1, 1, bytes(pcm)).wav_bytes())
            self.sounds.append((-1, f'__dtmf_{key}', len(self.clips)))

    def add_csnd(self):
        """The MacroMind Sounds file (banks of samples used by movies): type MMSD on the floppy,
        DATA in the first CD release. That one keeps MacroMind's stock sounds (banks 513-521)
        as synthesizer scripts, rendered here as its MacroMind Player 2.0 plays them (synth.py).
        A synthesized sound only plays while its movie keeps it in the score, so its slot is
        stored negated: the player stops it when the sound channel changes or the movie ends."""
        tables = None
        for f in self.files:
            ov = rsrc.parse(f.rsrc).get('OVWD', {}).get(103) if f.type == b'APPL' else None
            if ov is not None:
                tables = synth.find_tables(ov.data) or tables
        for f in self.files:
            if f.type not in (b'MMSD', b'DATA') or f.data[4:8] == b'STAK':
                continue
            for rid, r in rsrc.parse(f.rsrc).get('CSND', {}).items():
                samples = sound.decode_csnd_bank(r.data)
                if samples:
                    for i, snd in enumerate(samples, 1):
                        if snd is not None:
                            self.clips.append(snd.wav_bytes())
                            self.csnd_slots[(rid, i)] = len(self.clips)
                    continue
                if tables is None and not synth.is_noise_bank(r.data):
                    continue
                for i, made in enumerate(synth.render_bank(r.data, tables), 1):
                    if made is not None:
                        pcm, _looped = made
                        self.clips.append(sound.Sound(synth.RATE, 1, 1, pcm).wav_bytes())
                        self.csnd_slots[(rid, i)] = -len(self.clips)

    def add_movie(self, name, fork, base=None):
        """A movie file's movie (its resource fork), or the one numbered base in a stack's."""
        try:
            mv = director.parse(fork, base)
            if self.fix_quirks:
                self.quirk_report += quirks.apply_movie(name, mv)
        except Exception as e:      # a damaged movie should not stop the conversion
            print(f'movie {name}: {e!r}')
            return
        cast_slots = {}     # cast id -> clip slot as the score plays it (negative: held)
        name_slots = {}     # cast id -> clip slot for "play name" (the sound once)
        for cid, data in mv.sounds.items():
            try:
                snd = sound.decode(data)
            except (ValueError, NotImplementedError):
                continue
            self.clips.append(snd.wav_bytes())
            name_slots[cid] = cast_slots[cid] = len(self.clips)
            held = sustained(snd)
            if held is not None:
                self.clips.append(held.wav_bytes())
                cast_slots[cid] = -len(self.clips)
        # The movie add-on keeps the movie file open, so HyperCard's play finds its named sounds
        # too ("play splash" in CO.22 plays a sound from the Submarine movie). Listed last
        # (stack -1 after the stacks' own), they only fill names nothing else has.
        by_data = {id(data): cid for cid, data in mv.sounds.items()}
        known = {n.lower() for _, n, _ in self.sounds}
        # (a stack's movie: its sounds are the stack's own)
        for r in (mv.resources or {}).get('snd ', {}).values() if base is None else ():
            cid = by_data.get(id(r.data))
            if r.name and cid in name_slots and r.name.lower() not in known:
                self.sounds.append((-1, r.name, name_slots[cid]))
                known.add(r.name.lower())
        comp = dirrender.Compositor(mv)
        for fr in mv.frames:
            first = next((sp for sp in fr.sprites if sp.active and sp.type == 1 and sp.cast in mv.cast), None)
            if first is not None:
                self.movie_refs[name] = (first.x, first.y)
                break
        variants = {}
        frames = []
        for fr in mv.frames:
            sprites = []
            for sp in fr.sprites:
                if sp.active and sp.type in SHAPE_TYPES and sp.width >= 0 and sp.height >= 0:
                    # QuickDraw shape: (-type, left, top, width, height, info) with
                    # info = mode | fore << 4 | back << 5 | thickness << 8 | pattern << 12.
                    # For shapes the score's cast field is the fill pattern (1-based, 0 = none),
                    # The outline is (thickness & 3) - 1 pixels wide: thickness 1 means no line.
                    # (ScummVM draws thickness & 3, but many movies use white thickness-1
                    # rectangles as invisible erasers, and outlined frames use thickness 2.)
                    mode = DRAW_REVERSE if sp.ink in (2, 6) else DRAW_GHOST if sp.ink in (3, 7) else DRAW_BLACK
                    fore = 1 if (sp.fore ^ 0x80) >= 128 else 0      # 1 = black
                    back = 1 if (sp.back ^ 0x80) >= 128 else 0
                    sprites.append((-sp.type, sp.x, sp.y, sp.width, sp.height,
                                    mode | fore << 4 | back << 5 | max(0, (sp.thickness & 3) - 1) << 8
                                    | (sp.cast & 63) << 12))
                    continue
                if not sp.active or sp.type != 1:
                    continue
                m = mv.cast.get(sp.cast)
                if m is None or m.pixels is None or m.rect is None:
                    continue
                key = (sp.cast, sp.ink)
                if key not in variants:
                    if m.cpixels is not None and self.ed.colour:
                        variants[key] = (self.images.add(cast_color_image(m, sp.ink, mv)), DRAW_OPAQUE)
                    else:
                        img, mode = cast_image(m, sp.ink, mv)
                        variants[key] = (self.images.add(img), mode)
                idx, mode = variants[key]
                l, t, r, b = comp.sprite_rect(sp, m)
                sprites.append((idx, l, t, r - l, b - t, mode))
            sounds = []
            for typ, val in ((fr.sound_type1, fr.sound1), (fr.sound_type2, fr.sound2)):
                slot = 0
                if val:
                    if typ == 23:
                        slot = cast_slots.get(val, 0)
                    elif CSND_FIRST_TYPE <= typ <= CSND_LAST_TYPE:
                        slot = self.csnd_slots.get((512 + typ, val), 0)
                sounds.append(slot)
            # 1-120: frames per second from here on; 196-255: wait 256 - t seconds on this frame
            # (Spelunx's intro and elevator), written as -seconds; the rest (wait for a click or
            # a sound) is left out
            tempo = fr.tempo if 0 < fr.tempo <= 120 else fr.tempo - 256 if fr.tempo >= 196 else 0
            # the registration point of the frame's first sprite: the 1991 CD's VideoWorks
            # add-on puts that of the first frame a range plays at vwLocation h,v
            first = next((sp for sp in fr.sprites if sp.active and sp.type == 1 and sp.cast in mv.cast), None)
            ref = (first.x, first.y) if first is not None else (NO_REF, NO_REF)
            frames.append((tempo, sounds[0], sounds[1], sprites, ref))
        # the stage colour (black for Spelunx's intro): the screen a movie clears to
        self.movie_stage[name] = 1 if mv.stage_color >= 128 else 0
        self.movies.append((name, frames))

    def write_movies(self):
        body = Writer()
        offsets = []
        for name, frames in self.movies:
            offsets.append(len(body.buf))
            # playMovie's movieLocation h,v puts the registration point of the first sprite
            # in the movie's first non-empty frame at h,v
            ref = self.movie_refs.get(name, (0, 0))
            body.ints([len(frames), ref[0], ref[1], self.movie_stage.get(name, 0)])
            for tempo, s1, s2, sprites, fref in frames:
                body.ints([tempo, s1, s2, len(sprites), fref[0], fref[1]])
                for sp in sprites:
                    body.ints(sp)
        head = Writer()
        head.ints([MAGIC, DATA_VERSION, len(self.movies)])
        for name, _ in self.movies:
            head.str(name)
        names_len = len(head.buf) + 4 * len(self.movies)
        head.ints(names_len + o for o in offsets)
        return bytes(head.buf + body.buf)

    def edition(self):
        """Which player the data needs ('cd', 'floppy', 'cd1991', 'spelunx1', ...: games.py)."""
        return self.ed.id

    # -- output ------------------------------------------------------------
    def write(self, out_dir):
        os.makedirs(out_dir, exist_ok=True)
        w = Writer()
        # magic, data version and the converter's version start every osmo.dat (version.py)
        w.ints([MAGIC, DATA_VERSION])
        w.str(osmover.describe() + (', quirks fixed' if self.fix_quirks else ''))
        # the game and edition: the player checks the game is its own, and keeps the edition's
        # state apart (data version 6 on)
        w.str(self.ed.game)
        w.str(self.ed.title)
        w.str(self.ed.id)
        w.int(self.app_stack)
        c = self.code
        w.int(len(c.consts))
        for s in c.consts:
            w.str(s)
        w.int(len(c.ints))
        w.ints(c.ints)
        w.int(len(c.globals))
        for name in sorted(c.globals, key=c.globals.get):
            w.str(name)
        w.int(len(c.messages))
        for name in sorted(c.messages, key=c.messages.get):
            w.str(name)
        handlers = []
        for o in self.objs:
            first = len(handlers)
            handlers.extend(o.handlers)
            o.hfirst, o.hcount = first, len(o.handlers)
        w.int(len(handlers))
        for h in handlers:
            w.ints([h.message, 1 if h.is_function else 0, h.addr, h.nparams, len(h.local_names)])
            w.ints(h.local_names)
        # objects
        part_table, card_table = [], []
        w.int(len(self.objs))
        for o in self.objs:
            pstart = len(part_table)
            part_table.extend(o.parts + o.spares)
            cstart = len(card_table)
            card_table.extend(o.cards + o.spare_cards)
            fields = [KIND[o.kind], o.owner, o.stack, o.id, o.number, o.hfirst, o.hcount,
                      *o.rect, o.flags, o.style, o.icon, *o.text, o.image, o.link,
                      pstart, len(o.parts), cstart, len(o.cards)]
            assert len(fields) == NFIELDS, len(fields)
            w.ints(fields)
            w.str(o.name)
            w.str(o.contents)
        w.int(len(part_table))
        w.ints(part_table)
        w.int(len(card_table))
        w.ints(card_table)
        w.int(len(self.bkgd_contents))
        for ch, ph, text in self.bkgd_contents:
            w.ints([ch, ph])
            w.str(text)
        # scripts that are only text, no handlers: data that scripts read with "the script of"
        # (Spelunx's plant buttons each hold a "set icon of ..." line that buildPlant runs with do)
        data_scripts = [(h, o.script.strip()) for h, o in enumerate(self.objs)
                        if o.kind in ('button', 'field') and o.script.strip() and not HANDLER_LINE.search(o.script)]
        w.int(len(data_scripts))
        for h, text in data_scripts:
            w.int(h)
            w.str(text.replace('\r', '\n'))
        w.int(len(self.sounds))
        for sh, name, slot in self.sounds:
            w.int(sh)
            w.str(name)
            w.int(slot)
        w.int(len(self.icons))
        for sh, iid, name, img in self.icons:
            w.ints([sh, iid])
            w.str(name)
            w.int(img)
        w.int(len(self.cursors))
        for sh, cid, name, img, hx, hy in self.cursors:
            w.ints([sh, cid])
            w.str(name)
            w.ints([img, hx, hy])
        # PAT# 128's table, then ";stack=table" for each stack (older players read just the first)
        w.str(self.hc_patterns + ''.join(f';{sh}={hx}' for sh, hx in self.stack_patterns))
        w.int(len(self.fonts))
        w.int(sum(len(rec) for rec in self.fonts.values()))
        for (sh, fam, size), rec in sorted(self.fonts.items()):
            w.ints([sh, fam, size, len(rec)])
            w.ints(rec)
        w.int(len(self.picts))
        for sh, rid, name, img, vec in self.picts:
            w.ints([sh, rid, img])
            w.str(name)
            w.str(vec)
        w.int(len(self.text_runs))
        for ch, ph, text, runs in self.text_runs:
            w.ints([ch, ph])
            w.str(text)
            w.str(runs)
        # (data 13) the game's text files, by name: Spelunx's "Builder Key", the Cave Builder
        # lock's letters, which the player shows on H at the lock
        notes = [(f.name, f.data.decode('mac_roman').replace('\r', '\n'))
                 for f in self.files if f.type in (b'TEXT', b'ttro') and f.data]
        w.int(len(notes))
        for name, text in notes:
            w.str(name)
            w.str(text)
        # (data 15) colour icons
        w.int(len(self.cicns))
        for sh, rid, img in self.cicns:
            w.ints([sh, rid, img])
        # (data 16) Japanese text: 1 when the text is Shift-JIS; Osaka's sizes and two-byte
        # glyphs; then other names of the stack the game starts in (a launcher left out)
        w.int(1 if self.ed.japanese else 0)
        w.int(len(self.dbcs_sizes))
        for size, asc, desc in self.dbcs_sizes:
            w.ints([size, asc, desc])
        w.int(len(self.dbcs))
        for rec in self.dbcs:
            w.ints(rec)
        w.int(len(self.stack_aliases))
        for name in self.stack_aliases:
            w.str(name)
        with open(os.path.join(out_dir, 'osmo.dat'), 'wb') as f:
            f.write(w.buf)
        with open(os.path.join(out_dir, 'osmoimg.dat'), 'wb') as f:
            f.write(self.images.write())
        self.images.write_colour(out_dir)
        with open(os.path.join(out_dir, 'osmomov.dat'), 'wb') as f:
            f.write(self.write_movies())
        with open(os.path.join(out_dir, 'audio.vox'), 'wb') as f:
            f.write(clib.write('audio.vox', {f'au{i:06X}.wav': d for i, d in enumerate(self.clips, 1)}))

    def report(self):
        kinds = {}
        for o in self.objs:
            kinds[o.kind] = kinds.get(o.kind, 0) + 1
        print(f'objects: {kinds}')
        print(f'code: {len(self.code.ints)} ints, {len(self.code.consts)} strings, '
              f'{len(self.code.messages)} messages, {len(self.code.globals)} globals')
        print(f'images: {len(self.images.images)}, icons: {len(self.icons)}, cursors: {len(self.cursors)}, sounds: {len(self.sounds)}, '
              f'movies: {len(self.movies)} ({sum(len(f) for _, f in self.movies)} frames), '
              f'tunes: {len(self.tunes)}, clips: {len(self.clips)}')
        print(f'unsupported statements: {len(self.code.unsupported)}')
        if self.fix_quirks:
            for line in self.quirk_report or ['fix-quirks: none of the fixes apply to this release']:
                print(line)


def main(argv):
    fonts = []
    hypercard = []
    fix_quirks = False
    args = []
    i = 0
    while i < len(argv):
        if argv[i] == '--fonts' and i + 1 < len(argv):
            fonts.append(argv[i + 1])
            i += 2
        elif argv[i] == '--fix-quirks':
            fix_quirks = True
            i += 1
        elif argv[i] == '--hypercard' and i + 1 < len(argv):
            hypercard.append(argv[i + 1])
            i += 2
        else:
            args.append(argv[i])
            i += 1
    argv = args
    if argv == ['--version']:
        print(f'Osmotanium {osmover.describe()} (data version {DATA_VERSION})')
        return 0
    if len(argv) != 2:
        print(__doc__)
        return 2
    print(f'Osmotanium {osmover.describe()}')
    ex = Exporter(argv[0], fonts, hypercard, fix_quirks)
    ex.run()
    ex.write(argv[1])
    ex.report()
    ed = ex.ed
    print(f'game: {ed.folder}')
    if ed in games.SUPPORTED:
        print(f'edition: {ed.id} (use the player-{ed.id} or release-{ed.id} player)')
    else:
        print(f'edition: {ed.id} (no player for it yet: this edition is still being worked on)')
    for name in ('osmo.dat', 'osmoimg.dat', 'osmomov.dat', 'audio.vox'):
        p = os.path.join(argv[1], name)
        print(f'{name}: {os.path.getsize(p) / 1e6:.1f} MB')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
