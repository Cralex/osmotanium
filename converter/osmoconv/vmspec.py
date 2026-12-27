"""Bytecode, built-in command and built-in function numbering shared by converter and player.

The player's AGS header is generated from this file (see `ags_header()`), so both sides
always agree. Append new entries at the end of a list: numbers are positions.

Stack machine; every value is a string. Instruction = opcode followed by its operands
(count given below). Jump targets are absolute positions in the game's code array.
"""

# name, operand count, stack effect / meaning
OPCODES = [
    ('NOP', 0, ''),
    ('PUSHC', 1, 'push string constant [k]'),
    ('PUSHL', 1, 'push local slot'),
    ('PUSHG', 1, 'push global slot'),
    ('STOREL', 1, 'pop -> local slot'),
    ('STOREG', 1, 'pop -> global slot'),
    ('POP', 0, 'drop top'),
    ('DUP', 0, 'duplicate top'),
    ('JMP', 1, 'jump'),
    ('JF', 1, 'pop; jump if not "true"'),
    ('BIN', 1, 'pop b, pop a, push a <op> b (op from BINOPS)'),
    ('UN', 1, 'pop a, push <op> a (op from UNOPS)'),
    ('CHUNK', 2, 'ctype, form(1 = index, 2 = range): pop [b] a container; push piece'),
    ('CHUNKREP', 3, 'ctype, form, prep(0 into, 1 after, 2 before): pop value [b] a container; push new container'),
    ('COUNT', 1, 'ctype: pop s; push number of chunks'),
    ('CALLB', 2, 'builtin function id, nargs: pop args; push result'),
    ('CMD', 2, 'builtin command id, nargs: pop args'),
    ('SEND', 2, 'message id, nargs: pop args; send command message from me'),
    ('CALLFN', 2, 'message id, nargs: pop args; call function handler; push result'),
    ('SENDDYN', 1, 'nargs: pop args, pop target ("" = me), pop message text; send by name'),
    ('RET', 0, 'pop value; return it'),
    ('RETV', 0, 'return empty'),
    ('PASS', 0, 'pass message to the next object on the path'),
    ('EXITALL', 0, 'exit to HyperCard: unwind all handlers'),
    ('OBJ', 4, 'kind, layer, reftype, has_owner: pop [owner] [ref]; push object ref'),
    ('OBJME', 0, 'push ref to me'),
    ('OBJTARGET', 0, 'push ref to the target'),
    ('GETPROP', 1, 'property id: pop object ref ("" = global); push value'),
    ('SETPROP', 1, 'property id: pop value, pop object ref'),
    ('GETCONT', 0, 'pop object ref; push its contents (field text)'),
    ('PUTCONT', 1, 'prep: pop value, pop object ref'),
    ('GO', 1, 'desttype (GO_*): pops per type'),
    ('PLAYCLIP', 0, 'pop clip slot (pre-rendered note sequence); play it'),
    ('PLAYVOICE', 0, 'pop table "|voice=slot|...", pop voice; play its pre-rendered clip, else the voice'),
]

BINOPS = ['+', '-', '*', '/', 'div', 'mod', '^', '&', '&&', '=', '<>', '<', '>', '<=', '>=',
          'contains', 'is in', 'is not in', 'and', 'or', 'is within', 'is not within']
UNOPS = ['-', 'not']
CHUNK_TYPES = ['char', 'word', 'item', 'line']
OBJ_KINDS = ['button', 'field', 'card', 'bkgd', 'stack', 'part']
OBJ_LAYERS = ['default', 'card', 'bkgd']
# reftype: how the object is named
REF_THIS, REF_ID, REF_NAME, REF_ANY, REF_NEXT, REF_PREV = range(6)
# go destination types
GO_THIS, GO_CARD, GO_NEXT, GO_PREV, GO_FIRST, GO_LAST, GO_BACK, GO_STACK, GO_HOME = range(9)
# the next/prev/first/last card of this background
GO_NEXTBG, GO_PREVBG, GO_FIRSTBG, GO_LASTBG = range(9, 13)

# Built-in commands (CMD). Arguments are popped in order pushed.
COMMANDS = [
    'visual',        # (effect)
    'play',          # (sound name) - '' stops
    'wait',          # (ticks)
    'lockscreen',    # ()
    'unlockscreen',  # (effect)
    'hide',          # (objref)
    'show',          # (objref)
    'showat',        # (objref, point)
    'beep',          # (count)
    'answer',        # (prompt, buttons...)
    'click',         # (point)
    'drag',          # (from, to)
    'choose',        # (tool)
    'do',            # (text)
    'push',          # ()
    'pop',           # ()
    'domenu',        # (item)
    'type',          # (text)
    'showpict',      # (layer, visible)
    'delete',        # (objref)  -- deleting chunks is compiled to CHUNKREP
    'global',        # unused (globals are compile-time)
    'msgbox',        # (text) put into message box
    'playmovie',     # (args...)  XCMD
    'flash',         # (count)    XCMD
    'xcursor',       # (id)       XCMD
    'setcursor',     # (name)     set the cursor to ...
    'startusing',    # (stack name) add a stack's script to the message path
    'stopusing',     # (stack name)
    'select',        # (objref)  select a part, for doMenu "Copy Button" / "Clear Button"
    'selecttext',    # (objref, mode)  put the insertion point in a field: after, before, all; empty
]

# Built-in functions (CALLB) and global properties (GETPROP on "").
FUNCTIONS = [
    'ticks', 'seconds', 'time', 'date', 'mouse', 'mouseloc', 'mouseh', 'mousev', 'mouseclick',
    'sound', 'result', 'clickloc', 'clickh', 'clickv', 'commandkey', 'optionkey', 'shiftkey',
    'random', 'abs', 'round', 'trunc', 'sqrt', 'length', 'value', 'chartonum', 'numtochar',
    'offset', 'max', 'min', 'average', 'sum', 'paramcount', 'param', 'params', 'screenrect',
    'there', 'isa', 'tool', 'version', 'number', 'target', 'systemversion',
    'heapspace', 'shorttarget', 'convertdate', 'longversion',
    'sin', 'cos', 'tan', 'atan', 'exp', 'ln', 'msgtext', 'abbrevdate', 'longdate',
    'selectedloc', 'selectedtext', 'stacksinuse',
]

# Object and global properties (GETPROP/SETPROP).
PROPERTIES = [
    'name', 'short name', 'long name', 'id', 'short id', 'number', 'loc', 'rect', 'top',
    'left', 'bottom', 'right', 'width', 'height', 'topleft', 'botright', 'visible', 'hilite',
    'icon', 'style', 'enabled', 'autohilite', 'showname', 'textfont', 'textsize',
    'textstyle', 'textalign', 'locktext', 'script', 'showpict', 'owner', 'contents',
    # global properties
    'cursor', 'lockscreen', 'lockmessages', 'lockrecent', 'userlevel', 'itemdelimiter',
    'cantmodify', 'cantabort', 'dragspeed', 'editbkgnd', 'numberformat', 'blindtyping',
    'powerkeys', 'textarrows', 'usermodify', 'brush', 'pattern', 'linesize', 'filled',
    'centered', 'grid', 'multiple', 'polysides', 'scroll', 'sharedhilite', 'marked',
    'abbr name', 'abbr id', 'long id', 'textheight', 'family', 'cmdchar',
    'windows', 'scale', 'room',
]

PROP_ALIASES = {'location': 'loc', 'highlight': 'hilite', 'highlite': 'hilite', 'rectangle': 'rect',
                'bottomright': 'botright', 'abbreviated name': 'abbr name', 'abbrev name': 'abbr name',
                'abbreviated id': 'abbr id', 'abbrev id': 'abbr id', 'short number': 'number'}

OP = {name: i for i, (name, _, _) in enumerate(OPCODES)}
NARGS = {i: n for i, (_, n, _) in enumerate(OPCODES)}


def ags_header():
    """AGS script header (#define constants) for the player."""
    out = ['// Generated from converter/osmoconv/vmspec.py - do not edit.']
    for i, (name, _, doc) in enumerate(OPCODES):
        out.append(f'#define OP_{name} {i}  // {doc}')
    def block(prefix, items):
        for i, it in enumerate(items):
            ident = ''.join(c if c.isalnum() else '_' for c in it.upper())
            out.append(f'#define {prefix}_{ident} {i}')
    block('BIN', ['ADD', 'SUB', 'MUL', 'DIV', 'IDIV', 'MOD', 'POW', 'CAT', 'CATSP', 'EQ', 'NE',
                  'LT', 'GT', 'LE', 'GE', 'CONTAINS', 'ISIN', 'ISNOTIN', 'AND', 'OR', 'WITHIN', 'NOTWITHIN'])
    block('UN', ['NEG', 'NOT'])
    block('CH', CHUNK_TYPES)
    block('KIND', OBJ_KINDS)
    block('LAYER', OBJ_LAYERS)
    block('REF', ['THIS', 'ID', 'NAME', 'ANY', 'NEXT', 'PREV'])
    block('GO', ['THIS', 'CARD', 'NEXT', 'PREV', 'FIRST', 'LAST', 'BACK', 'STACK', 'HOME',
                 'NEXTBG', 'PREVBG', 'FIRSTBG', 'LASTBG'])
    block('CMD', COMMANDS)
    block('FN', FUNCTIONS)
    block('PROP', PROPERTIES)
    return '\n'.join(out) + '\n'
