"""Write (and read back, for validation) a minimal AGS 3.5.x room file (.crm, room version 33).

Format per AGS 3.5.1 Common/game/room_file.cpp (WriteRoomData / ReadRoomData).
The room is blank: one background, empty masks, no objects, the 50 standard hotspots.
"""
import struct
import sys

ROOM_VERSION = 33          # kRoomVersion_3508
MAX_ROOM_HOTSPOTS = 50
MAX_ROOM_REGIONS = 16
MAX_WALK_AREAS = 15


def _str(s):
    b = s.encode('latin-1')
    return struct.pack('<i', len(b)) + b


def _lzw_literal(raw):
    """AGS 'LZW' is LZSS: a flag byte per 8 items, bit=0 means literal. Emit all literals."""
    out = bytearray()
    for i in range(0, len(raw), 8):
        out.append(0)
        out += raw[i:i + 8]
    return bytes(out)


def _save_lzw(width, height, bpp, pixels):
    raw = struct.pack('<ii', width * bpp, height) + pixels
    comp = _lzw_literal(raw)
    return bytes(1024) + struct.pack('<ii', len(raw), len(comp)) + comp


def _packbits_line(line):
    """AGS cpackbitl, as a sequence of literal runs (always valid)."""
    out = bytearray()
    for i in range(0, len(line), 127):
        chunk = line[i:i + 127]
        out.append(len(chunk) - 1)
        out += chunk
    return bytes(out)


def _save_mask(width, height):
    out = bytearray(struct.pack('<hh', width, height))
    zero = bytes(width)
    for _ in range(height):
        out += _packbits_line(zero)
    out += bytes(768)
    return bytes(out)


def _interactions(names):
    return struct.pack('<i', len(names)) + b''.join(_str(n) for n in names)


def main_block(width, height, bpp=4, background=None):
    b = bytearray()
    b += struct.pack('<i', bpp)
    b += struct.pack('<h', 0)                                   # walk-behinds
    b += struct.pack('<i', MAX_ROOM_HOTSPOTS)
    b += struct.pack('<hh', 0, 0) * MAX_ROOM_HOTSPOTS            # walk-to points
    names = ['No hotspot'] + [f'Hotspot {i}' for i in range(1, MAX_ROOM_HOTSPOTS)]
    b += b''.join(_str(n) for n in names)
    b += b''.join(_str(f'hHotspot{i}') for i in range(MAX_ROOM_HOTSPOTS))
    b += struct.pack('<i', 0)                                   # legacy poly-point areas
    b += struct.pack('<hhhh', 0, height, 0, width)              # edges top, bottom, left, right
    b += struct.pack('<h', 0)                                   # objects
    b += struct.pack('<i', 0)                                   # legacy interaction vars
    b += struct.pack('<i', MAX_ROOM_REGIONS)
    b += _interactions([])                                      # room events
    for _ in range(MAX_ROOM_HOTSPOTS):
        b += _interactions([])
    for _ in range(MAX_ROOM_REGIONS):
        b += _interactions([])
    b += struct.pack('<hh', width, height)
    b += struct.pack('<h', 1)                                   # mask resolution
    n = MAX_WALK_AREAS + 1
    b += struct.pack('<i', n)
    b += struct.pack(f'<{n}h', *[100] * n)                       # scaling far
    b += struct.pack(f'<{n}h', *[0] * n)                         # light
    b += struct.pack(f'<{n}h', *[100] * n)                       # scaling near
    b += struct.pack(f'<{n}h', *[0] * n)                         # top
    b += struct.pack(f'<{n}h', *[0] * n)                         # bottom
    b += bytes(11)                                              # legacy password
    b += bytes([0, 0, 1, 0, 0]) + bytes(5)                      # options: player char off
    b += struct.pack('<h', 0)                                   # messages
    b += struct.pack('<i', 0)                                   # game id (editor fills on save)
    b += struct.pack('<h', 0)                                   # legacy room animations
    b += struct.pack(f'<{n}h', *[0] * n)                         # walk area light
    b += struct.pack(f'<{MAX_ROOM_REGIONS}h', *[0] * MAX_ROOM_REGIONS)   # region light
    b += struct.pack(f'<{MAX_ROOM_REGIONS}i', *[0] * MAX_ROOM_REGIONS)   # region tint
    if background is None:
        background = bytes(width * height * bpp)
    b += _save_lzw(width, height, bpp, background)
    for _ in range(4):                                          # region, walkable, walk-behind, hotspot
        b += _save_mask(width, height)
    return bytes(b)


def properties_block(hotspots=MAX_ROOM_HOTSPOTS):
    empty = struct.pack('<ii', 2, 0)                            # kPropertyVersion_340, 0 entries
    return struct.pack('<i', 1) + empty * (1 + hotspots)


def build(width, height, bpp=4):
    out = bytearray(struct.pack('<h', ROOM_VERSION))
    for bid, data in ((1, main_block(width, height, bpp)), (8, properties_block())):
        out += bytes([bid]) + struct.pack('<q', len(data)) + data
    out.append(0xFF)
    return bytes(out)


def blocks(data):
    """Parse a room file into [(block id, payload)] (for validation)."""
    ver = struct.unpack('<h', data[:2])[0]
    o, out = 2, []
    while True:
        bid = data[o]
        o += 1
        if bid == 0xFF:
            break
        ln = struct.unpack('<q', data[o:o + 8])[0]
        o += 8
        out.append((bid, data[o:o + ln]))
        o += ln
    return ver, out


if __name__ == '__main__':
    w, h, path = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    with open(path, 'wb') as f:
        f.write(build(w, h))
