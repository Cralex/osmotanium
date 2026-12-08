"""Make the promo overlays: the ScummVM logo on orange outside the ship's window after the wormhole.

  .venv/bin/python -I tools/promo_overlays.py <floppy image> <scummmodern.zip> <game folder>

Writes overlay-CO.1-<card id>.bmp for the eight cards a planet button ends on (each planet's
dark and lit cockpit); the promo player draws each over its card's picture (render). The window
panes are the white openings in the cockpit background, so the frames, the sign and the fuzzy
dice stay in front. The logo comes from ScummVM's Modern theme (scummmodern.zip, in the
ScummVM app's resources), with the theme's dark orange behind it.
"""
import io
import os
import sys
import zipfile

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'converter'))
from osmoconv import disk, stack  # noqa: E402

ORANGE = (210, 114, 10)          # the Modern theme's "darkorange"
PINK = (255, 0, 255)             # transparent in AGS sprites
CARDS = {9099: (20232, 10940, 4920, 13474),     # lit cockpit: Vegi, Osmo, Fish, Japan
         3288: (22478, 18601, 14774, 15851)}    # the same planets with the lights off
SEEDS = [(45, 140), (95, 140), (190, 140), (320, 140), (415, 140), (467, 140),
         (145, 100), (205, 100), (300, 100), (370, 100)]
LOGO_CENTRE = (258, 140)


def panes(bitmap):
    """The window openings: white areas of the background reached from the seeds."""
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
    for bkgd, cards in CARDS.items():
        img, _mask = st.bitmap(st.bkgds[bkgd].bitmap_id)
        ov = Image.new('RGB', st.card_size, PINK)
        ov.paste(view, (0, 0), panes(img))
        for c in cards:
            path = os.path.join(out, f'overlay-CO.1-{c}.bmp')
            ov.save(path)
            print(path)


if __name__ == '__main__':
    main(sys.argv[1:])
