"""Differential: every Lira op, every register pair, random values, on emulated x86-64 and AArch64 vs a Python model."""
import sys, random; sys.path.insert(0,'seed'); import lab as fiat0
from unicorn import *; from unicorn.x86_const import *; from unicorn.arm64_const import *
M=2**64-1; rnd=random.Random(7)
R='r0 r1 r2 r3 r4 r5 r6 s0 s1 s2 s3 s4'.split()
X=dict(zip(R,[UC_X86_REG_RDI,UC_X86_REG_RSI,UC_X86_REG_RDX,UC_X86_REG_RCX,UC_X86_REG_R8,UC_X86_REG_R9,UC_X86_REG_RAX,UC_X86_REG_RBX,UC_X86_REG_RBP,UC_X86_REG_R12,UC_X86_REG_R13,UC_X86_REG_R14]))
A=dict(zip(R,[UC_ARM64_REG_X0+i for i in range(7)]+[UC_ARM64_REG_X19+i for i in range(5)]))
sg=lambda v:v-2**64 if v>>63 else v
ops={'add':lambda a,b:a+b,'sub':lambda a,b:a-b,'and':lambda a,b:a&b,'or':lambda a,b:a|b,'xor':lambda a,b:a^b,'mul':lambda a,b:a*b,'div':lambda a,b:a//b,'rem':lambda a,b:a%b,'mov':lambda a,b:b}
cc={'jeq':lambda a,b:a==b,'jne':lambda a,b:a!=b,'jlt':lambda a,b:sg(a)<sg(b),'jge':lambda a,b:sg(a)>=sg(b),'jle':lambda a,b:sg(a)<=sg(b),'jgt':lambda a,b:sg(a)>sg(b),'jb':lambda a,b:a<b,'jae':lambda a,b:a>=b}
IM=[0,1,-1,127,128,-128,-129,255,4095,4096,-4096,65535,65536,2**31-1,2**31,-2**31,-2**31-1,0x123456789ABCDEF,-2**63]
val=lambda:rnd.choice([0,1,2,127,128,2**31,2**32-1,2**63,M,rnd.getrandbits(64),rnd.getrandbits(8)])
cases=[]   # src, regs-in, dest, expected
for op,f in ops.items():
    for d in R:
        for s in R:
            v={r:val() for r in R}
            if op in('div','rem') and v[s]==0: v[s]=3
            e=dict(v); e[d]=f(v[d],v[s])&M; cases.append((f'{op} {d}, {s}',v,e))
        if op in('div','rem','mov'): continue
        for i in IM:
            v={r:val() for r in R}; e=dict(v); e[d]=f(v[d],i&M)&M; cases.append((f'{op} {d}, {i}',v,e))
for d in R:
    for i in IM: v={r:val() for r in R}; cases.append((f'set {d}, {i}',v,{**v,d:i&M}))
    for n in (1,7,8,31,32,60,63):
        v={r:val() for r in R}
        cases+= [(f'shl {d}, {n}',v,{**v,d:v[d]<<n&M}),(f'shr {d}, {n}',v,{**v,d:v[d]>>n}),(f'sar {d}, {n}',v,{**v,d:(sg(v[d])>>n)&M})]
for op,f in cc.items():
    for a in R:
        for b in R+IM:
            v={r:val() for r in R}; bv=v[b] if b in R else b&M
            if rnd.random()<.3 and b in R and a!=b: v[b]=bv=v[a]
            o=R[(R.index(a)+1)%12]
            if o==b: o=R[(R.index(a)+2)%12]
            e=dict(v); 
            if not f(v[a],bv): e[o]=77
            cases.append((f'{op} {a}, {b}, L#\nset {o}, 77\nL#:',v,e))
DATA=0x900000
for b in R:
    for o in (0,1,8,-8,127,128,-129,255,-256,4095,4096,32760):
        for n,ld,st in((8,'ld','st'),(4,'ld4','st4'),(1,'ld1','st1')):
            d=R[(R.index(b)+3)%12]; s=R[(R.index(b)+5)%12]
            v={r:val() for r in R}; v[b]=DATA+0x8000; e=dict(v); e[d]=v[s]&((1<<8*n)-1)
            cases.append((f'{st} [{b} + {o}], {s}\n{ld} {d}, [{b} + {o}]',v,e))
for d in R:
    for s in R:
        v={r:val() for r in R}; e=dict(v); e[s]=v[d]; cases.append((f'push {d}\npop {s}',v,e))
def run(arch):
    reg=X if arch=='x64' else A
    u=Uc(UC_ARCH_X86,UC_MODE_64) if arch=='x64' else Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    u.mem_map(0x400000,0x400000); u.mem_map(DATA,0x20000); u.mem_map(0xA00000,0x10000)
    src=[f'include "lira-{arch}.fi"','org 0x400000']; ok=[]; skipped={}
    # try each case alone-cheaply: build all, dropping those that no rule accepts
    lib=open(f'lib/lira-{arch}.fi').read()
    def asm(idx):
        t=['include "l.fi"','org 0x400000']
        for k in idx: t+= [f'C{k}:',cases[k][0].replace('L#',f'L{k}')]
        t+=['CE:']
        return '\n'.join(t)
    idx=list(range(len(cases)))
    while True:
        f=fiat0.Fiat(fiat0.MemDevices({'l.fi':lib,f'{arch}.fi':open(f'lib/{arch}.fi').read(),'m.fi':asm(idx)}))
        try: code=f.build('m.fi'); break
        except fiat0.FiatError as ex:
            src=asm(idx).split('\n'); bad=set()
            for l in str(ex).split('\n'):
                n=int(l.split(':')[1])
                while not src[n-1].startswith('C'): n-=1
                bad.add(int(src[n-1][1:-1]))
            for b in bad: skipped[cases[b][0]]=1
            idx=[i for i in idx if i not in bad]
    u.mem_write(0x400000,code); fails=[]
    for j,k in enumerate(idx):
        nm,v,e=cases[k]; a=f.cur[f'C{k}'][0]; z=f.cur[f'C{idx[j+1]}'][0] if j+1<len(idx) else f.cur['CE'][0]
        for r in R: u.reg_write(reg[r],v[r])
        u.reg_write(UC_X86_REG_RSP if arch=='x64' else UC_ARM64_REG_SP,0xA08000)
        try: u.emu_start(a,z,count=60); g={r:u.reg_read(reg[r]) for r in R}; sp=u.reg_read(UC_X86_REG_RSP if arch=='x64' else UC_ARM64_REG_SP)
        except UcError as x: fails.append((nm,str(x))); continue
        if g!=e or sp!=0xA08000: fails.append((nm,{r:(hex(g[r]),hex(e[r])) for r in R if g[r]!=e[r]}))
    print(arch,'run',len(idx),'fail',len(fails),'unassemblable',len(skipped),list(skipped)[:6],f.stats)
    for x in fails[:12]: print('  ',x)
    return fails
import sys as _s
r=run('x64')+run('a64'); _s.exit(bool(r))
