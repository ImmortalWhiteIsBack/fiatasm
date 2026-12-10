import sys,subprocess,glob; sys.path.insert(0,'seed'); import lab as fiat0
def ref(p):
    h,n=0xcbf29ce484222325,0
    for l in open(p):
        i=0
        l=l.rstrip('\n')
        while i<len(l):
            m=fiat0.LEX.match(l,i); i=m.end()
            if m.lastgroup=='ws': continue
            n+=1
            for b in m.group().encode()+b'\n': h=((h^b)*0x100000001b3)%2**64
    return f'{h:016x} {n:016x}'
bad=0
for p in sorted(glob.glob('**/*.fi',recursive=True)):
    a=subprocess.run(['build/lexer-x64',p],capture_output=True,text=True).stdout.strip()
    b=subprocess.run(['qemu-aarch64-static','build/lexer-a64',p],capture_output=True,text=True).stdout.strip()
    ok=ref(p)==a==b; bad+=not ok
    print('ok ' if ok else 'BAD',p,ref(p),a if not ok else '',b if not ok else '')
sys.exit(bad)
