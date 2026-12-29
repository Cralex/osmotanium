"""The Mac archives the games came in, unpacked in Python (so the web converter can too).

- StuffIt (classic, "SIT!"): Spelunx 2.01's colour version. Forks are stored (method 0) or
  compressed with method 13, LZ77 with Huffman codes: each fork starts with a byte whose top
  four bits pick one of five built-in code sets (stuffit_tables.py) or, when 0, code lengths
  written with a fixed meta code; bit 3 says the code after a match is the same as after a
  literal, bits 0-2 the distance code's size (10-17). Bits are read least significant first.
- Compact Pro: the Japanese Spelunx CD's installer holds one (without the archive's 8-byte
  header; disk.py finds it). Forks are run-length coded (0x81 escapes) and may be compressed
  first with LZH: blocks of three Huffman tables (literals, lengths, distances, as code-length
  nibbles) and codes for up to 0x1fff0 "units", read most significant bit first, with an 8K
  window that starts out as zeros.

Each file is checked against the archive's CRC. Names are Mac Roman, as on an HFS disk. The
files come in the order disk.read_folder would list them unpacked, so a conversion is the same
whichever way the archive was opened.
"""
import struct
import unicodedata
import zlib

from . import stuffit_tables as T

STUFFIT_FOLDER, STUFFIT_FOLDER_END = 32, 33


# ---------------------------------------------------------------- prefix codes

def _canonical(lengths):
    """(symbol, length, code) for a canonical code whose shortest codes are all zeros."""
    out = []
    code = 0
    for n in range(1, max(lengths, default=0) + 1):
        for s, ln in enumerate(lengths):
            if ln == n:
                out.append((s, n, code))
                code += 1
        code <<= 1
    return out


def _reverse(v, n):
    r = 0
    for _ in range(n):
        r = (r << 1) | (v & 1)
        v >>= 1
    return r


class _Code:
    """A lookup table over the next `bits` bits: entry = symbol | length << 16."""

    def __init__(self, codes, lsb_first):
        if not codes:
            raise ValueError('an empty code')
        self.bits = max(n for _, n, _ in codes)
        if self.bits > 24:
            raise ValueError('a code longer than 24 bits')
        size = 1 << self.bits
        table = [0] * size
        for s, n, c in codes:
            entry = s | n << 16
            if lsb_first:           # the code's first bit is the stream's lowest
                for i in range(c, size, 1 << n):
                    table[i] = entry
            else:                   # the code's first bit is the highest of the next `bits`
                lo = c << (self.bits - n)
                table[lo:lo + (1 << (self.bits - n))] = [entry] * (1 << (self.bits - n))
        self.table = table


def _lsb_code(lengths):
    return _Code([(s, n, _reverse(c, n)) for s, n, c in _canonical(lengths)], True)


# ---------------------------------------------------------------- StuffIt

def _crc16(d):
    """StuffIt's CRC-16 (polynomial 0xA001, reflected, starting at 0)."""
    table = _CRC16
    c = 0
    for x in d:
        c = (c >> 8) ^ table[(c ^ x) & 0xFF]
    return c


def _crc16_table():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
        t.append(c)
    return t


_CRC16 = _crc16_table()


def _sit13(src, size):
    """Method 13: LZ77 with Huffman codes (module docstring)."""
    d = bytes(src) + bytes(8)
    pos = 0
    acc = 0
    nb = 0

    def need(k):
        nonlocal acc, nb, pos
        while nb < k:
            acc |= d[pos] << nb
            pos += 1
            nb += 8

    def bits(k):
        nonlocal acc, nb
        need(k)
        v = acc & ((1 << k) - 1)
        acc >>= k
        nb -= k
        return v

    def sym(code):
        nonlocal acc, nb
        need(code.bits)
        e = code.table[acc & ((1 << code.bits) - 1)]
        n = e >> 16
        if n == 0:
            raise ValueError('a code that isn\'t in the table')
        acc >>= n
        nb -= n
        return e & 0xFFFF

    def lengths(n, meta):
        out = [0] * n
        ln = 0
        i = 0
        while i < n:
            v = sym(meta)
            if v == 31:
                ln = -1
            elif v == 32:
                ln += 1
            elif v == 33:
                ln -= 1
            elif v == 34:
                if bits(1):
                    out[i] = ln
                    i += 1
            elif v == 35:
                for _ in range(bits(3) + 2):
                    out[i] = ln
                    i += 1
            elif v == 36:
                for _ in range(bits(6) + 10):
                    out[i] = ln
                    i += 1
            else:
                ln = v + 1
            if i < n:
                out[i] = ln
            i += 1
        return out

    head = bits(8)
    kind = head >> 4
    if kind == 0:
        meta = _Code(list(zip(range(37), T.META_LENGTHS, T.META_CODES)), True)
        first = _lsb_code(lengths(321, meta))
        second = first if head & 8 else _lsb_code(lengths(321, meta))
        offset = _lsb_code(lengths((head & 7) + 10, meta))
    elif kind <= 5:
        first = _lsb_code(T.FIRST[kind - 1])
        second = _lsb_code(T.SECOND[kind - 1])
        offset = _lsb_code(T.OFFSET[kind - 1])
    else:
        raise ValueError(f'StuffIt method 13 with an unknown code set ({kind})')

    out = bytearray()
    code = first
    while len(out) < size:
        v = sym(code)
        if v < 256:
            out.append(v)
            code = first
            continue
        code = second
        if v < 0x13E:
            n = v - 0x100 + 3
        elif v == 0x13E:
            n = bits(10) + 65
        elif v == 0x13F:
            n = bits(15) + 65
        else:
            break                   # the end
        b = sym(offset)
        dist = 1 if b == 0 else 2 if b == 1 else (1 << (b - 1)) + bits(b - 1) + 1
        if dist > len(out):
            raise ValueError('a match before the start')
        if dist >= n:
            start = len(out) - dist
            out += out[start:start + n]
        else:
            for _ in range(n):
                out.append(out[-dist])
    return bytes(out[:size])


def _sit_fork(method, data, size, name):
    if method & 0x10:
        raise ValueError(f'{name} is encrypted in the StuffIt archive')
    method &= 0x0F
    if method == 0:
        return bytes(data[:size])
    if method == 13:
        return _sit13(data, size)
    raise ValueError(f'{name} uses a StuffIt method this converter doesn\'t unpack ({method}): '
                     f'unpack the archive first (The Unarchiver, unar or StuffIt Expander)')


def read_stuffit(raw):
    """[(path, type, creator, data, rsrc)] for a classic StuffIt archive ("SIT!")."""
    if raw[:4] != b'SIT!' or raw[10:14] != b'rLau':
        raise ValueError('not a classic StuffIt archive')
    o = 22
    folder = []
    files = []
    while o + 112 <= len(raw):
        h = raw[o:o + 112]
        o += 112
        rm, dm, nl = h[0], h[1], h[2]
        name = h[3:3 + min(nl, 63)].decode('mac_roman')
        if rm == STUFFIT_FOLDER or dm == STUFFIT_FOLDER:
            folder.append(name)
            continue
        if rm == STUFFIT_FOLDER_END or dm == STUFFIT_FOLDER_END:
            if folder:
                folder.pop()
            continue
        ftype, creator = h[66:70], h[70:74]
        rlen, dlen, rclen, dclen = struct.unpack('>IIII', h[84:100])
        rcrc, dcrc = struct.unpack('>HH', h[100:104])
        rsrc = _sit_fork(rm, raw[o:o + rclen], rlen, name)
        o += rclen
        data = _sit_fork(dm, raw[o:o + dclen], dlen, name)
        o += dclen
        if (rm & 0x0F) == 13 and _crc16(rsrc) != rcrc or (dm & 0x0F) == 13 and _crc16(data) != dcrc:
            raise ValueError(f'{name} doesn\'t unpack correctly from the StuffIt archive (CRC)')
        files.append((tuple(folder) + (name,), ftype, creator, data, rsrc))
    return _as_unpacked(files)


# ---------------------------------------------------------------- Compact Pro

def _cpt_tables_ok(d, p, end):
    """Whether three code tables (literals, lengths, distances) can be read at byte p."""
    try:
        for n in (256, 64, 128):
            k = d[p]
            p += 1
            if k == 0 or 2 * k > n:
                return False
            s = 0
            for x in d[p:p + k]:
                for ln in (x >> 4, x & 15):
                    if ln:
                        s += 1 << (16 - ln)
            p += k
            if s == 0 or s > 1 << 16:
                return False
        return p <= end
    except IndexError:
        return False


def _cpt_lzh(src):
    """Compact Pro's LZH layer (module docstring); the RLE layer comes after it."""
    end = len(src)
    d = bytes(src) + bytes(16)      # codes can look past the end
    pos = 0
    acc = 0
    nb = 0
    out = bytearray(8192)           # the window starts as zeros

    def table(n):
        nonlocal pos
        k = d[pos]
        pos += 1
        lens = [0] * n
        for i in range(k):
            x = d[pos + i]
            lens[2 * i] = x >> 4
            lens[2 * i + 1] = x & 15
        pos += k
        return _Code(_canonical(lens), False)

    while pos - nb // 8 < end:
        acc = 0
        nb = 0
        start = pos
        lit, lng, off = table(256), table(64), table(128)
        lb, nbits, ob = lit.bits, lng.bits, off.bits
        lt, nt, otab = lit.table, lng.table, off.table
        units = 0
        while units < 0x1FFF0 and pos * 8 - nb < end * 8:
            while nb < 24:
                acc = (acc << 8) | d[pos]
                pos += 1
                nb += 8
            nb -= 1
            if (acc >> nb) & 1:
                e = lt[(acc >> (nb - lb)) & ((1 << lb) - 1)]
                nb -= e >> 16
                out.append(e & 0xFFFF)
                units += 2
            else:
                e = nt[(acc >> (nb - nbits)) & ((1 << nbits) - 1)]
                nb -= e >> 16
                n = e & 0xFFFF
                while nb < 24:
                    acc = (acc << 8) | d[pos]
                    pos += 1
                    nb += 8
                e = otab[(acc >> (nb - ob)) & ((1 << ob) - 1)]
                nb -= e >> 16
                nb -= 6
                dist = (((e & 0xFFFF) << 6) | ((acc >> nb) & 63)) or 8192   # a circular 8K window
                if dist >= n:
                    s = len(out) - dist
                    out += out[s:s + n]
                else:
                    for _ in range(n):
                        out.append(out[-dist])
                units += 3
            acc &= (1 << nb) - 1
        # 2 or 3 zero bytes follow a block (by a rule not worked out): the next block starts
        # where three tables can be read
        p = pos - nb // 8
        if p >= end:
            break
        pos = p + (2 if _cpt_tables_ok(d, p + 2, end) else 3)
        nb = 0
        if start == pos:
            break
    return out[8192:]


def _cpt_rle(src):
    """Compact Pro's run-length layer: 0x81 0x82 n repeats the last byte n-1 more times
    (n = 0: the bytes 0x81 0x82); 0x81 then anything else is 0x81 and that byte."""
    out = bytearray()
    i, n = 0, len(src)
    save = 0
    while i < n:
        j = src.find(0x81, i)
        if j < 0:
            out += src[i:]
            break
        if j > i:
            out += src[i:j]
            save = src[j - 1]
        if j + 1 >= n:
            break
        c = src[j + 1]
        if c == 0x82:
            if j + 2 >= n:
                break
            k = src[j + 2]
            if k == 0:
                out += b'\x81\x82'
                save = 0x82
            else:
                out += bytes([save]) * (k - 1)
            i = j + 3
        elif c == 0x81:
            out.append(0x81)
            save = 0x81
            i = j + 1               # the second 0x81 escapes what follows it
        else:
            out.append(0x81)
            out.append(c)
            save = c
            i = j + 2
    return bytes(out)


def _cpt_fork(d, o, clen, size, lzh):
    raw = d[o:o + clen]
    if lzh:
        raw = _cpt_lzh(raw)
    return _cpt_rle(bytes(raw))[:size]


def read_compact_pro(d, directory=0):
    """[(path, ...)] for a Compact Pro archive whose directory starts at `directory` in d (the
    entry count after its CRC-32), with fork offsets from the start of d."""
    p = directory
    n = struct.unpack('>H', d[p + 4:p + 6])[0]
    p += 7 + d[p + 6]
    stack = []
    files = []
    for _ in range(n):
        ln = d[p]
        name = d[p + 1:p + 1 + (ln & 0x7F)].decode('mac_roman')
        p += 1 + (ln & 0x7F)
        # a folder's count is of every entry inside it, at any depth
        while stack and stack[-1][1] == 0:
            stack.pop()
        for f in stack:
            f[1] -= 1
        if ln & 0x80:
            stack.append([name, struct.unpack('>H', d[p:p + 2])[0]])
            p += 2
            continue
        e = d[p:p + 45]
        p += 45
        off = struct.unpack('>I', e[1:5])[0]
        ftype, creator = e[5:9], e[9:13]
        crc, flags, rlen, dlen, rclen, dclen = struct.unpack('>IHIIII', e[23:45])
        name_path = tuple(s[0] for s in stack) + (name,)
        if flags & 1:
            raise ValueError(f'{name} is encrypted in the Compact Pro archive')
        rsrc = _cpt_fork(d, off, rclen, rlen, flags & 2)
        data = _cpt_fork(d, off + rclen, dclen, dlen, flags & 4)
        if zlib.crc32(rsrc + data) ^ 0xFFFFFFFF != crc:
            raise ValueError(f'{name} doesn\'t unpack correctly from the Compact Pro archive (CRC)')
        files.append((name_path, ftype, creator, data, rsrc))
    return _as_unpacked(files)


# ---------------------------------------------------------------- as if unpacked

def _as_unpacked(files):
    """The files as disk.read_folder lists a folder they were unpacked into: Finder icons and
    dot files left out, names composed, each folder's files (sorted) before its folders."""
    tree = {}
    for path, ftype, creator, data, rsrc in files:
        path = tuple(unicodedata.normalize('NFC', s) for s in path)
        if path[-1] in ('Icon\r', 'Icon') or path[-1].startswith('.'):
            continue
        node = tree
        for s in path[:-1]:
            node = node.setdefault(s, {})
        node[path[-1]] = (path, ftype, creator, data, rsrc)
    out = []

    def key(name):              # in the order macOS lists them: decomposed
        return unicodedata.normalize('NFD', name)

    def walk(node):
        for k in sorted((k for k, v in node.items() if not isinstance(v, dict)), key=key):
            out.append(node[k])
        for k in sorted((k for k, v in node.items() if isinstance(v, dict)), key=key):
            walk(node[k])
    walk(tree)
    return out
