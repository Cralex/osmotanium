"""Report how much of a disk image's HyperTalk the parser understands.

python -m osmoconv.coverage <image> [-v]
"""
import collections
import sys

from . import disk, hypertalk, stack


def all_scripts(image):
    for f in disk.read_volume(image):
        if f.data[4:8] != b'STAK':
            continue
        st = stack.parse(f.data)
        yield f.name, 'stack', st.script
        for lay in list(st.bkgds.values()) + list(st.cards.values()):
            yield f.name, f'{lay.kind} {lay.id}', lay.script
            for p in lay.parts:
                yield f.name, f'{lay.kind} {lay.id} {p.kind} {p.id}', p.script


def count_stmts(stmts):
    n = 0
    for s in stmts:
        n += 1
        if s[0] == 'if':
            n += count_stmts(s[2]) + count_stmts(s[3])
        elif s[0] == 'repeat':
            n += count_stmts(s[2])
    return n


def main(argv):
    image = argv[0]
    verbose = '-v' in argv
    total = 0
    bad = []
    crashes = []
    n_ignored = [0]
    for stk, where, text in all_scripts(image):
        if not text.strip():
            continue
        try:
            sc = hypertalk.parse(text)
        except Exception as e:  # parser bug: report, keep going
            crashes.append((stk, where, repr(e)))
            continue
        total += sum(count_stmts(h.body) for h in sc.handlers)
        # HyperCard ignores lines outside handlers (often commented-out handlers)
        ignored = [u for u in sc.unknown if u[2] == 'statement outside handler']
        bad += [(stk, where) + u for u in sc.unknown if u[2] != 'statement outside handler']
        n_ignored[0] += len(ignored)
    reasons = collections.Counter(u[4] for u in bad)
    print(f'{image}: {total} statements, {len(bad)} unparsed ({100 * (1 - len(bad) / max(1, total)):.1f}% ok), {len(crashes)} parser crashes, {n_ignored[0]} lines outside handlers ignored')
    for r, n in reasons.most_common(25):
        print(f'  {n:5}  {r}')
    if verbose:
        for b in bad[:80]:
            print('   ', b[0], b[1], 'line', b[2], ':', b[3])
        for c in crashes[:20]:
            print('  CRASH', c)


if __name__ == '__main__':
    main(sys.argv[1:])
