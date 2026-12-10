#!/usr/bin/env python3
"""Gate test for source-level `with "path"` overlay directive (issue #26, SPEC §§3, 12)."""
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT0 = os.path.join(ROOT, 'build', 'fiat0')
FIAT_X64 = os.path.join(ROOT, 'build', 'fiat-x64')
FIAT_A64 = os.path.join(ROOT, 'build', 'fiat-a64')
FIAT_RV64 = os.path.join(ROOT, 'build', 'fiat-rv64')
QA = shutil.which('qemu-aarch64-static') or shutil.which('qemu-aarch64')
QRV = shutil.which('qemu-riscv64-static') or shutil.which('qemu-riscv64')

IMPL_CMDS = [
    ('fiat0', [FIAT0]),
    ('fiat-x64', [FIAT_X64]),
]
if QA and os.path.exists(FIAT_A64):
    IMPL_CMDS.append(('fiat-a64', [QA, FIAT_A64]))
if QRV and os.path.exists(FIAT_RV64):
    IMPL_CMDS.append(('fiat-rv64', [QRV, FIAT_RV64]))

def run_ok(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f'failed ({p.returncode}): {cmd}\nstdout: {p.stdout}\nstderr: {p.stderr}')
    return p.stdout

def run_err(cmd, needle):
    p = subprocess.run(cmd, capture_output=True, text=True)
    assert p.returncode != 0, f'expected failure for {cmd}, got exit 0'
    assert needle in p.stderr, f'expected {needle!r} in stderr for {cmd}, got:\n{p.stderr}'

def assemble_all(src, extra_cli=()):
    outs = {}
    with tempfile.TemporaryDirectory() as td:
        for name, base in IMPL_CMDS:
            out = os.path.join(td, name + '.bin')
            run_ok(base + list(extra_cli) + [src, out])
            outs[name] = open(out, 'rb').read()
    ref = outs['fiat0']
    for name, data in outs.items():
        assert data == ref, f'{name} output {data.hex()} != fiat0 {ref.hex()}'
    return ref

with tempfile.TemporaryDirectory() as tmp:
    sub = os.path.join(tmp, 'sub')
    os.makedirs(sub)

    # 1. Source `with` outranks rules defined later in main file and included files,
    #    including shape overlays and `next` fallthrough.
    open(os.path.join(sub, 'ov1.fi'), 'w').write('''
rule op x
| x == 0 => emit 1, 0xAA
end
rule
    pair a
    pair b
=>
    emit 1, a + b + 0x10
end
''')
    open(os.path.join(sub, 'lib.fi'), 'w').write('''
rule op x => emit 1, x
rule pair x => emit 1, x
''')
    src1 = os.path.join(tmp, 'prog1.fi')
    open(src1, 'w').write('''
with "sub/ov1.fi"
include "sub/lib.fi"
op 0
op 5
pair 2
pair 3
''')
    got = assemble_all(src1)
    assert got == bytes([0xAA, 0x05, 0x15]), f'unexpected bytes: {got.hex()}'

    # 2. Multiple source `with` directives: later wins; `next` falls through to earlier `with` then normal rule.
    open(os.path.join(sub, 'ov2.fi'), 'w').write('''
rule op x
| x == 0
    emit 1, 0xBB
    next op 0
end
''')
    src2 = os.path.join(tmp, 'prog2.fi')
    open(src2, 'w').write('''
with "sub/ov1.fi"
with "sub/ov2.fi"
include "sub/lib.fi"
op 0
op 7
''')
    got2 = assemble_all(src2)
    assert got2 == bytes([0xBB, 0xAA, 0x07]), f'unexpected bytes: {got2.hex()}'

    # 3. CLI `--with` outranks source `with`.
    cli_ov = os.path.join(tmp, 'cli.fi')
    open(cli_ov, 'w').write('''
rule op x
| x == 0 => emit 1, 0xCC
end
''')
    got3 = assemble_all(src2, extra_cli=['--with', cli_ov])
    assert got3 == bytes([0xCC, 0x07]), f'CLI --with did not outrank source with: {got3.hex()}'

    # 4. Relative `with` inside an included file resolves relative to that included file.
    open(os.path.join(sub, 'inc_with.fi'), 'w').write('''
with "ov1.fi"
include "lib.fi"
''')
    src4 = os.path.join(tmp, 'prog4.fi')
    open(src4, 'w').write('''
include "sub/inc_with.fi"
op 0
op 9
''')
    got4 = assemble_all(src4)
    assert got4 == bytes([0xAA, 0x09]), f'relative with in include failed: {got4.hex()}'

    # 5. `with` inside an overlay file is rejected (`an overlay holds only rules`).
    bad_nested = os.path.join(tmp, 'bad_nested.fi')
    open(bad_nested, 'w').write('with "sub/ov1.fi"\n')
    src5 = os.path.join(tmp, 'prog5.fi')
    open(src5, 'w').write('with "bad_nested.fi"\nemit 1, 1\n')
    for name, base in IMPL_CMDS:
        run_err(base + [src5, os.path.join(tmp, 'no.bin')], 'an overlay holds only rules')

    # 6. Non-rule statement inside a `with` target is rejected.
    bad_stmt = os.path.join(tmp, 'bad_stmt.fi')
    open(bad_stmt, 'w').write('emit 1, 0xFF\n')
    src6 = os.path.join(tmp, 'prog6.fi')
    open(src6, 'w').write('with "bad_stmt.fi"\nemit 1, 1\n')
    for name, base in IMPL_CMDS:
        run_err(base + [src6, os.path.join(tmp, 'no.bin')], 'an overlay holds only rules')

    # 7. --coverage and --provenance include source `with` overlays.
    prov_path = os.path.join(tmp, 'prov.json')
    out7 = os.path.join(tmp, 'out7.bin')
    cov_out = run_ok([os.path.join(ROOT, 'build', 'fiat'), '--coverage', '--provenance', prov_path, src1, out7])
    assert 'applied 1' in cov_out, f'expected coverage hit, got:\n{cov_out}'
    prov = json.load(open(prov_path))
    assert any('ov1.fi' in p for p in prov.get('overlays', [])), f'ov1.fi missing from provenance overlays: {prov.get("overlays")}'
    assert any('ov1.fi' in p for p in prov.get('inputs', {})), f'ov1.fi missing from provenance inputs: {prov.get("inputs")}'

    # 8. --session mode handles adding, editing, and removing `with` overlays cleanly.
    p = subprocess.Popen([os.path.join(ROOT, 'build', 'fiat-session'), '--session'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def session_put(path, text):
        b = text.encode()
        p.stdin.write(f'PUT {path} {len(b)}\n'.encode() + b)
        p.stdin.flush()
    def session_build(path):
        p.stdin.write(f'BUILD {path}\n'.encode())
        p.stdin.flush()
        hdr = p.stdout.readline().decode().strip().split()
        assert hdr[0] == 'OK', f'session build failed: {hdr}'
        n = int(hdr[5])
        return p.stdout.read(n)

    v_ov = os.path.join(tmp, 'v_ov.fi')
    v_main = os.path.join(tmp, 'v_main.fi')
    session_put(v_ov, 'rule k => emit 1, 0x11\n')
    session_put(v_main, 'with "v_ov.fi"\nrule k => emit 1, 0x01\nk\n')
    assert session_build(v_main) == bytes([0x11])
    # Edit overlay
    session_put(v_ov, 'rule k => emit 1, 0x22\n')
    assert session_build(v_main) == bytes([0x22])
    # Remove `with` directive
    session_put(v_main, 'rule k => emit 1, 0x01\nk\n')
    assert session_build(v_main) == bytes([0x01])
    p.stdin.close(); p.wait()

    print(f'ok  source-level `with` verified across {len(IMPL_CMDS)} impl(s), --coverage, --provenance, --session')
