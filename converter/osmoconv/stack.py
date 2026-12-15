"""HyperCard 2.x stack parser: stack, backgrounds, cards, parts, scripts, bitmaps."""
import struct
from dataclasses import dataclass, field

from . import woba

TEXT = 'mac_roman'


def _cstr(b, o):
    e = b.index(b'\0', o)
    return b[o:e].decode(TEXT).replace('\r', '\n'), e + 1


@dataclass
class Part:
    id: int
    kind: str          # 'button' or 'field'
    rect: tuple        # (left, top, right, bottom)
    flags: int         # bit 7 hidden, bit 5 dontWrap, ...
    flags2: int        # bit 7 showName, bit 6 highlight, bit 5 autoHighlight, bit 0 enabled(inverted)...
    style: int
    icon: int
    text_font: int
    text_size: int
    text_style: int
    name: str
    script: str
    text_align: int = 0     # 0 left, 1 center, -1 right
    text_height: int = 0    # line height in pixels

    @property
    def visible(self):
        return not (self.flags & 0x80)


@dataclass
class Layer:
    kind: str          # 'CARD' or 'BKGD'
    id: int
    bitmap_id: int
    flags: int
    name: str
    script: str
    parts: list
    contents: dict     # in a card: -id = that card's own part, +id = a background field's text on this card
    bkgd_id: int = None
    runs: dict = field(default_factory=dict)   # as contents: [(char position, style id)] of styled text


@dataclass
class Stack:
    script: str
    card_order: list   # card ids in stack order
    cards: dict = field(default_factory=dict)
    bkgds: dict = field(default_factory=dict)
    bitmaps: dict = field(default_factory=dict)   # id -> raw BMAP block
    card_size: tuple = (512, 342)
    styles: dict = field(default_factory=dict)    # STBL: style id -> (font, style, size), -1 = the field's
    hc1: bool = False                             # a HyperCard 1.x stack

    def bitmap(self, bmap_id):
        """Decode bitmap -> (image, mask) as woba.Bitmap pair, or None."""
        raw = self.bitmaps.get(bmap_id)
        return woba.decode(raw) if raw else None


def _parse_layer(b, kind, hc1=False):
    lid = struct.unpack('>i', b[8:12])[0]
    # HyperCard 1.x headers lack the 4-byte filler after the id, so later fields come 4 earlier
    k = 12 if hc1 else 16
    bmap = struct.unpack('>i', b[k:k + 4])[0]
    flags = struct.unpack('>H', b[k + 4:k + 6])[0]
    bkgd = None
    o = 32 if hc1 else 36
    if kind == 'CARD':
        bkgd = struct.unpack('>i', b[o:o + 4])[0]
        o += 4
    nparts, _next_id, _psize, ncontents, _csize = struct.unpack('>HHIHI', b[o:o + 14])
    o += 14
    parts = []
    for _ in range(nparts):
        size, pid, typ, fl = struct.unpack('>HHBB', b[o:o + 6])
        top, left, bottom, right = struct.unpack('>hhhh', b[o + 6:o + 14])
        flags2, style = b[o + 14], b[o + 15]
        icon = struct.unpack('>h', b[o + 18:o + 20])[0]
        font, tsize = struct.unpack('>hh', b[o + 22:o + 26])
        tstyle = b[o + 26]
        talign = struct.unpack('>h', b[o + 20:o + 22])[0]
        theight = struct.unpack('>h', b[o + 28:o + 30])[0]
        name, p = _cstr(b, o + 30)
        p += 1  # filler byte between name and script
        script = _cstr(b, p)[0] if p < o + size else ''
        parts.append(Part(pid, 'button' if typ == 1 else 'field', (left, top, right, bottom),
                          fl, flags2, style, icon, font, tsize, tstyle, name, script,
                          talign, theight))
        o += size
    contents = {}
    runs = {}
    for _ in range(ncontents):
        if hc1:  # HyperCard 1.x: part id, then the text up to a null (no length, no styles)
            pid = struct.unpack('>h', b[o:o + 2])[0]
            end = b.index(b'\0', o + 2)
            contents[pid] = b[o + 2:end].decode(TEXT).replace('\r', '\n')
            o = end + 1
            continue
        pid, size = struct.unpack('>hH', b[o:o + 4])
        body = b[o + 4:o + 4 + size]
        if body[:1] == b'\0':
            text = body[1:]
        else:  # styled text: 2-byte style-run length (high bit set) then runs
            slen = struct.unpack('>H', body[:2])[0] & 0x7FFF
            text = body[slen:]
            runs[pid] = [struct.unpack('>HH', body[k:k + 4]) for k in range(2, slen - 3, 4)]
        contents[pid] = text.split(b'\0')[0].decode(TEXT).replace('\r', '\n')
        o += 4 + size + (size & 1)
    name, o = _cstr(b, o)
    script, o = _cstr(b, o)
    return Layer(kind, lid, bmap, flags, name, script, parts, contents, bkgd, runs)


def parse(data):
    if data[4:8] != b'STAK':
        raise ValueError('not a HyperCard stack')
    st = Stack(script='', card_order=[])
    hc1 = struct.unpack('>I', data[16:20])[0] < 9  # stack format 1-8: HyperCard 1.x
    st.hc1 = hc1
    pages = []
    o = 0
    while o + 12 <= len(data):
        size, btype = struct.unpack('>I4s', data[o:o + 8])
        if size < 12:
            break
        blk = data[o:o + size]
        btype = btype.decode(TEXT)
        if btype == 'STAK':
            h, w = struct.unpack('>hh', blk[0x1B8:0x1BC])
            if h > 0 and w > 0:
                st.card_size = (w, h)
            st.script = _cstr(blk, 0x600)[0]
        elif btype == 'CARD':
            lay = _parse_layer(blk, 'CARD', hc1)
            st.cards[lay.id] = lay
        elif btype == 'BKGD':
            lay = _parse_layer(blk, 'BKGD', hc1)
            st.bkgds[lay.id] = lay
        elif btype == 'STBL':
            # text styles of styled field text: id, run count, (2 unused words), font, style, size;
            # -1 keeps the field's own (style: high byte, HyperCard's bits)
            n = struct.unpack('>I', blk[16:20])[0]
            for k in range(n):
                e = blk[24 + 24 * k:48 + 24 * k]
                if len(e) < 24:
                    break
                sid = struct.unpack('>I', e[0:4])[0]
                sfont, sstyle, ssize = struct.unpack('>hhh', e[12:18])
                st.styles[sid] = (sfont, -1 if sstyle == -1 else (sstyle >> 8) & 0xFF, ssize)
        elif btype == 'BMAP':
            if hc1:  # give it HyperCard 2's 4-byte filler after the id, so the decoder reads both
                blk = blk[:12] + bytes(4) + blk[12:]
            st.bitmaps[struct.unpack('>i', blk[8:12])[0]] = blk
        elif btype == 'LIST':
            list_blk = blk
        elif btype == 'PAGE':
            pages.append(blk)
        elif btype == 'TAIL':
            break
        o += size
    st.card_order = _card_order(list_blk, {struct.unpack('>i', p[8:12])[0]: p for p in pages}, hc1)
    return st


def _card_order(list_blk, pages, hc1=False):
    """Card ids in stack order, from the LIST block's page table."""
    d = 4 if hc1 else 0  # HyperCard 1.x: the LIST header lacks the filler after the id
    npages = struct.unpack('>I', list_blk[16 - d:20 - d])[0]
    entry_size = struct.unpack('>H', list_blk[28 - d:30 - d])[0]
    order = []
    for i in range(npages):
        t = 48 + 6 * i
        pid = struct.unpack('>i', list_blk[t:t + 4])[0]
        ncards = struct.unpack('>H', list_blk[t + 4:t + 6])[0]
        page = pages[pid]
        for j in range(ncards):
            e = 24 + entry_size * j
            order.append(struct.unpack('>i', page[e:e + 4])[0])
    return order
