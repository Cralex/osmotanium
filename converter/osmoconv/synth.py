"""MacroMind's sound synthesizer (VideoWorks II / Director 2 "sound menus" 1-9).

The first CD release's Sounds file keeps MacroMind's stock sounds (Hey Cabby, the machine gun,
the birds, the drum kit, the tunes...) as small scripts, not recordings. MacroMind Player 2.0
(its OVWD 103 overlay) runs them once per video frame (60.15 times a second), writing 370
samples straight into the Mac's sound buffer (22254.5 Hz, 8 bits): a 256-step waveform read at
the note's rate, ANDed with a volume mask. This module does the same, offline, and returns each
sound as samples. The waveform and the note table are read from the player on the disk.

A script is a list of commands (state per sound: step, glide, mask, mask change, transpose):

  0x00-0x7F n, d   note: octave in the high nibble, semitone (+ transpose) in the low one
                   (12 = rest), held for d frames
  0x80 xx yy zz    glide: the 24-bit value 0xXXYYZZ (signed) is added to the step every frame
  0x81 xx yy d     the step is 0xXXYY, for d frames
  0x82 _           transpose by 6 semitones
  0x90 _           no glide
  0x91 m           volume mask = m
  0x92 c           the mask grows by c (signed, wrapping) every frame
  0xA0 d           a fixed high note (the code meant to pick a random one), for d frames
  0xA1 d           the same, with the mask cleared
  0xC0 n           jump back 2n bytes (forever)
  0xFF (or other)  end

A bank whose first word is 0 is 68000 code that the player calls every frame instead. In the
first CD release that's bank 514 (explosions, rockslide, forest fire, jet engine): noise from a
32-bit shift register, made by run_noise() below; it's recognised by its code. Others (bank 575,
an empty routine) stay silent.
"""
import struct

RATE = 22255                # the Mac's sound buffer: 22254.5 Hz
SAMPLES_PER_FRAME = 370
FRAMES_PER_SECOND = 60.15
MAX_FRAMES = 600            # a looping sound is rendered for 10 seconds; the player cuts it


def find_tables(ovwd103):
    """(note steps for octave 7 [24 longs], waveform [256 bytes]) from MacroMind Player 2.0's
    OVWD 103, found by the instructions that load them (lsr.w #4,d1 + lea table(pc),a2, and
    lea wave(pc),a0 + movea.l SoundBase,a6), or None."""
    i = ovwd103.find(bytes.fromhex('e84945fa'))
    j = ovwd103.find(bytes.fromhex('2c780266'))
    if i < 0 or j < 4 or ovwd103[j - 4:j - 2] != b'\x41\xfa':
        return None
    notes_at = i + 4 + struct.unpack('>h', ovwd103[i + 4:i + 6])[0]
    wave_at = j - 2 + struct.unpack('>h', ovwd103[j - 2:j])[0]
    notes = struct.unpack('>24I', ovwd103[notes_at:notes_at + 96])
    wave = ovwd103[wave_at:wave_at + 256]
    if len(wave) != 256:
        return None
    return notes, wave


def script_offsets(bank):
    """Each sound's script offset in a script bank (count, then a word offset per sound)."""
    count = struct.unpack('>H', bank[:2])[0]
    return list(struct.unpack(f'>{count}H', bank[2:2 + 2 * count]))


def run_script(bank, start, notes, max_frames=MAX_FRAMES):
    """Run one script as the player does, frame by frame: (8-bit unsigned samples, looped)."""
    step = glide = phase = 0
    mask, dmask, transpose = 0xFF, 0, 0
    pc = start
    left = 1                    # frames left in the current note
    ended = False
    looped = False
    out = bytearray()
    for _frame in range(max_frames):
        if not ended:
            if left == 0xFF:                        # a note of 0 (or 255) frames ran out
                break
            left = (left - 1) & 0xFF
            if left == 0:
                while True:
                    op = bank[pc] if pc < len(bank) else 0xFF
                    pc += 1
                    if op < 0x80 or op in (0xA0, 0xA1):
                        if op == 0xA1:
                            mask = 0
                        if op >= 0xA0:
                            op = 0x71
                        semi = op & 0x0F
                        if semi == 12:
                            step = 0
                        else:
                            idx = (semi + transpose) & 0xFF
                            step = notes[idx] if idx < len(notes) else 0
                            shift = 7 - (op >> 4)
                            if shift:
                                step >>= shift
                        left = bank[pc]
                        pc += 1
                        break
                    if op == 0x80:
                        g = struct.unpack('>I', bank[pc - 1:pc + 3])[0] & 0xFFFFFF
                        glide = g - 0x1000000 if g & 0x800000 else g
                        pc += 3
                    elif op == 0x90:
                        glide = 0
                        pc += 1
                    elif op == 0x91:
                        mask = bank[pc]
                        pc += 1
                    elif op == 0x92:
                        dmask = bank[pc]
                        pc += 1
                    elif op == 0x81:
                        step = bank[pc] << 8 | bank[pc + 1]
                        left = bank[pc + 2]
                        pc += 3
                        break
                    elif op == 0xC0:
                        pc = pc - 1 - 2 * bank[pc]
                        looped = True
                    elif op == 0x82:
                        transpose = 6
                        pc += 1
                    else:                           # 0xFF, or anything unknown: the end
                        ended = True
                        step = glide = 0
                        break
            if ended:
                break
            step = (step + glide) & 0xFFFFFFFF
            mask = (mask + dmask) & 0xFF
        for _ in range(SAMPLES_PER_FRAME):
            phase = (phase + step) & 0xFFFFFFFF
            out.append(_WAVE[(phase >> 16) & 0xFF] & mask)
    return bytes(out), looped


_WAVE = bytes(256)


# Bank 514's code: its shift register step (lsl.l #1,d1; bcc; eori.l #$1D872B41,d1) and the
# lea of its table of sounds (count, offsets, then (range, frames) pairs ending in 0xFF).
NOISE_SIGNATURE = bytes.fromhex('e38964060a811d872b41')


def is_noise_bank(bank):
    return bank[:2] == b'\0\0' and NOISE_SIGNATURE in bank


def run_noise(table, start, max_frames=MAX_FRAMES):
    """Bank 514's sound routine, frame by frame. A sawtooth (the step's phase) whose polarity
    flips each time the phase wraps; at each flip the step is redrawn from the shift register,
    limited by the current range byte (the mask 0x00RRFFFF), so the pitch wanders: noise."""
    phase, step = 0, 0x00F00000
    lfsr = 0x80000000
    flip = 0
    limit = 0x00FFFFFF
    pc = start
    left = 1
    out = bytearray()
    for _frame in range(max_frames):
        if left == 0xFF:
            break
        left = (left - 1) & 0xFF
        if left == 0:
            b = table[pc] if pc < len(table) else 0xFF
            if b >= 0x80:                       # 0xFF (or any byte with bit 7): the end
                break
            limit = (limit & 0xFF00FFFF) | b << 16
            left = table[pc + 1]
            pc += 2
        for _ in range(SAMPLES_PER_FRAME):
            phase += step
            if phase & 0x1000000:
                phase &= 0xFFFFFF
                flip ^= 0xFF
                for _ in range(2):
                    carry = lfsr & 0x80000000
                    lfsr = (lfsr << 1) & 0xFFFFFFFF
                    if carry:
                        lfsr ^= 0x1D872B41
                step = (lfsr & limit) | 0x10000
            out.append(((phase >> 16) & 0xFF) ^ flip)
    return bytes(out)


def render_bank(bank, tables):
    """[(samples, looped) or None] for each sound in a bank: a script bank, or bank 514's noise
    routine (recognised by its code). Other code banks give []."""
    global _WAVE
    if bank[:2] == b'\0\0':
        if not is_noise_bank(bank):
            return []
        # its table: lea table(pc),a0 is the first lea in the routine
        i = bank.find(b'\x41\xfa')
        at = i + 2 + struct.unpack('>h', bank[i + 2:i + 4])[0]
        table = bank[at:]
        return [(run_noise(table, off), False) if off < len(table) else None
                for off in script_offsets(table)]
    notes, _WAVE = tables
    out = []
    for off in script_offsets(bank):
        if off >= len(bank):
            out.append(None)
            continue
        pcm, looped = run_script(bank, off, notes)
        out.append((pcm, looped) if pcm else None)
    return out
