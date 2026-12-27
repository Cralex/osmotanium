"""Compile parsed HyperTalk (hypertalk.py trees) into bytecode for the player's VM (vmspec.py)."""
from dataclasses import dataclass, field

from . import hypertalk, vmspec
from .vmspec import OP

BIN_INDEX = {op: i for i, op in enumerate(vmspec.BINOPS)}
FUNC_INDEX = {f: i for i, f in enumerate(vmspec.FUNCTIONS)}
CMD_INDEX = {c: i for i, c in enumerate(vmspec.COMMANDS)}
PROP_INDEX = {p: i for i, p in enumerate(vmspec.PROPERTIES)}
CHUNK_INDEX = {c: i for i, c in enumerate(vmspec.CHUNK_TYPES)}
KIND_INDEX = {k: i for i, k in enumerate(vmspec.OBJ_KINDS)}
LAYER_INDEX = {'default': 0, None: 0, 'card': 1, 'bkgd': 2}
PREP_INDEX = {'into': 0, 'after': 1, 'before': 2, 'delete': 3}

# "the X" names that are functions rather than properties
THE_FUNCTION_NAMES = {'ticks': 'ticks', 'tick': 'ticks', 'seconds': 'seconds', 'secs': 'seconds',
                      'sec': 'seconds', 'time': 'time', 'date': 'date', 'mouse': 'mouse',
                      'mouseloc': 'mouseloc', 'mouseh': 'mouseh', 'mousev': 'mousev',
                      'mouseclick': 'mouseclick', 'sound': 'sound', 'result': 'result',
                      'clickloc': 'clickloc', 'clickh': 'clickh', 'clickv': 'clickv',
                      'commandkey': 'commandkey', 'cmdkey': 'commandkey', 'optionkey': 'optionkey',
                      'shiftkey': 'shiftkey', 'paramcount': 'paramcount', 'params': 'params',
                      'screenrect': 'screenrect', 'tool': 'tool', 'version': 'version',
                      'long version': 'longversion', 'short date': 'date', 'long date': 'longdate',
                      'abbrev date': 'abbrevdate', 'abbreviated date': 'abbrevdate', 'abbr date': 'abbrevdate',
                      'abbr date': 'date', 'short time': 'time', 'long time': 'time',
                      'target': 'target', 'short target': 'shorttarget', 'long target': 'target',
                      'systemversion': 'systemversion', 'heapspace': 'heapspace',
                      'selectedloc': 'selectedloc', 'selectedtext': 'selectedtext', 'stacksinuse': 'stacksinuse',
                      'stackspace': 'heapspace', 'diskspace': 'heapspace', 'freesize': 'heapspace'}


class CompileError(Exception):
    pass


@dataclass
class HandlerCode:
    message: int        # message id
    is_function: bool
    addr: int           # entry point in Code.ints
    nparams: int
    local_names: list   # const ids of local variable names (params first, then 'it', ...)


@dataclass
class Code:
    """Game-wide code and tables, shared by all compiled scripts."""
    ints: list = field(default_factory=list)
    consts: list = field(default_factory=list)
    const_ids: dict = field(default_factory=dict)
    globals: dict = field(default_factory=dict)     # name -> slot
    messages: dict = field(default_factory=dict)    # name -> id
    unsupported: list = field(default_factory=list)  # (where, text)
    clip_for_notes: object = None   # callback(sound name, tempo, notes) -> clip slot or None
    clips_for_any_voice: object = None   # callback(tempo, notes) -> [(voice, slot)] or None
    want_pitches: object = None   # callback(voice): it is played at notes computed at run time

    def const(self, s):
        s = str(s)
        if s not in self.const_ids:
            self.const_ids[s] = len(self.consts)
            self.consts.append(s)
        return self.const_ids[s]

    def message(self, name):
        name = name.lower()
        if name not in self.messages:
            self.messages[name] = len(self.messages)
        return self.messages[name]

    def global_slot(self, name):
        if name not in self.globals:
            self.globals[name] = len(self.globals)
        return self.globals[name]


def compile_script(code, script_text, where=''):
    """Compile one object's script; returns [HandlerCode]."""
    parsed = hypertalk.parse(script_text)
    for u in parsed.unknown:
        if u[2] != 'statement outside handler':
            code.unsupported.append((where, u[1]))
    return [HandlerCompiler(code, h, where).compile() for h in parsed.handlers]


class HandlerCompiler:
    def __init__(self, code, handler, where):
        self.c = code
        self.h = handler
        self.where = where
        self.locals = {}
        self.local_order = []
        self.globals = set()
        self.known = {}          # variable -> literal value it must have here
        self.loops = []          # [(continue_target or None, [break patch positions], [continue patches])]
        for p in handler.params:
            self.local(p)
        self.local('it')
        self._scan_globals(handler.body)

    # -- helpers ---------------------------------------------------------
    def _scan_globals(self, stmts):
        for s in stmts:
            if s[0] == 'global':
                self.globals.update(s[1])
            elif s[0] == 'if':
                self._scan_globals(s[2])
                self._scan_globals(s[3])
            elif s[0] == 'repeat':
                self._scan_globals(s[2])

    def local(self, name):
        if name not in self.locals:
            self.locals[name] = len(self.local_order)
            self.local_order.append(name)
        return self.locals[name]

    def emit(self, op, *args):
        if len(args) != vmspec.NARGS[OP[op]]:
            raise CompileError(f'{op} takes {vmspec.NARGS[OP[op]]} operands')
        self.c.ints.append(OP[op])
        self.c.ints.extend(args)
        return len(self.c.ints) - 1     # position of the last operand (for patching jumps)

    def here(self):
        return len(self.c.ints)

    def patch(self, pos, target):
        self.c.ints[pos] = target

    def pushc(self, s):
        self.emit('PUSHC', self.c.const(s))

    def unsupported(self, text):
        self.c.unsupported.append((self.where, text))

    # -- handler ---------------------------------------------------------
    def compile(self):
        addr = self.here()
        for s in self.h.body:
            self.stmt(s)
        self.emit('RETV')
        return HandlerCode(self.c.message(self.h.name), self.h.kind == 'function', addr,
                           len(self.h.params), [self.c.const(n) for n in self.local_order])

    # -- statements ------------------------------------------------------
    def stmts(self, ss):
        for s in ss:
            self.stmt(s)

    def stmt(self, s):
        k = s[0]
        m = getattr(self, 's_' + k, None)
        if m is None:
            self.unsupported(f'statement {k}')
            return
        m(s)

    def s_nop(self, s):
        pass

    def s_unknown(self, s):
        pass    # already reported by the parser

    def s_global(self, s):
        pass

    def s_put(self, s):
        _, value, prep, container = s
        if prep == 'msg':
            self.expr(value)
            self.emit('CMD', CMD_INDEX['msgbox'], 1)
            return
        self.store(container, lambda: self.expr(value), prep)

    def s_arith(self, s):
        _, op, value, container = s
        binop = {'+': '+', '-': '-', '*': '*', '/': '/'}[op]

        def newval():
            self.expr(container)
            self.expr(value)
            self.emit('BIN', BIN_INDEX[binop])
        self.store(container, newval, 'into')

    def s_delete(self, s):
        # a chunk goes with its delimiter (CHUNKREP's delete); anything else is emptied
        prep = 'delete' if s[1][0] == 'chunk' else 'into'
        self.store(s[1], lambda: self.pushc(''), prep)

    def s_set(self, s):
        _, prop, obj, value = s
        prop = vmspec.PROP_ALIASES.get(prop, prop)
        if prop not in PROP_INDEX:
            self.unsupported(f'set {prop}')
            return
        if obj is None:
            self.pushc('')
        else:
            self.objref(obj)
        self.expr(value)
        self.emit('SETPROP', PROP_INDEX[prop])

    def s_if(self, s):
        _, cond, then_b, else_b, _n = s
        self.expr(cond)
        jf = self.emit('JF', 0)
        # inside "if v is "Drum" then", v is known to be "Drum" (used to pick a tune's voice)
        known = None
        if cond[0] == 'bin' and cond[1] == '=' and cond[2][0] == 'var' and cond[3][0] == 'lit':
            known = cond[2][1]
            saved = self.known.get(known)
            self.known[known] = cond[3][1]
        self.stmts(then_b)
        if known is not None:
            if saved is None:
                del self.known[known]
            else:
                self.known[known] = saved
        if else_b:
            jend = self.emit('JMP', 0)
            self.patch(jf, self.here())
            self.stmts(else_b)
            self.patch(jend, self.here())
        else:
            self.patch(jf, self.here())

    def s_repeat(self, s):
        _, form, body, _n = s
        kind = form[0]
        breaks, conts = [], []
        if kind == 'forever':
            top = self.here()
            self.loops.append((breaks, conts))
            self.stmts(body)
            cont = self.here()
            self.emit('JMP', top)
        elif kind in ('while', 'until'):
            top = self.here()
            self.expr(form[1])
            if kind == 'until':
                self.emit('UN', vmspec.UNOPS.index('not'))
            breaks.append(self.emit('JF', 0))
            self.loops.append((breaks, conts))
            self.stmts(body)
            cont = self.here()
            self.emit('JMP', top)
        elif kind == 'times':
            counter = self.local(f'#count{self.here()}')
            limit = self.local(f'#limit{self.here()}')
            self.expr(form[1])
            self.emit('STOREL', limit)
            self.pushc('1')
            self.emit('STOREL', counter)
            top = self.here()
            self.emit('PUSHL', counter)
            self.emit('PUSHL', limit)
            self.emit('BIN', BIN_INDEX['<='])
            breaks.append(self.emit('JF', 0))
            self.loops.append((breaks, conts))
            self.stmts(body)
            cont = self.here()
            self.emit('PUSHL', counter)
            self.pushc('1')
            self.emit('BIN', BIN_INDEX['+'])
            self.emit('STOREL', counter)
            self.emit('JMP', top)
        elif kind == 'with':
            _, var, start, end, down = form
            limit = self.local(f'#limit{self.here()}')
            self.expr(end)
            self.emit('STOREL', limit)
            self.expr(start)
            self.store_var(var)
            top = self.here()
            self.load_var(var)
            self.emit('PUSHL', limit)
            self.emit('BIN', BIN_INDEX['>=' if down else '<='])
            breaks.append(self.emit('JF', 0))
            self.loops.append((breaks, conts))
            self.stmts(body)
            # the last pass leaves the variable at the end value, as HyperCard does (Spelunx's
            # telescope coordinates click at the column its motor loop ended on)
            cont = self.here()
            self.load_var(var)
            self.emit('PUSHL', limit)
            self.emit('BIN', BIN_INDEX['>' if down else '<'])
            breaks.append(self.emit('JF', 0))
            self.load_var(var)
            self.pushc('1')
            self.emit('BIN', BIN_INDEX['-' if down else '+'])
            self.store_var(var)
            self.emit('JMP', top)
        else:
            raise CompileError(f'repeat {kind}')
        end = self.here()
        self.loops.pop()
        for p in breaks:
            self.patch(p, end)
        for p in conts:
            self.patch(p, cont)

    def s_exit(self, s):
        what = s[1]
        if what == 'repeat':
            if not self.loops:
                return
            self.loops[-1][0].append(self.emit('JMP', 0))
        elif what in ('to',):
            self.emit('EXITALL')
        else:
            self.emit('RETV')

    def s_next(self, s):
        if s[1] == 'repeat' and self.loops:
            self.loops[-1][1].append(self.emit('JMP', 0))

    def s_pass(self, s):
        self.emit('PASS')

    def s_return(self, s):
        self.expr(s[1])
        self.emit('RET')

    def s_send(self, s):
        _, name, args = s
        for a in args:
            self.expr(a)
        self.emit('SEND', self.c.message(name), len(args))

    def s_sendto(self, s):
        _, msg, target = s
        # SENDDYN: pop args (none here), pop target ("" = me), pop message text
        self.expr(msg)
        if target is None:
            self.pushc('')
        else:
            self.objref(target)
        self.emit('SENDDYN', 0)

    def s_go(self, s):
        dest = s[1]
        t = dest[0]
        if t == 'this':
            self.emit('GO', vmspec.GO_THIS)
        elif t == 'rel':
            which = {'next': vmspec.GO_NEXT, 'prev': vmspec.GO_PREV, 'first': vmspec.GO_FIRST,
                     'last': vmspec.GO_LAST, 'this': vmspec.GO_THIS}[dest[1]]
            if dest[2] == 'bgcard':
                which = {'next': vmspec.GO_NEXTBG, 'prev': vmspec.GO_PREVBG, 'first': vmspec.GO_FIRSTBG,
                         'last': vmspec.GO_LASTBG}[dest[1]]
            self.emit('GO', which)
        elif t in ('back', 'recent', 'forth'):
            self.emit('GO', vmspec.GO_BACK)
        elif t in ('home', 'help'):
            self.emit('GO', vmspec.GO_HOME)
        elif t == 'stack':
            self.expr(dest[1])
            self.emit('GO', vmspec.GO_STACK)
        elif t == 'card':
            _, target, stack = dest
            # pops: stack name, kind, reftype, ref value
            if stack is None:
                self.pushc('')
            else:
                self.expr(stack)
            if target[0] != 'obj' or target[1] not in ('card', 'bkgd'):
                # "go to <expr>": a card name or number held in a variable
                self.pushc(KIND_INDEX['card'])
                self.pushc(vmspec.REF_ANY)
                self.expr(target)
            else:
                kind, ref = target[1], target[3]
                self.pushc(KIND_INDEX[kind])
                self.ref_value(ref)
            self.emit('GO', vmspec.GO_CARD)
        else:
            self.unsupported(f'go {t}')

    def s_visual(self, s):
        self.pushc(s[1])
        self.emit('CMD', CMD_INDEX['visual'], 1)

    def s_play(self, s):
        _, snd, tempo, notes = s
        if snd is None:
            self.pushc('')
            self.emit('CMD', CMD_INDEX['play'], 1)
            return
        # a literal voice name, or an unassigned local (which evaluates to its own name)
        voice = snd[1] if snd[0] == 'lit' else snd[1] if snd[0] == 'var' and snd[1] not in self.globals else None
        if snd[0] == 'var' and snd[1] in self.known:
            voice = self.known[snd[1]]
        if isinstance(notes, tuple) or isinstance(tempo, tuple):
            # a note or tempo computed at run time: played as "do play voice tempo n <note>",
            # which queues a pre-rendered single-note clip (see export.add_do_notes and
            # add_pitch_clips)
            if voice is not None:
                if self.c.want_pitches:
                    self.c.want_pitches(voice)
                self.pushc(f'play {voice} tempo ')
                if isinstance(tempo, tuple):
                    self.expr(tempo[1])
                else:
                    self.pushc(tempo or '200')
                self.emit('BIN', BIN_INDEX['&'])
                self.pushc(' ')
                self.emit('BIN', BIN_INDEX['&'])
                if isinstance(notes, tuple):
                    self.expr(notes[1])
                else:
                    self.pushc(notes)
                self.emit('BIN', BIN_INDEX['&'])
                self.emit('CMD', CMD_INDEX['do'], 1)
                return
            notes = '' if isinstance(notes, tuple) else notes
            tempo = None if isinstance(tempo, tuple) else tempo
        if (tempo or notes) and voice is not None and self.c.clip_for_notes:
            slot = self.c.clip_for_notes(voice, tempo, notes)
            if slot is not None:
                self.pushc(slot)
                self.emit('PLAYCLIP')
                return
        if (tempo or notes) and self.c.clips_for_any_voice and snd[0] == 'var' and snd[1] not in self.known:
            # the voice is computed (e.g. "play instru tempo 800 d7" with instru a parameter):
            # render the tune for each voice the script could mean; pick one at run time
            table = self.c.clips_for_any_voice(tempo, notes)
            if table:
                self.expr(snd)
                self.pushc('|' + ''.join(f'{v}={sl}|' for v, sl in table))
                self.emit('PLAYVOICE')
                return
        self.expr(snd)
        self.emit('CMD', CMD_INDEX['play'], 1)

    def s_wait(self, s):
        _, mode, e = s
        if mode in ('ticks', 'seconds'):
            self.expr(e)
            if mode == 'seconds':
                self.pushc('60')
                self.emit('BIN', BIN_INDEX['*'])
            self.emit('CMD', CMD_INDEX['wait'], 1)
            return
        top = self.here()
        self.expr(e)
        if mode == 'until':
            self.emit('UN', vmspec.UNOPS.index('not'))
        jend = self.emit('JF', 0)
        self.pushc('1')
        self.emit('CMD', CMD_INDEX['wait'], 1)
        self.emit('JMP', top)
        self.patch(jend, self.here())

    def s_visible(self, s):
        _, obj, flag = s
        self.objref(obj)
        self.emit('CMD', CMD_INDEX['show' if flag else 'hide'], 1)

    def s_selecttext(self, s):
        _, mode, obj = s
        if obj is None:
            self.pushc('')
        else:
            self.objref(obj)
        self.pushc(mode)
        self.emit('CMD', CMD_INDEX['selecttext'], 2)

    def s_selectpart(self, s):
        self.objref(s[1])
        self.emit('CMD', CMD_INDEX['select'], 1)

    def s_showat(self, s):
        self.objref(s[1])
        self.expr(s[2])
        self.emit('CMD', CMD_INDEX['showat'], 2)

    def s_showpict(self, s):
        _, flag, layer = s
        self.pushc('bkgd' if layer in ('bg', 'bkgnd', 'background') else 'card')
        self.pushc('true' if flag else 'false')
        self.emit('CMD', CMD_INDEX['showpict'], 2)

    def s_lockscreen(self, s):
        if s[1]:
            self.emit('CMD', CMD_INDEX['lockscreen'], 0)
        else:
            self.pushc(s[2] if len(s) > 2 else '')
            self.emit('CMD', CMD_INDEX['unlockscreen'], 1)

    def _cmd(self, name, args):
        for a in args:
            self.expr(a)
        self.emit('CMD', CMD_INDEX[name], len(args))

    def s_beep(self, s):
        self._cmd('beep', [s[1]])

    def s_answer(self, s):
        # the player shows the dialog and sets the result to the button chosen; it goes into it
        self._cmd('answer', [s[1]] + list(s[2]))
        self.emit('CALLB', FUNC_INDEX['result'], 0)
        self.emit('STOREL', self.local('it'))

    def s_click(self, s):
        self._cmd('click', [s[1]])

    def s_drag(self, s):
        self._cmd('drag', [s[1], s[2]])

    def s_choose(self, s):
        self.pushc(s[1])
        self.emit('CMD', CMD_INDEX['choose'], 1)

    def s_do(self, s):
        self._cmd('do', [s[1]])

    def s_push(self, s):
        self.emit('CMD', CMD_INDEX['push'], 0)

    def s_pop(self, s):
        self.emit('CMD', CMD_INDEX['pop'], 0)

    def s_domenu(self, s):
        self._cmd('domenu', [s[1]])

    def s_startusing(self, s):
        self._cmd('startusing' if s[2] else 'stopusing', [s[1]])

    def s_type(self, s):
        self._cmd('type', [s[1]])

    # -- containers --------------------------------------------------------
    def store(self, container, emit_value, prep):
        """Emit code storing emit_value() into container with prep (into/after/before)."""
        k = container[0]
        if k == 'var':
            name = container[1]
            if prep == 'into':
                emit_value()
            elif prep == 'after':
                self.load_var(name)
                emit_value()
                self.emit('BIN', BIN_INDEX['&'])
            else:
                emit_value()
                self.load_var(name)
                self.emit('BIN', BIN_INDEX['&'])
            self.store_var(name)
        elif k == 'obj':
            self.objref(container)
            emit_value()
            self.emit('PUTCONT', PREP_INDEX[prep])
        elif k == 'chunk':
            _, ctype, sel, inner = container

            def new_inner():
                self.value_of(inner)
                form = self.selector(sel)
                emit_value()
                self.emit('CHUNKREP', CHUNK_INDEX[ctype], form, PREP_INDEX[prep])
            self.store(inner, new_inner, 'into')
        elif k == 'msgbox':
            emit_value()
            self.emit('CMD', CMD_INDEX['msgbox'], 1)
        else:
            self.unsupported(f'store into {k}')

    def load_var(self, name):
        if name in self.globals:
            self.emit('PUSHG', self.c.global_slot(name))
        else:
            self.emit('PUSHL', self.local(name))

    def store_var(self, name):
        if name in self.globals:
            self.emit('STOREG', self.c.global_slot(name))
        else:
            self.emit('STOREL', self.local(name))

    # -- expressions -------------------------------------------------------
    def value_of(self, e):
        """Value of an expression; object references yield their contents."""
        self.expr(e)

    def expr(self, e):
        k = e[0]
        if k == 'lit':
            self.pushc(e[1])
        elif k == 'var':
            self.load_var(e[1])
        elif k == 'bin':
            _, op, a, b = e
            self.expr(a)
            self.expr(b)
            self.emit('BIN', BIN_INDEX[op])
        elif k == 'un':
            self.expr(e[2])
            self.emit('UN', vmspec.UNOPS.index(e[1]))
        elif k == 'list':
            # "a, b, c" as one value: a & "," & b & "," & c
            for i, item in enumerate(e[1]):
                if i:
                    self.pushc(',')
                    self.emit('BIN', BIN_INDEX['&'])
                self.expr(item)
                if i:
                    self.emit('BIN', BIN_INDEX['&'])
        elif k == 'chunk':
            _, ctype, sel, inner = e
            self.value_of(inner)
            form = self.selector(sel)
            self.emit('CHUNK', CHUNK_INDEX[ctype], form)
        elif k == 'count':
            self.expr(e[2])
            self.emit('COUNT', CHUNK_INDEX[e[1]])
        elif k == 'countobj':
            _, kind, layer, scope = e
            self.pushc(kind)
            self.pushc(layer or '')
            n = 2
            if scope is not None:
                self.expr(scope)
                n = 3
            self.emit('CALLB', FUNC_INDEX['number'], n)
        elif k == 'call':
            _, name, args = e
            for a in args:
                self.expr(a)
            if name in FUNC_INDEX:
                self.emit('CALLB', FUNC_INDEX[name], len(args))
            else:
                self.emit('CALLFN', self.c.message(name), len(args))
        elif k == 'prop':
            self.prop(e)
        elif k == 'obj':
            self.objref(e)
            self.emit('GETCONT')
        elif k == 'msgbox':
            # the message box's contents (msgtext is internal: no script calls it by name)
            self.emit('CALLB', FUNC_INDEX['msgtext'], 0)
        elif k == 'isa':
            _, typ, inner, neg = e
            self.expr(inner)
            self.pushc(typ)
            self.emit('CALLB', FUNC_INDEX['isa'], 2)
            if neg:
                self.emit('UN', vmspec.UNOPS.index('not'))
        elif k == 'there':
            _, what, neg = e
            if what[0] == 'win':
                what = ('thing', 'window', what[1])
            if what[0] == 'obj' and what[1] != 'stack':
                self.objref(what)
                self.pushc('')
                self.emit('BIN', BIN_INDEX['<>'])
            elif what[0] == 'obj':
                # there is a stack "x": ask the player (stacks are known at run time)
                self.pushc('stack')
                if what[3][0] in ('name', 'num', 'id'):
                    self.expr(what[3][1])
                else:
                    self.pushc('')
                self.emit('CALLB', FUNC_INDEX['there'], 2)
            else:
                # ('thing', kind, expr): file, menu, window, menuitem...
                self.pushc(what[1])
                self.expr(what[2])
                self.emit('CALLB', FUNC_INDEX['there'], 2)
            if neg:
                self.emit('UN', vmspec.UNOPS.index('not'))
        elif k == 'unknown':
            self.pushc('')
        else:
            self.unsupported(f'expression {k}')
            self.pushc('')

    def prop(self, e):
        _, name, obj = e
        if obj is None:
            if name in THE_FUNCTION_NAMES:
                self.emit('CALLB', FUNC_INDEX[THE_FUNCTION_NAMES[name]], 0)
                return
            pname = vmspec.PROP_ALIASES.get(name, name)
            if pname in PROP_INDEX:
                self.pushc('')
                self.emit('GETPROP', PROP_INDEX[pname])
                return
            self.unsupported(f'the {name}')
            self.pushc('')
            return
        if name in ('random',):     # "the random of N"
            self.expr(obj)
            self.emit('CALLB', FUNC_INDEX['random'], 1)
            return
        pname = vmspec.PROP_ALIASES.get(name, name)
        if pname not in PROP_INDEX:
            self.unsupported(f'property {name}')
            self.pushc('')
            return
        if obj[0] in ('obj', 'win') or (obj[0] == 'prop' and obj[1] in ('target', 'long target') and obj[2] is None):
            self.objref(obj)
        else:
            # "the name of x" where x holds an object description: resolve at run time
            self.expr(obj)
        self.emit('GETPROP', PROP_INDEX[pname])

    def selector(self, sel):
        """Push chunk selector operands; return form (1 = single, 2 = range)."""
        if sel[0] == 'ord':
            self.pushc(sel[1])
            return 1
        _, a, b = sel
        self.expr(a)
        if b is None:
            return 1
        self.expr(b)
        return 2

    def ref_value(self, ref):
        """Push reftype then the ref value (for GO)."""
        t = ref[0]
        if t == 'this':
            self.pushc(vmspec.REF_THIS)
            self.pushc('')
        elif t == 'id':
            self.pushc(vmspec.REF_ID)
            self.expr(ref[1])
        elif t == 'name':
            self.pushc(vmspec.REF_NAME)
            self.expr(ref[1])
        elif t == 'num':
            self.pushc(vmspec.REF_ANY)
            self.expr(ref[1])
        elif t == 'rel':
            self.pushc(vmspec.REF_NEXT if ref[1] == 'next' else vmspec.REF_PREV)
            self.pushc('')
        else:
            raise CompileError(f'ref {t}')

    def objref(self, o):
        if o[0] == 'win':
            # a picture window: the player knows it as "window:<name>"
            self.pushc('window:')
            self.expr(o[1])
            self.emit('BIN', BIN_INDEX['&'])
            return
        if o[0] == 'prop' and o[1] in ('target', 'long target') and o[2] is None:
            # "the id of the target", "hide the target": the object itself, not its name (the
            # Cave Builder's many buttons named "0,LT" all resolved to the first)
            self.emit('OBJTARGET')
            return
        if o[0] != 'obj':
            # an expression naming an object (e.g. "the target" stored in a variable)
            self.expr(o)
            return
        kind = o[1]
        if kind == 'me':
            self.emit('OBJME')
            return
        if kind == 'target':
            self.emit('OBJTARGET')
            return
        layer, ref = o[2], o[3]
        owner = o[4] if len(o) > 4 else None
        if owner is not None:
            self.objref(owner)
        t = ref[0]
        reftype = {'this': vmspec.REF_THIS, 'id': vmspec.REF_ID, 'name': vmspec.REF_NAME,
                   'num': vmspec.REF_ANY}.get(t)
        if t == 'rel':
            reftype = vmspec.REF_NEXT if ref[1] == 'next' else vmspec.REF_PREV
        elif t in ('id', 'name', 'num'):
            self.expr(ref[1])
        if kind not in KIND_INDEX:
            raise CompileError(f'object kind {kind}')
        self.emit('OBJ', KIND_INDEX[kind], LAYER_INDEX[layer], reftype, 1 if owner is not None else 0)
