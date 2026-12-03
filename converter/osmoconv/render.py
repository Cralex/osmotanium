"""Render HyperCard cards to images (bitmap layers only for now)."""
from PIL import Image, ImageChops


def layer_images(stack, bitmap_id):
    """Return (image 'L' 0=black/255=white, mask '1' True=opaque) or None."""
    if not bitmap_id or bitmap_id not in stack.bitmaps:
        return None
    img, mask = stack.bitmap(bitmap_id)
    return img.to_image().convert('L'), mask.to_image().point(lambda v: 255 - v).convert('1')


def render_card(stack, card_id):
    card = stack.cards[card_id]
    bkgd = stack.bkgds[card.bkgd_id]
    w, h = stack.card_size
    out = Image.new('L', (w, h), 255)
    for lay in (bkgd, card):
        li = layer_images(stack, lay.bitmap_id)
        if li:
            img, mask = li
            # opaque where the mask is set or the image has black pixels
            opaque = ImageChops.logical_or(mask, img.point(lambda v: 255 if v == 0 else 0).convert('1'))
            out.paste(img, (0, 0), opaque)
    return out
