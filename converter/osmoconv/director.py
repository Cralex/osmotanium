"""MacroMind Director 2/3 movie parser (movies stored in a Mac resource fork).

Layouts follow ScummVM's Director engine (engines/director): VWCF config,
VWCR cast records, BITD bitmaps, VWSC score, VWLB labels.
"""
import struct
from dataclasses import dataclass, field

from . import rsrc

CAST_TYPES = {1: 'bitmap', 2: 'filmloop', 3: 'text', 4: 'palette', 5: 'picture',
              6: 'sound', 7: 'button', 8: 'shape', 9: 'movie', 10: 'video', 11: 'script'}
INKS = {0: 'copy', 1: 'transparent', 2: 'reverse', 3: 'ghost', 4: 'notCopy',
        5: 'notTransparent', 6: 'notReverse', 7: 'notGhost', 8: 'matte', 9: 'mask',
        32: 'blend', 33: 'addPin', 34: 'add', 35: 'subPin', 36: 'backgroundTransparent',
        37: 'lightest', 38: 'subtract', 39: 'darkest'}

MAIN_SIZE = 32      # bytes of main channels (tempo, sound, transition, palette...)
SPRITE_SIZE = 16    # bytes per sprite channel
NUM_SPRITES = 48    # Director 3 has 48 sprite channels (D2: 24)


@dataclass
class CastMember:
    id: int
    type: str
    flags: int
    raw: bytes                      # record bytes after type/flags
    rect: tuple = None              # bitmap: (left, top, right, bottom) of initialRect
    reg: tuple = None               # bitmap: registration point (x, y) in canvas space
    pixels: bytes = None            # bitmap: 1 byte per pixel, 1 = black
    name: str = ''
    cpixels: bytes = None           # an 8-bit bitmap: 1 byte per pixel, a palette index
    palette: list = None            # its palette: index -> (r, g, b)

    @property
    def size(self):
        return (self.rect[2] - self.rect[0], self.rect[3] - self.rect[1])

    @property
    def reg_offset(self):
        """Registration point relative to the bitmap's top-left."""
        return (self.reg[0] - self.rect[0], self.reg[1] - self.rect[1])


@dataclass
class Sprite:
    script: int
    type: int
    fore: int
    back: int
    thickness: int
    ink: int
    cast: int
    y: int
    x: int
    height: int
    width: int
    stretch: bool = False    # ink byte bit 7: draw at the score's width/height

    @property
    def active(self):
        return self.type != 0 and self.width > 0 and self.height > 0


@dataclass
class Frame:
    action: int
    sound_type1: int
    trans_flags: int
    trans_chunk: int
    tempo: int
    trans_type: int
    sound1: int
    sound2: int
    sound_type2: int
    sprites: list    # NUM_SPRITES Sprite entries (channel 1..48)


@dataclass
class Movie:
    version: int
    stage: tuple                     # (left, top, right, bottom) on screen
    cast: dict = field(default_factory=dict)   # cast id -> CastMember
    frames: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)  # frame number (1-based) -> label
    sounds: dict = field(default_factory=dict)  # cast id -> raw 'snd ' data
    resources: dict = None
    stage_color: int = 0             # palette index the stage clears to: 0 white, 255 black


def parse(fork, base=None):
    """The movie in a resource fork: a movie file's, or with base, the one numbered base among
    several stored in a stack (VWSC, VWCR, VWCF... base, cast bitmaps and sounds base + n)."""
    res = rsrc.parse(fork)

    def one(t):
        rs = res.get(t, {})
        if base is None:
            return next(iter(rs.items()), (None, None))
        return (base, rs[base]) if base in rs else (None, None)

    cf = one('VWCF')[1].data
    top, left, bottom, right = struct.unpack('>hhhh', cf[4:12])
    cast_start, cast_end = struct.unpack('>HH', cf[12:16])
    # (the first CD release's older movies have a shorter VWCF, without the version)
    version = struct.unpack('>H', cf[36:38])[0] if len(cf) >= 38 else 0
    mv = Movie(version, (left, top, right, bottom), resources=res)
    if len(cf) >= 28:
        mv.stage_color = struct.unpack('>H', cf[26:28])[0]

    cr_id, cr = one('VWCR')
    if cr is not None:
        _parse_cast(mv, cr.data, cast_start, cast_end, cr_id, res)
    sc = one('VWSC')[1]
    if sc is not None:
        mv.frames = _parse_score(sc.data)
    lb = one('VWLB')[1]
    if lb is not None:
        mv.labels = _parse_labels(lb.data)
    return mv


def movie_ids(fork):
    """The ids of the movies stored in a stack's resource fork (each has a VWCF)."""
    return sorted(rsrc.parse(fork).get('VWCF', {}))


def _parse_cast(mv, data, start, end, offset, res):
    names = _cast_names(res, offset, start, end)
    o = 0
    for cid in range(start, end + 1):
        if o >= len(data):
            break
        size = data[o]
        o += 1
        if size == 0:
            continue
        rec = data[o:o + size]
        o += size
        ctype = CAST_TYPES.get(rec[0], f'type{rec[0]}')
        flags = rec[1] if len(rec) > 1 else 0
        m = CastMember(cid, ctype, flags, rec[2:], name=names.get(cid, ''))
        if ctype == 'bitmap':
            b = rec[2:]
            nbytes = struct.unpack('>H', b[0:2])[0]
            it, il, ib, ir = struct.unpack('>hhhh', b[2:10])
            regy, regx = struct.unpack('>hh', b[18:22])
            bpp = struct.unpack('>H', b[22:24])[0] if nbytes & 0x8000 else 1
            m.rect = (il, it, ir, ib)
            m.reg = (regx, regy)
            bitd = res.get('BITD', {}).get(cid + offset)
            if bitd is not None and bpp == 1:
                m.pixels = _decode_bitd(bitd.data, ir - il, ib - it)
            elif bitd is not None and bpp == 8:
                # a colour member (Spelunx 2.01's movies): palette indices, in the Mac's standard
                # palette; pixels keeps it in black and white for what works on those
                from .pict import _mac_palette, _dark
                m.palette = _mac_palette()
                m.cpixels = _decode_bitd8(bitd.data, ir - il, ib - it)
                m.pixels = bytes(int(_dark(*(c * 257 for c in m.palette[i]))) for i in m.cpixels)
        elif ctype == 'sound':
            snd = res.get('snd ', {}).get(cid + offset)
            if snd is not None:
                mv.sounds[cid] = snd.data
        mv.cast[cid] = m


def _cast_names(res, offset, start, end):
    """VWCI holds per-member info; the name is its last Pascal-string entry. (A stack's fork
    can hold several movies' members: only this movie's cast range is its own.)"""
    names = {}
    for rid, r in res.get('VWCI', {}).items():
        if start <= rid - offset <= end:
            names[rid - offset] = _vwci_name(r.data)
    return names


def _vwci_name(d):
    # Layout: u32 dataOffset, ..., u16 count at dataOffset, then (count+1) u32 offsets, then strings.
    try:
        off = struct.unpack('>I', d[0:4])[0]
        count = struct.unpack('>H', d[off:off + 2])[0]
        offs = [struct.unpack('>I', d[off + 2 + 4 * i:off + 6 + 4 * i])[0] for i in range(count + 1)]
        base = off + 2 + 4 * (count + 1)
        if count >= 2:
            s = d[base + offs[1]:base + offs[2]]
            if s:
                return s[1:1 + s[0]].decode('mac_roman')
    except (struct.error, IndexError):
        pass
    return ''


def _decode_bitd(data, w, h):
    pitch = w
    if pitch % 16:
        pitch += 16 - w % 16
    pitch >>= 3
    if pitch % 2:
        pitch += 1
    need = pitch * h
    if len(data) == need:
        raw = data
    else:
        out = bytearray()
        i = 0
        while i < len(data):
            c = data[i]
            i += 1
            if c & 0x80:
                if i >= len(data):   # truncated final run (seen in real files)
                    break
                out += bytes([data[i]]) * ((c ^ 0xFF) + 2)
                i += 1
            else:
                out += data[i:i + c + 1]
                i += c + 1
        raw = bytes(out[:need]).ljust(need, b'\0')
    px = bytearray(w * h)
    for y in range(h):
        row = raw[y * pitch:(y + 1) * pitch]
        for x in range(w):
            px[y * w + x] = (row[x >> 3] >> (7 - (x & 7))) & 1
    return bytes(px)


def _decode_bitd8(data, w, h):
    """An 8-bit BITD: rows of w bytes (padded to even), compressed as the 1-bit ones."""
    pitch = w + (w & 1)
    need = pitch * h
    if len(data) == need:
        raw = data
    else:
        out = bytearray()
        i = 0
        while i < len(data) and len(out) < need:
            c = data[i]
            i += 1
            if c & 0x80:
                if i >= len(data):
                    break
                out += bytes([data[i]]) * ((c ^ 0xFF) + 2)
                i += 1
            else:
                out += data[i:i + c + 1]
                i += c + 1
        raw = bytes(out[:need]).ljust(need, b'\0')
    px = bytearray(w * h)
    for y in range(h):
        px[y * w:(y + 1) * w] = raw[y * pitch:y * pitch + w]
    return bytes(px)


def _parse_score(data):
    total = struct.unpack('>I', data[:4])[0]
    o = 4
    chan = bytearray(MAIN_SIZE + SPRITE_SIZE * NUM_SPRITES)
    frames = []
    while o < min(total, len(data)):
        fsize = struct.unpack('>H', data[o:o + 2])[0]
        if fsize == 0:
            break
        end = o + fsize
        p = o + 2
        while p < end:
            csize, coff = data[p] * 2, data[p + 1] * 2
            p += 2
            chan[coff:coff + csize] = data[p:p + csize]
            p += csize
        frames.append(_frame(bytes(chan)))
        o = end
    return frames


def _frame(c):
    action, st1, tflags, tchunk, tempo, ttype = c[0], c[1], c[2], c[3], c[4], c[5]
    s1, s2 = struct.unpack('>HH', c[6:10])
    st2 = c[10]
    sprites = []
    for i in range(NUM_SPRITES):
        b = c[MAIN_SIZE + SPRITE_SIZE * i:MAIN_SIZE + SPRITE_SIZE * (i + 1)]
        cast, y, x, hgt, wid = struct.unpack('>Hhhhh', b[6:16])
        sprites.append(Sprite(b[0], b[1], b[2], b[3], b[4] & 0x7F, b[5] & 0x3F, cast, y, x, hgt, wid,
                              bool(b[5] & 0x80)))
    return Frame(action, st1, tflags, tchunk, tempo, ttype, s1, s2, st2, sprites)


def _parse_labels(d):
    count = struct.unpack('>H', d[:2])[0]
    entries = [struct.unpack('>HH', d[2 + 4 * i:6 + 4 * i]) for i in range(count + 1)]
    base = 2 + 4 * (count + 1)
    labels = {}
    for i in range(count):
        frame, off = entries[i]
        labels[frame] = d[base + off:base + entries[i + 1][1]].decode('mac_roman')
    return labels
