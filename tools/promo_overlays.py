"""Make the promo overlays: the ScummVM logo on orange outside the ship's window after the wormhole.

  .venv/bin/python -I tools/promo_overlays.py <floppy image> <scummmodern.zip> <game folder>

Writes, for the eight cards a planet button ends on (each planet's dark and lit cockpit),
overlay-CO.1-<card id>.bmp, which the promo player draws over the card's picture (render). The
window panes are the white openings in the cockpit backgrounds, so the frames, the sign and the
fuzzy dice stay in front. The logo comes from ScummVM's Modern theme (scummmodern.zip, in the
ScummVM app's resources), with the theme's dark orange behind it.

The lit cockpit's Dice movie first covers the painted dice with a copy-ink patch of black space
(cast 2, the string left white), then draws them swinging. For those cards -view.bmp (the view
out of the window) and -patch.bmp (the patch's shape) let the player put the view on the patch.
"""
import io
import os
import sys
import zipfile

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'converter'))
from osmoconv import director, disk, stack  # noqa: E402

ORANGE = (210, 114, 10)          # the Modern theme's "darkorange"
PINK = (255, 0, 255)             # transparent in AGS sprites
LIT, DARK = 9099, 3288           # cockpit backgrounds
CARDS = {LIT: (20232, 10940, 4920, 13474),      # Vegi, Osmo, Fish, Japan
         DARK: (22478, 18601, 14774, 15851)}    # the same planets with the lights off
SEEDS = [(45, 140), (95, 140), (190, 140), (320, 140), (415, 140), (467, 140),
         (145, 100), (205, 100), (300, 100), (370, 100)]
LOGO_CENTRE = (258, 140)


def flood(bitmap):
    """White areas of a background reached from the seeds."""
    im = bitmap.to_image().convert('RGB')
    for s in SEEDS:
        if im.getpixel(s) == (255, 255, 255):
            ImageDraw.floodfill(im, s, (255, 0, 0))
    m = Image.new('L', im.size, 0)
    m.putdata([255 if p == (255, 0, 0) else 0 for p in im.getdata()])
    return m


def main(argv):
    floppy, theme, out = argv
    files = {f.name: f for f in disk.read_volume(floppy)}
    st = stack.parse(files['CO.1'].data)
    with zipfile.ZipFile(theme) as z:
        logo = Image.open(io.BytesIO(z.read('logo.bmp'))).convert('RGB')
    keep = Image.new('L', logo.size, 0)
    keep.putdata([0 if (r > 200 and g < 60 and b > 200) else 255 for r, g, b in logo.getdata()])
    view = Image.new('RGB', st.card_size, ORANGE)
    view.paste(logo, (LOGO_CENTRE[0] - logo.width // 2, LOGO_CENTRE[1] - logo.height // 2), keep)
    # The lit ceiling's dither has white pixels touching the window: only what is window in
    # both cockpits counts.
    panes = ImageChops.darker(flood(st.bitmap(st.bkgds[LIT].bitmap_id)[0]),
                              flood(st.bitmap(st.bkgds[DARK].bitmap_id)[0]))
    ov = Image.new('RGB', st.card_size, PINK)
    ov.paste(view, (0, 0), panes)
    cast = director.parse(files['Dice'].rsrc).cast[2]
    w, h = cast.size
    patch = Image.new('RGB', (w, h), PINK)
    patch.putdata([(0, 0, 0) if p else PINK for p in cast.pixels])
    written = []
    for bkgd, cards in CARDS.items():
        for c in cards:
            base = os.path.join(out, f'overlay-CO.1-{c}')
            ov.save(base + '.bmp')
            written.append(base + '.bmp')
            if bkgd == LIT:
                view.save(base + '-view.bmp')
                patch.save(base + '-patch.bmp')
                written += [base + '-view.bmp', base + '-patch.bmp']
    print('\n'.join(written))


if __name__ == '__main__':
    main(sys.argv[1:])
