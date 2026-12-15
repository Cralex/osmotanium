"""Decode classic Mac OS 'snd ' resources to PCM / WAV."""
import struct
from dataclasses import dataclass


@dataclass
class Sound:
    rate: int          # Hz
    channels: int
    width: int         # bytes per sample (1 = unsigned 8-bit, 2 = signed 16-bit LE)
    pcm: bytes
    loop: tuple = None  # (start, end) in frames, or None
    base_note: int = 60  # MIDI note the sample sounds at when played at its own rate

    def wav_bytes(self):
        """A PCM WAV file, padded to an even length as RIFF requires. Written here rather than
        with the wave module, which pads only from Python 3.15: the same on every Python."""
        pcm = self.pcm
        pad = b'\0' if len(pcm) % 2 else b''
        block = self.channels * self.width
        fmt = struct.pack('<HHIIHH', 1, self.channels, self.rate, self.rate * block, block,
                          8 * self.width)
        body = (b'WAVE' + b'fmt ' + struct.pack('<I', len(fmt)) + fmt
                + b'data' + struct.pack('<I', len(pcm)) + pcm + pad)
        return b'RIFF' + struct.pack('<I', len(body)) + body


def _header_offset(snd):
    fmt = struct.unpack('>h', snd[:2])[0]
    if fmt == 1:
        nmods = struct.unpack('>h', snd[2:4])[0]
        o = 4 + 6 * nmods
    elif fmt == 2:
        o = 4
    else:
        raise ValueError(f'unknown snd format {fmt}')
    ncmds = struct.unpack('>h', snd[o:o + 2])[0]
    o += 2
    for i in range(ncmds):
        cmd, _p1, p2 = struct.unpack('>HhI', snd[o + 8 * i:o + 8 * i + 8])
        if cmd & 0x7FFF in (0x50, 0x51):  # soundCmd / bufferCmd
            return p2
    raise ValueError('no sound data command')


def decode(snd):
    """Decode a 'snd ' resource into a Sound."""
    h = _header_offset(snd)
    rate = struct.unpack('>I', snd[h + 8:h + 12])[0] / 65536.0
    loop_start, loop_end = struct.unpack('>II', snd[h + 12:h + 20])
    encode = snd[h + 20]
    base = snd[h + 21] or 60
    loop = (loop_start, loop_end) if loop_end > loop_start + 1 else None
    if encode == 0x00:   # standard: 8-bit unsigned mono
        length = struct.unpack('>I', snd[h + 4:h + 8])[0]
        return Sound(round(rate), 1, 1, snd[h + 22:h + 22 + length], loop, base)
    if encode == 0xFF:   # extended
        channels = struct.unpack('>I', snd[h + 4:h + 8])[0]
        frames = struct.unpack('>I', snd[h + 22:h + 26])[0]
        bits = struct.unpack('>H', snd[h + 48:h + 50])[0]
        nbytes = frames * channels * bits // 8
        data = snd[h + 64:h + 64 + nbytes]
        if bits == 16:   # big-endian signed -> little-endian
            data = b''.join(data[i + 1:i + 2] + data[i:i + 1] for i in range(0, len(data), 2))
            return Sound(round(rate), channels, 2, data, loop, base)
        return Sound(round(rate), channels, 1, data, loop, base)
    if encode == 0xFE:
        comp_id = struct.unpack('>h', snd[h + 56:h + 58])[0]
        raise NotImplementedError(f'compressed snd (compression id {comp_id})')
    raise ValueError(f'unknown sound header encoding {encode:#x}')


# MacroMind Sounds File (type MMSD): banks of 8-bit samples in 'CSND' resources.
# Bank layout: u32 magic(0x604E), u16 count, (count+1) u32 entry offsets.
# Entry: u32 sample count, u16 rate code, u16 flags, then unsigned 8-bit samples.
CSND_RATES = {1: 22255, 2: 11127, 3: 7418, 4: 5564}


def decode_csnd_bank(data):
    """Return [Sound or None] for each slot of a CSND bank (None = empty slot)."""
    if data[:4] != b'\0\0\x60\x4e':
        return []   # not a sample bank (the first CD release has small ones of another kind)
    count = struct.unpack('>H', data[4:6])[0]
    offs = struct.unpack(f'>{count}I', data[6:6 + 4 * count])
    sounds = []
    for o in offs:
        if o + 8 > len(data):
            sounds.append(None)
            continue
        n, rate_code, _flags = struct.unpack('>IHH', data[o:o + 8])
        if n == 0 or rate_code not in CSND_RATES:
            sounds.append(None)
            continue
        sounds.append(Sound(CSND_RATES[rate_code], 1, 1, data[o + 8:o + 8 + n]))
    return sounds


def csnd_names(str_data):
    """Names from the bank's STR resource: Pascal string, ';'-separated."""
    s = str_data[1:1 + str_data[0]].decode('mac_roman')
    return [n.strip() for n in s.split(';')]
