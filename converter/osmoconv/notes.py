"""Render HyperCard `play "voice" [tempo n] "notes"` to PCM, as HyperCard's player does:
each note plays the voice sample at the note's pitch for the note's length.

Notes: letter a-g or r (rest), optional # or b, optional octave (carries over, default 4),
optional duration w h q e s t x (carries over, default q), optional '.' (dotted) and '3' (triplet).
Tempo (default 200, as in HyperCard) is quarter notes per minute. c4 is MIDI note 60 (middle C).
A number is a MIDI note number (CO.21's bells: play jingle 47 + pitch).
"""
import re

from .sound import Sound

NOTE_RE = re.compile(r'([a-gr])([#b]?)(\d*)([whqestx]?)(\.?)(3?)$', re.I)
SEMITONE = {'c': 0, 'd': 2, 'e': 4, 'f': 5, 'g': 7, 'a': 9, 'b': 11}
BEATS = {'w': 4, 'h': 2, 'q': 1, 'e': 0.5, 's': 0.25, 't': 0.125, 'x': 0.0625}
OUT_RATE = 22050


def parse(notes):
    """[(midi note or None for rest, beats)]."""
    out = []
    octave, dur = 4, 'q'
    for word in notes.split():
        if word.isdigit():
            out.append((int(word), BEATS[dur]))
            continue
        m = NOTE_RE.match(word)
        if not m:
            continue
        letter, acc, octv, d, dot, trip = m.groups()
        if octv:
            octave = int(octv)
        if d:
            dur = d.lower()
        beats = BEATS[dur] * (1.5 if dot else 1) * (2 / 3 if trip else 1)
        if letter.lower() == 'r':
            out.append((None, beats))
            continue
        n = 12 * (octave + 1) + SEMITONE[letter.lower()] + (1 if acc == '#' else -1 if acc == 'b' else 0)
        out.append((n, beats))
    return out


def render(voice: Sound, notes, tempo=None):
    """8-bit unsigned mono PCM at OUT_RATE."""
    tempo = float(tempo) if tempo else 200.0
    if tempo <= 0:
        tempo = 200.0
    seq = parse(notes)
    if not seq:
        seq = [(voice.base_note, 1)]
    src = voice.pcm
    if voice.width != 1 or voice.channels != 1:
        return None
    out = bytearray()
    for note, beats in seq:
        length = int(OUT_RATE * beats * 60.0 / tempo)
        if note is None:
            out += b'\x80' * length
            continue
        step = (2 ** ((note - voice.base_note) / 12.0)) * voice.rate / OUT_RATE
        pos = 0.0
        n = len(src)
        loop = voice.loop
        for _ in range(length):
            i = int(pos)
            if i >= n - 1:
                if loop:
                    pos = loop[0] + (pos - loop[1]) % max(1, loop[1] - loop[0])
                    i = int(pos)
                else:
                    out.append(0x80)
                    pos += step
                    continue
            frac = pos - i
            out.append(int(src[i] * (1 - frac) + src[min(i + 1, n - 1)] * frac))
            pos += step
    return Sound(OUT_RATE, 1, 1, bytes(out))
