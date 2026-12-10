"""S7: x86-64 source assembled by x64.fi and, through x64-on-a64.fi, as AArch64. Same answers, or a refusal."""
import sys, struct; sys.path.insert(0, 'seed'); import lab as fiat0
from unicorn import *; from unicorn.x86_const import *; from unicorn.arm64_const import *
bad = 0
def asm(lib, src): return fiat0.Fiat(fiat0.MemDevices({'m.fi': f'include "lib/{lib}.fi"\norg 0x400000\n' + src, **{f'lib/{n}.fi': open(f'lib/{n}.fi').read() for n in ('x64', 'a64', 'x64-on-a64')}})).build('m.fi')
def run(lib, src, n, di):
    b = asm(lib, src); x = lib == 'x64'
    u = Uc(UC_ARCH_X86, UC_MODE_64) if x else Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    u.mem_map(0x400000, 0x10000); u.mem_write(0x400000, b); u.mem_write(0x408000, struct.pack('<9q', *range(1, 10)))
    for (a, c), v in zip(((UC_X86_REG_RCX, UC_ARM64_REG_X1), (UC_X86_REG_RSI, UC_ARM64_REG_X4), (UC_X86_REG_RDI, UC_ARM64_REG_X5)), (n, 0x408000, di)): u.reg_write(a if x else c, v)
    u.emu_start(0x400000, 0x400000 + len(b), count=1000); return u.reg_read(UC_X86_REG_RAX if x else UC_ARM64_REG_X0), len(b)
P = '''    mov rax, 0
again:
    mov rdx, [rsi + 0]
    imul rdx, rdx
    add rax, rdx
    add rsi, 8
    sub rcx, 1
    jne again              ; no compare: x86 reads sub's flags
    cmp rdi, 0
    je skip                ; fuses to one AArch64 instruction
    add rax, 100
skip:
    cmp rax, 60
    jl small
    sub rax, 1
small:
'''
for n in (1, 3, 5, 9):
    for di in (0, 7):
        x, a = run('x64', P, n, di), run('x64-on-a64', P, n, di); ok = x[0] == a[0]; bad += not ok
        if n == 5: print('ok ' if ok else 'BAD', f'n={n} rdi={di}: {x[0]} {a[0]}  ({x[1]} and {a[1]} bytes)')
import itertools
fused = asm('x64-on-a64', 'cmp rax, 0\nje x\nx:\n'); ok = len(fused) == 4; bad += not ok; print('ok ' if ok else 'BAD', 'cmp+je became', len(fused), 'bytes')
for why, src in (('flag register overwritten', 'sub rcx, 1\nmov rcx, 5\njne x\nx:\n'), ('flags across a label', 'sub rcx, 1\ny:\njne x\nx:\n'), ('less-than without compare', 'sub rcx, 1\njl x\nx:\n'), ('after a fused compare', 'cmp rax, 0\nje x\njl x\nx:\n')):
    try: asm('x64-on-a64', src); ok = False
    except fiat0.FiatError as e: ok = 'assert failed' in str(e)
    bad += not ok; print('ok ' if ok else 'BAD', 'refuses:', why)
sys.exit(bad)
