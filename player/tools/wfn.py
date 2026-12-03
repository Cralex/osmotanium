"""Write AGS WFN bitmap fonts.

Format (AGS Common/font/wfnfont.cpp): "WGT Font File  " (15 bytes), u16 offset-table
address, character data (u16 width, u16 height, rows of packed MSB-first bits, each row
(width+7)//8 bytes), then a u16 offset per character code. All little-endian.
"""
import struct
import sys

SIG = b'WGT Font File  '


def build(glyphs, count=128):
    """glyphs: {char code: (width, height, rows)} where rows is a list of row ints (MSB = left)."""
    data = bytearray()
    base = len(SIG) + 2
    offsets = []
    empty_off = None
    for code in range(count):
        g = glyphs.get(code)
        if g is None:
            if empty_off is None:
                empty_off = base + len(data)
                data += struct.pack('<hh', 0, 0)
            offsets.append(empty_off)
            continue
        w, h, rows = g
        offsets.append(base + len(data))
        stride = (w + 7) // 8
        data += struct.pack('<hh', w, h)
        for r in rows:
            data += (r << (stride * 8 - w)).to_bytes(stride, 'big')
    table = base + len(data)
    return SIG + struct.pack('<H', table) + bytes(data) + struct.pack(f'<{count}H', *offsets)


def nibble_font():
    """16 glyphs 'A'..'P', each 4x1 pixels: glyph 'A'+n draws the bit pattern of n (MSB left)."""
    return build({ord('A') + n: (4, 1, [n]) for n in range(16)})


if __name__ == '__main__':
    open(sys.argv[1], 'wb').write(nibble_font())
