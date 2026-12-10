#!/usr/bin/env python3
"""Run encoding rules backwards: a disassembler derived from the same rules that assemble.
usage: dis.py LIB.fi IMAGE [ADDRESS [SKIP [LENGTH]]]

No decoding tables. Each rule is probed with sample operands to learn which output bits each operand bit moves.
Decoding solves for the operands, then ASSEMBLES THE ANSWER and compares, so a printed instruction is never wrong;
what cannot be decoded is printed as bytes."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'seed')); import lab
class Dis:
    def __init__(s, lib):
        s.f = f = lab.Fiat(); f.build(lib); f.events = []; s.lib = os.path.basename(lib); s.memo = {}
        s.regs = {}
        for n, (v, k, c) in f.cur.items():
            if c: s.regs.setdefault(c, {}).setdefault(v, n)
        s.t = []
        for h, rs in f.rules.items():
            for r in rs:
                if os.path.basename(r.where.split(':')[0]) == s.lib and not re.match(r'[xa]\.', h): s.learn(r)
        s.t.sort(key=lambda t: -t['len'])
    def asm(s, text, pos=0, floors=()):
        k = (text, pos, floors)
        if k in s.memo: return s.memo[k]
        f = s.f; f.shapes, f.rules_ = (), f.rules
        try: c = f.run_cell([(('s', lab.lex(text, ''), 'dis'), {}, None, ())], None, pos, '', (floors, ()))
        except lab.FiatError: c = None
        r = None if c is None or c.errors or not c.data else (c.data, c.tree, tuple((n[0], tuple(a['arm'] for a in n[7] if a['verdict'].startswith('taken'))) for n in c.tree))
        s.memo[k] = r; return r
    def text(s, r, val):
        out = []
        for x in r.pat:
            if x[0] == 'lit': out.append(str(x[1][1]))
            elif x[2]: out.append(s.regs[x[2]].get(val[x[1]], '?'))
            else: out.append(str(val[x[1]]))
        return ' '.join(out)
    def learn(s, r):
        caps = [(x[1], x[2]) for x in r.pat if x[0] == 'cap']
        if any(c and c not in s.regs for _, c in caps) or sum(1 for _, c in caps if not c) > 1: return
        zero = {n: 0 for n, _ in caps}; first = s.asm(s.text(r, zero))
        if not first: return
        plans = {()}
        for node in first[1]:
            arms = len(node[5].arms)
            for i in range(1, arms): plans.add(((node[0], i),))
        free = [n for n, c in caps if not c]
        rel = 0
        if free:
            far = s.asm(s.text(r, zero), 4096)
            rel = int(bool(far) and far[0] != first[0])
        for fl in plans:
            todo = [dict(zero)] + ([{**zero, **{n: -1 for n in free}}] if free and not rel else [])     # -1 reaches arms meant for negatives
            while todo:
                base = todo.pop()
                fixed = {n for n in base if base[n] != zero[n] and n not in free}
                for bias in (range(0, 9) if rel else [0]):
                    b0 = dict(base); neg = any(base[n] < 0 for n in free); [b0.__setitem__(n, base[n] + bias) for n in free]
                    a0 = s.asm(s.text(r, b0), 0, fl)
                    if not a0: continue
                    L = len(a0[0]); f0 = int.from_bytes(a0[0], 'little'); cols = []; split = None
                    def probe(n, dv):
                        v = dict(b0); v[n] = v[n] + dv; a = s.asm(s.text(r, v), 0, fl)
                        return int.from_bytes(a[0], 'little') ^ f0 if a and len(a[0]) == L and a[2] == a0[2] else None     # same length by the same arms
                    for n, c in caps:
                        if c:
                            if n in fixed: continue
                            for i in range(6):
                                if 1 << i in s.regs[c]:
                                    q = probe(n, 1 << i)
                                    if q is None: split = n
                                    elif q: cols.append((n, 1 << i, q))
                        else:
                            top = None
                            for i in range(64):
                                dv = -(1 << i) if neg else 1 << i; q = probe(n, dv)
                                if q: cols.append((n, dv, q)); top = i
                                elif q is None and top is not None: break
                            q = probe(n, -(1 << i)) if top is not None and i < 64 and not neg else None
                            if q: cols.append((n, -(1 << i), q))
                    basis = []; ok = True
                    for j, (n, d, q) in enumerate(cols):
                        m = 1 << j
                        for pv, vec, mm in basis:
                            if q >> pv & 1: q ^= vec; m ^= mm
                        if q: basis.append((q.bit_length() - 1, q, m))
                    if rel and len(basis) != len(cols): continue
                    s.t.append(dict(rule=r, len=L, f0=f0, cols=cols, basis=basis, base=b0, fl=fl, rel=rel, free=free))
                    if split and not fixed and bias == 0:
                        c = dict(caps)[split]
                        todo += [{**zero, split: v} for v in s.regs[c] if v]
                    if not rel: break
    def one(s, data, pos):
        for t in s.t:
            L = t['len']
            if L > len(data): continue
            q = int.from_bytes(data[:L], 'little') ^ t['f0']; m = 0
            for pv, vec, mm in t['basis']:
                if q >> pv & 1: q ^= vec; m ^= mm
            if q: continue
            v = dict(t['base'])
            for j, (n, d, _) in enumerate(t['cols']):
                if m >> j & 1: v[n] += d
            if t['rel']:
                for n in t['free']: v[n] += pos
            x = s.text(t['rule'], v)
            if '?' in x: continue
            a = s.asm(x, pos, t['fl'])
            if a and a[0] == data[:L]:
                plain = s.asm(x, pos)                  # does the plain statement choose the same encoding?
                return x, L, bool(plain and plain[0] == a[0])
        return None
    def all(s, data, pos):
        o = 0
        while o < len(data):
            h = s.one(data[o:o+64], pos + o)
            if h: yield pos + o, data[o:o+h[1]], h[0], h[2]; o += h[1]
            else: yield pos + o, data[o:o+1], f'emit 1, {data[o]}', None; o += 1
if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    d = open(sys.argv[2], 'rb').read(); n = [int(x, 0) for x in sys.argv[3:]] + [0, 0, 0]; d = d[n[1]:]; d = d[:n[2]] if n[2] else d
    for a, b, t, same in Dis(sys.argv[1]).all(d, n[0]): print(f'{a:8x}  {b.hex():<24} {t}' + ('' if same or same is None else '    ; not the encoding Fiat would pick'))
