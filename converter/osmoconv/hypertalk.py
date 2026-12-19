"""HyperTalk (HyperCard 2.x) parser: script text -> handlers with statement/expression trees.

The tree uses plain tuples so the compiler can pattern-match on them:
  statements: ('put', expr, prep, container) ('if', cond, then_stmts, else_stmts) ...
  expressions: ('lit', str) ('var', name) ('bin', op, a, b) ('un', op, a)
               ('prop', name, obj_or_None) ('call', name, args) ('chunk', type, sel, expr)
               ('obj', kind, layer, ref) ...
Unparseable statements become ('unknown', text) so coverage can be measured and improved.
"""
import re
from dataclasses import dataclass, field


class ParseError(Exception):
    pass


# ---------------------------------------------------------------- tokens

TOKEN_RE = re.compile(r'''
    (?P<str>"[^"\n]*"?)                     # strings (HyperTalk has no escapes)
  | (?P<num>\d+\.\d*|\.\d+|\d+)
  | (?P<op><>|<=|>=|&&|[≤≥≠=<>&+\-*/^(),:])
  | (?P<word>[A-Za-z_À-ɏ][A-Za-z0-9_À-ɏ.'?]*|[A-Za-z_])
  | (?P<other>\S)
''', re.X)


@dataclass
class Tok:
    kind: str   # str num op word other
    text: str
    space_before: bool = True

    @property
    def low(self):
        return self.text.lower()


def tokenize(line):
    toks = []
    for m in TOKEN_RE.finditer(line):
        kind = m.lastgroup
        text = m.group(kind)
        if kind == 'str':
            text = text[1:-1] if text.endswith('"') and len(text) > 1 else text[1:]
        elif kind == 'word':
            # words may not end with '.' (e.g. "vwCastleInstru." is a quoted string elsewhere)
            text = text.rstrip('.') or text
        toks.append(Tok(kind, text, m.start() == 0 or line[m.start() - 1].isspace()))
    return toks


def logical_lines(script):
    """Split script into (line number, text) with ¬ continuations joined and comments removed."""
    out = []
    buf, start = '', None
    for n, raw in enumerate(script.split('\n'), 1):
        line = _strip_comment(raw)
        if start is None:
            start = n
        if line.rstrip().endswith('¬'):
            buf += line.rstrip()[:-1] + ' '
            continue
        buf += line
        if buf.strip():
            out.append((start, buf.strip()))
        buf, start = '', None
    if buf.strip():
        out.append((start, buf.strip()))
    return out


def _strip_comment(line):
    in_str = False
    for i, c in enumerate(line):
        if c == '"':
            in_str = not in_str
        elif not in_str and line.startswith('--', i):
            return line[:i]
    return line


# ---------------------------------------------------------------- tree

@dataclass
class Handler:
    kind: str          # 'on' or 'function'
    name: str          # lower-cased
    params: list
    body: list
    line: int


@dataclass
class Script:
    handlers: list = field(default_factory=list)
    unknown: list = field(default_factory=list)   # (line, text, reason) of unparsed statements


# ---------------------------------------------------------------- vocabulary

CHUNKS = {'char': 'char', 'chars': 'char', 'character': 'char', 'characters': 'char',
          'word': 'word', 'words': 'word', 'item': 'item', 'items': 'item',
          'line': 'line', 'lines': 'line'}
ORDINALS = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'fifth': 5, 'sixth': 6,
            'seventh': 7, 'eighth': 8, 'ninth': 9, 'tenth': 10, 'last': -1, 'middle': 0, 'mid': 0,
            'any': -2}
OBJECTS = {'button': 'button', 'buttons': 'button', 'btn': 'button', 'btns': 'button',
           'field': 'field', 'fields': 'field', 'fld': 'field', 'flds': 'field',
           'card': 'card', 'cards': 'card', 'cd': 'card', 'cds': 'card',
           'background': 'bkgd', 'backgrounds': 'bkgd', 'bkgnd': 'bkgd', 'bkgnds': 'bkgd',
           'bg': 'bkgd', 'bgs': 'bkgd', 'bkgd': 'bkgd',
           'stack': 'stack', 'part': 'part', 'window': 'window', 'menu': 'menu'}
PLURALS = {k for k in OBJECTS if k.endswith('s')}
CONSTANTS = {'empty': '', 'space': ' ', 'tab': '\t', 'quote': '"', 'comma': ',',
             'return': '\n', 'linefeed': '\n', 'formfeed': '\f', 'colon': ':',
             'true': 'true', 'false': 'false', 'up': 'up', 'down': 'down',
             'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5',
             'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10', 'pi': '3.14159265358979'}
# "the X" functions/properties that take no "of"
THE_FUNCS = {'ticks', 'tick', 'seconds', 'secs', 'sec', 'time', 'date', 'mouse', 'mouseloc',
             'mouseh', 'mousev', 'mouseclick', 'sound', 'target', 'result', 'clickloc',
             'clickh', 'clickv', 'commandkey', 'cmdkey', 'optionkey', 'shiftkey', 'screenrect',
             'paramcount', 'params', 'selectedtext', 'foundtext', 'tool', 'version',
             'heapspace', 'stackspace', 'diskspace', 'freesize', 'lockscreen', 'lockmessages',
             'lockrecent', 'userlevel', 'cursor', 'itemdelimiter', 'menus', 'windows',
             'systemversion', 'longversion', 'random', 'key', 'abbrev', 'short', 'long',
             'english'}
PROPS = {'loc', 'location', 'hilite', 'highlight', 'highlite', 'icon', 'visible', 'name', 'number',
         'id', 'rect', 'rectangle', 'top', 'left', 'bottom', 'right', 'width', 'height', 'style',
         'textfont', 'textsize', 'textstyle', 'textalign', 'textheight', 'autohilite', 'enabled',
         'script', 'topleft', 'botright', 'bottomright', 'sharedhilite', 'showname', 'locktext',
         'cantmodify', 'cantdelete', 'dontsearch', 'showpict', 'marked', 'size', 'family',
         'scroll', 'wraptext', 'dontwrap', 'autotab', 'widemargins', 'fixedlineheight',
         'showlines', 'sharedtext', 'freesize', 'owner', 'short', 'long', 'abbrev', 'abbreviated'}
UNARY_FUNCS = {'random', 'abs', 'round', 'trunc', 'sqrt', 'length', 'value', 'chartonum',
               'numtochar', 'offset', 'max', 'min', 'average', 'sum', 'exp', 'ln', 'sin',
               'cos', 'tan', 'atan'}
VISUAL_WORDS = {'dissolve', 'barn', 'door', 'open', 'close', 'checkerboard', 'iris',
                'scroll', 'wipe', 'zoom', 'in', 'out', 'venetian', 'blinds', 'cut', 'plain',
                'left', 'right', 'up', 'down', 'slow', 'slowly', 'fast', 'very', 'to',
                'black', 'white', 'gray', 'grey', 'card', 'inverse', 'push', 'shrink', 'stretch',
                'from', 'top', 'bottom', 'center', 'centre', 'effect'}


# ---------------------------------------------------------------- parser

class Parser:
    def __init__(self, script_text):
        self.lines = logical_lines(script_text)
        self.i = 0
        self.result = Script()

    # -- line level ------------------------------------------------------
    def parse(self):
        while self.i < len(self.lines):
            n, text = self.lines[self.i]
            toks = tokenize(text)
            self.i += 1
            if toks and toks[0].low in ('on', 'function') and len(toks) > 1:
                kind, name = toks[0].low, toks[1].low
                params = [t.low for t in toks[2:] if t.kind == 'word']
                body = self.block({'end'}, name)
                self.result.handlers.append(Handler(kind, name, params, body, n))
            else:
                self.result.unknown.append((n, text, 'statement outside handler'))
        return self.result

    def block(self, terminators, handler_name=None):
        """Parse statements until a line starting with one of terminators.
        'end ...' is consumed; other terminators (e.g. 'else') are left for the caller.
        self.ended_by records which terminator stopped the block ('' at end of script)."""
        stmts = []
        while self.i < len(self.lines):
            n, text = self.lines[self.i]
            toks = tokenize(text)
            first = toks[0].low if toks else ''
            if first == 'end' and 'end' in terminators:
                self.i += 1
                self.ended_by = 'end'
                return stmts
            if first in terminators and first != 'end':
                self.ended_by = first
                return stmts
            self.i += 1
            stmts.extend(self.statement(n, text, toks))
        self.ended_by = ''
        return stmts

    def statement(self, n, text, toks):
        try:
            if toks[0].low == 'if':
                return [self.if_statement(n, toks)]
            if toks[0].low == 'repeat':
                return [self.repeat_statement(n, toks)]
            s = StmtParser(toks).parse()
            return [s]
        except ParseError as e:
            self.result.unknown.append((n, text, str(e)))
            return [('unknown', text, n)]

    def if_statement(self, n, toks):
        # if <cond> then [stmt] ; [else [stmt]] ; end if
        words = [t.low for t in toks]
        if 'then' not in words:
            # condition may continue on the next line ("if x\nthen ...")
            nxt = tokenize(self.lines[self.i][1]) if self.i < len(self.lines) else []
            if nxt and nxt[0].low == 'then':
                self.i += 1
                toks = toks + nxt
                words = [t.low for t in toks]
            else:
                raise ParseError('if without then')
        ti = _top_level_index(toks, 'then')
        try:
            cond = ExprParser(toks[1:ti]).parse_all()
        except ParseError as e:
            # keep parsing the block structure; the condition itself is reported
            text = ' '.join(t.text for t in toks[1:ti])
            self.result.unknown.append((n, 'if ' + text, str(e)))
            cond = ('unknown', text, n)
        rest = toks[ti + 1:]
        if rest:
            # single-line then; maybe "then x else y" on the same line
            ei = _top_level_index(rest, 'else')
            if ei is not None:
                then_body = [self.inline(n, rest[:ei])]
                else_body = [self.inline(n, rest[ei + 1:])] if rest[ei + 1:] else self._else_block(n)
                return ('if', cond, then_body, else_body, n)
            then_body = [self.inline(n, rest)]
            # an 'else' may follow on the next line
            if self.i < len(self.lines):
                nt = tokenize(self.lines[self.i][1])
                if nt and nt[0].low == 'else':
                    self.i += 1
                    return ('if', cond, then_body, self._after_else(n, nt), n)
            return ('if', cond, then_body, [], n)
        then_body = self.block({'else', 'end'})
        if self.ended_by != 'else':
            return ('if', cond, then_body, [], n)
        nt = tokenize(self.lines[self.i][1])
        self.i += 1
        return ('if', cond, then_body, self._after_else(n, nt), n)

    def _after_else(self, n, else_toks):
        rest = else_toks[1:]
        if not rest:
            return self.block({'end'})
        if rest[0].low == 'if':
            return [self.if_statement(n, rest)]
        return [self.inline(n, rest)]

    def _else_block(self, n):
        return self.block({'end'})

    def inline(self, n, toks):
        if not toks:
            return ('nop',)
        if toks[0].low == 'if':
            return self.if_statement(n, toks)
        try:
            return StmtParser(toks).parse()
        except ParseError as e:
            text = ' '.join(t.text for t in toks)
            self.result.unknown.append((n, text, str(e)))
            return ('unknown', text, n)

    def repeat_statement(self, n, toks):
        w = [t.low for t in toks]
        body_start = self.i
        if len(w) == 1 or w[1] == 'forever':
            form = ('forever',)
        elif w[1] in ('while', 'until'):
            try:
                form = (w[1], ExprParser(toks[2:]).parse_all())
            except ParseError as e:
                self.result.unknown.append((n, ' '.join(t.text for t in toks), str(e)))
                form = (w[1], ('unknown', '', n))
        elif w[1] == 'with':
            var = w[2]
            eq = _top_level_index(toks, '=')
            if eq is None:
                raise ParseError('repeat with: no =')
            down = 'down' in w[eq:]
            ti = _top_level_index(toks, 'to', eq)
            start_toks = toks[eq + 1:ti]
            if start_toks and start_toks[-1].low == 'down':
                start_toks = start_toks[:-1]
            form = ('with', var, ExprParser(start_toks).parse_all(),
                    ExprParser(toks[ti + 1:]).parse_all(), down)
        else:
            cnt = toks[1:]
            if cnt and cnt[0].low == 'for':
                cnt = cnt[1:]
            if cnt and cnt[-1].low in ('times', 'time'):
                cnt = cnt[:-1]
            form = ('times', ExprParser(cnt).parse_all())
        body = self.block({'end'})
        return ('repeat', form, body, n)


def _top_level_index(toks, word, start=0):
    depth = 0
    for i in range(start, len(toks)):
        t = toks[i]
        if t.text == '(':
            depth += 1
        elif t.text == ')':
            depth -= 1
        elif depth == 0 and t.low == word and t.kind in ('word', 'op'):
            return i
    return None


# ---------------------------------------------------------------- statements

class StmtParser:
    def __init__(self, toks):
        self.toks = toks
        self.w = [t.low for t in toks]

    def ex(self, a, b=None):
        return ExprParser(self.toks[a:b]).parse_all()

    def idx(self, word, start=0):
        return _top_level_index(self.toks, word, start)

    def parse(self):
        w = self.w
        cmd = w[0]
        m = getattr(self, 'cmd_' + cmd.replace("'", ''), None)
        if m:
            return m()
        if cmd in ('exit', 'pass', 'next'):
            return (cmd, w[1] if len(w) > 1 else '')
        # anything else is a message send: name [arg, arg...]
        if self.toks[0].kind != 'word':
            raise ParseError('not a command')
        args = ExprParser(self.toks[1:]).parse_list(allow_empty=True) if len(self.toks) > 1 else []
        return ('send', cmd, args)

    def cmd_global(self):
        return ('global', [t.low for t in self.toks[1:] if t.kind == 'word'])

    def cmd_put(self):
        for prep in ('into', 'after', 'before'):
            i = self.idx(prep, 1)
            if i is not None:
                return ('put', list_value(self.toks[1:i]), prep, ContainerParser(self.toks[i + 1:]).parse())
        return ('put', list_value(self.toks[1:]), 'msg', None)

    def cmd_convert(self):
        # convert <container> to dateItems|seconds|...: CO.1's sign picks a saying by month
        i = self.idx('to', 1)
        if i is None:
            return None
        dest = ContainerParser(self.toks[1:i]).parse()
        fmt = ' '.join(t.low for t in self.toks[i + 1:])
        return ('put', ('call', 'convertdate', [ExprParser(self.toks[1:i]).parse_all(), ('lit', fmt)]), 'into', dest)

    def cmd_get(self):
        return ('put', self.ex(1), 'into', ('var', 'it'))

    def cmd_return(self):
        return ('return', self.ex(1) if len(self.toks) > 1 else ('lit', ''))

    def cmd_add(self):
        i = self.idx('to', 1)
        return ('arith', '+', self.ex(1, i), ContainerParser(self.toks[i + 1:]).parse())

    def cmd_subtract(self):
        i = self.idx('from', 1)
        return ('arith', '-', self.ex(1, i), ContainerParser(self.toks[i + 1:]).parse())

    def cmd_multiply(self):
        i = self.idx('by', 1)
        return ('arith', '*', self.ex(i + 1), ContainerParser(self.toks[1:i]).parse())

    def cmd_divide(self):
        i = self.idx('by', 1)
        return ('arith', '/', self.ex(i + 1), ContainerParser(self.toks[1:i]).parse())

    def cmd_set(self):
        ti = self.idx('to', 1)
        if ti is None:
            raise ParseError('set without to')
        lhs = self.toks[1:ti]
        if lhs and lhs[0].low == 'the':
            lhs = lhs[1:]
        prop = lhs[0].low
        obj = None
        if len(lhs) > 1:
            if lhs[1].low not in ('of', 'in'):
                raise ParseError('set: expected of')
            obj = ObjectParser(lhs[2:]).parse_all()
        return ('set', prop, obj, list_value(self.toks[ti + 1:]))

    def cmd_go(self):
        rest = self.toks[1:]
        if rest and rest[0].low == 'to':
            rest = rest[1:]
        return ('go', parse_destination(rest))

    def cmd_visual(self):
        words = self.w[1:]
        if words and words[0] == 'effect':
            words = words[1:]
        return ('visual', ' '.join(words))

    def cmd_play(self):
        if len(self.toks) > 1 and self.w[1] == 'stop':
            return ('play', None, None, '')
        # play <sound expr> [tempo n] [notes...]
        rest = self.toks[1:]
        tempo = None
        notes = ''
        ti = _top_level_index(rest, 'tempo')
        snd_toks = rest
        after = []
        if ti is not None:
            snd_toks = rest[:ti]
            tempo = rest[ti + 1].text if ti + 1 < len(rest) else None
            after = rest[ti + 2:]
            if tempo == '(':
                # a computed tempo: "play antBaby tempo (temp*SINGSPEED) note"
                depth, k = 0, ti + 1
                while k < len(rest):
                    depth += 1 if rest[k].text == '(' else -1 if rest[k].text == ')' else 0
                    if depth == 0:
                        break
                    k += 1
                tempo = ('expr', ExprParser(rest[ti + 1:k + 1]).parse_all())
                after = rest[k + 1:]
        else:
            # notes follow the sound: the first token, extended over operators
            # (play "Iraq&Roll" && x+1 names the sound "Iraq&Roll 2")
            ops = ('&', '&&', '+', '-', '*', '/')
            n = 1
            if rest and rest[0].text == '(' and rest[0].kind != 'str':
                # a computed name in brackets: play (theSnd & it) (Spelunx)
                depth, n = 0, 0
                while n < len(rest):
                    depth += 1 if rest[n].text == '(' else -1 if rest[n].text == ')' else 0
                    n += 1
                    if depth == 0:
                        break
            while n < len(rest) and (rest[n].text in ops or rest[n - 1].text in ops):
                # a chunk after an operator is the rest of the name: play cPage & any item of
                # "1,2" (Spelunx's book; it played "cpageany")
                if rest[n - 1].text in ops and rest[n].kind != 'str' and rest[n].low in (
                        'any', 'first', 'last', 'middle', 'line', 'item', 'word', 'char', 'character'):
                    n = len(rest)
                    break
                n += 1
            # a chunk names the sound, with no notes: play line it of card field music (Spelunx)
            if rest and rest[0].kind != 'str' and rest[0].low in ('line', 'item', 'word', 'char', 'character'):
                n = len(rest)
            snd_toks, after = rest[:n], rest[n:]
        snd = ExprParser(snd_toks).parse_all()
        # notes computed at run time: "play jingle 47 + pitch" plays MIDI note 47 + pitch;
        # "play osmosweep tempo 30 playrate" the note in a variable
        from .notes import NOTE_RE
        if after and (any(t.text in ('+', '-', '*', '/', '(') for t in after) or
                      len(after) == 1 and after[0].kind != 'str' and not after[0].text.isdigit()
                      and not NOTE_RE.match(after[0].text)) or isinstance(tempo, tuple):
            return ('play', snd, tempo, ('expr', ExprParser(after).parse_all()) if after else '')
        if after:
            # rebuild the note text with its original spacing ("f#4q" is one note)
            notes = ''.join((' ' if t.space_before and i else '') + (f'"{t.text}"' if t.kind == 'str' else t.text)
                            for i, t in enumerate(after)).replace('"', '')
        return ('play', snd, tempo, notes)

    def cmd_wait(self):
        w = self.w
        if len(w) > 1 and w[1] in ('until', 'while'):
            return ('wait', w[1], self.ex(2))
        end = len(self.toks)
        unit = 'ticks'
        if w[-1] in ('ticks', 'tick', 'seconds', 'second', 'secs', 'sec'):
            unit = 'seconds' if w[-1].startswith('sec') else 'ticks'
            end -= 1
        start = 1
        if len(w) > 2 and w[1] == 'for':
            start = 2
        return ('wait', unit, self.ex(start, end))

    def window_cmd(self, what):
        """show/hide/close window <name>: a message the player handles (picture windows)."""
        return ('send', what + 'window', [ExprParser(self.toks[2:]).parse_all()])

    def cmd_hide(self):
        w = self.w
        if len(w) > 2 and w[1] == 'window':
            return self.window_cmd('hide')
        if len(w) > 1 and w[1] in ('menubar', 'msg', 'message', 'pattern', 'tool', 'picture'):
            return ('nop',)
        if len(w) > 1 and w[1] in ('card', 'cd', 'bg', 'bkgnd', 'background'):
            if 'picture' in w:
                return ('showpict', False, w[1])
            # "hide bg button x" hides a part; "hide card window" and the like do nothing here
            if len(w) < 3 or w[2] not in ('button', 'buttons', 'btn', 'btns', 'field', 'fields',
                                          'fld', 'flds', 'part'):
                return ('nop',)
        return ('visible', ObjectParser(self.toks[1:]).parse_all(), False)

    def cmd_show(self):
        if len(self.w) > 2 and self.w[1] == 'window':
            return self.window_cmd('show')
        if len(self.w) > 1 and self.w[1] in ('menubar', 'msg', 'message', 'pattern', 'tool',
                                              'cards', 'all', 'marked'):
            return ('nop',)
        if len(self.w) > 1 and self.w[1] in ('card', 'cd', 'bg', 'bkgnd', 'background') and 'picture' in self.w:
            return ('showpict', True, self.w[1])
        ai = self.idx('at', 1)
        if ai is not None:
            return ('showat', ObjectParser(self.toks[1:ai]).parse_all(), list_value(self.toks[ai + 1:]))
        return ('visible', ObjectParser(self.toks[1:]).parse_all(), True)

    def cmd_lock(self):
        # HyperCard 2's "lock messages" is "set lockMessages to true"
        if 'messages' in self.w:
            return ('set', 'lockmessages', None, ('lit', 'true'))
        return ('lockscreen', True) if 'screen' in self.w else ('nop',)

    def cmd_unlock(self):
        if 'messages' in self.w:
            return ('set', 'lockmessages', None, ('lit', 'false'))
        if 'screen' not in self.w:
            return ('nop',)
        effect = ''
        if 'with' in self.w:
            i = self.w.index('with')
            words = self.w[i + 1:]
            if words and words[0] == 'visual':
                words = words[1:]
            if words and words[0] == 'effect':
                words = words[1:]
            effect = ' '.join(words)
        return ('lockscreen', False, effect)

    def cmd_beep(self):
        return ('beep', self.ex(1) if len(self.toks) > 1 else ('lit', '1'))

    def cmd_answer(self):
        # answer <prompt> [with <button> [or <button> [or <button>]]]
        wi = self.idx('with', 1)
        if not wi:
            return ('answer', self.ex(1), [])
        buttons, start = [], wi + 1
        for i in range(wi + 1, len(self.toks) + 1):
            if i == len(self.toks) or self.w[i] == 'or':
                if i > start:
                    buttons.append(self.ex(start, i))
                start = i + 1
        return ('answer', self.ex(1, wi), buttons)

    def cmd_ask(self):
        return ('answer', self.ex(1), [])

    def cmd_click(self):
        i = self.idx('at', 1)
        return ('click', list_value(self.toks[i + 1:]))

    def cmd_drag(self):
        fi, ti = self.idx('from', 1), self.idx('to', 1)
        return ('drag', list_value(self.toks[fi + 1:ti]), list_value(self.toks[ti + 1:]))

    def cmd_choose(self):
        return ('choose', self.w[1] if len(self.w) > 1 else '')

    def cmd_send(self):
        ti = self.idx('to', 1)
        msg = self.ex(1, ti)
        target = ObjectParser(self.toks[ti + 1:]).parse_all() if ti else None
        return ('sendto', msg, target)

    def cmd_do(self):
        return ('do', self.ex(1))

    def cmd_push(self):
        return ('push', parse_destination(self.toks[1:]) if len(self.toks) > 1 else ('this',))

    def cmd_pop(self):
        return ('pop',)

    def cmd_domenu(self):
        return ('domenu', self.ex(1))

    def cmd_select(self):
        # "select bg button x" / "select me" (before doMenu "Copy Button" or "Clear Button");
        # selecting text or a line does nothing here
        w = self.w
        if len(w) > 1 and (w[1] == 'me' or any(k in w[1:4] for k in ('button', 'btn'))):
            return ('selectpart', ObjectParser(self.toks[1:]).parse_all())
        # text: "select after text of bg field right" (the notebook's pages), "select empty";
        # a chunk ("select line 2 of field x") isn't supported
        if len(w) == 2 and w[1] == 'empty':
            return ('selecttext', 'empty', None)
        i = 1
        mode = 'all'
        if len(w) > i and w[i] in ('after', 'before'):
            mode = w[i]
            i += 1
        if len(w) > i + 1 and w[i] == 'text' and w[i + 1] == 'of':
            i += 2
        if len(w) > i:
            try:
                e = ObjectParser(self.toks[i:]).parse_all()
            except ParseError:
                e = None
            if e is not None and e[0] == 'obj':
                return ('selecttext', mode, e)
        return ('nop',)

    def cmd_type(self):
        return ('type', self.ex(1))

    def cmd_flash(self):
        return ('send', 'flash', ExprParser(self.toks[1:]).parse_list() if len(self.toks) > 1 else [])

    def cmd_find(self):
        return ('nop',)

    def cmd_close(self):
        if len(self.w) > 2 and self.w[1] == 'window':
            return self.window_cmd('close')
        return ('nop',)

    def cmd_open(self):
        return ('nop',)

    def cmd_reset(self):
        return ('nop',)

    def cmd_delete(self):
        return ('delete', ContainerParser(self.toks[1:]).parse())

    def cmd_sort(self):
        return ('nop',)

    def cmd_mark(self):
        return ('nop',)

    def cmd_unmark(self):
        return ('nop',)

    def cmd_start(self):
        if len(self.w) > 2 and self.w[1] == 'using':
            toks = self.toks[2:]
            if toks and toks[0].low == 'stack':
                toks = toks[1:]
            return ('startusing', ExprParser(toks).parse_all(), True)
        raise ParseError('start what?')

    def cmd_stop(self):
        if len(self.w) > 2 and self.w[1] == 'using':
            toks = self.toks[2:]
            if toks and toks[0].low == 'stack':
                toks = toks[1:]
            return ('startusing', ExprParser(toks).parse_all(), False)
        raise ParseError('stop what?')

    def cmd_enable(self):
        return ('set', 'enabled', ObjectParser(self.toks[1:]).parse_all(), ('lit', 'true'))

    def cmd_disable(self):
        return ('set', 'enabled', ObjectParser(self.toks[1:]).parse_all(), ('lit', 'false'))


def list_value(toks):
    """An expression, or a comma list of expressions joined into one value (points, rects)."""
    items = ExprParser(toks).parse_list()
    return items[0] if len(items) == 1 else ('list', items)


def parse_destination(toks):
    """go/push destinations: card id N [of stack x], next card, prev, this card, back, stack "x"..."""
    w = [t.low for t in toks]
    # trailing options that don't change the destination
    for tail in (['without', 'dialog'], ['in', 'a', 'new', 'window'], ['in', 'new', 'window']):
        if w[-len(tail):] == tail:
            toks, w = toks[:-len(tail)], w[:-len(tail)]
    if not w:
        return ('this',)
    if w[0] in ('back', 'home', 'help', 'recent', 'forth'):
        return (w[0],)
    if w and w[0] == 'the':
        toks, w = toks[1:], w[1:]
    # "the first card of this bg" (Spelunx's tree machine): within the current background
    if (len(w) == 5 and w[0] in ('next', 'prev', 'previous', 'first', 'last') and w[1] in ('card', 'cd')
            and w[2] == 'of' and w[3] == 'this' and w[4] in ('bg', 'bkgnd', 'background')):
        return ('rel', w[0][:4] if w[0].startswith('prev') else w[0], 'bgcard')
    if w[0] in ('next', 'prev', 'previous', 'first', 'last', 'this') and (len(w) == 1 or w[1] in ('card', 'cd', 'bg', 'bkgnd', 'background', 'marked')):
        return ('rel', w[0][:4] if w[0].startswith('prev') else w[0], w[1] if len(w) > 1 else 'card')
    if w[0] in ('stack',):
        return ('stack', ExprParser(toks[1:]).parse_all())
    # card/bkgd reference, optionally "of stack <expr>" or "in stack"
    si = None
    for i, x in enumerate(w):
        if x in ('of', 'in') and i + 1 < len(w) and w[i + 1] == 'stack':
            si = i
            break
    stack = ExprParser(toks[si + 2:]).parse_all() if si is not None else None
    ctoks = toks[:si] if si is not None else toks
    # a name built by an expression: go to card "M" & T_MONTH (Spelunx's calendar)
    if (len(ctoks) > 2 and w[0] in ('card', 'cd') and ctoks[1].kind == 'str'
            and ctoks[2].text in ('&', '&&')):
        return ('card', ('obj', 'card', None, ('name', ExprParser(ctoks[1:]).parse_all())), stack)
    target = ObjectParser(ctoks).parse_all()
    return ('card', target, stack)


# ---------------------------------------------------------------- containers

class ContainerParser:
    """Destinations of put/add/delete: variables, chunks of containers, fields, the message box."""
    def __init__(self, toks):
        self.toks = toks

    def parse(self):
        if not self.toks:
            raise ParseError('missing container')
        e = ExprParser(self.toks).parse_all()
        if e[0] in ('var', 'chunk', 'obj', 'msgbox'):
            return e
        raise ParseError(f'not a container: {e[0]}')


# ---------------------------------------------------------------- objects

class ObjectParser:
    def __init__(self, toks):
        self.p = ExprParser(toks)

    def parse_all(self):
        e = self.p.object_ref()
        if e is None:
            e = self.p.parse_all()
        elif self.p.pos != len(self.p.toks):
            raise ParseError('trailing tokens after object')
        return e


# ---------------------------------------------------------------- expressions

BINOPS = [  # lowest precedence first
    ('or',), ('and',),
    ('=', 'is', '<>', '≠', 'contains', 'is in', 'is not', 'is not in', 'is within', 'is not within'),
    ('<', '>', '<=', '>=', '≤', '≥'),
    ('&', '&&'),
    ('+', '-'),
    ('*', '/', 'div', 'mod'),
    ('^',),
]


class ExprParser:
    def __init__(self, toks):
        self.toks = toks
        self.pos = 0

    def peek(self, k=0):
        j = self.pos + k
        return self.toks[j] if j < len(self.toks) else None

    def peekw(self, k=0):
        """The next token as a keyword or operator: a quoted string ("-", "to") is never one."""
        t = self.peek(k)
        if t is None:
            return None
        return '"' + t.low if t.kind == 'str' else t.low

    def take(self):
        t = self.peek()
        if t is None:
            raise ParseError('unexpected end of expression')
        self.pos += 1
        return t

    def expect(self, word):
        t = self.take()
        if t.low != word:
            raise ParseError(f'expected {word}, got {t.text}')

    def parse_all(self):
        if not self.toks:
            raise ParseError('empty expression')
        e = self.expr(0)
        if self.pos != len(self.toks):
            raise ParseError(f'unexpected {self.peek().text!r}')
        return e

    def parse_list(self, allow_empty=False):
        # allow_empty: a message's parameters may be left out ("htVisual "wipe left",,,1,16"),
        # each passing empty, as HyperCard does
        def item():
            if allow_empty and (self.pos >= len(self.toks) or self.peekw() == ','):
                return ('lit', '')
            return self.expr(0)
        out = [item()]
        while self.peekw() == ',':
            self.take()
            out.append(item())
        if self.pos != len(self.toks):
            raise ParseError(f'unexpected {self.peek().text!r}')
        return out

    # precedence climbing
    def expr(self, level):
        if level >= len(BINOPS):
            return self.unary()
        left = self.expr(level + 1)
        while True:
            op = self.match_op(level)
            if op is None:
                return left
            if op.startswith(('is a ', 'isnot a ')):
                left = ('isa', op.split()[-1], left, op.startswith('isnot'))
                continue
            right = self.expr(level + 1)
            left = ('bin', op, left, right)

    def match_op(self, level):
        w0, w1, w2 = self.peekw(), self.peekw(1), self.peekw(2)
        ops = BINOPS[level]
        if w0 is None:
            return None
        if level == 2:
            if w0 == 'is':
                if w1 == 'not' and w2 in ('in', 'within'):
                    self.pos += 3
                    return 'is not ' + w2
                if w1 in ('a', 'an') or (w1 == 'not' and w2 in ('a', 'an')):
                    neg = w1 == 'not'
                    self.pos += 3 if neg else 2
                    typ = self.take().low
                    return ('isnot a ' if neg else 'is a ') + typ
                if w1 == 'not':
                    self.pos += 2
                    return '<>'
                if w1 in ('in', 'within'):
                    self.pos += 2
                    return 'is ' + w1
                self.pos += 1
                return '='
            if w0 in ('=', '<>', '≠', 'contains'):
                self.pos += 1
                return {'≠': '<>'}.get(w0, w0)
            return None
        if level == 3:
            if w0 in ('<', '>') and w1 == '=' :
                self.pos += 2
                return w0 + '='
            if w0 == '<' and w1 == '>':
                self.pos += 2
                return '<>'
            if w0 in ops:
                self.pos += 1
                return {'≤': '<=', '≥': '>='}.get(w0, w0)
            return None
        if w0 in ops:
            self.pos += 1
            return w0
        return None

    def factor(self):
        """One value, as HyperCard reads an object's name or number, or what "of" applies to:
        "card field theTime * 60" multiplies the field's contents (Spelunx's thunder timer)."""
        return self.unary()

    def unary(self):
        w = self.peekw()
        if w == '-':
            self.take()
            return ('un', '-', self.unary())
        if w == 'not':
            self.take()
            return ('un', 'not', self.expr(2))
        return self.primary()

    def primary(self):
        t = self.peek()
        if t is None:
            raise ParseError('unexpected end of expression')
        if t.kind == 'str':
            self.take()
            return ('lit', t.text)
        if t.kind == 'num':
            self.take()
            return ('lit', t.text)
        if t.text == '(':
            self.take()
            e = self.expr(0)
            if self.peekw() != ')':
                raise ParseError('missing )')
            self.take()
            return e
        if t.kind != 'word':
            raise ParseError(f'unexpected {t.text!r}')
        w = t.low

        if w == 'there' and self.peekw(1) == 'is':
            self.pos += 2
            neg = self.peekw() == 'not'
            if neg:
                self.take()
            if self.peekw() in ('a', 'an'):
                self.take()
            what = self.object_ref()
            if what is None:
                kind = self.take().low
                what = ('thing', kind, self.expr(6) if self.peek() is not None else ('lit', ''))
            return ('there', what, neg)
        # chunk expressions
        chunk = self.chunk_expr()
        if chunk is not None:
            return chunk
        # "the number of X in/of Y"
        if w == 'the' or w in ('number',):
            r = self.the_expr()
            if r is not None:
                return r
        # property without "the": "hilite of bg button x", "short name of me"
        if w in PROPS and self.peekw(1) in ('of', 'name', 'id', 'number'):
            r = self.prop_without_the()
            if r is not None:
                return r
        # a one-argument function without "the": "length of it" (the 1991 CD's CO.Hard Disk
        # reads what you type that way)
        if w in UNARY_FUNCS and self.peekw(1) == 'of':
            self.take()
            self.take()
            return ('call', w, [self.factor()])
        # objects as values (contents of fields, names...)
        obj = self.object_ref()
        if obj is not None:
            return obj
        if w in CONSTANTS and self.peekw(1) != '(':
            self.take()
            return ('lit', CONSTANTS[w])
        if w in ('me', 'target'):
            self.take()
            return ('obj', w, None, None)
        if w in ('msg', 'message') and self.peekw(1) in ('box', 'window', None):
            self.take()
            if self.peekw() in ('box', 'window'):
                self.take()
            return ('msgbox',)
        # function call name(args)
        if self.peekw(1) == '(':
            self.take()
            self.take()
            args = []
            if self.peekw() != ')':
                args.append(self.expr(0))
                while self.peekw() == ',':
                    self.take()
                    args.append(self.expr(0))
            if self.peekw() != ')':
                raise ParseError('missing ) in call')
            self.take()
            return ('call', w, args)
        self.take()
        return ('var', w)

    def the_expr(self):
        start = self.pos
        if self.peekw() == 'the':
            self.take()
        w = self.peekw()
        if w is None:
            self.pos = start
            return None
        # the number of <objects/chunks> [in|of <expr>]
        if w == 'number' and self.peekw(1) == 'of' and (self.peekw(2) in CHUNKS or self.peekw(2) in PLURALS or
                                                          self.peekw(2) in OBJECTS and self.peekw(3) in PLURALS):
            # a count ("the number of cards in..."); otherwise "the number of <object>" is the
            # object's number property (CO.21's bells: put the number of the target into pitch)
            self.pos += 2
            what = self.peekw()
            if what in CHUNKS:
                self.take()
                self.expect_any(('in', 'of'))
                return ('count', CHUNKS[what], self.expr(4))
            layer = None
            if what in ('card', 'cd', 'background', 'bkgnd', 'bg') and self.peekw(1) in ('buttons', 'btns', 'fields', 'flds'):
                layer = OBJECTS[what]
                self.take()
                what = self.peekw()
            if what in OBJECTS:
                self.take()
                scope = None
                if self.peekw() in ('in', 'of'):
                    self.take()
                    scope = self.expr(4)
                return ('countobj', OBJECTS[what], layer, scope)
            self.pos = start
            return None
        # ordinal forms handled by chunk_expr; here: properties and functions
        mods = []
        while w in ('short', 'long', 'abbreviated', 'abbrev', 'abbr', 'english'):
            mods.append(self.take().low)
            w = self.peekw()
        name = self.take().low
        # "of" belongs to properties and one-argument functions; "the sound of x" is not a
        # thing, so in "item last word of the sound of x" the "of x" belongs to the item.
        takes_of = name in PROPS or name in UNARY_FUNCS or name not in THE_FUNCS or mods
        if self.peekw() in ('of', 'in') and takes_of and name not in ('mouse',):
            self.take()
            if name in UNARY_FUNCS:
                return ('call', name, [self.factor()])
            obj = self.object_ref()
            if obj is None:
                obj = self.factor()
            return ('prop', (' '.join(mods + [name])), obj)
        if self.pos - start >= 1 and (name in THE_FUNCS or start != self.pos - 1 or True):
            if self.toks[start].low != 'the':
                # bare word without "the": not ours
                self.pos = start
                return None
            return ('prop', ' '.join(mods + [name]), None)
        self.pos = start
        return None

    def prop_without_the(self):
        start = self.pos
        mods = []
        while self.peekw() in ('short', 'long', 'abbreviated', 'abbrev', 'abbr') and self.peekw(1) in ('name', 'id', 'number'):
            mods.append(self.take().low)
        name = self.take().low
        if self.peekw() != 'of':
            self.pos = start
            return None
        self.take()
        obj = self.object_ref()
        if obj is None:
            obj = self.factor()
        return ('prop', ' '.join(mods + [name]), obj)

    def expect_any(self, words):
        t = self.take()
        if t.low not in words:
            raise ParseError(f'expected {"/".join(words)}')

    def chunk_expr(self):
        """[the] (ordinal|<chunk> <expr> [to <expr>]) of <expr>."""
        start = self.pos
        if self.peekw() == 'the':
            self.take()
        w = self.peekw()
        sel = None
        if w in ORDINALS and self.peekw(1) in CHUNKS:
            self.take()
            ctype = CHUNKS[self.take().low]
            sel = ('ord', ORDINALS[w])
        elif w in CHUNKS and self.peek(1) is not None and self.peekw(1) not in ('of', 'in'):
            ctype = CHUNKS[self.take().low]
            # not a chunk when no expression follows: a variable named like one ("item 1 of
            # word * 38", Spelunx's WordToLoc, whose parameter is "word")
            try:
                a = self.expr(5)
                b = None
                if self.peekw() == 'to':
                    self.take()
                    b = self.expr(5)
            except ParseError:
                self.pos = start
                return None
            sel = ('range', a, b)
        else:
            self.pos = start
            return None
        if self.peekw() not in ('of', 'in'):
            self.pos = start
            return None
        self.take()
        # chunks nest: "char 1 of word 2 of x"
        inner = self.chunk_expr()
        if inner is None:
            inner = self.object_ref() or self.factor()
        return ('chunk', ctype, sel, inner)

    def object_ref(self):
        """[card|bkgnd] button|field <id N | "name" | N | ordinal>, card/bkgd refs, me."""
        start = self.pos
        w = self.peekw()
        if w == 'the':
            self.take()
            w = self.peekw()
        ordinal = None
        if w in ORDINALS and self.peekw(1) in OBJECTS:
            ordinal = ORDINALS[self.take().low]
            w = self.peekw()
        if w == 'this' and self.peekw(1) in OBJECTS:
            self.take()
            kind = OBJECTS[self.take().low]
            return ('obj', kind, None, ('this',))
        if w in ('next', 'prev', 'previous') and self.peekw(1) in OBJECTS:
            self.take()
            kind = OBJECTS[self.take().low]
            return ('obj', kind, None, ('rel', w[:4]))
        if w in ('card', 'cd') and self.peekw(1) == 'window':
            # the card window: the player's is the screen's top-left 512x342
            self.take()
            self.take()
            return ('win', ('lit', 'card window'))
        if w == 'window' and self.peekw(1) is not None and ordinal is None:
            # a picture window by name: window "ocean-M", window (N_PLANET & "-" & DEPTH)
            self.take()
            return ('win', self.factor())
        layer = None
        if w in ('card', 'cd', 'background', 'bkgnd', 'bg', 'bkgd') and self.peekw(1) in ('button', 'btn', 'field', 'fld', 'part'):
            layer = OBJECTS[self.take().low]
            w = self.peekw()
        if w not in OBJECTS or OBJECTS[w] in ('window', 'menu'):
            self.pos = start
            return None
        kind = OBJECTS[self.take().low]
        if ordinal is not None:
            return ('obj', kind, layer, ('num', ('lit', str(ordinal))))
        nw = self.peekw()
        if nw is None:
            if kind in ('card', 'bkgd'):
                return ('obj', kind, layer, ('this',))
            self.pos = start
            return None
        if nw == 'id':
            self.take()
            return ('obj', kind, layer, ('id', self.factor()))
        if nw in ('of', 'in', 'to', ',', ')', 'then', 'is', '=', '&', '&&', 'with', 'and', 'or'):
            if kind in ('card', 'bkgd'):
                return ('obj', kind, layer, ('this',))
            self.pos = start
            return None
        t = self.peek()
        if t.kind == 'str':
            self.take()
            ref = ('name', ('lit', t.text))
        else:
            ref = ('num', self.factor())
        obj = ('obj', kind, layer, ref)
        if kind in ('button', 'field') and self.peekw() in ('of', 'in') and self.peekw(1) in ('card', 'cd', 'background', 'bkgnd', 'bg'):
            self.take()
            obj = ('obj', kind, layer, ref, self.object_ref())
        return obj


def parse(script_text):
    return Parser(script_text).parse()
