#!/usr/bin/env python3
"""M1 step 3 check: compare src/block.fi AST dump (x64 & a64) against seed/lab.py
on every .fi file in the repository and every source in tests/cases.txt."""
import glob, os, subprocess, sys, tempfile
sys.path.insert(0, 'seed')
import lab

def dump_nodes(nodes):
    out = []
    for n in nodes:
        if n[0] == 's':
            out.append(f'S{len(n[1])}')
        elif n[0] == 'if':
            out.append(f'I{len(n[1])}({dump_nodes(n[2])})({dump_nodes(n[3])})')
        elif n[0] == 'rule':
            r = n[1]
            if isinstance(r, lab.Shape):
                out.append(f'H{len(r.lines)}:{len(r.guard)}({dump_nodes(r.body)})')
            else:
                arms = ''.join(f'A{len(g)}({dump_nodes(b)})' for g, b in r.arms)
                out.append(f'R{len(r.pat)}:{len(r.arms)}[{arms}]')
    return ''.join(x + ' ' for x in out)

def lab_dump(path):
    f = lab.Fiat()
    f.inputs, f.notes = {}, {}
    lines = f.lines(path, [])
    nodes, _ = lab.parse(lines)
    return dump_nodes(nodes) + '\n'

bad = 0
checked = 0
bins = [('x64', ['build/blockdump-x64']), ('a64', ['qemu-aarch64-static', 'build/blockdump-a64'])]

def verify(label, path):
    global bad, checked
    checked += 1
    try:
        want = lab_dump(path)
        want_ok = True
    except (lab.FiatError, OSError):
        want = None
        want_ok = False
    for arch, cmd in bins:
        p = subprocess.run(cmd + [path], capture_output=True, text=True)
        if want_ok:
            if p.returncode != 0 or p.stdout != want:
                bad += 1
                print(f'FAIL {arch} {label}: rc={p.returncode} err={p.stderr.strip()!r}')
                if p.returncode == 0:
                    print(f'  got : {p.stdout[:120]!r}\n  want: {want[:120]!r}')
        else:
            if p.returncode == 0:
                bad += 1
                print(f'FAIL {arch} {label}: expected error, got ok')

for pat in ('lib/*.fi', 'src/*.fi', 'spikes/*.fi'):
    for p in sorted(glob.glob(pat)):
        verify(p, p)

text = [l for l in open('tests/cases.txt').read().split('\n') if not l.startswith('# ')]
with tempfile.TemporaryDirectory() as d:
    for block in '\n'.join(text).split('\n=== '):
        block = block.removeprefix('=== ')
        if not block.strip(): continue
        name, _, rest = block.partition('\n')
        lines = rest.split('\n')
        k = next(i for i, l in enumerate(lines) if l.startswith('---'))
        src = '\n'.join(lines[:k]) + '\n'
        p = os.path.join(d, f'{name}.fi')
        open(p, 'w').write(src)
        verify(f'case:{name}', p)

print(f'blockdump: {checked} files x {len(bins)} CPUs, {bad} failures')
sys.exit(bad > 0)
