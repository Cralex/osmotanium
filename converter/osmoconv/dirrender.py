"""Composite Director 3 score frames (1-bit) onto a canvas."""
from collections import deque

from PIL import Image

from . import director


def _matte(m):
    """Opacity mask for matte ink: white pixels reachable from the border are transparent."""
    w, h = m.size
    px = m.pixels
    if m.cpixels is not None:
        # a colour member: only true white lets the matte through
        px = bytes(0 if m.palette[i] == (255, 255, 255) else 1 for i in m.cpixels)
    transparent = bytearray(w * h)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            q.append((x, y))
    while q:
        x, y = q.popleft()
        i = y * w + x
        if transparent[i] or px[i]:
            continue
        transparent[i] = 1
        if x > 0: q.append((x - 1, y))
        if x < w - 1: q.append((x + 1, y))
        if y > 0: q.append((x, y - 1))
        if y < h - 1: q.append((x, y + 1))
    return bytes(1 - t for t in transparent)


def mask_of(m, movie):
    """Mask ink's mask for cast member m, one byte per pixel of m (1 = opaque), or None.

    The mask is the next cast member. One the picture's size is used as it is (CO's tree bee).
    One of another size is placed by the two registration points, if it then covers the whole
    picture (Spelunx's toaster has a mask 3 pixels taller); otherwise it isn't a mask (the CD's
    rocket blast is followed by a puff of smoke) and the picture is drawn without one."""
    mk = movie.cast.get(m.id + 1)
    if mk is None or mk.pixels is None or mk.rect is None or m.rect is None:
        return None
    w, h = m.size
    mw, mh = mk.size
    if (w, h) == (mw, mh):
        return mk.pixels
    (rx, ry), (mrx, mry) = m.reg_offset, mk.reg_offset
    dx, dy = mrx - rx, mry - ry
    out = bytearray(w * h)
    for y in range(h):
        my = y + dy
        if not 0 <= my < mh:
            continue
        for x in range(w):
            mx = x + dx
            if 0 <= mx < mw:
                out[y * w + x] = mk.pixels[my * mw + mx]
    if any(p and not o for p, o in zip(m.pixels, out)):
        return None
    return bytes(out)


class Compositor:
    def __init__(self, movie):
        self.mv = movie
        self._mattes = {}

    def sprite_rect(self, s, m):
        """Screen rect (left, top, right, bottom) of a bitmap sprite, stage-relative."""
        w0, h0 = m.size
        rx, ry = m.reg_offset
        # the score's width/height are only used when the sprite is stretched; otherwise they
        # can be stale values and the cast picture keeps its own size
        w, h = (s.width, s.height) if s.stretch and s.width and s.height else (w0, h0)
        ox, oy = rx * w // max(1, w0), ry * h // max(1, h0)
        return (s.x - ox, s.y - oy, s.x - ox + w, s.y - oy + h)

    def draw(self, canvas, frame, offset=(0, 0)):
        """canvas: bytearray of W*H pixels (1 = black), modified in place."""
        W, H = self.size_of(canvas)
        for s in frame.sprites:
            if not s.active or s.type != 1:
                continue   # TODO: QuickDraw shape sprites (types 2-6)
            m = self.mv.cast.get(s.cast)
            if m is None or m.pixels is None:
                continue
            l, t, r, b = self.sprite_rect(s, m)
            w0, h0 = m.size
            sw, sh = r - l, b - t
            ink = s.ink
            if ink == 8:
                if s.cast not in self._mattes:
                    self._mattes[s.cast] = _matte(m)
                opaque = self._mattes[s.cast]
            elif ink == 9:
                opaque = mask_of(m, self.mv)
            else:
                opaque = None
            for y in range(sh):
                cy = t + y + offset[1]
                if not 0 <= cy < H:
                    continue
                sy = y * h0 // sh
                for x in range(sw):
                    cx = l + x + offset[0]
                    if not 0 <= cx < W:
                        continue
                    sx = x * w0 // sw
                    i = sy * w0 + sx
                    src = m.pixels[i]
                    j = cy * W + cx
                    if ink == 0:            # copy
                        canvas[j] = src
                    elif ink in (8, 9):     # matte / mask
                        if opaque is None or opaque[i]:
                            canvas[j] = src
                    elif ink == 1:          # transparent: black only
                        if src: canvas[j] = 1
                    elif ink == 2:          # reverse: XOR
                        if src: canvas[j] ^= 1
                    elif ink == 3:          # ghost: black paints white
                        if src: canvas[j] = 0
                    elif ink == 4:          # notCopy
                        canvas[j] = 1 - src
                    elif ink == 5:          # notTransparent
                        if not src: canvas[j] = 1
                    elif ink == 6:          # notReverse
                        if not src: canvas[j] ^= 1
                    elif ink == 7:          # notGhost
                        if not src: canvas[j] = 0
                    else:
                        canvas[j] = src

    def size_of(self, canvas):
        return self.W, self.H


def render_frames(movie, background=None, frames=None, size=(512, 342), offset=(0, 0)):
    """Yield PIL images; background is a PIL 'L' image or None (white)."""
    comp = Compositor(movie)
    comp.W, comp.H = size
    if background is not None:
        base = bytes(1 if v < 128 else 0 for v in background.convert('L').getdata())
    else:
        base = bytes(size[0] * size[1])
    for n in (frames or range(1, len(movie.frames) + 1)):
        canvas = bytearray(base)
        comp.draw(canvas, movie.frames[n - 1], offset)
        yield Image.frombytes('L', size, bytes(0 if v else 255 for v in canvas))
