#!/usr/bin/env python3
"""The Fiat lab: a second, independent implementation of SPEC.md, with everything observable.
Not the bootstrap (that is fiat0.c) and not needed to build Fiat. Use it to trace, to explore and to compare.

usage: lab.py [OPTION...] IN.fi OUT [ARG...]
  --stats  --listing  --coverage  --trace FILE  --why 0xADDR|path:LINE|NAME  --provenance FILE  --with FILE (repeatable)
--listing prints every expansion: Lira, then the native instruction, then helpers, with bytes.
"""
import re, sys, os, hashlib
sys.setrecursionlimit(50000)
M = (1 << 64) - 1
def wrap(x):
    x &= M
    return x - (1 << 64) if x >> 63 else x

class FiatError(Exception): pass

# ---------------------------------------------------------------- devices (SPEC 8)
class HostDevices:
    def __init__(s, args=()): s.args = list(args)
    def load(s, path):
        with open(path, 'rb') as f: return f.read()
    def dir(s, path): return sorted(os.listdir(path))
    def arg(s, i): return s.args[i].encode() if 0 <= i < len(s.args) else b''
class MemDevices(HostDevices):
    def __init__(s, files, args=()): super().__init__(args); s.files = files
    def load(s, path):
        if path not in s.files: raise FileNotFoundError(path)
        d = s.files[path]; return d.encode() if isinstance(d, str) else d
    def dir(s, path): return sorted(s.files)

# ---------------------------------------------------------------- tokens (SPEC 2)
LEX = re.compile(r'''(?P<ws>[ \t\r]+|;.*)|(?P<num>0[xX][0-9a-fA-F_]+|0[bB][01_]+|[0-9][0-9_]*)
|(?P<id>[A-Za-z_.][A-Za-z0-9_.]*)|(?P<str>"[^"]*")|(?P<chr>'[^']')
|(?P<op>=>|<<|>>|==|!=|<=|>=|[-+*/%&|^~!<>=()\[\],:$@#{}?])''', re.X)
def lex(line, where):
    out, i = [], 0
    while i < len(line):
        m = LEX.match(line, i)
        if not m: raise FiatError(f'{where}: bad character {line[i]!r}')
        i = m.end(); k, t = m.lastgroup, m.group()
        if k == 'ws': continue
        if k == 'num': out.append(('num', wrap(int(t.replace('_', ''), 0 if t[:1] == '0' and t[1:2] in 'xXbB' and len(t) > 1 else 10))))
        elif k == 'chr': out.append(('num', ord(t[1])))
        elif k == 'str': out.append(('str', t[1:-1].encode()))
        else: out.append((k, t))
    return tuple(out)

# ---------------------------------------------------------------- block structure (SPEC 3)
ARROW, BAR = ('op', '=>'), ('op', '|')
def bare(n):   # a node without source locations, so moving a rule does not change its identity
    if isinstance(n, (list, tuple)) and (not n or not isinstance(n[0], str)): return [bare(x) for x in n]
    return ('if', n[1], bare(n[2]), bare(n[3])) if n[0] == 'if' else n[:-1]
class Rule:
    def __init__(s, pat, arms, where=''):
        s.pat, s.arms, s.where = pat, arms, where
        s.id = pat[0][1][1] + '@' + hashlib.sha1(repr((pat, [(g, bare(b)) for g, b in arms])).encode()).hexdigest()[:8]
    def text(s): return ' '.join(x[1] + (':' + x[2] if x[2] else '') if x[0] == 'cap' else str(x[1][1]) for x in s.pat)
class Shape:     # a rule over several statements (SPEC 5.1)
    def __init__(s, lines, guard, body, where):
        s.where, s.guard, s.body, s.lines = where, guard, body, []
        for t, w in lines:
            lab = len(t) >= 2 and t[-1] == ('op', ':') and t[-2][0] == 'id'
            if t[0][0] == 'id' and t[0][1].endswith('...'):
                n = [x[1] for x in t[1:] if x[0] == 'num']
                if len(t) == 1: s.lines.append(('many', t[0][1], 0, None, []))
                elif len(t) == 4 and t[2] == ('op', ',') and len(n) == 2 and 0 <= n[0] <= n[1]: s.lines.append(('many', t[0][1], n[0], n[1], []))
                else: raise FiatError(f'{w}: a gap is NAME... MIN, MAX')
            elif t[0] == ('op', '!'):
                if not s.lines or s.lines[-1][0] != 'many' or s.lines[-1][3] is None: raise FiatError(f'{w}: ! follows a gap')
                if len(t) == 3 and t[1] == ('id', 'has') and t[2][0] == 'id': q = ('has', t[2][1])
                elif lab and len(t) == 3: q = ('pat', (('cap', t[1][1], None), ('lit', t[2])))
                else: q = ('pat', pattern(t[1:], w))
                s.lines[-1][4].append(q)
            elif lab and len(t) == 2: s.lines.append(('one', (('cap', t[0][1], None), ('lit', t[1]))))
            else: s.lines.append(('one', pattern(t, w)))
        if not s.lines or s.lines[0][0] == 'many' or s.lines[-1][0] == 'many': raise FiatError(f'{where}: a shape begins and ends with a statement')
        if any(a[0] == b[0] == 'many' for a, b in zip(s.lines, s.lines[1:])): raise FiatError(f'{where}: two open runs in a row')
        s.arms = ()
        s.id = 'shape@' + hashlib.sha1(repr((s.lines, guard, bare(body))).encode()).hexdigest()[:8]
    def text(s): return ' / '.join(x[1] + ('' if x[3] is None else f' {x[2]}, {x[3]}') if x[0] == 'many' else Rule(x[1], []).text() if x[1][0][0] == 'lit' else x[1][0][1] + ':' for x in s.lines)
def parse(lines, pos=0, inner=False):
    """-> nodes, next. node = ('s',toks,where) | ('if',toks,then,else,where) | ('rule',Rule,where)"""
    nodes = []
    while pos < len(lines):
        toks, where = lines[pos]
        h = toks[0]
        if inner and (h in (('id', 'end'), ('id', 'else')) or h == BAR): return nodes, pos
        if h == ('id', 'if'):
            th, p = parse(lines, pos + 1, True); el = []
            if p < len(lines) and lines[p][0][0] == ('id', 'else'): el, p = parse(lines, p + 1, True)
            need_end(lines, p, where)
            nodes.append(('if', toks[1:], th, el, where)); pos = p + 1
        elif h == ('id', 'rule'):
            if len(toks) == 1:
                p = pos + 1
                while p < len(lines) and lines[p][0][0] != ARROW: p += 1
                if p == len(lines): raise FiatError(f'{where}: shape has no =>')
                g = lines[p][0][1:]
                if g and g[0] != ('id', 'if'): raise FiatError(f'{where}: expected => or => if E')
                b, q = parse(lines, p + 1, True); need_end(lines, q, where)
                nodes.append(('rule', Shape(lines[pos+1:p], g[1:], b, where), where)); pos = q + 1
            elif ARROW in toks:
                i = toks.index(ARROW)
                nodes.append(('rule', Rule(pattern(toks[1:i], where), [((), [('s', toks[i+1:], where)])], where), where)); pos += 1
            else:
                pat = pattern(toks[1:], where); arms = []; p = pos + 1
                if p < len(lines) and lines[p][0][0] == BAR:
                    while p < len(lines) and lines[p][0][0] == BAR:
                        t, w = lines[p]
                        if ARROW in t:
                            i = t.index(ARROW); arms.append((t[1:i], [('s', t[i+1:], w)])); p += 1
                        else:
                            b, p2 = parse(lines, p + 1, True); arms.append((t[1:], b)); p = p2
                else:
                    b, p = parse(lines, p, True); arms.append(((), b))
                need_end(lines, p, where)
                nodes.append(('rule', Rule(pat, arms, where), where)); pos = p + 1
        elif h in (('id', 'end'), ('id', 'else')): raise FiatError(f'{where}: stray {h[1]}')
        else: nodes.append(('s', toks, where)); pos += 1
    return nodes, pos
def scan(nodes, names):      # every ghost named anywhere
    for n in nodes:
        if n[0] == 's' and len(n[1]) > 1 and n[1][0] == ('id', 'ghost'): names.add(n[1][1][1])
        elif n[0] == 'if': scan(n[2], names); scan(n[3], names)
        elif n[0] == 'rule':
            if isinstance(n[1], Shape): scan(n[1].body, names)
            else:
                for g, b in n[1].arms: scan(b, names)
def need_end(lines, p, where):
    if p >= len(lines) or lines[p][0] != (('id', 'end'),): raise FiatError(f'{where}: block has no end')
def pattern(toks, where):
    out, i = [], 1
    if not toks or toks[0][0] != 'id': raise FiatError(f'{where}: a rule begins with a word')
    out.append(('lit', toks[0]))
    while i < len(toks):
        t = toks[i]
        if t[0] == 'id':
            if i + 2 < len(toks) and toks[i+1] == ('op', ':') and toks[i+2][0] == 'id':
                out.append(('cap', t[1], toks[i+2][1])); i += 3; continue
            out.append(('cap', t[1], None))
        elif t[0] == 'str': out.append(('lit', ('id', t[1].decode())))   # a literal word
        else: out.append(('lit', t))
        i += 1
    return tuple(out)

# ---------------------------------------------------------------- values
# name -> (value, k, cls). k=1 position, k=0 plain number. unknown = None
class Cell:     # result of executing one top-level statement
    __slots__ = 'data size defs floors locs scope relocs errors org reads abspos rules tree greads gwrites lreads flow'.split()

class Fiat:
    def __init__(s, dev=None):
        s.dev = dev or HostDevices(); s.memo = {}; s.stats = {}; s.trace = None
        s.events = None; s.over = ()      # events: list when tracing (SPEC 11). over: files laid over the source (SPEC 12); s.trace = None
    # ---- source, include expanded; traced through the device table
    def lines(s, path, out, stack=()):
        if path in stack: raise FiatError(f'include cycle at {path}')
        raw = s.dev.load(path); text = raw.decode(); s.inputs[path] = hashlib.sha256(raw).hexdigest(); held = []
        for n, l in enumerate(text.split('\n'), 1):
            t = lex(l, f'{path}:{n}')
            if not t: continue
            if t[0] == ('op', '@'):          # annotation: describes the next line, changes nothing (SPEC 13)
                if len(t) < 2 or t[1][0] != 'id': raise FiatError(f'{path}:{n}: an annotation is @word ...')
                held.append([t[1][1]] + [x[1].decode() if x[0] == 'str' else x[1] for x in t[2:]]); continue
            if held: s.notes[f'{path}:{n}'] = held; held = []
            if t[0] == ('id', 'include'):
                p = t[1][1].decode()
                s.lines(os.path.join(os.path.dirname(path), p) if not p.startswith('/') else p, out, stack + (path,))
            else: out.append((t, f'{path}:{n}'))
        return out
    # ---- the settle loop (SPEC 6)
    def build(s, path):
        s.inputs, s.notes = {}, {}
        nodes, _ = parse(s.lines(path, [])); s.top = {}; s.topshapes = (); s.uses = {}
        for o in s.over:
            for n in parse(s.lines(o, []))[0]:
                if n[0] != 'rule': raise FiatError(f'{n[-1]}: an overlay holds only rules')
                s.uses[n[1].id] = [n[1], 0]
                if isinstance(n[1], Shape): s.topshapes = (n[1],) + s.topshapes
                else: h = n[1].pat[0][1][1]; s.top[h] = (n[1],) + s.top.get(h, ())
        ids = ' '.join(s.uses)
        prev, state, s.glast = {}, {}, {}; executed = reused = rounds = quiet = 0
        s.gnames = set(); scan(nodes, s.gnames); scan([('rule', u[0], '') for u in s.uses.values()], s.gnames)
        while True:
            rounds += 1
            s.prev, s.cur, s.rules, s.shapes, s.ghosts = prev, {}, dict(s.top), s.topshapes, {}
            pos, out, scope, errors, newstate, s.relocs = 0, bytearray(), '', [], {}, []
            armmoved = False; i = 0; seen = ''
            items = [(n, {}, None, ()) for n in nodes]
            while i < len(nodes):
                n, me = nodes[i], i
                if n[0] == 'rule':
                    i += 1
                    if isinstance(n[1], Shape): s.shapes = s.topshapes + (n[1],) + s.shapes[len(s.topshapes):]; seen += n[1].id
                    else: h = n[1].pat[0][1][1]; T = s.top.get(h, ()); s.rules[h] = T + (n[1],) + s.rules.get(h, ())[len(T):]
                    continue
                s.c = Cell(); s.c.defs, s.c.errors, s.c.reads, s.c.greads, s.c.lreads = {}, [], {}, {}, {}; s.c.scope = scope; s.c.abspos = None
                s.c.gwrites, s.c.flow, s.pos0, s.pos, s.locin, s.locout = {}, False, pos, pos, {}, {}
                win = s.window(items, i) if s.shapes else None
                errors += [f'{n[-1]}: {e}' for e in s.c.errors]
                span = items[i:i + (win[3] if win else 1)]; i += len(span)
                st = state.get(me, ((), ()))
                key = (n[:-1] if n[0] == 's' and not win else repr([bare(x[0]) for x in span]), scope, st, ids, seen, win and win[0].id)
                c = None; why = 'first time'
                for e in (s.memo.get(key, ()) if s.trace is None else ()):
                    if s.events is not None and e.tree is None: continue
                    why = s.stale(e, pos)
                    if why is None: c = e; reused += 1; break
                if c is None and why == 'first time' and me in state: why = 'its own arms or private names moved'
                if c is None:
                    c = s.run_cell(span, win, pos, scope, st); executed += 1
                    s.memo.setdefault(key, []).append(c)
                    out_ = 'executed'
                else: out_ = 'reused'
                if s.events is not None: s.note(rounds, n, pos, c, out_, why, win and win[0])
                if c.flow: s.ghosts = {k: v for k, v in s.ghosts.items() if isinstance(k, tuple)}
                for g, v in c.gwrites.items():
                    if v is None: s.ghosts.pop(g, None)
                    else: s.ghosts[g] = (v[0] + pos, 1, v[2]) if v[1] else v
                for nm, (v, k, cl) in c.defs.items():
                    if nm in s.cur: errors.append(f'{n[-1]}: {nm} decreed twice')
                    s.cur[nm] = (v + (pos if k else 0), k, cl)
                newstate[me] = (c.floors, c.locs)
                if c.floors != st[0]: armmoved = True
                s.relocs += [(len(out) + o, w) for o, w in c.relocs]
                out += c.data; scope = c.scope; errors += [f'{n[-1]}: {e}' for e in c.errors]
                pos = c.org if c.org is not None else pos + c.size
            if s.cur == prev and newstate == state and s.ghosts == s.glast: break
            s.glast = s.ghosts
            if s.trace is not None: s.trace.clear()
            quiet = 0 if armmoved else quiet + 1
            if quiet > 64:
                d = sorted(x for x in s.cur if s.cur.get(x) != prev.get(x))[:8] or ['ghosts']
                raise FiatError('counterfeit: these decrees never settle: ' + ', '.join(d))
            prev, state = s.cur, newstate
        s.stats = dict(rounds=rounds, cells=sum(n[0] != 'rule' for n in nodes), executed=executed, reused=reused)
        if errors: raise FiatError('\n'.join(errors))
        return bytes(out)
    def stale(s, c, pos):
        """None if memo entry c still holds at pos, else why not"""
        if c.abspos is not None and c.abspos != pos: return f'it uses its absolute address, which moved from {c.abspos:#x} to {pos:#x}'
        for nm, want in c.reads.items():
            g = s.cur.get(nm) or s.prev.get(nm)
            if g is not None and g[1]: g = (g[0] - pos, 1, g[2])
            if g != want:
                f = lambda v: 'unknown' if v is None else f'{v[0]:+} bytes away' if v[1] else str(v[0])
                return f'{nm} changed from {f(want)} to {f(g)}'
        for dic, now in ((c.greads, s.ghosts), (c.lreads, s.glast)):
            for g, want in dic.items():
                x = now.get(g)
                if x is not None and x[1]: x = (x[0] - pos, 1, x[2])
                if x != want: return f'ghost {g if isinstance(g, str) else g[0] + "[" + str(g[1]) + "]"} changed'
        for h, ids in c.rules.items():
            if tuple(r.id for r in s.rules.get(h, ())) != ids: return f'the rules for {h} changed'
        return None
    # ---- tracing (SPEC 11): observes, never influences
    def note(s, rnd, n, pos, c, outcome, why, shape=None):
        ev = s.events; me = len(ev) + 1
        e = dict(id=me, parent=0, depth=0, kind='cell', round=rnd, outcome=outcome, at=pos, size=len(c.data), span=n[-1], key=show(n[1]) if n[0] == 's' else 'if ' + show(n[1]))
        if outcome == 'executed': e['why'] = why
        e['bytes'] = c.data[:64].hex()
        if c.defs: e['decrees'] = {k: v + (pos if kk else 0) for k, (v, kk, _) in c.defs.items()}
        if c.reads: e['reads'] = {k: None if v is None else v[0] + (pos if v[1] else 0) for k, v in c.reads.items()}
        if c.abspos is not None: e['absolute'] = True
        gs = lambda d: {g if isinstance(g, str) else f'{g[0]}[{g[1]}]': None if v is None else v[0] if not isinstance(v[0], bytes) else v[0].decode('latin1') for g, v in d.items()}
        if c.greads: e['ghost_reads'] = gs(c.greads)
        if c.gwrites: e['ghost_writes'] = gs(c.gwrites)
        if c.flow: e['ghosts_forgotten'] = True
        if c.errors: e['errors'] = list(c.errors)
        if n[-1] in s.notes: e['notes'] = s.notes[n[-1]]
        ev.append(e); ids = {}
        for path, dep, rel, size, key, rule, rej, arms in c.tree or ():
            if rule.id in s.uses: s.uses[rule.id][1] += 1
            q = dict(id=len(ev) + 1, parent=ids.get(dep - 1, me) if dep else me, depth=dep + 1, kind='rule', round=rnd, at=pos + rel, size=size, key=key, rule=rule.id, pattern=rule.text(), span=rule.where)
            if rule.where in s.notes: q['notes'] = s.notes[rule.where]
            if rej: q['rejected'] = [dict(rule=r.id, pattern=r.text(), span=r.where) for r in rej]
            if arms: q['arms'] = arms
            if rule.id in s.uses: q['overlay'] = True
            ids[dep] = q['id']; ev.append(q)
    # ---- executing one cell
    def run_cell(s, items, win, pos, scope, st):
        c = s.c = Cell()
        c.data, c.defs, c.relocs, c.errors, c.org, c.reads, c.abspos, c.rules = bytearray(), {}, [], [], None, {}, None, {}
        c.greads, c.gwrites, c.lreads, c.flow = {}, {}, {}, False
        c.tree = [] if s.events is not None else None
        s.pos0 = s.pos = pos; s.floors = dict(st[0]); s.locin = dict(st[1]); s.locout = {}; c.scope = scope; s.count = 0; s.dyn = (); s.under = None
        if win: s.apply_shape(win, 0)
        else: s.exec(items[0][0], {}, pos, (), 0)
        c.floors = tuple(sorted(s.floors.items())); c.locs = tuple(sorted(s.locout.items()))
        c.size = s.pos - pos if c.org is None else 0
        c.data = bytes(c.data)
        return c
    def err(s, m): s.c.errors.append(m)
    def local(s, t, path):
        if t[0] == 'id' and t[1][0] == '.':
            if path: return ('id', '~' + '.'.join(map(str, path)) + t[1])
            return ('id', s.c.scope + t[1])
        return t
    def inst(s, toks, caps, dollar, path):
        out = []
        for t in toks:
            if t[0] == 'id' and t[1] in caps and not t[1].endswith('...'):
                g = caps[t[1]]; out.append(g[0] if len(g) == 1 else ('grp', g))
            elif t == ('op', '$') and dollar is not None: out.append(('pos', dollar - s.pos0))
            else: out.append(s.local(t, path))
        edge = {('op', ','), ('op', '['), ('op', ']')}
        r = []
        for i, t in enumerate(out):      # a group standing alone as an operand dissolves
            if t[0] == 'grp' and (i == 0 or i == 1 or out[i-1] in edge) and (i+1 == len(out) or out[i+1] in edge): r += t[1]
            else: r.append(t)
        return tuple(r)
    def exec(s, node, caps, dollar, path, depth):
        if depth > 256: raise FiatError(f'{node[-1]}: rules nest too deep')
        if node[0] == 'if':
            v = s.num(s.eval(s.inst(node[1], caps, dollar, path)))
            if v is None: s.err('if: condition is unknown')
            s.seq(node[2] if v else node[3], caps, dollar, path, depth)
            return
        if node[0] == 'rule': raise FiatError(f'{node[-1]}: rule inside a block')
        t = s.inst(node[1], caps, dollar, path)
        if not t or t[0][0] != 'id': s.err('statement begins with a word'); return
        h = t[0][1]
        if len(t) == 2 and t[1] == ('op', ':'):
            s.define(h, s.pos, 1, None)
            s.c.flow = True; s.c.gwrites = {k: v for k, v in s.c.gwrites.items() if isinstance(k, tuple)}   # control may arrive from elsewhere
            if not path and '.' not in h: s.c.scope = h
        elif h == 'ghost':
            if len(t) < 3 or t[1][0] != 'id' or ('op', '=') not in t: s.err('ghost NAME = E, or ghost NAME[E] = E'); return
            i, g = 2, t[1][1]
            if t[2:3] == (('op', '['),):
                j = t.index(('op', '=')); x = s.num(s.eval(t[3:j-1])); g = (g, x); i = j
                if x is None: s.err('ghost: unknown index'); return
            if t[i:i+1] != (('op', '='),): s.err('ghost NAME = E, or ghost NAME[E] = E'); return
            r = t[i+1:]
            if r == (('op', '?'),): s.c.gwrites[g] = None; return
            v = s.eval(r)
            if v is None: s.c.gwrites[g] = None; s.err('ghost: unknown value ' + show(r)); return
            if isinstance(v, bytes): s.c.gwrites[g] = (v, 0, None); return
            src = s.name(r[0][1]) if len(r) == 1 and r[0][0] == 'id' else None
            s.c.gwrites[g] = (v[0] - (s.pos0 if v[1] else 0), v[1], src[2] if src else None)
        elif h == 'let':
            i = 2; cls = None
            if t[2:3] == (('op', ':'),): cls = t[3][1]; i = 4
            if t[i:i+1] != (('op', '='),) or t[1][0] != 'id': s.err('let NAME [: CLASS] = EXPR'); return
            v = s.eval(t[i+1:])
            if isinstance(v, bytes): s.err('a name holds a number')
            elif v is None: s.err('let: unknown value ' + show(t[i+1:]))
            else: s.define(t[1][1], v[0], v[1], cls)
        elif h == 'emit':
            a = s.split(t[1:]); w = s.num(s.eval(a[0]))
            if w not in (1, 2, 4, 8): s.err('emit: width is 1, 2, 4 or 8'); return
            for e in a[1:]:
                v = s.eval(e)
                if isinstance(v, bytes): b = b''.join(x.to_bytes(w, 'little') for x in v)
                elif v is None: s.err('emit: unknown value ' + show(e)); b = bytes(w)
                else:
                    if v[1]: s.c.abspos = s.pos0; s.c.relocs.append((len(s.c.data), w))
                    x = v[0]
                    if w < 8 and not -(1 << 8*w-1) <= x < 1 << 8*w: s.err(f'emit: {x} does not fit {w} bytes')
                    b = (x & (1 << 8*w) - 1).to_bytes(w, 'little')
                s.c.data += b; s.pos += len(b)
        elif h == 'fill':
            a = s.split(t[1:]); n = s.num(s.eval(a[0])); b = s.num(s.eval(a[1])) if len(a) > 1 else 0
            if n is None or n < 0 or n > 1 << 26: s.err('fill: bad count'); n = 0
            s.c.data += bytes([(b or 0) & 255]) * n; s.pos += n
        elif h == 'org':
            v = s.num(s.eval(t[1:]))
            if v is None: s.err('org: unknown')
            else: s.c.org = v
        elif h == 'assert':
            v = s.num(s.eval(s.split(t[1:])[0]))
            if not v: s.err('assert failed' if v is not None else 'assert: unknown')
        elif h == 'next' and len(t) > 1 and s.under is not None: s.apply(t[1][1], t[1:], path, depth, s.under)
        else: s.apply(h, t, path, depth)
    # ---- shapes (SPEC 5.1)
    def seq(s, nodes, caps, dollar, path, depth):
        s.run([(n, caps, dollar, path) for n in nodes], depth)
    def run(s, items, depth):
        items = list(items); i = 0
        while i < len(items):
            n, caps, dollar, path = items[i]
            if n[0] == 's' and len(n[1]) == 1 and n[1][0][1] in caps and str(n[1][0][1]).endswith('...'):
                items[i:i+1] = caps[n[1][0][1]]; continue        # splice captured statements
            w = s.window(items, i) if s.shapes else None
            if w: s.apply_shape(w, depth); i += w[3]
            else: s.exec(n, caps, s.pos if dollar is None else dollar, path, depth); i += 1
    def window(s, items, at):
        """-> (shape, captures, (), statements consumed) or None"""
        def line(i):
            n, caps, dollar, path = items[i]
            if n[0] != 's': return None
            return s.inst(n[1], caps, dollar, path)
        def one(pat, t): return None if t is None else s.match(pat, t)
        first = line(at)
        if not first: return None
        def agree(caps, m): return m is not None and all(caps.get(x, y) == y for x, y in m.items())   # a repeated name must match the same tokens
        def same(a, b):
            if a == b: return True
            if a[0] != 'id' or b[0] != 'id': return False
            x, y = s.name(a[1]), s.name(b[1])                   # two spellings of one register
            return bool(x and y and x[2] and x[2] == y[2] and x[0] == y[0])
        def mentions(t, w): return any((len(w) == 1 and same(x, w[0])) or (x[0] == 'grp' and mentions(x[1], w)) for x in t) or any(t[i:i+len(w)] == w for i in range(len(t)))
        for sh in s.shapes:
            L = sh.lines
            def done(caps):
                for q in L:
                    if q[0] != 'many' or not q[4]: continue
                    for e in range(len(caps[q[1]])):
                        n, c, d, p = caps[q[1]][e]; t = s.inst(n[1], c, d, p)
                        for kind, x in q[4]:
                            if kind == 'has' and x in caps and mentions(t, caps[x]): return False
                            if kind == 'pat' and agree(caps, s.match(x, t)): return False
                if not sh.guard: return True
                v = s.num(s.eval(s.inst(sh.guard, caps, s.pos, ())))    # a fact: unknown counts as false
                return bool(v)
            def go(k, i, caps):
                if k == len(L): return (caps, i) if done(caps) else None
                q = L[k]
                if q[0] == 'one':
                    m = one(q[1], line(i)) if i < len(items) else None
                    return go(k + 1, i + 1, {**caps, **m}) if agree(caps, m) else None
                if q[3] is not None:                             # a gap: MIN to MAX plain statements, shortest first
                    for j in range(i, min(len(items), i + q[3] + 1)):
                        if j > i and items[j-1][0][0] != 's': return None
                        if j - i >= q[2]:
                            r = go(k + 1, j, {**caps, q[1]: items[i:j]})
                            if r: return r
                    return None
                d = 0                                            # a block: nested openers need their own closers
                for j in range(i, len(items)):
                    t = line(j)
                    if one(L[k+1][1], t) is not None:
                        if d: d -= 1; continue
                        r = go(k + 1, j, {**caps, q[1]: items[i:j]})
                        if r: return r
                    elif one(L[0][1], t) is not None: d += 1
                return None
            r = go(0, at, {})
            if r: return sh, r[0], (), r[1] - at
        return None
    def apply_shape(s, w, depth):
        if depth > 256: raise FiatError(f'{w[0].where}: rules nest too deep')
        sh, caps = w[0], w[1]
        dyn, me = s.dyn, s.dyn + (s.count,); s.count += 1; here = s.pos; node = None
        if s.c.tree is not None:
            node = [me, depth, here - s.pos0, 0, sh.text(), sh, [], []]; s.c.tree.append(node)
        save, s.count, s.dyn = s.count, 0, me
        s.seq(sh.body, caps, here, me, depth + 1)
        s.count, s.dyn = save, dyn
        if node: node[3] = s.pos - here
    # ---- ghosts (SPEC 5.2): written in order, read in order, forgotten every round
    def ghost(s, g):
        c = s.c
        if g in c.gwrites: v = c.gwrites[g]
        elif c.flow and isinstance(g, str): v = None
        else:
            v = s.ghosts.get(g)
            if v is not None and v[1]: v = (v[0] - s.pos0, 1, v[2])
            c.greads[g] = v
        return (v[0] + s.pos0, 1, v[2]) if v is not None and v[1] else v
    def apply(s, h, t, path, depth, under=None):
        """Later rules outrank earlier; when no arm of a rule applies, the next one down is tried. under: skip it and all above."""
        rs = s.rules.get(h, ()); s.c.rules[h] = tuple(r.id for r in rs); rej = []
        if under is not None: rs = rs[next((i + 1 for i, r in enumerate(rs) if r is under), 0):]
        me = s.dyn + (s.count,); f = s.floors.get(me, 0); idx = -1; matched = False; arms = []; here = s.pos
        for r in rs:
            caps = s.match(r.pat, t)
            if caps is None: rej.append(r); continue
            if not matched: s.count += 1; matched = True
            for i, (g, body) in enumerate(r.arms):
                idx += 1; say = lambda w, v=None: arms.append(dict(rule=r.id, arm=i, guard=show(g), value=v, verdict=w)) if len(r.arms) > 1 or g else None
                if idx < f: say('ratcheted past'); continue
                if g:
                    v = s.num(s.eval(s.inst(g, caps, here, me)))
                    say('refused' if v == 0 else 'taken' if v else 'taken, value unknown', v)
                    if v == 0: continue
                    if v is None: s.err('guard: unknown value ' + show(g))   # true for now; fatal if it never resolves
                else: say('taken')
                if idx: s.floors[me] = idx
                row = node = None
                if s.trace is not None: row = [depth, here, show(t), b'']; s.trace.append(row); at = len(s.c.data)
                if s.c.tree is not None: node = [me, depth, here - s.pos0, 0, show(t), r, rej, arms]; s.c.tree.append(node)
                # ordinals inside an arm are counted from the arm so paths stay stable
                save, dyn, held, s.count, s.dyn, s.under = s.count, s.dyn, s.under, 0, me + (idx,), r
                s.seq(body, caps, here, me + (idx,), depth + 1)
                s.count, s.dyn, s.under = save, dyn, held
                if row: row[3] = bytes(s.c.data[at:])
                if node: node[3] = s.pos - here
                return
        s.err(('no arm applies: ' if matched else 'no rule: ') + show(t))
    def match(s, pat, t):
        def go(pi, ti, caps):
            if pi == len(pat): return caps if ti == len(t) else None
            p = pat[pi]
            if p[0] == 'lit': return go(pi+1, ti+1, caps) if ti < len(t) and t[ti] == p[1] else None
            if p[2]:
                if ti < len(t) and t[ti][0] == 'id':
                    n = s.name(t[ti][1])
                    if n and n[2] == p[2]: return go(pi+1, ti+1, {**caps, p[1]: (t[ti],)})
                return None
            d, e = 0, ti
            while e < len(t):
                x = t[e]
                if x[0] == 'op':
                    if x[1] in '([' : d += 1
                    elif x[1] in ')]':
                        if d == 0: return None
                        d -= 1
                    elif x[1] == ',' and d == 0: return None
                e += 1
                if d == 0:
                    r = go(pi+1, e, {**caps, p[1]: t[ti:e]})
                    if r is not None: return r
            return None
        return go(0, 0, {})
    # ---- names
    def define(s, nm, v, k, cls):
        if nm[0] == '~':
            if nm in s.locout: s.err(f'{nm} decreed twice')
            s.locout[nm] = (v - (s.pos0 if k else 0), k, cls)
        else:
            if nm in s.c.defs: s.err(f'{nm} decreed twice')
            s.c.defs[nm] = (v - (s.pos0 if k else 0), k, cls)
    def name(s, nm):
        c = s.c
        if nm in s.gnames: return s.ghost(nm)
        if nm[0] == '~': g = s.locout.get(nm) or s.locin.get(nm)
        elif nm in c.defs: g = c.defs[nm]
        else:
            g = s.cur.get(nm) or s.prev.get(nm)
            if g is not None and g[1]: g = (g[0] - s.pos0, 1, g[2])
            c.reads[nm] = g
        if g is None: return None
        return (g[0] + (s.pos0 if g[1] else 0), g[1], g[2])
    # ---- expressions (SPEC 4). value: None | bytes | (int, k)
    def num(s, v):
        if v is None or isinstance(v, bytes): return None
        if v[1]: s.c.abspos = s.pos0
        return v[0]
    def split(s, t):
        out, cur, d = [], [], 0
        for x in t:
            if x[0] == 'op' and x[1] in '([': d += 1
            if x[0] == 'op' and x[1] in ')]': d -= 1
            if x == ('op', ',') and d == 0: out.append(tuple(cur)); cur = []
            else: cur.append(x)
        out.append(tuple(cur)); return out
    PREC = {'==':1,'!=':1,'<':1,'<=':1,'>':1,'>=':1,'|':2,'^':3,'&':4,'<<':5,'>>':5,'+':6,'-':6,'*':7,'/':7,'%':7}
    def eval(s, t):
        s_t = t; p = 0
        def peek(): return s_t[p] if p < len(s_t) else None
        def atom():
            nonlocal p
            x = peek()
            if x is None: s.err('expression ends early'); return None
            p += 1
            if x[0] == 'num': return (x[1], 0)
            if x[0] == 'str': return x[1]
            if x[0] == 'pos': return (x[1] + s.pos0, 1)
            if x[0] == 'grp': return s.eval(x[1])
            if x == ('op', '('):
                v = expr(1)
                if peek() != ('op', ')'): s.err('missing )')
                p += 1; return v
            if x == ('op', '-'):
                v = s.num(atom()); return None if v is None else (wrap(-v), 0)
            if x == ('op', '~'):
                v = s.num(atom()); return None if v is None else (~v, 0)
            if x == ('op', '!'):
                v = s.num(atom()); return None if v is None else (int(not v), 0)
            if x[0] == 'id':
                if peek() == ('op', '(') and x[1] in ('fits', 'len', 'file', 'arg'):
                    p += 1; a = []
                    while True:
                        a.append(expr(1))
                        if peek() == ('op', ','): p += 1; continue
                        break
                    if peek() != ('op', ')'): s.err('missing )')
                    p += 1
                    if x[1] == 'fits':
                        n, v = s.num(a[0]), s.num(a[1])
                        return None if None in (n, v) else (int(n >= 64 or (n > 0 and -(1 << n-1) <= v < 1 << n-1)), 0)
                    if x[1] == 'len': return (len(a[0]), 0) if isinstance(a[0], bytes) else None
                    if x[1] == 'file':
                        if not isinstance(a[0], bytes): return None
                        b = s.dev.load(a[0].decode()); s.inputs[a[0].decode()] = hashlib.sha256(b).hexdigest(); return b
                    if x[1] == 'arg':
                        n = s.num(a[0])
                        return None if n is None else s.dev.arg(n)
                if x[1] in ('known', 'last') and peek() == ('op', '('):
                    p += 1; nm = peek(); p += 1
                    if nm is None or nm[0] != 'id' or nm[1] not in s.gnames:
                        # a captured operand is never a ghost
                        while peek() not in (None, ('op', ')')): p += 1
                        p += 1; return (0, 0) if x[1] == 'known' else None
                    g = nm[1]
                    if peek() == ('op', '['): p += 1; ix = s.num(expr(1)); p += 1; g = (g, ix)
                    p += 1
                    if x[1] == 'known': return (int(s.ghost(g) is not None), 0)
                    v = s.glast.get(g); s.c.lreads[g] = v if v is None or not v[1] else (v[0] - s.pos0, 1, v[2])
                    return None if v is None else v[0] if isinstance(v[0], bytes) else (v[0], v[1])
                if x[1] in s.gnames and peek() == ('op', '['):
                    p += 1; ix = s.num(expr(1)); p += 1; g = s.ghost((x[1], ix))
                else: g = s.name(x[1])
                return None if g is None else g[0] if isinstance(g[0], bytes) else (g[0], g[1])
            s.err(f'unexpected {x[1]!r}'); return None
        def expr(lv):
            nonlocal p
            a = atom()
            while True:
                x = peek()
                if x is None or x[0] != 'op' or s.PREC.get(x[1], 0) < lv: return a
                p += 1
                b = expr(s.PREC[x[1]] + 1); a = s.bin(x[1], a, b)
        v = expr(1)
        if p != len(t): s.err('trailing tokens: ' + show(t[p:]))
        return v
    def bin(s, o, a, b):
        if a is None or b is None or isinstance(a, bytes) or isinstance(b, bytes): return None
        (x, k), (y, m) = a, b
        if o == '+' and k + m <= 1: return (wrap(x + y), k + m)
        if o == '-' and 0 <= k - m <= 1: return (wrap(x - y), k - m)
        if s.PREC[o] != 1 or k != m: x, y = s.num(a), s.num(b)
        if o in '/%':
            if y == 0: s.err('division by zero'); return None
            q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
            return (wrap(q if o == '/' else x - q * y), 0)
        if o in ('<<', '>>') and not 0 <= y < 64: s.err('shift out of range'); return None
        return (wrap({'+': lambda: x+y, '-': lambda: x-y, '*': lambda: x*y, '&': lambda: x&y, '|': lambda: x|y, '^': lambda: x^y,
            '<<': lambda: x<<y, '>>': lambda: x>>y, '==': lambda: int(x==y), '!=': lambda: int(x!=y), '<': lambda: int(x<y),
            '<=': lambda: int(x<=y), '>': lambda: int(x>y), '>=': lambda: int(x>=y)}[o]()), 0)
def show(t): return ' '.join(str(x[1]) if x[0] != 'grp' else '(' + show(x[1]) + ')' for x in t)

def why(f, q):
    """Explain an address, a source line or a name from the trace of the last round."""
    last = max(e['round'] for e in f.events); ev = [e for e in f.events if e['round'] == last]; out = []
    if re.fullmatch(r'0x[0-9a-fA-F]+', q): hit = {e['id'] for e in ev if e['at'] <= int(q, 16) < e['at'] + e['size']}
    elif re.search(r':\d+$', q):
        roots = {e['id'] for e in ev if e['span'].endswith(q)}; hit = set()
        for e in ev:
            if e['id'] in roots or e['parent'] in hit: hit.add(e['id'])
    else:
        n = None
        for e in f.events:
            if q in e.get('decrees', ()):
                v = e['decrees'][q]
                if v != n: out.append(f'round {e["round"]}: {q} = {v} ({v:#x})  decreed at {e["span"]}: {e["key"]}'); n = v
        rd = [f'  read at {e["at"]:#x} by {e["span"]}: {e["key"]}' for e in ev if q in e.get('reads', ())]
        return out + (rd or (['  nobody reads it'] if out else [f'{q}: no such name']))
    for e in ev:
        if e['id'] not in hit: continue
        pad = '  ' * e['depth']
        out.append(f'{pad}{e["at"]:#x} +{e["size"]}  {e["key"]}    <- {e["span"]}' + (f'  [{e["rule"]}]' if 'rule' in e else ''))
        if e['kind'] == 'cell':
            hist = [x for x in f.events if x['kind'] == 'cell' and x['span'] == e['span'] and x['outcome'] == 'executed']
            for x in hist: out.append(f'{pad}  round {x["round"]}: executed, {x["why"]}; {x["size"]} bytes')
        for a in e.get('arms', ()): out.append(f'{pad}  arm {a["arm"]} {a["guard"] or "(otherwise)"}: {a["verdict"]}')
        for r in e.get('rejected', ()): out.append(f'{pad}  did not match: {r["pattern"]}  ({r["span"]})')
        for k, *v in e.get('notes', ()): out.append(f'{pad}  @{k} {" ".join(map(str, v))}')
        if 'overlay' in e: out.append(f'{pad}  from an overlay')
    return out or [f'{q}: nothing there']

if __name__ == '__main__':
    import json
    a = sys.argv[1:]; opt = {}; over = []
    while a and a[0].startswith('--'):
        k = a.pop(0)[2:]
        if k in ('stats', 'listing', 'coverage'): opt[k] = True
        elif k == 'with' and a: over.append(a.pop(0))
        elif k in ('trace', 'why', 'provenance') and a: opt[k] = a.pop(0)
        else: sys.exit(__doc__)
    if len(a) < 2: sys.exit(__doc__)
    f = Fiat(HostDevices(a[2:])); d = None
    if 'listing' in opt: f.trace = []
    if opt.keys() & {'trace', 'why', 'provenance', 'coverage'}: f.events = []
    try:
        f.over = tuple(over)
        d = f.build(a[0])
    except (FiatError, OSError) as e: sys.stderr.write(f'fiat: {e}\n')
    if d is not None: open(a[1], 'wb').write(d); os.chmod(a[1], 0o755)
    # a failed build is exactly when the trace matters, so these come out either way
    if 'trace' in opt:
        with open(opt['trace'], 'w') as t:
            for e in f.events: t.write(json.dumps(e) + '\n')
            t.write(json.dumps(dict(summary=f.stats, ok=d is not None, overlay={k: n for k, (r, n) in f.uses.items()})) + '\n')
    if 'why' in opt and f.events: print('\n'.join(why(f, opt['why'])))
    if d is None: sys.exit(1)
    if 'provenance' in opt:
        last = [e for e in f.events if e['round'] == f.stats['rounds']]; off = 0; by = {e['id']: e for e in last}; rows = []
        kids = {}
        for e in last: kids.setdefault(e['parent'], []).append(e)
        def leaves(e, chain, at0, off):
            chain = chain + [dict(span=e['span'], **({'rule': e['rule']} if 'rule' in e else {}), **({'notes': e['notes']} if 'notes' in e else {}))]
            ks = [k for k in kids.get(e['id'], ()) if k['size']]
            if not ks or sum(k['size'] for k in ks) != e['size']: rows.append(dict(offset=off + e['at'] - at0, size=e['size'], address=e['at'], chain=chain))
            else:
                for k in ks: leaves(k, chain, at0, off)
        for e in kids.get(0, ()):
            if e['size']: leaves(e, [], e['at'], off); off += e['size']
        rec = dict(format='fiat.provenance', version=1, root=a[0], arguments=a[2:], inputs=f.inputs, overlays=over, output=dict(size=len(d), sha256=hashlib.sha256(d).hexdigest()), bytes=rows)
        json.dump(rec, open(opt['provenance'], 'w'), indent=1)
    for dep, ad, t, b in f.trace or (): print(f'{ad:08x}  {b.hex():<24} {"  " * dep}{t}')
    if 'coverage' in opt:
        live = {r.id for rs in f.rules.values() for r in rs}
        for r, n in f.uses.values():
            gone = [v for k, *v in f.notes.get(r.where, ()) if k == 'for' and v[0] not in live]
            print(f'{r.where}: {r.text()}: ' + (f'applied {n}' if n else 'never applied') + (f'; stale, written for {gone[0][0]}' if gone else ''))
    if 'stats' in opt: print(f.stats, len(d), 'bytes')
