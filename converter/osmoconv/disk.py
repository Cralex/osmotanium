"""Read files (both forks) from a classic Mac HFS disk image.

Takes a raw volume or one behind an Apple partition map (.iso, .toast, .img, .hfs, an
uncompressed .dmg), and unwraps a Disk Copy 4.2 image, a MacBinary file, a raw CD dump with
2352- or 2448-byte sectors (.bin, .mdf) and a compressed .dmg (zlib, bzip2 or lzma).
"""
import os
import plistlib
import unicodedata
import struct
import zlib
from dataclasses import dataclass

import machfs


@dataclass
class MacFile:
    path: tuple  # path components below the volume root
    type: bytes
    creator: bytes
    data: bytes
    rsrc: bytes

    @property
    def name(self):
        return self.path[-1]


def _disk_copy_42(raw):
    """The volume inside a Disk Copy 4.2 image (84-byte header), else None."""
    if len(raw) > 84 and raw[0] < 64 and raw[0x52:0x54] == b'\x01\x00':
        size = int.from_bytes(raw[0x40:0x44], 'big')
        if 0 < size <= len(raw) - 84:
            return raw[84:84 + size]
    return None


def _macbinary(raw):
    """The data fork of a MacBinary file (a disk image wrapped for downloading), else None."""
    if len(raw) > 128 and raw[0] == 0 and raw[74] == 0 and raw[82] == 0 and 1 <= raw[1] <= 63:
        size = int.from_bytes(raw[83:87], 'big')
        if size > 0x600 and 128 + size <= len(raw):
            return raw[128:128 + size]
    return None


SYNC = b'\x00' + b'\xff' * 10 + b'\x00'


def _raw_sectors(raw):
    """The 2048-byte user data of a raw CD dump (2352-byte sectors, or 2448 with subchannels),
    else None."""
    if raw[:12] != SYNC:
        return None
    for size in (2352, 2448):
        if raw[size:size + 12] == SYNC:
            break
    else:
        return None
    out = bytearray()
    for o in range(0, len(raw) - size + 1, size):
        mode = raw[o + 15]
        start = o + (24 if mode == 2 else 16)     # mode 2 form 1 has an 8-byte subheader
        out += raw[start:start + 2048]
    return bytes(out)


def _dmg(raw):
    """The disk inside a compressed .dmg (UDZO, UDBZ, ULMO; uncompressed parts too), else None."""
    if len(raw) < 512 or raw[-512:-508] != b'koly':
        return None
    k = raw[-512:]
    xml_off, xml_len = struct.unpack('>QQ', k[0xD8:0xE8])
    plist = plistlib.loads(raw[xml_off:xml_off + xml_len])
    parts = []
    for blk in plist['resource-fork']['blkx']:
        mish = blk['Data']
        first_sector, = struct.unpack('>Q', mish[8:16])
        data_start, = struct.unpack('>Q', mish[24:32])
        count, = struct.unpack('>I', mish[200:204])
        for i in range(count):
            kind, _, sec, nsec, off, length = struct.unpack('>IIQQQQ', mish[204 + 40 * i:244 + 40 * i])
            if kind == 0xFFFFFFFF:      # end of the table
                break
            at = (first_sector + sec) * 512
            src = raw[data_start + off:data_start + off + length]
            if kind == 1:
                chunk = src
            elif kind in (0, 2):        # zeroes, or a gap
                chunk = bytes(nsec * 512)
            elif kind == 0x80000005:
                chunk = zlib.decompress(src)
            elif kind == 0x80000006:
                import bz2
                chunk = bz2.decompress(src)
            elif kind == 0x80000008:
                import lzma
                chunk = lzma.decompress(src)
            elif kind == 0x7FFFFFFE:    # a comment
                continue
            else:
                raise ValueError(f'this .dmg uses a compression the converter can\'t read '
                                 f'(chunk type {kind:#x}): make a plain image of it with '
                                 f'"hdiutil convert <file> -format UDTO -o <name>" on a Mac')
            parts.append((at, chunk))
    size = max(at + len(c) for at, c in parts)
    out = bytearray(size)
    for at, c in parts:
        out[at:at + len(c)] = c
    return bytes(out)


def _check_format(raw):
    """Explain the inputs we can't read, rather than failing somewhere inside the HFS reader."""
    if raw[-512:-508] == b'koly':      # a .dmg (a bzip2 one starts like a .bz2 archive)
        return
    if raw[:4] in (b'SIT!', b'ST46', b'ST50', b'ST60', b'ST65') or raw[:7] == b'StuffIt':
        raise ValueError('this is a StuffIt archive, not a disk image: the converter needs the '
                         'game as an .iso, .toast or .img disk image')
    if raw[:2] == b'PK' or raw[:6] == b"7z\xbc\xaf'\x1c" or raw[:3] == b'BZh' or raw[:2] == b'\x1f\x8b':
        raise ValueError('this is a compressed archive: unpack it, then give the converter the '
                         '.iso, .toast or .img disk image inside')
    if raw[:5] in (b'FILE ', b'REM ', b'TRACK') or raw[:9] == b'CATALOG ':
        raise ValueError('this is a .cue sheet: choose the .bin file it names instead')
    mdb = raw[0x400:0x402]
    if mdb == b'BD' and len(raw) < int.from_bytes(raw[0x412:0x414], 'big') * \
            int.from_bytes(raw[0x414:0x418], 'big') // 2:
        raise ValueError('this looks like a compressed Disk Copy 6 image (most of its volume is '
                         'missing): use an uncompressed copy, such as an .iso, .toast or .img '
                         'made with Disk Copy 4.2 or as a plain disk image')


def _finder_info_mac(path):
    """A file's type and creator from its Finder info on macOS (com.apple.FinderInfo), or None."""
    import ctypes
    import ctypes.util
    try:
        libc = ctypes.CDLL(ctypes.util.find_library('c'))
        buf = ctypes.create_string_buffer(32)
        n = libc.getxattr(path.encode('utf-8'), b'com.apple.FinderInfo', buf, 32, 0, 0)
        if n >= 8:
            return buf.raw[0:4], buf.raw[4:8]
    except Exception:
        pass
    return None


def _apple_double(path):
    """(resource fork, type, creator) from an AppleDouble file ("._name"), else (b'', None, None)."""
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError:
        return b'', None, None
    if raw[:4] not in (b'\x00\x05\x16\x07', b'\x00\x05\x16\x00'):
        return b'', None, None
    n = int.from_bytes(raw[24:26], 'big')
    fork, ftype, creator = b'', None, None
    for i in range(n):
        eid, off, ln = struct.unpack('>III', raw[26 + 12 * i:38 + 12 * i])
        if eid == 2:
            fork = raw[off:off + ln]
        elif eid == 9 and ln >= 8:
            ftype, creator = raw[off:off + 4], raw[off + 4:off + 8]
    return fork, ftype, creator


def read_folder(root):
    """MacFiles for a folder of Mac files unpacked from an archive (Spelunx 2.01 came as a
    StuffIt archive): resource forks kept by macOS or as AppleDouble "._" files beside them."""
    import os
    files = []
    for dirpath, dirs, names in os.walk(root):
        dirs.sort()
        for n in sorted(names):
            if n.startswith('._') or n in ('.DS_Store', 'Icon\r', 'Icon') or n.startswith('.'):
                continue
            full = os.path.join(dirpath, n)
            with open(full, 'rb') as f:
                data = f.read()
            fork, ftype, creator = _apple_double(os.path.join(dirpath, '._' + n))
            if not fork:
                try:
                    with open(os.path.join(full, '..namedfork', 'rsrc'), 'rb') as f:
                        fork = f.read()
                except OSError:
                    pass
            if ftype is None:
                fi = _finder_info_mac(full)
                if fi:
                    ftype, creator = fi
            # (macOS keeps names decomposed: composed again, as the Mac's own names were)
            rel = [unicodedata.normalize('NFC', p) for p in os.path.relpath(full, root).split(os.sep)]
            files.append(MacFile(tuple(rel), ftype or b'????', creator or b'????', data, fork))
    return files


def _unstuff(sit_path, raw):
    """The MacFiles in a StuffIt archive: unpacked here (archives.py), or, for a StuffIt
    method it doesn't know, by unar (The Unarchiver's command line) if it's installed."""
    import shutil
    import subprocess
    import sys
    import tempfile
    from . import archives
    try:
        return [MacFile(*f) for f in archives.read_stuffit(raw)]
    except ValueError:
        unar = shutil.which('unar')
        if unar is None or sit_path is None:
            raise
    tmp = tempfile.mkdtemp(prefix='osmoconv-')
    try:
        forks = 'fork' if sys.platform == 'darwin' else 'visible'
        subprocess.run([unar, '-q', '-forks', forks, '-o', tmp, sit_path], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return read_folder(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cpt_directory_end(d):
    """Where a Compact Pro directory at the start of d ends (its files follow it), or None if d
    doesn't start with one: CRC-32 of the rest, entry count, comment, then the entries. Its
    files' fork offsets (in each entry's bytes 1-4) are returned too."""
    import zlib
    if len(d) < 8:
        return None
    n = struct.unpack('>H', d[4:6])[0]
    p = 7 + d[6]
    offsets = []
    try:
        i = 0
        while i < n:
            ln = d[p]
            p += 1 + (ln & 0x7F)
            if ln & 0x80:           # a folder: the entries inside it follow
                p += 2
            else:
                offsets.append(p + 1)
                p += 45
            i += 1
    except IndexError:
        return None
    if p > len(d) or zlib.crc32(d[4:p]) ^ 0xFFFFFFFF != struct.unpack('>I', d[:4])[0]:
        return None
    return p, offsets


def _smaller_installer(f, use_unar=False):
    """The files inside Bill Goodman's Smaller Installer (the Japanese Spelunx CD's
    "スペランクスインストーラ"), or None if f isn't one. Its data fork is a Compact Pro archive
    without the archive's 8-byte header, its directory first (archives.py unpacks it). With
    use_unar, unar does instead, given the header and the fork offsets moved past it (to
    check archives.py against). Names stay in Mac Roman as on an HFS disk."""
    import shutil
    import subprocess
    import sys
    import tempfile
    import zlib
    from . import archives
    if f.type != b'APPL' or b'Smaller Installer' not in f.rsrc:
        return None
    found = _cpt_directory_end(f.data)
    if found is None:
        return None
    if not use_unar:
        return [MacFile(*g) for g in archives.read_compact_pro(f.data)]
    end, offsets = found
    unar = shutil.which('unar')
    if unar is None:
        raise ValueError('unar (The Unarchiver\'s command line) isn\'t installed')
    d = bytearray(f.data)
    for o in offsets:
        d[o:o + 4] = struct.pack('>I', struct.unpack('>I', d[o:o + 4])[0] + 8)
    d[:4] = struct.pack('>I', zlib.crc32(bytes(d[4:end])) ^ 0xFFFFFFFF)
    tmp = tempfile.mkdtemp(prefix='osmoconv-')
    try:
        cpt = os.path.join(tmp, 'installer.cpt')
        with open(cpt, 'wb') as out:
            out.write(bytes([1, 1, 0, 0]) + struct.pack('>I', 8) + bytes(d))
        forks = 'fork' if sys.platform == 'darwin' else 'visible'
        subprocess.run([unar, '-q', '-e', 'macintosh', '-forks', forks, '-o', os.path.join(tmp, 'x'), cpt],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return read_folder(os.path.join(tmp, 'x'))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_volume(image_path):
    """Return a list of MacFile for every file on the HFS volume in image_path (a raw volume,
    a CD image with an Apple partition map, or a Disk Copy 4.2 image), in a folder of unpacked
    Mac files, or in a StuffIt archive (archives.py). A game that is still inside its installer
    on the disk (the Japanese Spelunx) is unpacked from it."""
    import os
    if os.path.isdir(image_path):
        return read_folder(image_path)
    with open(image_path, 'rb') as f:
        raw = f.read()
    if raw[:4] == b'SIT!' and raw[10:14] == b'rLau':
        return _unstuff(image_path, raw)
    _check_format(raw)
    raw = _macbinary(raw) or raw
    if raw[:4] == b'SIT!' and raw[10:14] == b'rLau':
        return _unstuff(None, raw)
    _check_format(raw)
    raw = _disk_copy_42(raw) or _raw_sectors(raw) or _dmg(raw) or raw
    if raw[0x400:0x402] != b'BD' and raw[0x200:0x202] != b'PM' and raw[:2] != b'ER':
        raise ValueError('this isn\'t a Mac (HFS) disk image the converter knows: use the '
                         'game\'s CD or floppy as an .iso, .toast, .img, .bin or .dmg')
    _check_format(raw)
    vol = machfs.Volume()
    vol.read(raw)
    files = []
    for path, obj in _walk(vol, ()):
        files.append(MacFile(path, obj.type, obj.creator, bytes(obj.data), bytes(obj.rsrc)))
    # (the Japanese CD also has demos of other games, one in the same kind of installer)
    for f in files:
        if f.type == b'APPL' and b'Smaller Installer' in f.rsrc and len(f.data) > 4:
            inside = _smaller_installer(f)
            if inside is not None and any(g.data[4:8] == b'STAK' for g in inside):
                return inside
    return files


def _walk(folder, prefix):
    for name, obj in folder.items():
        path = prefix + (name,)
        if isinstance(obj, machfs.Folder):
            yield from _walk(obj, path)
        else:
            yield path, obj


def resource_maps(path):
    """Parsed resource maps found at path, for picking fonts out of whatever the player has:
    a disk image (every file's resource fork), a file with a resource fork (macOS), a MacBinary
    file, a bare resource file, or a folder of these. Unreadable things are skipped."""
    import os
    from . import rsrc
    out = []

    def add(fork):
        if fork:
            try:
                out.append(rsrc.parse(fork))
            except Exception:
                pass

    if os.path.isdir(path):
        for root, _dirs, names in os.walk(path):
            for n in sorted(names):
                out.extend(resource_maps(os.path.join(root, n)))
        return out
    try:
        for f in read_volume(path):
            add(f.rsrc)
        return out
    except Exception:
        pass
    try:
        with open(os.path.join(path, '..namedfork', 'rsrc'), 'rb') as f:
            add(f.read())
        if out:
            return out
    except OSError:
        pass
    with open(path, 'rb') as f:
        raw = f.read()
    if len(raw) > 128 and raw[0] == 0 and 1 <= raw[1] <= 63 and raw[74] == 0 and raw[82] == 0:
        # MacBinary: 128-byte header, data fork, then the resource fork (each padded to 128)
        dlen = int.from_bytes(raw[83:87], 'big')
        rlen = int.from_bytes(raw[87:91], 'big')
        start = 128 + (dlen + 127) // 128 * 128
        add(raw[start:start + rlen])
        if out:
            return out
    add(raw)
    return out
