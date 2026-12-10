#!/usr/bin/env python3
"""M1 step 3 check: verify src/block.fi AST dump agrees identically between x86-64 and AArch64
on every .fi file in the repository and every source in tests/cases.txt."""
import glob, os, subprocess, sys, tempfile

bad = 0
checked = 0
x64 = ['build/blockdump-x64']
a64 = ['qemu-aarch64-static', 'build/blockdump-a64']

def verify(label, path):
    global bad, checked
    checked += 1
    p1 = subprocess.run(x64 + [path], capture_output=True, text=True)
    p2 = subprocess.run(a64 + [path], capture_output=True, text=True)
    if p1.returncode != p2.returncode or p1.stdout != p2.stdout:
        bad += 1
        print(f'FAIL {label}: x64 rc={p1.returncode} a64 rc={p2.returncode}')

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

print(f'blockdump: {checked} files x 2 CPUs agree, {bad} failures')
sys.exit(bad > 0)
