"""Classic Mac OS resource fork parser."""
import struct
from dataclasses import dataclass


@dataclass
class Resource:
    type: str
    id: int
    name: str
    attrs: int
    data: bytes


def parse(fork):
    """Return {type: {id: Resource}} for a resource fork (empty dict if none)."""
    out = {}
    if len(fork) < 16:
        return out
    data_off, map_off, _data_len, map_len = struct.unpack('>IIII', fork[:16])
    m = fork[map_off:map_off + map_len]
    type_list_off, name_list_off = struct.unpack('>HH', m[24:28])
    ntypes = struct.unpack('>h', m[type_list_off:type_list_off + 2])[0] + 1
    for i in range(ntypes):
        e = type_list_off + 2 + 8 * i
        rtype, count, ref_off = struct.unpack('>4sHH', m[e:e + 8])
        rtype = rtype.decode('mac_roman')
        table = out.setdefault(rtype, {})
        for j in range(count + 1):
            r = type_list_off + ref_off + 12 * j
            rid, name_off, attr_and_off = struct.unpack('>hhI', m[r:r + 8])
            attrs, off = attr_and_off >> 24, attr_and_off & 0xFFFFFF
            p = data_off + off
            length = struct.unpack('>I', fork[p:p + 4])[0]
            name = ''
            if name_off != -1:
                n = name_list_off + name_off
                name = m[n + 1:n + 1 + m[n]].decode('mac_roman')
            table[rid] = Resource(rtype, rid, name, attrs, fork[p + 4:p + 4 + length])
    return out
