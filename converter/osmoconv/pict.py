"""QuickDraw PICT pictures (versions 1 and 2) drawn in black and white, as Cyan's add-on commands
draw them (GetPicture / DrawPicture): the elevator's shaft walls and slider knob in CO.24,
Spelunx's cave map (a 1-bit PixMap) and its zoomable solar system (ovals and Geneva labels).

Bitmaps, PixMaps of 1 bit per pixel, rectangles, ovals, lines and text are drawn; colours become
black or white as on a 1-bit screen. A picture holding anything else decodes to None."""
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


def _dark(r, g, b):
    """A colour on a 1-bit screen: black unless it is light."""
    return (r * 30 + g * 59 + b * 11) / 100 < 0x8000


# old-style QuickDraw colours (ForeColor): only white is white
_WHITE_COLOR = 30


class _Canvas:
    def __init__(self, top, left, w, h):
        self.top, self.left, self.w, self.h = top, left, w, h
        self.rows = [[False] * w for _ in range(h)]

    def set(self, x, y, v):
        cx, cy = x - self.left, y - self.top
        if 0 <= cx < self.w and 0 <= cy < self.h:
            self.rows[cy][cx] = v

    def get(self, x, y):
        cx, cy = x - self.left, y - self.top
        return 0 <= cx < self.w and 0 <= cy < self.h and self.rows[cy][cx]

    def shape(self, kind, verb, t, l, b, r, fg_black, pen=1):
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
                    self.set(x, y, fg_black)
                elif verb == 2:
                    self.set(x, y, False)
                else:
                    self.set(x, y, not self.get(x, y))

    def line(self, x0, y0, x1, y1, fg_black, pen=1):
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            for py in range(pen):
                for px in range(pen):
                    self.set(x0 + px, y0 + py, fg_black)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy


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


def _text(canvas, fonts, fam, size, h, v, text, fg_black):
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
                    canvas.set(int(gx) + xx, int(v - font.ascent * k) + yy, fg_black)
        x += g.advance * k


def decode(data, fonts=None, ops=None):
    """PICT -> (width, height, rows of bools: True = black), or None if it holds anything other
    than what this draws (and the opcodes that don't draw). fonts: {(family id, size): Font}
    for its text. ops, a list, gets the drawing as shapes and text, for a player that draws it
    at other sizes (Spelunx's telescope zooms in 16 times): 'frame', top, left, w, h first, then
    ('shape', 'rect' or 'oval', verb, t, l, b, r, black) and ('text', family, size, h, v, black,
    bytes); 'bitmap' marks anything else drawn."""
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
    cv = _Canvas(top, left, w, h)
    if ops is not None:
        ops.append(('frame', top, left, w, h))
    else:
        ops = []
    fg_black = True
    pen = 1
    fam, size = 0, 12
    tx_h, tx_v = 0, 0
    pen_h, pen_v = 0, 0
    last = {}

    def u16(q):
        return struct.unpack('>H', data[q:q + 2])[0]

    def rect(q):
        return struct.unpack('>hhhh', data[q:q + 8])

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
            fg_black = struct.unpack('>i', data[p:p + 4])[0] != _WHITE_COLOR
            p += 4
        elif op == 0x0F:                                  # bkColor
            p += 4
        elif op == 0x1A:                                  # RGBFgCol
            fg_black = _dark(*struct.unpack('>HHH', data[p:p + 6]))
            p += 6
        elif op in (0x1B, 0x1F, 0x1D):                    # RGBBkCol, OpColor, HiliteColor
            p += 6
        elif op == 0x20:                                  # line
            v0, h0, v1, h1 = rect(p)
            cv.line(h0, v0, h1, v1, fg_black, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h1, v1
            p += 8
        elif op == 0x21:                                  # lineFrom
            v1, h1 = struct.unpack('>hh', data[p:p + 4])
            cv.line(pen_h, pen_v, h1, v1, fg_black, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h1, v1
            p += 4
        elif op == 0x22:                                  # shortLine
            v0, h0 = struct.unpack('>hh', data[p:p + 4])
            dh, dv = struct.unpack('>bb', data[p + 4:p + 6])
            cv.line(h0, v0, h0 + dh, v0 + dv, fg_black, pen)
            ops.append(('bitmap',))
            pen_h, pen_v = h0 + dh, v0 + dv
            p += 6
        elif op == 0x23:                                  # shortLineFrom
            dh, dv = struct.unpack('>bb', data[p:p + 2])
            cv.line(pen_h, pen_v, pen_h + dh, pen_v + dv, fg_black, pen)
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
            _text(cv, fonts, fam, size, tx_h, tx_v, text, fg_black)
            ops.append(('text', fam, size, tx_h, tx_v, fg_black, text))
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
            cv.shape(kind, verb, *r, fg_black=fg_black, pen=pen)
            ops.append(('shape', kind, verb, *r, fg_black) if verb in (1, 2, 4) else ('bitmap',))
        elif op in (0x90, 0x98):                          # BitsRect / PackBitsRect
            q = _bits(data, p, cv, op == 0x98)
            ops.append(('bitmap',))
            if q is None:
                return None
            p = q
        else:
            return None
    return w, h, cv.rows


def _bits(data, p, cv, packed):
    """A BitsRect or PackBitsRect (a 1-bit BitMap or PixMap) drawn into the canvas; returns the
    position after it, or None for a deeper PixMap."""
    rb = struct.unpack('>H', data[p:p + 2])[0]
    row_bytes = rb & 0x3FFF
    bt, bl, bb, br = struct.unpack('>hhhh', data[p + 2:p + 10])
    p += 10
    black = None                                         # pixel value -> black, for a PixMap
    if rb & 0x8000:
        pixel_size = struct.unpack('>H', data[p + 18:p + 20])[0]
        if pixel_size != 1:
            return None
        p += 36
        ct_flags, ct_size = struct.unpack('>HH', data[p + 4:p + 8])
        p += 8
        black = {}
        for i in range(ct_size + 1):
            val, r, g, b = struct.unpack('>HHHH', data[p:p + 8])
            # a device table's entries are in pixel order (their values unused)
            black[(i if ct_flags & 0x8000 else val) & 1] = _dark(r, g, b)
            p += 8
    st, sl, sb, sr = struct.unpack('>hhhh', data[p:p + 8])
    dt, dl, db, dr = struct.unpack('>hhhh', data[p + 8:p + 16])
    p += 18                                              # + transfer mode
    rows = []
    for _ in range(bb - bt):
        if not packed or row_bytes < 8:
            row = data[p:p + row_bytes]
            p += row_bytes
        else:
            n = data[p] if row_bytes <= 250 else struct.unpack('>H', data[p:p + 2])[0]
            p += 1 if row_bytes <= 250 else 2
            row, _ = _unpack_bits(data, p, row_bytes)
            p += n
        rows.append(row)
    sw, sh = sr - sl, sb - st
    dw, dh = dr - dl, db - dt
    if sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return p
    for y in range(dh):
        sy = st - bt + y * sh // dh
        if not 0 <= sy < len(rows):
            continue
        r = rows[sy]
        for x in range(dw):
            sx = sl - bl + x * sw // dw
            bit = (sx >> 3) < len(r) and sx >= 0 and bool((r[sx >> 3] >> (7 - (sx & 7))) & 1)
            if black is not None:
                bit = black.get(int(bit), bit)
            cv.set(dl + x, dt + y, bit)
    return p
