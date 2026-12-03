"""QuickDraw PICT (version 1) pictures made of 1-bit bitmaps, as Cyan's add-on commands draw them
(GetPicture / DrawPicture): the elevator's shaft walls and slider knob in CO.24."""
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


def decode(data):
    """PICT v1 -> (width, height, rows of bools: True = black), or None if it holds anything
    other than bitmaps (and the opcodes that don't draw)."""
    if len(data) < 12:
        return None
    top, left, bottom, right = struct.unpack('>hhhh', data[2:10])
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0 or data[10:12] != b'\x11\x01':
        return None
    canvas = [[False] * w for _ in range(h)]
    p = 12
    while p < len(data):
        op = data[p]
        p += 1
        if op == 0xFF:
            break
        if op == 0x00:
            continue
        if op == 0x01:                                    # clipRgn
            p += struct.unpack('>H', data[p:p + 2])[0]
        elif op == 0xA0:                                  # shortComment
            p += 2
        elif op == 0xA1:                                  # longComment
            p += 2
            p += 2 + struct.unpack('>H', data[p:p + 2])[0]
        elif op in (0x90, 0x98):                          # BitsRect / PackBitsRect
            row_bytes = struct.unpack('>H', data[p:p + 2])[0] & 0x3FFF
            bt, bl, bb, br = struct.unpack('>hhhh', data[p + 2:p + 10])
            st, sl, sb, sr = struct.unpack('>hhhh', data[p + 10:p + 18])
            dt, dl, db, dr = struct.unpack('>hhhh', data[p + 18:p + 26])
            p += 28                                       # + transfer mode
            rows = []
            for _ in range(bb - bt):
                if op == 0x90 or row_bytes < 8:
                    row = data[p:p + row_bytes]
                    p += row_bytes
                else:
                    n = data[p] if row_bytes <= 250 else struct.unpack('>H', data[p:p + 2])[0]
                    p += 1 if row_bytes <= 250 else 2
                    row, _ = _unpack_bits(data, p, row_bytes)
                    p += n
                rows.append(row)
            for y in range(sb - st):
                for x in range(sr - sl):
                    sy, sx = st - bt + y, sl - bl + x
                    cy, cx = dt - top + y, dl - left + x
                    if 0 <= sy < len(rows) and 0 <= cy < h and 0 <= cx < w:
                        r = rows[sy]
                        canvas[cy][cx] = bool((r[sx >> 3] >> (7 - (sx & 7))) & 1) if (sx >> 3) < len(r) else False
        else:
            return None
    return w, h, canvas
