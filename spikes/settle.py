"""S3: is an incremental build byte-identical to a cold one? what do relaxation worst cases cost?"""
import sys, random, time, subprocess
LIB='''rule jmp t
| fits(8, t - $ - 2) => emit 1, 0xEB, t - $ - 2
|
    emit 1, 0xE9
    emit 4, t - $ - 5
end
rule nop => emit 1, 0x90
rule id
    emit 1, n[0] & 127
    ghost n[0] = n[0] + 1
end
rule
    id
    nop
=>
    id
    ghost r = 3
end
'''
class Session:
    def __init__(s):
        s.p = subprocess.Popen(['build/fiat-session', '--session'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def put(s, path, text):
        b = text.encode()
        s.p.stdin.write(f'PUT {path} {len(b)}\n'.encode() + b)
    def reset(s):
        s.p.stdin.write(b'RESET\n')
    def build(s, root):
        s.p.stdin.write(f'BUILD {root}\n'.encode()); s.p.stdin.flush()
        hdr = s.p.stdout.readline().decode().split()
        status, rnd, cells, exe, reu, n = hdr[0], int(hdr[1]), int(hdr[2]), int(hdr[3]), int(hdr[4]), int(hdr[5])
        payload = s.p.stdout.read(n)
        st = dict(rounds=rnd, cells=cells, executed=exe, reused=reu)
        if status == 'OK': return payload, st
        return 'ERR ' + payload.decode(errors='replace')[:60], st
    def close(s):
        s.p.stdin.close(); s.p.wait()

S_INC = Session(); S_COLD = Session()
S_INC.put('l.fi', LIB); S_COLD.put('l.fi', LIB)

def build(lines, inc=False):
    t = time.time(); s = S_INC if inc else S_COLD
    if not inc: s.reset()
    s.put('m.fi', 'include "l.fi"\n' + '\n'.join(lines))
    r, st = s.build('m.fi')
    return r, st, time.time() - t

rnd = random.Random(1)
def gen(n):
    L = ['org 0x1000', 'ghost n[0] = 0', 'emit 4, last(n[0])']
    for i in range(n):
        L.append(f'L{i}:'); L.append(f'jmp L{rnd.randrange(n)}')
        k = rnd.random()
        if k < .3: L.append(f'fill {rnd.randrange(40)}, 0x90')
        if k > .9: L.append('fill (0-$)&15')
        if .6 < k < .7: L.append('id')
        if .65 < k < .75: L.append('nop')
        if .3 < k < .35: L.append('emit 1, known(r)')
        if .5 < k < .55: L.append(f'emit 8, L{rnd.randrange(n)}')
    return L

bad = 0; res = resu = 0; errs = 0
for trial in range(40):
    L = gen(60); S_INC.reset(); build(L, True)
    for e in range(12):
        i = rnd.randrange(3, len(L)); k = rnd.random()
        if k < .3: L.insert(i, f'fill {rnd.randrange(150)}, 0x90')
        elif k < .6 and not L[i].endswith(':'): L.pop(i)
        elif k < .75: L.insert(i, rnd.choice(['id', 'nop', 'emit 1, known(r)', 'ghost r = 1']))
        else: L.insert(i, f'jmp L{rnd.randrange(60)}')
        a, st, _ = build(L, True); b, st2, _ = build(L, False)
        if a != b: bad += 1; print('DIFF', a[:50], b[:50])
        if isinstance(b, str): errs += 1
        res += st['executed']; resu += st2['executed']
print('edits', 40 * 12, 'mismatches', bad, 'errors', errs, 'cells executed incremental/cold', res, resu)
for n in (100, 400):
    L = ['org 0']
    for i in range(n): L += [f'A{i}:', f'jmp B{i}', 'fill 60, 0x90'] + ([f'B{i-2}:'] if i >= 2 else [])
    L += ['fill 4,0x90', f'B{n-2}:', f'B{n-1}:', 'fill 100']
    print('domino', n, build(L, False)[1:])
L = ['org 0'] + [x for i in range(3000) for x in (f'L{i}:', f'jmp L{rnd.randrange(max(0, i-60), min(3000, i+60))}')]
S_INC.reset(); print('3000 jumps cold', build(L, True)[1:])
L.insert(1, 'nop'); print('  + nop at the very start', build(L, True)[1:])
L.insert(3000, 'jmp L5'); print('  + jmp mid', build(L, True)[1:])
print('liar', build(['if x == 0', 'let x = 1', 'else', 'let x = 0', 'end'], False)[0])
print('growing', build(['let a = b + 1', 'let b = a'], False)[0])
print('undefined', build(['emit 4, nowhere'], False)[0])
S_INC.close(); S_COLD.close()
sys.exit(bad > 0)
