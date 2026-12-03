"""Compile-check an AGS 3.5.1 project's scripts on the Mac, using AGS's native compiler (agscheck).

  python3 tools/agscheck/check.py <project dir>     (a folder made by player/tools/make_project.py)

Mirrors what the editor does before compiling: preprocesses each script together with the
built-in API header (agsdefns.sh), a generated game header (fonts, cursors, audio clips,
characters from Game.agf) and every module header, then compiles it. Prints errors as
file:line: message. Exit status 1 on any error.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
AGS_SRC = os.environ.get('AGS_SRC', '')
if not AGS_SRC:
    sys.exit('set AGS_SRC to the AGS 3.5.1.22 source tree (see tools-env.example.sh)')
AGSDEFNS = os.path.join(AGS_SRC, 'Editor/AGS.Editor/Resources/agsdefns.sh')

MACROS = {'AGS_NEW_STRINGS': '1', 'AGS_SUPPORTS_IFVER': '1', 'STRICT': '1', 'STRICT_STRINGS': '1',
          'STRICT_AUDIO': '1', 'NEW_DIALOGOPTS_API': '1', 'LRPRECEDENCE': '1'}
for v in ('v321', 'v330', 'v334', 'v335', 'v340', 'v341', 'v350', 'v3507', 'v351'):
    MACROS['SCRIPT_API_' + v] = '1'

IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def strip_comments(text):
    """Remove // and /* */ comments (outside strings), keeping newlines so line numbers hold."""
    out = []
    i, n = 0, len(text)
    in_str = None
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == '\\' and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == in_str or c == '\n':
                in_str = None
            i += 1
        elif c in '"\'':
            in_str = c
            out.append(c)
            i += 1
        elif text.startswith('//', i):
            j = text.find('\n', i)
            i = n if j < 0 else j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append('\n' * text.count('\n', i, j))
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def preprocess(text, macros):
    """AGS-style preprocessor: #define/#undef/#ifdef/#ifndef/#else/#endif/#region; keeps line count."""
    out = []
    active = [True]
    text = strip_comments(text.replace('\r\n', '\n').replace('\r', '\n'))
    for line in text.split('\n'):
        s = line.strip()
        if s.startswith('#'):
            parts = s[1:].split(None, 2)
            d = parts[0] if parts else ''
            arg = parts[1] if len(parts) > 1 else ''
            if d == 'ifdef':
                active.append(active[-1] and arg in macros)
            elif d == 'ifndef':
                active.append(active[-1] and arg not in macros)
            elif d == 'else':
                parent = active[-2] if len(active) > 1 else True
                active[-1] = parent and not active[-1]
            elif d == 'endif':
                if len(active) > 1:
                    active.pop()
            elif active[-1] and d == 'define':
                macros[arg] = parts[2] if len(parts) > 2 else ''
            elif active[-1] and d == 'undef':
                macros.pop(arg, None)
            out.append('')
            continue
        if not active[-1]:
            out.append('')
            continue
        out.append(substitute(line, macros))
    return '\n'.join(out) + '\n'


def substitute(line, macros):
    res = []
    i = 0
    in_str = None
    while i < len(line):
        c = line[i]
        if in_str:
            res.append(c)
            if c == '\\' and i + 1 < len(line):
                res.append(line[i + 1])
                i += 2
                continue
            if c == in_str:
                in_str = None
            i += 1
            continue
        if c in '"\'':
            in_str = c
            res.append(c)
            i += 1
            continue
        if line.startswith('//', i):
            res.append(line[i:])
            break
        m = IDENT.match(line, i)
        if m:
            w = m.group(0)
            res.append(macros.get(w, w) if w in macros else w)
            i = m.end()
            continue
        res.append(c)
        i += 1
    return ''.join(res)


def auto_header(agf):
    fonts = re.findall(r'<Font>\s*<ID>(\d+)</ID>.*?<Name[^>]*>([^<]*)</Name>', agf, re.S)
    out = ['enum FontType {']
    out.append(',\n'.join(f'  eFont{re.sub(r"[^A-Za-z0-9]", "", n)} = {i}' for i, n in fonts))
    out.append('};')
    cursors = re.findall(r'<MouseCursor>\s*<ID>(\d+)</ID>.*?<Name[^>]*>([^<]*)</Name>', agf, re.S)
    if not cursors:
        cursors = [(str(i), n) for i, n in enumerate(['Walk to', 'Look at', 'Interact', 'Talk to',
                                                       'Use inv', 'Pick up', 'Pointer', 'Wait'])]
    out.append('enum CursorMode {')
    out.append(',\n'.join(f'  eMode{re.sub(r"[^A-Za-z0-9]", "", n)} = {i}' for i, n in cursors) + ',')
    out.append('  eDummyCursor__ = 99')
    out.append('};')
    out.append('enum AudioType {\n  eAudioTypeAmbientSound = 1,\n  eAudioTypeMusic = 2,\n  eAudioTypeSound = 3\n};')
    for name in re.findall(r'<AudioClip>.*?<ScriptName>([^<]*)</ScriptName>', agf, re.S):
        out.append(f'import AudioClip {name};')
    chars = re.findall(r'<Character>.*?<ScriptName>([^<]*)</ScriptName>', agf, re.S)
    out.append(f'import Character character[{max(1, len(chars))}];')
    for c in chars:
        out.append(f'import Character {c};')
    out.append('import Hotspot hotspot[50];\nimport Region region[16];')
    out.append('import InventoryItem inventory[1];')
    return '\n'.join(out) + '\n'


def modules(agf):
    """Script module base names in project order (GlobalScript last)."""
    names = re.findall(r'<FileName>([^<]+)\.ash</FileName>', agf)
    return names


def main(argv):
    proj = argv[0]
    agf = open(os.path.join(proj, 'Game.agf'), encoding='cp1251').read()
    checker = os.path.join(HERE, 'agscheck')
    if not os.path.exists(checker):
        subprocess.check_call([os.path.join(HERE, 'build.sh')])
    mods = modules(agf)
    if 'GlobalScript' in mods:
        mods.remove('GlobalScript')
        mods.append('GlobalScript')
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for i, m in enumerate(mods):
            macros = dict(MACROS)
            headers = [('agsdefns.sh', open(AGSDEFNS, encoding='latin-1').read()),
                       ('_AutoGenerated.ash', auto_header(agf))]
            # a script sees the headers of all modules before it, plus its own
            for h in mods[:i + 1]:
                headers.append((f'{h}.ash', open(os.path.join(proj, f'{h}.ash'), encoding='latin-1').read()))
            files = []
            for name, text in headers:
                p = os.path.join(tmp, name)
                open(p, 'w', encoding='latin-1').write(preprocess(text, macros))
                files.append(p)
            src = os.path.join(proj, f'{m}.asc')
            p = os.path.join(tmp, f'{m}.asc')
            open(p, 'w', encoding='latin-1').write(preprocess(open(src, encoding='latin-1').read(), macros))
            r = subprocess.run([checker] + files + ['--', p], capture_output=True, text=True)
            msg = (r.stdout + r.stderr).strip().replace(tmp + '/', '')
            print(f'{m}.asc: {msg}')
            failed |= r.returncode != 0
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
