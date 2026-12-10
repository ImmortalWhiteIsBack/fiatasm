#!/usr/bin/env python3
"""M6a gate test:
1. Overlays (--with) produce byte-identical outputs across fiat0, build/fiat-x64, and build/fiat-a64.
2. tools/search.py finds a planted improvement (rejecting semantically broken and worse candidates),
   emits @for and @tested annotations, and reports no improvement when none exists.
"""
import os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT0 = os.path.join(ROOT, 'build', 'fiat0')
FIAT = os.path.join(ROOT, 'build', 'fiat')
FIAT_X64 = os.path.join(ROOT, 'build', 'fiat-x64')
FIAT_A64 = os.path.join(ROOT, 'build', 'fiat-a64')
QA = shutil.which('qemu-aarch64-static') or shutil.which('qemu-aarch64') or 'qemu-aarch64-static'
SEARCH = os.path.join(ROOT, 'tools', 'search.py')

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f'failed ({p.returncode}): {cmd}\nstdout: {p.stdout}\nstderr: {p.stderr}')
    return p.stdout

with tempfile.TemporaryDirectory() as tmp:
    src = os.path.join(ROOT, 'spikes', 'lux-x64.fi')

    # 1. Planted improvement + wrong candidate + worse candidate
    cands = os.path.join(tmp, 'cands.fi')
    with open(cands, 'w') as f:
        f.write('''
; Worse candidate (forces 5-byte near jump everywhere)
rule jmp t => jmp.near t

; Semantically broken candidate (sets reg to 1 instead of 0 -- must be rejected by bench!)
rule set d:reg, v
| v == 0 => mov d, 1
end

; Planted winning candidate (xor d, d is 3 bytes instead of 7 bytes for mov d, 0)
rule set d:reg, v
| v == 0 => xor d, d
end
''')

    out_ov = os.path.join(tmp, 'best.fi')
    out_log = run([
        sys.executable, SEARCH, src,
        '--candidates', cands,
        '--out', out_ov,
        '--bench', 'test "$({bin})" = "fiat lux"',
        '--fiat', FIAT,
    ])
    assert 'found 1 improvement' in out_log, f'expected 1 improvement, got: {out_log}'
    ov_text = open(out_ov).read()
    assert '@for "set@' in ov_text, f'missing @for annotation:\n{ov_text}'
    assert '@tested "search:' in ov_text, f'missing @tested annotation:\n{ov_text}'
    assert 'xor d, d' in ov_text and 'mov d, 1' not in ov_text and 'jmp.near' not in ov_text, \
        f'unexpected overlay content:\n{ov_text}'

    # Verify byte identity across fiat0, build/fiat-x64, and build/fiat-a64 with the discovered overlay
    b0 = os.path.join(tmp, 'out0')
    bx = os.path.join(tmp, 'outx')
    ba = os.path.join(tmp, 'outa')
    base = os.path.join(tmp, 'base')
    run([FIAT0, src, base])
    run([FIAT0, '--with', out_ov, src, b0])
    run([FIAT_X64, '--with', out_ov, src, bx])
    run([QA, FIAT_A64, '--with', out_ov, src, ba])
    d0, dx, da = open(b0, 'rb').read(), open(bx, 'rb').read(), open(ba, 'rb').read()
    assert d0 == dx == da, 'overlay output differs across fiat0 / fiat-x64 / fiat-a64'
    assert len(d0) < os.path.getsize(base), 'overlay did not shrink binary'
    assert run([b0]).strip() == 'fiat lux'
    print(f'ok  search planted improvement: {os.path.getsize(base)} -> {len(d0)} bytes, fiat0 == fiat-x64 == fiat-a64')

    # 2. No improvement case (only worse + broken candidates)
    bad_cands = os.path.join(tmp, 'bad_cands.fi')
    with open(bad_cands, 'w') as f:
        f.write('''
rule jmp t => jmp.near t
rule set d:reg, v
| v == 0 => mov d, 1
end
''')
    no_ov = os.path.join(tmp, 'none.fi')
    out_none = run([
        sys.executable, SEARCH, src,
        '--candidates', bad_cands,
        '--out', no_ov,
        '--bench', 'test "$({bin})" = "fiat lux"',
        '--fiat', FIAT,
    ])
    assert 'no improvement' in out_none, f'expected no improvement, got: {out_none}'
    assert not os.path.exists(no_ov), 'overlay should not be written when no improvement exists'
    print('ok  search no-improvement case verified')
