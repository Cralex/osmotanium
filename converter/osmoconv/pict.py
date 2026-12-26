"""QuickDraw PICT pictures (versions 1 and 2), as Cyan's add-on commands and HyperTint draw them
(GetPicture / DrawPicture): the elevator's shaft walls and slider knob in CO.24, Spelunx's cave
map (a 1-bit PixMap) and its zoomable solar system (ovals and Geneva labels), and the colour
pictures of Spelunx 2.01.

decode() draws in black and white, colours becoming black or white as on a 1-bit screen; it
turns down pictures with deeper PixMaps (they are for colour screens). decode_rgb() draws in
colour: PixMaps of 1, 2, 4 or 8 bits with their colour tables, 16- and 32-bit direct colour,
and the RGB and old-style colours of shapes and text. Bitmaps, rectangles, ovals, lines and
text are drawn; a picture holding anything else decodes to None."""
import struct


def _unpack_bits(data, p, count):
    """PackBits-decode count bytes starting at data[p]; returns (bytes, new p)."""
    out = bytearray()
    while len(out) < count and p < len(data):
        n = data[p]
        p += 1
        if n < 128:
            out += data[p:p + n + 1]
            p += n + 1
        elif n > 128:
            out += bytes([data[p]]) * (257 - n)
            p += 1
    return bytes(out[:count]), p


def _unpack_words(data, p, count):
    """PackBits over 16-bit words (16-bit PixMaps, pack type 3): count bytes out."""
    out = bytearray()
    while len(out) < count and p < len(data):
        n = data[p]
        p += 1
        if n < 128:
            out += data[p:p + 2 * (n + 1)]
            p += 2 * (n + 1)
        elif n > 128:
            out += data[p:p + 2] * (257 - n)
            p += 2
    return bytes(out[:count]), p


def _dark(r, g, b):
    """A colour on a 1-bit screen: black unless it is light."""
    return (r * 30 + g * 59 + b * 11) / 100 < 0x8000


WHITE = (255, 255, 255)
BLACK = (0, 0, 0)

# old-style QuickDraw colours (ForeColor/BackColor), as 8-bit RGB
_OLD_COLORS = {33: BLACK, 30: WHITE, 205: (221, 8, 6), 341: (0, 171, 19), 409: (0, 0, 212),
               273: (2, 171, 234), 137: (242, 8, 132), 69: (252, 243, 5)}


def _rgb16(r, g, b):
    return (r >> 8, g >> 8, b >> 8)


class _Canvas:
    """Black and white: True is black."""
    color = False

    def __init__(self, top, left, w, h):
        self.top, self.left, self.w, self.h = top, left, w, h
        self.rows = [[False] * w for _ in range(h)]

    def put(self, cx, cy, rgb):
        self.rows[cy][cx] = _dark(rgb[0] * 257, rgb[1] * 257, rgb[2] * 257)

    def flip(self, cx, cy):
        self.rows[cy][cx] = not self.rows[cy][cx]

    def set(self, x, y, rgb):
        cx, cy = x - self.left, y - self.top
        if 0 <= cx < self.w and 0 <= cy < self.h:
            self.put(cx, cy, rgb)

    def shape(self, kind, verb, t, l, b, r, fg, pen=1):
        """verb: 0 frame, 1 paint, 2 erase, 3 invert, 4 fill (drawn as paint)."""
        cx, cy = (l + r) / 2, (t + b) / 2
        rx, ry = (r - l) / 2, (b - t) / 2

        def inside(x, y, inset):
            if kind == 'rect':
                return l + inset <= x < r - inset and t + inset <= y < b - inset
            ax, ay = rx - inset, ry - inset
            if ax <= 0 or ay <= 0:
                return False
            dx, dy = (x + 0.5 - cx) / ax, (y + 0.5 - cy) / ay
            return dx * dx + dy * dy <= 1.0

        for y in range(max(t, self.top), min(b, self.top + self.h)):
            for x in range(max(l, self.left), min(r, self.left + self.w)):
                if not inside(x, y, 0):
                    continue
                if verb == 0 and inside(x, y, pen):
                    continue
                if verb in (0, 1, 4):
                    self.set(x, y, fg)
                elif verb == 2:
                    self.set(x, y, WHITE)
                else:
                    self.flip(x - self.left, y - self.top)

    def line(self, x0, y0, x1, y1, fg, pen=1):
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            for py in range(pen):
                for px in range(pen):
                    self.set(x0 + px, y0 + py, fg)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy


class _RGBCanvas(_Canvas):
    """Colour: rows of (r, g, b), starting white."""
    color = True

    def __init__(self, top, left, w, h):
        self.top, self.left, self.w, self.h = top, left, w, h
        self.rows = [[WHITE] * w for _ in range(h)]

    def put(self, cx, cy, rgb):
        self.rows[cy][cx] = rgb

    def flip(self, cx, cy):
        r, g, b = self.rows[cy][cx]
        self.rows[cy][cx] = (255 - r, 255 - g, 255 - b)


def _strike(fonts, fam, size):
    """The bitmap strike QuickDraw draws (fam, size) with, and its scale: the size itself, else the
    nearest larger one scaled down (or the largest, scaled up)."""
    if not fonts:
        return None, 1.0
    sizes = sorted(s for f, s in fonts if f == fam) or sorted(s for f, s in fonts if f == 3)
    if not sizes:
        return None, 1.0
    if fam not in {f for f, _ in fonts}:
        fam = 3
    if size in sizes:
        return fonts[(fam, size)], 1.0
    bigger = [s for s in sizes if s > size]
    s = bigger[0] if bigger else sizes[-1]
    return fonts[(fam, s)], size / s


# Osaka's TrueType file, set for the Japanese edition: its pictures' text is Shift-JIS in Osaka
# (font 16384), which QuickDraw drew from the font's outlines at sizes without a bitmap strike
OSAKA = None
OSAKA_FAMILY = 16384


def _text_osaka(canvas, size, h, v, text, fg):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(OSAKA, max(1, size))
    s = text.decode('cp932', 'replace')
    asc, desc = f.getmetrics()
    w = int(f.getlength(s)) + size * 2
    im = Image.new('1', (w, asc + desc), 0)
    d = ImageDraw.Draw(im)
    d.fontmode = '1'
    d.text((size, asc), s, font=f, fill=1, anchor='ls')
    pix = im.load()
    for y in range(im.height):
        for x in range(im.width):
            if pix[x, y]:
                canvas.set(h + x - size, v - asc + y, fg)


def _text(canvas, fonts, fam, size, h, v, text, fg):
    if fam == OSAKA_FAMILY and OSAKA:
        _text_osaka(canvas, size, h, v, text, fg)
        return
    font, k = _strike(fonts, fam, size)
    if font is None:
        return
    x = float(h)
    for ch in text:                                      # Mac Roman codes
        g = font.glyphs.get(ch)
        if g is None:
            continue
        gx = x + (font.kern_max + g.offset) * k
        gh = len(g.rows)
        for yy in range(int(gh * k + 0.5)):
            sy = min(gh - 1, int(yy / k))
            row = g.rows[sy]
            for xx in range(int(g.width * k + 0.5)):
                sx = min(g.width - 1, int(xx / k))
                if row[sx]:
                    canvas.set(int(gx) + xx, int(v - font.ascent * k) + yy, fg)
        x += g.advance * k


def decode(data, fonts=None, ops=None):
    """PICT -> (width, height, rows of bools: True = black), or None if it holds anything other
    than what this draws (and the opcodes that don't draw). fonts: {(family id, size): Font}
    for its text. ops, a list, gets the drawing as shapes and text, for a player that draws it
    at other sizes (Spelunx's telescope zooms in 16 times): 'frame', top, left, w, h first, then
    ('shape', 'rect' or 'oval', verb, t, l, b, r, black) and ('text', family, size, h, v, black,
    bytes); 'bitmap' marks anything else drawn."""
    return _decode(data, fonts, ops, _Canvas)


def decode_rgb(data, fonts=None):
    """PICT -> (width, height, rows of (r, g, b)) drawn in colour on white, or None."""
    return _decode(data, fonts, None, _RGBCanvas)


def _decode(data, fonts, ops, canvas_class):
    if len(data) < 12:
        return None
    top, left, bottom, right = struct.unpack('>hhhh', data[2:10])
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0:
        return None
    if data[10:12] == b'\x11\x01':
        v2, p = False, 12
    elif data[10:14] == b'\x00\x11\x02\xff':
        v2, p = True, 14
    else:
        return None
    cv = canvas_class(top, left, w, h)
    if ops is not None:
        ops.append(('frame', top, left, w, h))
    else:
        ops = []
    fg = BLACK
    pen = 1
    fam, size = 0, 12
    tx_h, tx_v = 0, 0
    pen_h, pen_v = 0, 0
    last = {}

    def u16(q):
        return struct.unpack('>H', data[q:q + 2])[0]

    def rect(q):
        return struct.unpack('>hhhh', data[q:q + 8])

    def black(c):
        return int(_dark(c[0] * 257, c[1] * 257, c[2] * 257))

    while p < len(data):
        if v2:
            if p & 1:
                p += 1
            op = u16(p)
            p += 2
        else:
            op = data[p]
            p += 1
        if op == 0xFF:
            break
        if op in (0x00, 0x1E):                            # nop, defHilite
            continue
        if op == 0x11:                                    # version
            p += 1 if not v2 else 2
        elif op == 0x0C00:                                # v2 header
            p += 24
        elif op in (0x01,):                               # clipRgn
            p += u16(p)
        elif op in (0x70, 0x71, 0x72, 0x73, 0x74, 0x80, 0x81, 0x82, 0x83, 0x84):   # polygons, regions
            return None
        elif op == 0xA0:                                  # shortComment
            p += 2
        elif op == 0xA1:                                  # longComment
            p += 4 + u16(p + 2)
        elif op in (0x2C, 0x2E):                          # fontName, glyphState
            p += 2 + u16(p)
        elif op == 0x03:                                  # txFont
            fam = u16(p)
            p += 2
        elif op == 0x04:                                  # txFace
            p += 1
        elif op == 0x05:                                  # txMode
            p += 2
        elif op == 0x0D:                                  # txSize
            size = u16(p)
            p += 2
        elif op in (0x06, 0x10):                          # spExtra, txRatio
            p += 4 if op == 0x06 else 8
        elif op in (0x15, 0x16, 0x08):                    # pnLocHFrac, chExtra, pnMode
            p += 2
        elif op == 0x07:                                  # pnSize
            pen = max(1, struct.unpack('>hh', data[p:p + 4])[0])
            p += 4
        elif op in (0x09, 0x0A, 0x02):                    # pnPat, fillPat, bkPat
            p += 8
        elif op in (0x0B, 0x0C):                          # ovSize, origin
            p += 4
        elif op == 0x0E:                                  # fgColor
            c = struct.unpack('>i', data[p:p + 4])[0]
            fg = WHITE if c == 30 else (_OLD_COLORS.get(c, BLACK) if cv.color else BLACK)
            p += 4
        elif op == 0x0F:                                  # bkColor
            p += 4
        elif op == 0x1A:                                  # RGBFgCol
            fg = _rgb16(*struct.unpack('>HHH', data[p:p + 6]))
            if not cv.color:
                fg = BLACK if black(fg) else WHITE
            p += 6
        elif op in (0x1B, 0x1F, 0x1D):                    # RGBBkCol, OpColor, HiliteColor
            p += 6
        elif op == 0x20:                                  # line
            v0, h0, v1, h1 = rect(p)
            cv.line(h0, v0, h1, v1, fg, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h1, v1
            p += 8
        elif op == 0x21:                                  # lineFrom
            v1, h1 = struct.unpack('>hh', data[p:p + 4])
            cv.line(pen_h, pen_v, h1, v1, fg, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h1, v1
            p += 4
        elif op == 0x22:                                  # shortLine
            v0, h0 = struct.unpack('>hh', data[p:p + 4])
            dh, dv = struct.unpack('>bb', data[p + 4:p + 6])
            cv.line(h0, v0, h0 + dh, v0 + dv, fg, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h0 + dh, v0 + dv
            p += 6
        elif op == 0x23:                                  # shortLineFrom
            dh, dv = struct.unpack('>bb', data[p:p + 2])
            cv.line(pen_h, pen_v, pen_h + dh, pen_v + dv, fg, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = pen_h + dh, pen_v + dv
            p += 2
        elif 0x28 <= op <= 0x2B:                          # text
            if op == 0x28:
                tx_v, tx_h = struct.unpack('>hh', data[p:p + 4])
                p += 4
            elif op == 0x29:
                tx_h += struct.unpack('>B', data[p:p + 1])[0]
                p += 1
            elif op == 0x2A:
                tx_v += struct.unpack('>B', data[p:p + 1])[0]
                p += 1
            else:
                dh, dv = data[p], data[p + 1]
                tx_h += dh
                tx_v += dv
                p += 2
            n = data[p]
            text = data[p + 1:p + 1 + n]
            p += 1 + n
            _text(cv, fonts, fam, size, tx_h, tx_v, text, fg)
            ops.append(('text', fam, size, tx_h, tx_v, black(fg), text))
        elif 0x30 <= op <= 0x3C or 0x50 <= op <= 0x5C:    # rect / oval
            kind = 'rect' if op < 0x50 else 'oval'
            verb = op & 7
            if op & 8:
                r = last.get(kind)
                if r is None:
                    return None
            else:
                r = rect(p)
                p += 8
                last[kind] = r
            if verb > 4:
                return None
            cv.shape(kind, verb, *r, fg=fg, pen=pen)
            ops.append(('shape', kind, verb, *r, black(fg)) if verb in (1, 2, 4) else ('bitmap',))
        elif op == 0x8200:                                # CompressedQuickTime ('smc ')
            q = _quicktime(data, p, cv)
            ops.append(('bitmap',))
            if q is None:
                return None
            # what follows is for Macs without QuickTime ("QuickTime and a ... decompressor
            # are needed to see this picture"): QuickTime draws only the image
            break
        elif op in (0x90, 0x98, 0x91, 0x99, 0x9A, 0x9B):  # bits: rect / packed / with region / direct
            q = _bits(data, p, cv, op)
            ops.append(('bitmap',))
            if q is None:
                return None
            p = q
        else:
            return None
    return w, h, cv.rows


def decode_cicn(data):
    """A colour icon ('cicn') -> (width, height, rows of (r, g, b) or None where its mask is
    clear), or None. Layout: the icon's PixMap (50 bytes), mask and 1-bit BitMaps (14 each),
    a handle (4), then the mask's bits, the BitMap's, the colour table and the pixels."""
    try:
        prb = struct.unpack('>H', data[4:6])[0] & 0x3FFF
        t, l, b, r = struct.unpack('>hhhh', data[6:14])
        pixel_size = struct.unpack('>H', data[32:34])[0]
        mrb = struct.unpack('>H', data[54:56])[0]
        brb = struct.unpack('>H', data[68:70])[0]
        w, h = r - l, b - t
        if w <= 0 or h <= 0 or pixel_size not in (1, 2, 4, 8):
            return None
        p = 82
        mask = data[p:p + mrb * h]
        p += mrb * h + brb * h
        flags, n = struct.unpack('>HH', data[p + 4:p + 8])
        p += 8
        clut = {}
        for i in range(n + 1):
            val, cr, cg, cb = struct.unpack('>HHHH', data[p:p + 8])
            clut[i if flags & 0x8000 else val] = _rgb16(cr, cg, cb)
            p += 8
        pix = data[p:p + prb * h]
        rows = []
        per = 8 // pixel_size
        for y in range(h):
            row = []
            for x in range(w):
                if not (mask[y * mrb + (x >> 3)] >> (7 - (x & 7))) & 1:
                    row.append(None)
                    continue
                byte = pix[y * prb + x // per]
                v = (byte >> (8 - pixel_size * (x % per + 1))) & ((1 << pixel_size) - 1)
                row.append(clut.get(v, BLACK))
            rows.append(row)
        return w, h, rows
    except (struct.error, IndexError):
        return None


def decode_crsr(data):
    """A colour cursor ('crsr') -> (rows of (r, g, b) or None where its mask is clear, hotspot
    x, y), or None. Layout: type, offsets of the PixMap and of the pixels, the expanded data's
    fields (10 bytes), the 1-bit picture and mask (32 each), the hotspot (v, h); the PixMap's
    table field is the colour table's offset."""
    try:
        map_at, data_at = struct.unpack('>II', data[2:10])
        mask = data[52:84]
        hv, hh = struct.unpack('>hh', data[84:88])
        pm = data[map_at:map_at + 50]
        prb = struct.unpack('>H', pm[4:6])[0] & 0x3FFF
        t, l, b, r = struct.unpack('>hhhh', pm[6:14])
        pixel_size = struct.unpack('>H', pm[32:34])[0]
        ct_at = struct.unpack('>I', pm[42:46])[0]
        w, h = r - l, b - t
        if w != 16 or h != 16 or pixel_size not in (1, 2, 4, 8):
            return None
        flags, n = struct.unpack('>HH', data[ct_at + 4:ct_at + 8])
        clut = {}
        q = ct_at + 8
        for i in range(n + 1):
            val, cr, cg, cb = struct.unpack('>HHHH', data[q:q + 8])
            clut[i if flags & 0x8000 else val] = _rgb16(cr, cg, cb)
            q += 8
        pix = data[data_at:data_at + prb * h]
        per = 8 // pixel_size
        rows = []
        for y in range(h):
            row = []
            for x in range(w):
                if not (mask[y * 2 + (x >> 3)] >> (7 - (x & 7))) & 1:
                    row.append(None)
                    continue
                byte = pix[y * prb + x // per]
                v = (byte >> (8 - pixel_size * (x % per + 1))) & ((1 << pixel_size) - 1)
                row.append(clut.get(v, BLACK))
            rows.append(row)
        return rows, hh, hv
    except (struct.error, IndexError):
        return None


def _mac_palette():
    """The Mac's standard 256-colour table (clut 8): the 6x6x6 cube from white down, ramps of
    red, green, blue and grey without the cube's steps, then black."""
    steps = [0xFF, 0xCC, 0x99, 0x66, 0x33, 0x00]
    pal = [(r, g, b) for r in steps for g in steps for b in steps][:215]
    ramp = [0xEE, 0xDD, 0xBB, 0xAA, 0x88, 0x77, 0x55, 0x44, 0x22, 0x11]
    pal += [(v, 0, 0) for v in ramp] + [(0, v, 0) for v in ramp] + [(0, 0, v) for v in ramp]
    pal += [(v, v, v) for v in ramp] + [BLACK]
    return pal


def _smc(data, w, h, pal):
    """QuickTime's Apple Graphics ('smc ') codec: 4x4 blocks of 8-bit pixels. Returns rows of
    palette indices (w x h)."""
    bw, bh = (w + 3) // 4, (h + 3) // 4
    blocks = [None] * (bw * bh)
    pairs = [[0, 0] for _ in range(256)]
    quads = [[0] * 4 for _ in range(256)]
    octets = [[0] * 8 for _ in range(256)]
    pi = qi = oi = 0
    p = 4                                                # flags byte + 24-bit chunk size
    b = 0
    total = len(blocks)
    white = [0] * 16

    def byte():
        nonlocal p
        v = data[p]
        p += 1
        return v

    while b < total and p < len(data):
        opcode = byte()
        n = (opcode & 0x0F) + 1
        kind = opcode & 0xF0
        if kind in (0x10, 0x30, 0x50, 0x70):
            n = byte() + 1
            kind -= 0x10
        if kind == 0x00:                                 # skip blocks (they keep what was there)
            for _ in range(n):
                if b < total:
                    blocks[b] = blocks[b] or white
                    b += 1
        elif kind == 0x20:                               # repeat the previous block
            src = blocks[b - 1] if b > 0 else white
            for _ in range(n):
                if b < total:
                    blocks[b] = src
                    b += 1
        elif kind == 0x40:                               # repeat the previous two blocks, n times
            a = blocks[b - 2] if b > 1 else white
            c = blocks[b - 1] if b > 0 else white
            for k in range(2 * n):
                if b < total:
                    blocks[b] = a if k % 2 == 0 else c
                    b += 1
        elif kind == 0x60:                               # one colour
            v = byte()
            blk = [v] * 16
            for _ in range(n):
                if b < total:
                    blocks[b] = blk
                    b += 1
        elif kind in (0x80, 0x90):                       # two colours, 1 bit a pixel
            if kind == 0x80:
                pair = [byte(), byte()]
                pairs[pi] = pair
                pi = (pi + 1) % 256
            else:
                pair = pairs[byte()]
            for _ in range(n):
                flags = (byte() << 8) | byte()
                blk = [pair[(flags >> (15 - k)) & 1] for k in range(16)]
                if b < total:
                    blocks[b] = blk
                    b += 1
        elif kind in (0xA0, 0xB0):                       # four colours, 2 bits a pixel
            if kind == 0xA0:
                quad = [byte() for _ in range(4)]
                quads[qi] = quad
                qi = (qi + 1) % 256
            else:
                quad = quads[byte()]
            for _ in range(n):
                flags = (byte() << 24) | (byte() << 16) | (byte() << 8) | byte()
                blk = [quad[(flags >> (30 - 2 * k)) & 3] for k in range(16)]
                if b < total:
                    blocks[b] = blk
                    b += 1
        elif kind in (0xC0, 0xD0):                       # eight colours, 3 bits a pixel
            if kind == 0xC0:
                octet = [byte() for _ in range(8)]
                octets[oi] = octet
                oi = (oi + 1) % 256
            else:
                octet = octets[byte()]
            for _ in range(n):
                v1 = (byte() << 8) | byte()
                v2 = (byte() << 8) | byte()
                v3 = (byte() << 8) | byte()
                fa = ((v1 & 0xFFF0) << 8) | (v2 >> 4)
                fb = ((v3 & 0xFFF0) << 8) | ((v1 & 0x0F) << 8) | ((v2 & 0x0F) << 4) | (v3 & 0x0F)
                blk = []
                for row in range(4):
                    flags = fa if row < 2 else fb
                    base = 21 - 12 * (row % 2)
                    for x in range(4):
                        blk.append(octet[(flags >> (base - 3 * x)) & 7])
                if b < total:
                    blocks[b] = blk
                    b += 1
        elif kind == 0xE0:                               # sixteen colours, one byte a pixel
            for _ in range(n):
                blk = [byte() for _ in range(16)]
                if b < total:
                    blocks[b] = blk
                    b += 1
        else:
            break
    rows = [[0] * w for _ in range(h)]
    for i, blk in enumerate(blocks):
        if blk is None:
            continue
        bx, by = (i % bw) * 4, (i // bw) * 4
        for k in range(16):
            x, y = bx + k % 4, by + k // 4
            if x < w and y < h:
                rows[y][x] = blk[k]
    return rows


def _quicktime(data, p, cv):
    """A CompressedQuickTime opcode (0x8200): an 'smc ' image drawn at its source rectangle.
    Returns the position after it, or None for another codec (or a black and white canvas)."""
    size = struct.unpack('>I', data[p:p + 4])[0]
    end = p + 4 + size
    if not cv.color:
        return None
    q = p + 4 + 2 + 36                                   # version, matrix
    matte = struct.unpack('>I', data[q:q + 4])[0]
    q += 4 + 8 + 2                                       # matte size, matte rect, mode
    st, sl, sb, sr = struct.unpack('>hhhh', data[q:q + 8])
    q += 8 + 4                                           # src rect, accuracy
    mask = struct.unpack('>I', data[q:q + 4])[0]
    q += 4 + matte + mask
    idsize = struct.unpack('>I', data[q:q + 4])[0]
    ctype = data[q + 4:q + 8]
    if ctype != b'smc ':
        return None
    w, h = struct.unpack('>HH', data[q + 32:q + 36])
    dsize = struct.unpack('>I', data[q + 44:q + 48])[0]
    clut_id = struct.unpack('>h', data[q + 84:q + 86])[0]
    pal = _mac_palette()
    if clut_id == 0 and idsize > 86:                     # its own colour table follows
        c = q + 86
        flags, n = struct.unpack('>HH', data[c + 4:c + 8])
        pal = list(pal)
        for i in range(n + 1):
            val, r, g, b = struct.unpack('>HHHH', data[c + 8 + 8 * i:c + 16 + 8 * i])
            k = i if flags & 0x8000 else val
            if 0 <= k < 256:
                pal[k] = _rgb16(r, g, b)
    rows = _smc(data[q + idsize:q + idsize + dsize], w, h, pal)
    for y in range(h):
        cy = st + y - cv.top
        if not 0 <= cy < cv.h:
            continue
        for x in range(w):
            cx = sl + x - cv.left
            if 0 <= cx < cv.w:
                cv.put(cx, cy, pal[rows[y][x]])
    return end


def _bits(data, p, cv, op):
    """A BitsRect / PackBitsRect / DirectBitsRect (or its region form) drawn into the canvas;
    returns the position after it, or None for what this can't draw (a deep PixMap on a black
    and white canvas)."""
    direct = op in (0x9A, 0x9B)
    packed = op in (0x98, 0x99) or direct
    if direct:
        p += 4                                           # baseAddr
    rb = struct.unpack('>H', data[p:p + 2])[0]
    row_bytes = rb & 0x3FFF
    bt, bl, bb, br = struct.unpack('>hhhh', data[p + 2:p + 10])
    p += 10
    pixel_size, pack_type, cmp_count = 1, 0, 1
    clut = None                                          # pixel value -> (r, g, b)
    if rb & 0x8000 or direct:
        pack_type = struct.unpack('>H', data[p + 2:p + 4])[0]
        pixel_size = struct.unpack('>H', data[p + 18:p + 20])[0]
        cmp_count = struct.unpack('>H', data[p + 20:p + 22])[0]
        p += 36
        if pixel_size > 1 and not cv.color:
            return None
        if not direct:
            ct_flags, ct_size = struct.unpack('>HH', data[p + 4:p + 8])
            p += 8
            clut = {}
            for i in range(ct_size + 1):
                val, r, g, b = struct.unpack('>HHHH', data[p:p + 8])
                # a device table's entries are in pixel order (their values unused)
                clut[i if ct_flags & 0x8000 else val] = _rgb16(r, g, b)
                p += 8
    st, sl, sb, sr = struct.unpack('>hhhh', data[p:p + 8])
    dt, dl, db, dr = struct.unpack('>hhhh', data[p + 8:p + 16])
    p += 18                                              # + transfer mode
    if op in (0x91, 0x99, 0x9B):                         # a mask region follows
        p += struct.unpack('>H', data[p:p + 2])[0]
    rows = []
    for _ in range(bb - bt):
        if not packed or row_bytes < 8 or pack_type in (1, 2):
            n = row_bytes if pack_type != 2 else (br - bl) * 3
            row = data[p:p + n]
            p += n
        else:
            n = data[p] if row_bytes <= 250 else struct.unpack('>H', data[p:p + 2])[0]
            p += 1 if row_bytes <= 250 else 2
            if pixel_size == 16 and pack_type == 3:
                row, _ = _unpack_words(data, p, row_bytes)
            elif pixel_size == 32 and pack_type == 4:
                row, _ = _unpack_bits(data, p, (br - bl) * cmp_count)
            else:
                row, _ = _unpack_bits(data, p, row_bytes)
            p += n
        rows.append(row)
    pw = br - bl

    def pixel(r, sx):
        """(r, g, b) of pixel sx in row r."""
        if pixel_size <= 8:
            per = 8 // pixel_size
            byte = sx // per
            if byte >= len(r):
                return WHITE
            shift = 8 - pixel_size * (sx % per + 1)
            v = (r[byte] >> shift) & ((1 << pixel_size) - 1)
            if clut is None:
                return BLACK if v else WHITE
            return clut.get(v, BLACK if v else WHITE)
        if pixel_size == 16:
            if 2 * sx + 1 >= len(r):
                return WHITE
            v = (r[2 * sx] << 8) | r[2 * sx + 1]
            return (((v >> 10) & 31) * 255 // 31, ((v >> 5) & 31) * 255 // 31, (v & 31) * 255 // 31)
        # 32 bits
        if pack_type == 4:
            off = pw if cmp_count == 4 else 0            # planar: (alpha,) red, green, blue
            if off + 2 * pw + sx >= len(r):
                return WHITE
            return (r[off + sx], r[off + pw + sx], r[off + 2 * pw + sx])
        if pack_type == 2:
            return tuple(r[3 * sx:3 * sx + 3]) if 3 * sx + 2 < len(r) else WHITE
        return tuple(r[4 * sx + 1:4 * sx + 4]) if 4 * sx + 3 < len(r) else WHITE

    sw, sh = sr - sl, sb - st
    dw, dh = dr - dl, db - dt
    if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return p
    for y in range(dh):
        sy = st - bt + y * sh // dh
        if not 0 <= sy < len(rows):
            continue
        r = rows[sy]
        cy = dt + y - cv.top
        if not 0 <= cy < cv.h:
            continue
        for x in range(dw):
            sx = sl - bl + x * sw // dw
            cx = dl + x - cv.left
            if 0 <= cx < cv.w and sx >= 0:
                cv.put(cx, cy, pixel(r, sx))
    return p
