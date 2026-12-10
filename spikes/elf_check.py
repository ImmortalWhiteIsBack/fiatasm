#!/usr/bin/env python3
"""M5 ELF verification harness:
1. Multi-segment W^X ELF64 executables (lib/elf-seg.fi) on x86-64 and AArch64 (qemu):
   verifies readelf -l (R, R E, RW; no RWX; real .bss MemSiz > FileSiz), readelf -S, and execution.
2. Relocatable ELF64 .o objects (lib/elf-obj.fi) on x86-64 and AArch64:
   verifies readelf -h -S -s -r, links against a C driver with gcc / aarch64-linux-gnu-gcc, and executes.
3. Opt-in provenance ELF note (--provenance-note) on both lib/elf.fi and lib/elf-seg.fi:
   verifies readelf -n, readelf -S, embedded JSON validity, determinism, and execution.
"""
import hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT0 = os.path.join(ROOT, 'build', 'fiat0')
FIAT_SELF = os.path.join(ROOT, 'build', 'fiat-x64')
QA = shutil.which('qemu-aarch64-static') or shutil.which('qemu-aarch64') or 'qemu-aarch64-static'

def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f'cmd failed ({p.returncode}): {cmd}\nstdout: {p.stdout}\nstderr: {p.stderr}')
    return p.stdout

def check_elf_seg(tmp):
    # x86-64 multi-segment executable: reads .rodata, mutates .data, verifies zeroed .bss at +12000, writes "seg ok B\n"
    x64_src = os.path.join(tmp, 'seg-x64.fi')
    with open(x64_src, 'w') as f:
        f.write(f'''include "{ROOT}/lib/x64.fi"
let ELF_MACHINE = 62
include "{ROOT}/lib/elf-seg.fi"

msg:
    emit 1, "seg ok "
msg_end:

elf.text
start:
    ; increment byte in .data ('A' -> 'B')
    mov r8, counter
    mov al, [r8 + 0]
    add rax, 1
    mov [r8 + 0], al
    ; verify .bss at +12000 is zero-initialized, then write [counter] and '\\n' there
    mov r9, bss_start
    add r9, 12000
    mov bl, [r9 + 0]
    cmp rbx, 0
    jne fail
    mov [r9 + 0], al
    mov rcx, 10
    mov [r9 + 1], cl
    ; write(1, msg, 7)
    mov rax, 1
    mov rdi, 1
    mov rsi, msg
    mov rdx, msg_end - msg
    syscall
    ; write(1, bss_start + 12000, 2)
    mov rax, 1
    mov rdi, 1
    mov rsi, r9
    mov rdx, 2
    syscall
    ; exit(0)
    mov rax, 60
    mov rdi, 0
    syscall
fail:
    mov rax, 60
    mov rdi, 99
    syscall

elf.data
counter:
    emit 1, 65
elf.end 16384
''')

    a64_src = os.path.join(tmp, 'seg-a64.fi')
    with open(a64_src, 'w') as f:
        f.write(f'''include "{ROOT}/lib/a64.fi"
let ELF_MACHINE = 183
include "{ROOT}/lib/elf-seg.fi"

msg:
    emit 1, "seg ok "
msg_end:

elf.text
start:
    ; increment byte in .data ('A' -> 'B')
    mov x9, counter
    ldrb x10, [x9 + 0]
    add x10, x10, 1
    strb x10, [x9 + 0]
    ; verify .bss at +12000 is zero-initialized, then write [counter] and '\\n' there
    mov x11, bss_start
    mov x12, 12000
    add x11, x11, x12
    ldrb x13, [x11 + 0]
    cmp x13, 0
    b.ne fail
    strb x10, [x11 + 0]
    mov x14, 10
    strb x14, [x11 + 1]
    ; write(1, msg, 7)
    mov x8, 64
    mov x0, 1
    mov x1, msg
    mov x2, msg_end - msg
    svc 0
    ; write(1, bss_start + 12000, 2)
    mov x8, 64
    mov x0, 1
    mov x1, x11
    mov x2, 2
    svc 0
    ; exit(0)
    mov x8, 93
    mov x0, 0
    svc 0
fail:
    mov x8, 93
    mov x0, 99
    svc 0

elf.data
counter:
    emit 1, 65
elf.end 16384
''')

    for arch, src, runner in (('x64', x64_src, []), ('a64', a64_src, [QA])):
        out_bin = os.path.join(tmp, f'seg-{arch}')
        run([FIAT0, src, out_bin])
        if os.path.exists(FIAT_SELF):
            out_self = os.path.join(tmp, f'seg-{arch}-self')
            run([FIAT_SELF, src, out_self])
            assert open(out_bin, 'rb').read() == open(out_self, 'rb').read(), f'{arch}: fiat0 vs fiat-x64 mismatch'
        ph = run(['readelf', '-W', '-l', out_bin])
        loads = [ln for ln in ph.splitlines() if ln.strip().startswith('LOAD')]
        assert len(loads) == 3, f'{arch}: expected 3 PT_LOAD, got {len(loads)}:\n{ph}'
        flags = []
        for ln in loads:
            # Format: LOAD offset vaddr paddr filesz memsz flags align
            m = re.search(r'0x[0-9a-f]+\s+0x[0-9a-f]+\s+0x[0-9a-f]+\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+)\s+([RWE ]+?)\s+0x', ln)
            assert m, f'{arch}: could not parse PT_LOAD line: {ln}'
            flags.append((int(m.group(1), 16), int(m.group(2), 16), m.group(3).strip()))
        assert [f[2] for f in flags] == ['R', 'R E', 'RW'], f'{arch}: unexpected PT_LOAD flags: {flags}'
        assert flags[2][1] - flags[2][0] == 16384, f'{arch}: .bss memsz-filesz mismatch: {flags[2]}'

        sh = run(['readelf', '-W', '-S', out_bin])
        for sec in ('.rodata', '.text', '.data', '.bss', '.shstrtab'):
            assert sec in sh, f'{arch}: missing section {sec} in readelf -S:\n{sh}'
        assert 'NOBITS' in sh, f'{arch}: missing NOBITS for .bss'

        got = run(runner + [out_bin])
        assert got == 'seg ok B\n', f'{arch}: unexpected output {got!r}'
        print(f'ok  elf-seg {arch}: 3 PT_LOAD (R, R E, RW; +16384 .bss), 6 sections, output={got.strip()!r}')

def check_elf_obj(tmp):
    c_driver = os.path.join(tmp, 'driver.c')
    with open(c_driver, 'w') as f:
        f.write('''#include <stdio.h>
long c_helper(long x) { return x * 3; }
extern long fiat_compute(long a, long b);
int main(void) {
    long r = fiat_compute(10, 5);
    if (r != 52) { fprintf(stderr, "expected 52, got %ld\\n", r); return 1; }
    printf("obj ok %ld\\n", r);
    return 0;
}
''')

    x64_obj_src = os.path.join(tmp, 'mod-x64.fi')
    with open(x64_obj_src, 'w') as f:
        f.write(f'''include "{ROOT}/lib/x64.fi"
let ELF_MACHINE = 62
include "{ROOT}/lib/elf-obj.fi"

obj.extern sym_helper, "c_helper"

obj.func "fiat_compute"
    ; SysV AMD64: rdi = a, rsi = b; call c_helper(a + b) + 7
    push rbp
    mov rbp, rsp
    add rdi, rsi
    obj.call_x64 sym_helper
    add rax, 7
    pop rbp
    ret

obj.end
''')

    a64_obj_src = os.path.join(tmp, 'mod-a64.fi')
    with open(a64_obj_src, 'w') as f:
        f.write(f'''include "{ROOT}/lib/a64.fi"
let ELF_MACHINE = 183
include "{ROOT}/lib/elf-obj.fi"

obj.extern sym_helper, "c_helper"

obj.func "fiat_compute"
    ; AAPCS64: x0 = a, x1 = b; save lr (x30), call c_helper(a + b) + 7
    push x30
    add x0, x0, x1
    obj.call_a64 sym_helper
    add x0, x0, 7
    pop x30
    ret

obj.end
''')

    for arch, src, cc, cc_flags, runner in (
        ('x64', x64_obj_src, 'gcc', ['-O2'], []),
        ('a64', a64_obj_src, 'aarch64-linux-gnu-gcc', ['-O2', '-static'], [QA]),
    ):
        obj = os.path.join(tmp, f'mod-{arch}.o')
        exe = os.path.join(tmp, f'mod-{arch}')
        run([FIAT0, src, obj])
        if os.path.exists(FIAT_SELF):
            obj_self = os.path.join(tmp, f'mod-{arch}-self.o')
            run([FIAT_SELF, src, obj_self])
            assert open(obj, 'rb').read() == open(obj_self, 'rb').read(), f'{arch}: elf-obj fiat0 vs fiat-x64 mismatch'

        hdr = run(['readelf', '-W', '-h', '-S', '-s', '-r', obj])
        assert 'REL (Relocatable file)' in hdr, f'{arch}: not ET_REL:\n{hdr}'
        assert 'fiat_compute' in hdr and 'c_helper' in hdr, f'{arch}: missing symbols:\n{hdr}'
        assert '.rela.text' in hdr, f'{arch}: missing .rela.text:\n{hdr}'

        run([cc] + cc_flags + [c_driver, obj, '-o', exe])
        got = run(runner + [exe])
        assert got == 'obj ok 52\n', f'{arch}: unexpected linked output {got!r}'
        print(f'ok  elf-obj {arch}: ET_REL linked with {cc}, output={got.strip()!r}')

def extract_note_json(path):
    """Parse ELF64 .note.fiat.provenance section directly and verify Elf64_Nhdr."""
    data = open(path, 'rb').read()
    e_shoff = struct.unpack_from('<Q', data, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHH', data, 58)
    assert e_shentsize == 64 and e_shnum > 0
    shstr_off, shstr_sz = struct.unpack_from('<QQ', data, e_shoff + e_shstrndx * 64 + 24)
    shstr = data[shstr_off:shstr_off + shstr_sz]
    for i in range(e_shnum):
        sh_name, sh_type = struct.unpack_from('<II', data, e_shoff + i * 64)
        sh_off, sh_sz = struct.unpack_from('<QQ', data, e_shoff + i * 64 + 24)
        end = shstr.index(0, sh_name)
        name = shstr[sh_name:end].decode()
        if name == '.note.fiat.provenance':
            assert sh_type == 7, f'expected SHT_NOTE (7), got {sh_type}'
            n_namesz, n_descsz, n_type = struct.unpack_from('<III', data, sh_off)
            assert n_namesz == 5 and n_type == 1
            owner = data[sh_off + 12:sh_off + 12 + n_namesz]
            assert owner == b'FIAT\x00', f'bad owner: {owner!r}'
            desc_off = sh_off + 12 + ((n_namesz + 3) & ~3)
            desc = data[desc_off:desc_off + n_descsz]
            return json.loads(desc.decode('utf-8'))
    raise AssertionError('.note.fiat.provenance section not found')

def check_provenance_note(tmp):
    # 1. Test on lib/elf.fi binary (no pre-existing section headers): spikes/lux-x64.fi and spikes/lux-a64.fi
    for arch, runner in (('x64', []), ('a64', [QA])):
        src = os.path.join(ROOT, 'spikes', f'lux-{arch}.fi')
        plain = os.path.join(tmp, f'lux-{arch}-plain')
        noted1 = os.path.join(tmp, f'lux-{arch}-note1')
        noted2 = os.path.join(tmp, f'lux-{arch}-note2')
        run([FIAT0, src, plain])
        run([FIAT0, '--provenance-note', src, noted1])
        run([FIAT0, '--provenance-note', src, noted2])
        assert open(noted1, 'rb').read() == open(noted2, 'rb').read(), f'{arch}: --provenance-note not deterministic'

        rn = run(['readelf', '-W', '-n', noted1])
        assert 'FIAT' in rn and '.note.fiat.provenance' in rn, f'{arch}: readelf -n missing FIAT note:\n{rn}'

        pj = extract_note_json(noted1)
        plain_sha = hashlib.sha256(open(plain, 'rb').read()).hexdigest()
        assert pj['format'] == 'fiat.provenance' and pj['version'] == 1
        assert pj['output']['sha256'] == plain_sha
        assert len(pj['bytes']) > 0

        got = run(runner + [noted1])
        assert got == 'fiat lux\n', f'{arch}: noted binary output mismatch: {got!r}'
        print(f'ok  provenance-note elf.fi {arch}: readelf -n FIAT ({len(pj["bytes"])} ranges), deterministic, runs ok')

    # 2. Test on lib/elf-seg.fi binary (appending to existing section headers)
    seg_src = os.path.join(tmp, 'seg-x64.fi')
    seg_noted = os.path.join(tmp, 'seg-x64-note')
    run([FIAT0, '--provenance-note', seg_src, seg_noted])
    rn = run(['readelf', '-W', '-n', seg_noted])
    assert 'FIAT' in rn and '.note.fiat.provenance' in rn, f'elf-seg readelf -n missing FIAT note:\n{rn}'
    sh = run(['readelf', '-W', '-S', seg_noted])
    for sec in ('.rodata', '.text', '.data', '.bss', '.shstrtab', '.note.fiat.provenance'):
        assert sec in sh, f'elf-seg+note missing {sec}'
    pj = extract_note_json(seg_noted)
    assert pj['format'] == 'fiat.provenance' and len(pj['bytes']) > 0
    got = run([seg_noted])
    assert got == 'seg ok B\n', f'elf-seg+note output mismatch: {got!r}'
    print(f'ok  provenance-note elf-seg x64: preserved all 6 sections + .note.fiat.provenance, runs ok')

def check_dwarf(tmp):
    for arch, a2l, runner, second_off in (
        ('x64', 'addr2line', [], 7),
        ('a64', 'aarch64-linux-gnu-addr2line', [QA], 8),
    ):
        src = os.path.join(tmp, f'seg-{arch}.fi')
        out1 = os.path.join(tmp, f'seg-{arch}-dwarf1')
        out2 = os.path.join(tmp, f'seg-{arch}-dwarf2')
        names = os.path.join(tmp, f'seg-{arch}-dwarf.names')
        run([FIAT0, '--dwarf', '--provenance-note', '--names', names, src, out1])
        run([FIAT0, '--dwarf', '--provenance-note', src, out2])
        assert open(out1, 'rb').read() == open(out2, 'rb').read(), f'{arch}: --dwarf not deterministic'

        p = subprocess.run(['readelf', '--debug-dump=decodedline', out1], capture_output=True, text=True)
        assert p.returncode == 0 and 'Warning' not in p.stderr and 'Error' not in p.stderr, \
            f'{arch}: readelf decodedline warnings/errors:\n{p.stderr}'
        assert f'seg-{arch}.fi' in p.stdout, f'{arch}: decodedline missing source file'

        start_addr = [int(ln.split()[1]) for ln in open(names) if ln.startswith('start ')][0]
        # Line 11 is the first instruction after `start:` (`mov r8, counter` / `mov x9, counter`)
        # Line 12 is the second instruction (`mov al, [r8 + 0]` / `ldrb x10, [x9 + 0]`)
        lines = open(src).read().splitlines()
        l1 = next(i + 1 for i, l in enumerate(lines) if 'mov r8, counter' in l or 'mov x9, counter' in l)
        l2 = l1 + 1
        got_a2l = run([a2l, '-e', out1, hex(start_addr), hex(start_addr + second_off)]).strip().splitlines()
        assert got_a2l == [f'{src}:{l1}', f'{src}:{l2}'], f'{arch}: addr2line mismatch: {got_a2l} vs {[f"{src}:{l1}", f"{src}:{l2}"]}'

        got_run = run(runner + [out1])
        assert got_run == 'seg ok B\n', f'{arch}: dwarf binary output mismatch: {got_run!r}'
        print(f'ok  dwarf {arch}: readelf decodedline clean, {a2l} resolved exact lines ({l1}, {l2}), deterministic, runs ok')

with tempfile.TemporaryDirectory() as tmp:
    check_elf_seg(tmp)
    check_elf_obj(tmp)
    check_provenance_note(tmp)
    check_dwarf(tmp)
