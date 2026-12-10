#!/usr/bin/env python3
"""M1 step 2 check: compare src/lex.fi token dump (x64 & a64) against seed/lab.py
on every .fi file in the repository and every source in tests/cases.txt."""
import glob, os, subprocess, sys, tempfile
sys.path.insert(0, 'seed')
import lab

def lab_dump(path):
    f = lab.Fiat()
    f.inputs, f.notes = {}, {}
    lines = f.lines(path, [])
    out = []
    for toks, _ in lines:
        parts = []
        for k, v in toks:
            if k == 'num': parts.append(f'N{v & ((1 << 64) - 1):016x}')
            elif k == 'str': parts.append('S' + v.hex())
            elif k == 'id': parts.append('I' + v)
            elif k == 'op': parts.append('O' + v)
        out.append(' '.join(parts))
    return '\n'.join(out) + ('\n' if out else '')

bad = 0
checked = 0
bins = [('x64', ['build/lexdump-x64']), ('a64', ['qemu-aarch64-static', 'build/lexdump-a64'])]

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
                    for i, (a, b) in enumerate(zip(p.stdout.splitlines(), want.splitlines()), 1):
                        if a != b:
                            print(f'  line {i}:\n    got : {a}\n    want: {b}')
                            break
        else:
            if p.returncode == 0:
                bad += 1
                print(f'FAIL {arch} {label}: expected error, got ok')

# 1. Every .fi file in lib/, src/, spikes/
for pat in ('lib/*.fi', 'src/*.fi', 'spikes/*.fi'):
    for p in sorted(glob.glob(pat)):
        verify(p, p)

# 2. Every test source in tests/cases.txt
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

print(f'lexdump: {checked} files x {len(bins)} CPUs, {bad} failures')
sys.exit(bad > 0)
