"""S8: differential fuzz between two Fiat implementations (default: build/fiat0-san vs build/fiat-x64).
usage: twins.py BIN_A [COUNT] [SEED] [BIN_B]"""
import sys, random, re, subprocess, os, concurrent.futures as cf
A = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
rnd = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 1)
B = sys.argv[4] if len(sys.argv) > 4 else 'build/fiat-x64'
text = '\n'.join(l for l in open('tests/cases.txt').read().split('\n') if not l.startswith('# '))
srcs = [b.partition('\n')[2].split('\n---')[0] for b in text.split('\n=== ')]
words = sorted({w for s in srcs for w in re.findall(r'"[^"\n]*"|[\w.]+|=>|<<|>>|[^\s\w]', s)} - {'`'})
def mutate():
    s = rnd.choice(srcs)
    if rnd.random() < .3: s += '\n' + rnd.choice(srcs)
    L = s.split('\n')
    for _ in range(rnd.randrange(1, 4)):
        k = rnd.random(); i = rnd.randrange(len(L))
        if k < .25: L.insert(i, L[rnd.randrange(len(L))])
        elif k < .4 and len(L) > 1: L.pop(i)
        elif k < .5: j = rnd.randrange(len(L)); L[i], L[j] = L[j], L[i]
        else:
            t = re.findall(r'\s+|"[^"\n]*"|[\w.]+|=>|<<|>>|[^\s\w]', L[i]) or ['']
            t[rnd.randrange(len(t))] = rnd.choice(words) + ' '; L[i] = ''.join(t)
    return '\n'.join(L)
def run_one(exe, inp, outp):
    try: p = subprocess.run([exe, inp, outp], capture_output=True, timeout=20)
    except subprocess.TimeoutExpired: return 'hang', b''
    r = (open(outp, 'rb').read() if p.returncode == 0 else None) if p.returncode in (0, 1) else f'crash {p.returncode} {p.stderr.decode(errors="replace")[-600:]}'
    return r, p.stderr
def pair(job):
    n, s = job; i, oa, ob = f'build/tw{n}.fi', f'build/tw{n}a.out', f'build/tw{n}b.out'
    open(i, 'w').write(s)
    ra, ea = run_one(A, i, oa)
    rb, eb = run_one(B, i, ob)
    for f in (i, oa, ob):
        if os.path.exists(f): os.remove(f)
    return ra, ea, rb, eb
os.makedirs('build', exist_ok=True); bad = good = 0
jobs = [(n, mutate()) for n in range(N)]
with cf.ThreadPoolExecutor(4) as ex:
    for (n, s), (ra, ea, rb, eb) in zip(jobs, ex.map(pair, jobs)):
        if isinstance(ra, str) or isinstance(rb, str) or ra != rb:
            bad += 1
            if bad <= 6:
                print('---- DIFFER', (ra if isinstance(ra, str) else ra and ra.hex()), 'vs', (rb if isinstance(rb, str) else rb and rb.hex()))
                print('  A err:', ea.decode(errors='replace')[:200])
                print('  B err:', eb.decode(errors='replace')[:200])
                print(s)
        good += ra is not None and rb is not None
print(f'{N} programs ({A} vs {B}), {good} assemble, {bad} differ'); sys.exit(bad > 0)
