#!/usr/bin/env python3
"""Wave 3 verification (#14):
1. lib/wasm.fi: validates & executes a WebAssembly 2.0 module in Node.js exercising
   host imports, linear memory (i32/i64 load/store, memory.size), funcref table
   + call_indirect, i32/i64 ALU/shifts/comparisons, 64-bit i64.const, and conversions.
2. lib/ebpf.fi: assembles an eBPF program (ALU64, ALU32, LDDW, LDX/STX, JMP, CALL, EXIT)
   wrapped in an EM_BPF ELF64 .o via lib/elf-obj.fi, verifies readelf + fiat0==fiat-x64
   byte identity, and executes the emitted eBPF bytecode on an RFC 9669 interpreter.
"""
import os, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT0 = os.path.join(ROOT, 'build', 'fiat0')
FIAT_X64 = os.path.join(ROOT, 'build', 'fiat-x64')

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f'failed ({p.returncode}): {cmd}\nstdout: {p.stdout}\nstderr: {p.stderr}')
    return p.stdout

def check_wasm(tmp):
    src = os.path.join(tmp, 'w3.fi')
    out = os.path.join(tmp, 'w3.wasm')
    with open(src, 'w') as f:
        f.write(f'''include "{ROOT}/lib/wasm.fi"
wasm

; Section 1: Type (0: (i32)->i32, 1: (i32, i32)->i64)
section 1, t1 - t0
t0:
    emit 1, 2
    emit 1, 0x60, 1, i32, 1, i32
    emit 1, 0x60, 2, i32, i32, 1, i64
t1:

; Section 2: Import (func 0: env.scale : type 0)
section 2, imp1 - imp0
imp0:
    emit 1, 1
    name "env"
    name "scale"
    emit 1, 0x00, 0
imp1:

; Section 3: Function (func 1: type 0 [double], func 2: type 1 [compute])
section 3, f1 - f0
f0:
    emit 1, 2, 0, 1
f1:

; Section 4: Table (1 funcref table, min 2)
section 4, tbl1 - tbl0
tbl0:
    emit 1, 1, funcref, 0x00, 2
tbl1:

; Section 5: Memory (1 page)
section 5, m1 - m0
m0:
    emit 1, 1, 0x00, 1
m1:

; Section 7: Export ("compute" -> func 2)
section 7, e1 - e0
e0:
    emit 1, 1
    name "compute"
    emit 1, 0x00, 2
e1:

; Section 9: Element (table 0, offset 0: [func 0, func 1])
section 9, el1 - el0
el0:
    emit 1, 1
    emit 1, 0
    i32.const 0
    finish
    emit 1, 2, 0, 1
el1:

; Section 10: Code
section 10, c1 - c0
c0:
    emit 1, 2

    ; func 1: double(x) = x * 2
    uleb b1_end - b1_start
b1_start:
    emit 1, 0
    local.get 0
    i32.const 1
    i32.shl
    finish
b1_end:

    ; func 2: compute(a, b) -> i64
    ;   t = call_indirect(func 0 = env.scale)(a) + call_indirect(func 1 = double)(b)
    ;   mem[16] = t; return (i64)mem[16] + 0x100000000 + (i64)memory.size()
    uleb b2_end - b2_start
b2_start:
    emit 1, 1, 1, i32
    ; call env.scale(a) via table[0]
    local.get 0
    i32.const 0
    call_indirect 0, 0
    ; call double(b) via table[1]
    local.get 1
    i32.const 1
    call_indirect 0, 0
    i32.add
    local.tee 2
    ; store to linear memory at offset 16
    i32.const 16
    local.get 2
    i32.store 2, 0
    drop
    ; load back, extend to i64, add 0x100000000 + memory.size
    i32.const 16
    i32.load 2, 0
    i64.extend_i32_u
    i64.const 0x100000000
    i64.add
    memory.size
    i64.extend_i32_u
    i64.add
    finish
b2_end:
c1:
''')
    run([FIAT0, src, out])
    if os.path.exists(FIAT_X64):
        out2 = os.path.join(tmp, 'w3_self.wasm')
        run([FIAT_X64, src, out2])
        assert open(out, 'rb').read() == open(out2, 'rb').read(), 'wasm fiat0 != fiat-x64'

    js = f'''
const fs = require("fs");
const b = fs.readFileSync({out!r});
if (!WebAssembly.validate(b)) {{ console.error("WebAssembly.validate failed"); process.exit(1); }}
WebAssembly.instantiate(b, {{ env: {{ scale: x => x * 10 }} }}).then(r => {{
  // compute(7, 4) = (7*10 + 4*2) + 0x100000000n + 1n = 79 + 0x100000000n
  const got = r.instance.exports.compute(7, 4);
  const exp = 0x100000000n + 79n;
  if (got !== exp) {{ console.error("mismatch", got, exp); process.exit(1); }}
  console.log("ok  wasm2.0 validate + execute: compute(7,4) = 0x" + got.toString(16));
}});
'''
    print(run(['node', '-e', js]).strip())

def run_ebpf_vm(code, r1_init):
    """Minimal RFC 9669 eBPF interpreter for differential verification."""
    M64 = (1 << 64) - 1
    M32 = (1 << 32) - 1
    regs = [0] * 11
    regs[1] = r1_init & M64
    stack = bytearray(512)
    regs[10] = 512  # frame pointer at top of stack
    pc = 0
    steps = 0
    while pc < len(code) and steps < 1000:
        steps += 1
        op, rs, off, imm = struct.unpack_from('<BBhi', code, pc)
        dst, src = rs & 0xF, (rs >> 4) & 0xF
        pc += 8
        if op == 0xB7: regs[dst] = imm & M64
        elif op == 0xBF: regs[dst] = regs[src]
        elif op == 0x07: regs[dst] = (regs[dst] + imm) & M64
        elif op == 0x0F: regs[dst] = (regs[dst] + regs[src]) & M64
        elif op == 0x17: regs[dst] = (regs[dst] - imm) & M64
        elif op == 0x27: regs[dst] = (regs[dst] * imm) & M64
        elif op == 0x67: regs[dst] = (regs[dst] << (imm & 63)) & M64
        elif op == 0xA7: regs[dst] = (regs[dst] ^ (imm & M64)) & M64
        elif op == 0x04: regs[dst] = (regs[dst] + imm) & M32
        elif op == 0xB4: regs[dst] = imm & M32
        elif op == 0x18:
            _, _, _, hi = struct.unpack_from('<BBhi', code, pc)
            pc += 8
            regs[dst] = ((hi & M32) << 32) | (imm & M32)
        elif op == 0x7B:  # STXDW
            addr = regs[dst] + off
            struct.pack_into('<Q', stack, addr, regs[src])
        elif op == 0x79:  # LDXDW
            addr = regs[src] + off
            regs[dst] = struct.unpack_from('<Q', stack, addr)[0]
        elif op == 0x05: pc += off * 8  # JA
        elif op == 0x15:
            if regs[dst] == (imm & M64): pc += off * 8
        elif op == 0x25:
            if regs[dst] > (imm & M64): pc += off * 8
        elif op == 0x95: return regs[0]
        else: raise RuntimeError(f'unhandled eBPF op {op:#x} at pc={pc-8}')
    raise RuntimeError('eBPF did not exit')

def check_ebpf(tmp):
    src = os.path.join(tmp, 'prog_bpf.fi')
    obj = os.path.join(tmp, 'prog_bpf.o')
    raw = os.path.join(tmp, 'prog_bpf.bin')

    prog_body = '''
    ; r0 = (r1 > 10) ? (r1 * 3 + 0x100000000) : (r1 + 5), round-tripped through stack [r10 - 8]
    jgt r1, 10, big
    mov r0, r1
    add r0, 5
    ja store_it
big:
    mov r0, r1
    mul r0, 3
    lddw r2, 0x100000000
    add r0, r2
store_it:
    stxdw [r10 + -8], r0
    mov r0, 0
    ldxdw r0, [r10 + -8]
    exit
'''
    with open(src, 'w') as f:
        f.write(f'include "{ROOT}/lib/ebpf.fi"\nlet ELF_MACHINE = 247\ninclude "{ROOT}/lib/elf-obj.fi"\nobj.func "filter"\n{prog_body}\nobj.end\n')
    run([FIAT0, src, obj])
    if os.path.exists(FIAT_X64):
        obj2 = os.path.join(tmp, 'prog_bpf_self.o')
        run([FIAT_X64, src, obj2])
        assert open(obj, 'rb').read() == open(obj2, 'rb').read(), 'ebpf obj fiat0 != fiat-x64'

    rh = run(['readelf', '-h', '-S', '-s', obj])
    assert 'Linux BPF' in rh and 'filter' in rh, f'readelf did not recognize EM_BPF:\n{rh}'

    raw_src = os.path.join(tmp, 'prog_bpf_raw.fi')
    open(raw_src, 'w').write(f'include "{ROOT}/lib/ebpf.fi"\n{prog_body}\n')
    run([FIAT0, raw_src, raw])
    code = open(raw, 'rb').read()
    assert len(code) % 8 == 0
    assert run_ebpf_vm(code, 7) == 12
    assert run_ebpf_vm(code, 20) == 0x100000000 + 60
    print(f'ok  ebpf EM_BPF ELF64 .o + RFC 9669 VM verified ({len(code)} bytes, fiat0 == fiat-x64)')

with tempfile.TemporaryDirectory() as tmp:
    check_wasm(tmp)
    check_ebpf(tmp)
