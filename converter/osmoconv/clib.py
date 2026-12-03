"""AGS CLIB asset archives (version 30): templates (.agt), audio.vox, speech.vox.

Layout per ScummVM engines/ags/shared/util/multi_file_lib.cpp (ReadV30/WriteV30).
All integers little-endian; offsets are absolute within the archive file.
"""
import struct

SIG = b'CLIB\x1a'
VERSION = 30


def _cstr(b, o):
    e = b.index(b'\0', o)
    return b[o:e].decode('latin-1'), e + 1


def read(data):
    """Return {asset name: bytes} for a single-part CLIB v30 archive."""
    if data[:5] != SIG:
        raise ValueError('not a CLIB archive')
    version, index = data[5], data[6]
    if version != VERSION or index != 0:
        raise ValueError(f'unsupported CLIB version {version} / part {index}')
    o = 7
    _flags, nparts = struct.unpack('<iI', data[o:o + 8])
    o += 8
    for _ in range(nparts):
        _, o = _cstr(data, o)
    count = struct.unpack('<I', data[o:o + 4])[0]
    o += 4
    out = {}
    for _ in range(count):
        name, o = _cstr(data, o)
        _uid = data[o]
        off, size = struct.unpack('<qq', data[o + 1:o + 17])
        o += 17
        out[name] = data[off:off + size]
    return out


def write(lib_name, assets):
    """Build a single-part CLIB v30 archive from an ordered {name: bytes} mapping."""
    names = list(assets)
    head = bytearray(SIG + bytes([VERSION, 0]))
    head += struct.pack('<iI', 0, 1) + lib_name.encode('latin-1') + b'\0'
    head += struct.pack('<I', len(names))
    toc_size = sum(len(n.encode('latin-1')) + 1 + 17 for n in names)
    off = len(head) + toc_size
    body = bytearray()
    for n in names:
        head += n.encode('latin-1') + b'\0' + struct.pack('<Bqq', 0, off + len(body), len(assets[n]))
        body += assets[n]
    return bytes(head + body)
