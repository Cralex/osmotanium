"""Bitmap fonts for drawing field text as HyperCard did.

Sources, in order of preference:
- the game's own FONT/NFNT resources (COFont, COSign);
- Apple's fonts from a System file, font suitcase or disk image the player supplies (--fonts);
- stand-ins shipped with the converter (fonts_data/, see CREDITS.md there).

A FONT resource's id is family * 128 + size. An NFNT is found through its family's FOND
(font association table: size, style, resource id). Only plain-style strikes are used.
Glyphs are keyed by Unicode code point.
"""
import json
import os
import struct
from dataclasses import dataclass

# HyperCard's font numbers for the Mac's standard families (what the stacks' fields use)
FAMILY_IDS = {'chicago': 0, 'new york': 2, 'geneva': 3, 'monaco': 4, 'venice': 5, 'london': 6,
              'athens': 7, 'san francisco': 8, 'toronto': 9, 'cairo': 11, 'los angeles': 12,
              'times': 20, 'helvetica': 21, 'courier': 22, 'symbol': 23}
DATA = os.path.join(os.path.dirname(__file__), 'fonts_data')


@dataclass
class Glyph:
    width: int          # pixels in the strike
    offset: int         # image left = pen x + kern_max + offset
    advance: int        # pen moves by this
    rows: list          # rows of bools, height = font height


@dataclass
class Font:
    ascent: int
    descent: int
    leading: int
    kern_max: int
    first: int
    last: int
    glyphs: dict        # char code -> Glyph


def parse_font(data):
    """FONT/NFNT resource data -> Font, or None if it isn't a usable bitmap font."""
    if len(data) < 26:
        return None
    (ftype, first, last, _wid_max, kern_max, _ndescent, _frect_w, height, _owtloc, ascent,
     descent, leading, row_words) = struct.unpack('>HHHHhhHHHHHHH', data[:26])
    # 0x000C: more than 1 bit per pixel, 0x0080: colour table (0x0002 is just a width table)
    if last < first or height == 0 or row_words == 0 or ftype & 0x008C:
        return None
    stride = row_words * 2
    bits_at = 26
    loc_at = bits_at + stride * height
    n = last - first + 3
    ow_at = loc_at + 2 * n
    if len(data) < ow_at:
        return None
    loc = struct.unpack('>%dH' % n, data[loc_at:loc_at + 2 * n])
    # the offset/width table's last entry (the end marker) is missing in some of Apple's fonts
    # (System 7.0.1's Geneva 9): read what is there
    navail = min(n, (len(data) - ow_at) // 2)
    ow = struct.unpack('>%dH' % navail, data[ow_at:ow_at + 2 * navail]) + (0xFFFF,) * (n - navail)
    bits = data[bits_at:loc_at]
    glyphs = {}
    for i in range(last - first + 1):
        if ow[i] == 0xFFFF:
            continue
        x0, x1 = loc[i], loc[i + 1]
        rows = [[(bits[y * stride + (x >> 3)] >> (7 - (x & 7))) & 1 == 1 for x in range(x0, x1)]
                for y in range(height)]
        code = first + i
        if code >= 128:
            code = ord(bytes([code]).decode('mac_roman'))
        glyphs[code] = Glyph(x1 - x0, ow[i] >> 8, ow[i] & 0xFF, rows)
    return Font(ascent, descent, leading, kern_max, first, last, glyphs)


def fond_strikes(data):
    """FOND resource data -> [(size, NFNT/FONT id)] for the plain style."""
    if len(data) < 54:
        return []
    count = struct.unpack('>h', data[52:54])[0] + 1
    out = []
    for i in range(count):
        o = 54 + 6 * i
        if o + 6 > len(data):
            break
        size, style, rid = struct.unpack('>hhh', data[o:o + 6])
        if style == 0 and size > 0:
            out.append((size, rid))
    return out


def fonts_in(res, standard_names=False):
    """All plain bitmap strikes in a parsed resource map: {(family, size): Font}.
    standard_names: number families by name (Chicago 0, Geneva 3...) as HyperCard does, for
    Apple's fonts whose resource ids may differ between System versions."""
    def family(fid, name):
        if standard_names and name and name.lower() in FAMILY_IDS:
            return FAMILY_IDS[name.lower()]
        return fid
    names = {}
    for rid, r in res.get('FONT', {}).items():
        if rid & 127 == 0 and r.name:
            names[rid >> 7] = r.name
    for fid, r in res.get('FOND', {}).items():
        if r.name:
            names[fid] = r.name
    found = {}
    for rid, r in res.get('FONT', {}).items():
        fam, size = rid >> 7, rid & 127
        if size == 0:
            continue
        f = parse_font(r.data)
        if f is not None:
            found[(family(fam, names.get(fam)), size)] = f
    for fam0, r in res.get('FOND', {}).items():
        fam = family(fam0, r.name)
        for size, rid in fond_strikes(r.data):
            src = res.get('NFNT', {}).get(rid) or res.get('FONT', {}).get(rid)
            if src is not None and (fam, size) not in found:
                f = parse_font(src.data)
                if f is not None:
                    found[(fam, size)] = f
    return found


def _rows_font(glyph_rows, ascent, descent, spacing=1, advances=None, left=0):
    """Font from {code point: (rows, top)} where rows are lists of bools of equal length and
    top is the row index in a line of height ascent + descent."""
    h = ascent + descent
    glyphs = {}
    for code, (rows, top) in glyph_rows.items():
        width = max((len(r) for r in rows), default=0)
        full = [[False] * width for _ in range(h)]
        for i, r in enumerate(rows):
            if 0 <= top + i < h:
                full[top + i][:len(r)] = r
        adv = (advances or {}).get(code, width + spacing + left)
        glyphs[code] = Glyph(width, left, adv, full)
    return Font(ascent, descent, 0, 0, min(glyphs), max(glyphs), glyphs)


def text_font(path):
    """A font drawn as text (fonts_data/*.txt): '= <char> <top> [advance]' then '#' rows."""
    ascent = height = None
    mono = None
    left, right = 0, 1
    glyphs, advances = {}, {}
    cur = None
    for line in open(path, encoding='utf-8'):
        line = line.rstrip('\n')
        if line.startswith('#') and cur is None or not line.strip():
            cur = None if not line.strip() else cur
            continue
        if line.startswith('= '):
            parts = line.split()
            ch = parts[1]
            code = 32 if ch == 'sp' else int(ch[2:], 16) if ch.startswith('U+') else ord(ch)
            cur = []
            glyphs[code] = (cur, int(parts[2]))
            if len(parts) > 3:
                advances[code] = int(parts[3])
        elif cur is not None:
            cur.append([c == '#' for c in line])
        else:
            key, val = line.split()
            if key == 'height':
                height = int(val)
            elif key == 'ascent':
                ascent = int(val)
            elif key == 'monospace':
                mono = int(val)
            elif key == 'left':
                left = int(val)
            elif key == 'right':
                right = int(val)
    if mono:
        advances = {c: mono for c in glyphs}
    return _rows_font(glyphs, ascent, height - ascent, spacing=right, advances=advances, left=left)


def bitfontmaker_font(path, space, left=0, right=1):
    """A BitFontMaker2 font (16 rows of bit masks per code point, least significant bit on
    the left, baseline below row 11). Columns are trimmed to the ink, then given left and right
    side bearings in pixels."""
    data = json.load(open(path))
    glyphs = {}
    top, bottom = 16, 0
    for k, masks in data.items():
        rows = [[(m >> x) & 1 == 1 for x in range(16)] for m in masks]
        used = [y for y, r in enumerate(rows) if any(r)]
        if not used:
            continue
        top, bottom = min(top, used[0]), max(bottom, used[-1])
        cols = [x for x in range(16) if any(r[x] for r in rows)]
        glyphs[int(k)] = [r[cols[0]:cols[-1] + 1] for r in rows]
    ascent, descent = 12 - top, max(0, bottom - 11)
    shaped = {c: (rows[top:bottom + 1], 0) for c, rows in glyphs.items()}
    shaped[32] = ([[False] * space], 0)
    f = _rows_font(shaped, ascent, descent, spacing=right, advances={32: space}, left=left)
    return f


def pixel_ttf_font(path, size, ascent, descent):
    """A pixel font made as a TrueType file (e.g. with FontStruct), at the size where one of its
    squares is one pixel. It is drawn 8 times larger and each square read at its centre: drawn at
    that size, squares end exactly on pixel edges, which FreeType versions round differently."""
    from PIL import Image, ImageDraw, ImageFont
    S = 8
    f = ImageFont.truetype(path, size * S)
    h = ascent + descent
    glyphs = {}
    codes = list(range(32, 127)) + [ord(bytes([c]).decode('cp1252', 'ignore') or ' ') for c in range(128, 256)]
    for code in sorted(set(codes)):
        ch = chr(code)
        im = Image.new('1', (3 * size * S, h * S), 0)
        d = ImageDraw.Draw(im)
        d.fontmode = '1'
        d.text((0, ascent * S), ch, font=f, fill=1, anchor='ls')
        px = im.load()
        rows = [[px[x * S + S // 2, y * S + S // 2] != 0 for x in range(3 * size)] for y in range(h)]
        width = max((x + 1 for r in rows for x, on in enumerate(r) if on), default=0)
        if ch != ' ' and not width:
            continue
        rows = [r[:width] for r in rows]
        glyphs[code] = Glyph(width, 0, round(f.getlength(ch) / S), rows)
    return Font(ascent, descent, 0, 0, min(glyphs), max(glyphs), glyphs)


def builtin_fonts():
    """Stand-ins for the Mac system fonts the game's fields use: {(family, size): Font}."""
    return {
        # Chicago leaves 1 pixel each side of a letter and a 4-pixel space
        (0, 12): bitfontmaker_font(os.path.join(DATA, 'chikarego2.json'), space=4, left=1, right=1),
        # Geneva 9 leaves 1 pixel right of a letter (Geneva 12: 1 each side, in its file)
        (3, 9): bitfontmaker_font(os.path.join(DATA, 'finderskeepers.json'), space=3, left=0, right=1),
        (3, 12): text_font(os.path.join(DATA, 'geneva12.txt')),
        (4, 9): pixel_ttf_font(os.path.join(DATA, 'monaco-9', 'monaco-9.ttf'), 16, 9, 2),
    }


# ---------------------------------------------------------------- Osaka (the Japanese edition)

OSAKA = 16384     # KanjiTalk's font number for Osaka, the Japanese system font


def find_osaka(paths):
    """A TrueType Osaka to draw Japanese text with: one given with --fonts (a .ttf, .ttc or
    .dfont), else macOS's own copy (a font asset macOS installs), else None."""
    import glob
    for p in paths:
        if os.path.splitext(p)[1].lower() in ('.ttf', '.ttc', '.otf', '.dfont'):
            return p
    found = sorted(glob.glob('/System/Library/AssetsV2/*/*/com_apple_MobileAsset_Font*/*.asset/AssetData/Osaka.ttf') +
                   glob.glob('/System/Library/Fonts/Supplemental/Osaka.ttf') +
                   glob.glob(os.path.expanduser('~/Library/Fonts/Osaka.ttf')) +
                   glob.glob('/Library/Fonts/Osaka.ttf'))
    return found[0] if found else None


def _strike_metrics(path):
    """{ppem: (ascent, descent)} of a TrueType font's bitmap strikes (EBLC, or Apple's bloc)."""
    with open(path, 'rb') as f:
        d = f.read()
    if d[:4] == b'ttcf':
        d_off = struct.unpack('>I', d[12:16])[0]
    else:
        d_off = 0
    n = struct.unpack('>H', d[d_off + 4:d_off + 6])[0]
    out = {}
    for i in range(n):
        tag, _c, o, _l = struct.unpack('>4sIII', d[d_off + 12 + 16 * i:d_off + 28 + 16 * i])
        if tag in (b'EBLC', b'bloc'):
            num = struct.unpack('>I', d[o + 4:o + 8])[0]
            for k in range(num):
                b = o + 8 + 48 * k
                asc, desc = struct.unpack('>bb', d[b + 16:b + 18])
                out.setdefault(d[b + 44], (asc, -desc))
    return out


def osaka_fonts(path, sizes, chars):
    """Osaka at each size: {size: (Font of its one-byte characters, keyed by Shift-JIS byte;
    {two-byte Shift-JIS code: Glyph} for the given characters)}. Drawn by FreeType, which uses
    the font's bitmap strikes where it has one (Apple's Osaka has KanjiTalk's 9, 10, 12, 14, 18
    and 24); its metrics are the strike's. A size without a strike uses the next smaller one."""
    from PIL import Image, ImageDraw, ImageFont
    metrics = _strike_metrics(path)
    out = {}
    for size in sizes:
        strikes = [s for s in metrics if s <= size]
        px = max(strikes) if strikes else size
        f = ImageFont.truetype(path, px)
        asc, desc = metrics.get(px) or f.getmetrics()
        h = asc + desc

        def glyph(ch):
            margin = px
            im = Image.new('1', (px * 4, h), 0)
            d = ImageDraw.Draw(im)
            d.fontmode = '1'
            d.text((margin, asc), ch, font=f, fill=1, anchor='ls')
            pix = im.load()
            xs = [x for x in range(im.width) for y in range(h) if pix[x, y]]
            adv = round(f.getlength(ch))
            if not xs:
                return Glyph(0, 0, adv, [[] for _ in range(h)])
            x0, x1 = min(xs), max(xs) + 1
            rows = [[bool(pix[x, y]) for x in range(x0, x1)] for y in range(h)]
            return Glyph(x1 - x0, x0 - margin, adv, rows)

        single = {}
        for b in list(range(0x20, 0x7F)) + list(range(0xA1, 0xE0)):
            ch = bytes([b]).decode('cp932')
            single[b] = glyph(ch)
        double = {}
        for ch in chars:
            try:
                code = ch.encode('cp932')
            except UnicodeEncodeError:
                continue
            if len(code) == 2:
                double[int.from_bytes(code, 'big')] = glyph(ch)
        out[size] = (Font(asc, desc, 0, 0, min(single), max(single), single), double)
    return out
