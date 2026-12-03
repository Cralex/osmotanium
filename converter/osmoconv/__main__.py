"""Command line: python -m osmoconv <command> <disk image> [out dir]

Commands:
  survey   print what the image contains
  extract  dump cards (PNG), scripts (JSON), sounds (WAV) and movie frames (PNG) for inspection
"""
import json
import os
import sys

from . import director, dirrender, disk, render, rsrc, sound, stack


def _stacks(files):
    return [f for f in files if f.data[4:8] == b'STAK']


def _movies(files):
    return [f for f in files if f.type == b'VWMD']


def survey(image):
    files = disk.read_volume(image)
    ncards = sum(len(stack.parse(f.data).card_order) for f in _stacks(files))
    nsnd = sum(len(rsrc.parse(f.rsrc).get('snd ', {})) for f in files)
    print(f'{image}: {len(files)} files, {len(_stacks(files))} stacks, {ncards} cards, '
          f'{len(_movies(files))} movies, {nsnd} snd resources')


def _safe(name):
    return ''.join(c if c.isalnum() or c in '-_.' else '_' for c in name)


def extract(image, out):
    files = disk.read_volume(image)
    for f in _stacks(files):
        st = stack.parse(f.data)
        d = os.path.join(out, 'stacks', _safe(f.name))
        os.makedirs(d, exist_ok=True)
        meta = {'script': st.script, 'cards': [], 'bkgds': {}}
        for i, cid in enumerate(st.card_order):
            render.render_card(st, cid).save(os.path.join(d, f'{i:03d}_{cid}.png'))
            meta['cards'].append(_layer_json(st.cards[cid]))
        for bid, b in st.bkgds.items():
            meta['bkgds'][bid] = _layer_json(b)
        with open(os.path.join(d, 'stack.json'), 'w') as fp:
            json.dump(meta, fp, indent=1, ensure_ascii=False)
    sd = os.path.join(out, 'sounds')
    os.makedirs(sd, exist_ok=True)
    for f in files:
        for r in rsrc.parse(f.rsrc).get('snd ', {}).values():
            try:
                s = sound.decode(r.data)
            except (ValueError, NotImplementedError) as e:
                print('skip sound', f.name, r.id, e)
                continue
            with open(os.path.join(sd, f'{_safe(f.name)}__{r.id}_{_safe(r.name)}.wav'), 'wb') as fp:
                fp.write(s.wav_bytes())
    for f in _movies(files):
        mv = director.parse(f.rsrc)
        d = os.path.join(out, 'movies', _safe(f.name))
        os.makedirs(d, exist_ok=True)
        for n, im in enumerate(dirrender.render_frames(mv), 1):
            im.save(os.path.join(d, f'{n:03d}.png'))
    print('extracted to', out)


def _layer_json(l):
    return {'id': l.id, 'name': l.name, 'bkgd': l.bkgd_id, 'script': l.script,
            'contents': l.contents,
            'parts': [vars(p) for p in l.parts]}


def main(argv):
    if len(argv) < 2 or argv[0] not in ('survey', 'extract'):
        print(__doc__)
        return 2
    if argv[0] == 'survey':
        survey(argv[1])
    else:
        extract(argv[1], argv[2] if len(argv) > 2 else 'out/extract')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
