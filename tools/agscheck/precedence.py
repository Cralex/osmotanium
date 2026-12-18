"""Flag arithmetic that AGS 3.5's script compiler groups differently from C.

AGS ranks * above / and / above % (cc_symboltable.cpp), so "a / b * c" is a / (b * c),
"a % b * c" is a % (b * c) and "a % b / c" is a % (b / c). + and - share a rank and, with the
project's left-to-right precedence, group as usual. Bracket such chains explicitly.
"""
import re
import sys

RANK = {'*': 2, '/': 3, '%': 4}


def check(path):
    bad = 0
    for n, line in enumerate(open(path, encoding='latin-1'), 1):
        code = re.sub(r'"(\\.|[^"\\])*"', '""', line.split('//')[0])
        seen = {}
        depth = 0
        for t in re.findall(r'\+\+|--|[-+*/%(),;\[\]{}?:=<>!&|]', code):
            if t in '([{':
                depth += 1
                seen.pop(depth, None)
            elif t in ')]}':
                seen.pop(depth, None)
                depth -= 1
            elif t in RANK:
                prev = seen.get(depth)
                if prev and RANK[prev] > RANK[t]:
                    print(f'{path}:{n}: "{prev} ... {t}" groups as {prev} (... {t} ...) in AGS: add brackets')
                    bad += 1
                    break
                seen[depth] = t
            else:
                seen.pop(depth, None)
    return bad


if __name__ == '__main__':
    sys.exit(1 if sum(check(p) for p in sys.argv[1:]) else 0)
