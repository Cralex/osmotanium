"""Decoder for HyperCard's WOBA-compressed 1-bit BMAP blocks.

A BMAP block holds two independently compressed bitmaps: a mask and an
image. Each covers a bounding rectangle inside the card rectangle whose
horizontal edges are rounded out to 32-pixel boundaries.
"""
import struct
from dataclasses import dataclass


@dataclass
class Bitmap:
    width: int
    height: int
    rows: list   # list of bytearrays, one per card row (1 bit per pixel, MSB first, 1 = black)

    def to_image(self):
        from PIL import Image
        return Image.frombytes('1', (self.width, self.height),
                               bytes(b ^ 0xFF for r in self.rows for b in r))


def _rect(b, o):
    top, left, bottom, right = struct.unpack('>hhhh', b[o:o + 8])
    return left, top, right, bottom


def decode(blk):
    """Return (image, mask) Bitmaps covering the full card rectangle."""
    card = _rect(blk, 0x18)
    mask_rect = _rect(blk, 0x20)
    img_rect = _rect(blk, 0x28)
    mask_size, img_size = struct.unpack('>II', blk[0x38:0x40])
    mask_data = blk[0x40:0x40 + mask_size]
    img_data = blk[0x40 + mask_size:0x40 + mask_size + img_size]
    w, h = card[2] - card[0], card[3] - card[1]
    stride = (w + 7) // 8

    image = _blank(w, h)
    _decode_into(image, img_rect, img_data)

    if mask_rect[2] <= mask_rect[0] or mask_rect[3] <= mask_rect[1]:
        mask = Bitmap(w, h, [bytearray(r) for r in image.rows])   # mask = image
    elif mask_size == 0:
        mask = _blank(w, h)                                         # mask = filled rect
        _fill(mask, mask_rect)
    else:
        mask = _blank(w, h)
        _decode_into(mask, mask_rect, mask_data)
    assert all(len(r) == stride for r in image.rows)
    return image, mask


def _blank(w, h):
    return Bitmap(w, h, [bytearray((w + 7) // 8) for _ in range(h)])


def _fill(bm, rect):
    left, top, right, bottom = rect
    for y in range(max(top, 0), min(bottom, bm.height)):
        for x in range(left, right):
            bm.rows[y][x >> 3] |= 0x80 >> (x & 7)


def _decode_into(bm, rect, data):
    left, top, right, bottom = rect
    if right <= left or bottom <= top or not data:
        return
    left32 = left & ~31
    right32 = (right + 31) & ~31
    row_bytes = (right32 - left32) // 8
    height = bottom - top
    rows = _decode_rows(data, row_bytes, height)
    off = left32 // 8
    for y, row in enumerate(rows):
        cy = top + y
        if 0 <= cy < bm.height:
            dst = bm.rows[cy]
            n = min(row_bytes, len(dst) - off)
            dst[off:off + n] = row[:n]


def _decode_rows(data, row_bytes, height):
    rows = []
    patterns = bytearray([0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55])
    dx = dy = 0
    repeat = 1
    row = bytearray(row_bytes)
    x = 0          # byte position within the current row
    p = 0
    n = len(data)

    def finish_row(r, apply_delta):
        if apply_delta:
            if dx:
                _xor_shift(r, dx)
            if dy and len(rows) >= dy:
                prev = rows[-dy]
                for i in range(row_bytes):
                    r[i] ^= prev[i]
        rows.append(bytes(r))

    while p < n and len(rows) < height:
        op = data[p]
        p += 1
        if op < 0x80:
            ndata, nzero = op >> 4, op & 0x0F
            chunk = data[p:p + ndata]
            p += ndata
            for _ in range(repeat):
                for byte in bytes(nzero) + chunk:
                    row[x] = byte
                    x += 1
                    if x == row_bytes:
                        finish_row(row, True)
                        row = bytearray(row_bytes)
                        x = 0
            repeat = 1
        elif op <= 0x87:
            arg = None
            if op == 0x83:
                arg = data[p]
                p += 1
            for _ in range(repeat):
                y = len(rows)
                if op == 0x80:
                    # an uncompressed row is literal: no horizontal/vertical delta to undo
                    full = bytearray(data[p:p + row_bytes])
                    p += row_bytes
                    finish_row(full, False)
                    continue
                if op == 0x81:
                    full = bytearray(row_bytes)
                elif op == 0x82:
                    full = bytearray(b'\xff' * row_bytes)
                elif op == 0x83:
                    patterns[y & 7] = arg
                    full = bytearray([arg] * row_bytes)
                elif op == 0x84:
                    full = bytearray([patterns[y & 7]] * row_bytes)
                else:
                    back = op - 0x84
                    full = bytearray(rows[-back]) if len(rows) >= back else bytearray(row_bytes)
                rows.append(bytes(full))
            repeat = 1
        elif op <= 0x8F:
            dx, dy = {0x88: (16, 0), 0x89: (0, 0), 0x8A: (0, 1), 0x8B: (0, 2),
                      0x8C: (1, 0), 0x8D: (1, 1), 0x8E: (2, 2), 0x8F: (8, 0)}[op]
        elif 0xA0 <= op <= 0xBF:
            repeat = op & 0x1F
        elif 0xC0 <= op <= 0xDF:
            count = (op & 0x1F) * 8
            chunk = data[p:p + count]
            p += count
            for _ in range(repeat):
                for byte in chunk:
                    row[x] = byte
                    x += 1
                    if x == row_bytes:
                        finish_row(row, True)
                        row = bytearray(row_bytes)
                        x = 0
            repeat = 1
        elif op >= 0xE0:
            count = (op & 0x1F) * 16
            for _ in range(repeat):
                for _ in range(count):
                    row[x] = 0
                    x += 1
                    if x == row_bytes:
                        finish_row(row, True)
                        row = bytearray(row_bytes)
                        x = 0
            repeat = 1
        # 0x90-0x9F are unused
    while len(rows) < height:
        rows.append(bytes(row_bytes))
    return rows


def _xor_shift(r, dx):
    """Undo horizontal delta coding: each pixel is XORed with the pixel dx to its left."""
    if dx % 8 == 0:
        step = dx // 8
        for i in range(step, len(r)):
            r[i] ^= r[i - step]
        return
    nbits = len(r) * 8
    bits = int.from_bytes(r, 'big')
    # Prefix-XOR with stride dx, processing from the left (MSB side).
    shift = dx
    while shift < nbits:
        bits ^= bits >> shift
        shift *= 2
    r[:] = bits.to_bytes(len(r), 'big')
