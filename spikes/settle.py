"""S3: is an incremental build byte-identical to a cold one? what do relaxation worst cases cost?"""
import sys, random, time; sys.path.insert(0,'seed'); import lab as fiat0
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
def build(lines,f=None):
    files={'l.fi':LIB,'m.fi':'include "l.fi"\n'+'\n'.join(lines)}
    if f is None: f=fiat0.Fiat()
    f.dev=fiat0.MemDevices(files); t=time.time()
    try: r=f.build('m.fi')
    except fiat0.FiatError as e: r='ERR '+str(e)[:60]
    return r,f.stats,time.time()-t
rnd=random.Random(1)
def gen(n):
    L=['org 0x1000','ghost n[0] = 0','emit 4, last(n[0])']
    for i in range(n):
        L.append(f'L{i}:'); L.append(f'jmp L{rnd.randrange(n)}')
        k=rnd.random()
        if k<.3: L.append(f'fill {rnd.randrange(40)}, 0x90')
        if k>.9: L.append('fill (0-$)&15')           # alignment: non-monotone
        if .6<k<.7: L.append('id')
        if .65<k<.75: L.append('nop')
        if .3<k<.35: L.append('emit 1, known(r)')
        if .5<k<.55: L.append(f'emit 8, L{rnd.randrange(n)}')
    return L
bad=0; res=resu=0; errs=0
for trial in range(40):
    L=gen(60); f=fiat0.Fiat(); build(L,f)
    for e in range(12):
        i=rnd.randrange(3,len(L)); k=rnd.random()
        if k<.3: L.insert(i,f'fill {rnd.randrange(150)}, 0x90')
        elif k<.6 and not L[i].endswith(':'): L.pop(i)
        elif k<.75: L.insert(i,rnd.choice(['id','nop','emit 1, known(r)','ghost r = 1']))
        else: L.insert(i,f'jmp L{rnd.randrange(60)}')
        a,st,_=build(L,f); b,st2,_=build(L)
        if a!=b: bad+=1; print('DIFF',a[:50],b[:50])
        if isinstance(b,str): errs+=1
        res+=st['executed']; resu+=st2['executed']
print('edits',40*12,'mismatches',bad,'errors',errs,'cells executed incremental/cold',res,resu)
# domino: each jump sits on the short/long edge until its successor grows
for n in (100,400):
    L=['org 0']
    for i in range(n): L+= [f'A{i}:',f'jmp B{i}', 'fill 60, 0x90']+([f'B{i-2}:'] if i>=2 else [])
    L+= ['fill 4,0x90',f'B{n-2}:',f'B{n-1}:','fill 100',]
    print('domino',n,build(L)[1:])
L=['org 0']+[x for i in range(3000) for x in(f'L{i}:',f'jmp L{rnd.randrange(max(0,i-60),min(3000,i+60))}')]
f=fiat0.Fiat(); print('3000 jumps cold',build(L,f)[1:]); L.insert(1,'nop'); print('  + nop at the very start',build(L,f)[1:])
L.insert(3000,'jmp L5'); print('  + jmp mid',build(L,f)[1:])
print('liar',build(['if x == 0','let x = 1','else','let x = 0','end'])[0])
print('growing',build(['let a = b + 1','let b = a'])[0])
print('undefined',build(['emit 4, nowhere'])[0])
sys.exit(bad>0)
