"""Print a card's scripts and parts (with its background's), for investigating issues.

  .venv/bin/python tools/show.py <cd|floppy|toast> <stack> <card id> [--bkgd]
"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'converter'))
from osmoconv import disk, stack  # noqa: E402

IMAGES = {'cd': 'Cosmic Osmo CD.iso', 'floppy': 'Cosmic Osmo.img', 'toast': 'Cosmic_Osmo_CD.toast'}


def main(argv):
    root = os.path.join(os.path.dirname(__file__), '..')
    files = {f.name: f for f in disk.read_volume(os.path.join(root, IMAGES[argv[0]]))}
    st = stack.parse(files[argv[1]].data)
    c = st.cards[int(argv[2])]
    b = st.bkgds[c.bkgd_id]
    print(f'CARD {c.id} {c.name!r} (number {st.card_order.index(c.id) + 1}) bkgd {b.id}')
    print('--- card script:\n' + c.script)
    layers = [c] + ([b] if '--bkgd' in argv else [])
    if '--bkgd' in argv:
        print('--- bkgd script:\n' + b.script)
    for lay in layers:
        for p in lay.parts:
            print(f'=== {lay.kind} {p.kind} {p.id} {p.name!r} {p.rect} {"vis" if p.visible else "HIDDEN"} '
                  f'style={p.style} icon={p.icon}')
            if p.script.strip():
                print(p.script)
            key = -p.id if lay.kind == 'CARD' else p.id   # card parts' contents use negative ids
            if lay.contents.get(key):
                print('    contents:', repr(lay.contents[key][:200]))


if __name__ == '__main__':
    main(sys.argv[1:])
