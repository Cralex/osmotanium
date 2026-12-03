"""Read files (both forks) from a classic Mac HFS disk image."""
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


def read_volume(image_path):
    """Return a list of MacFile for every file on the HFS volume in image_path (a raw volume,
    a CD image with an Apple partition map, or a Disk Copy 4.2 image)."""
    with open(image_path, 'rb') as f:
        raw = f.read()
    raw = _disk_copy_42(raw) or raw
    vol = machfs.Volume()
    vol.read(raw)
    files = []
    for path, obj in _walk(vol, ()):
        files.append(MacFile(path, obj.type, obj.creator, bytes(obj.data), bytes(obj.rsrc)))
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
