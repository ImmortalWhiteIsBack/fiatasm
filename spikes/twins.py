"""S8: the C and Python stage 0 agree on bytes or on failure, for mutated programs. usage: twins.py BINARY [COUNT] [SEED]"""
import sys, random, re, subprocess, os, concurrent.futures as cf
sys.path.insert(0, 'seed'); import lab
B = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 1500; rnd = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 1)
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
def c(job):
    n, s = job; i, o = f'build/tw{n}.fi', f'build/tw{n}.out'; open(i, 'w').write(s)
    try: p = subprocess.run([B, i, o], capture_output=True, timeout=20)
    except subprocess.TimeoutExpired: return 'hang', b''
    r = (open(o, 'rb').read() if p.returncode == 0 else None) if p.returncode in (0, 1) else f'crash {p.returncode} {p.stderr.decode(errors="replace")[-600:]}'
    e = p.stderr
    for f in (i, o):
        if os.path.exists(f): os.remove(f)
    return r, e
os.makedirs('build', exist_ok=True); bad = good = odd = 0
jobs = [(n, mutate()) for n in range(N)]
with cf.ThreadPoolExecutor(4) as ex:
    for (n, s), (r, e) in zip(jobs, ex.map(c, jobs)):
        try: p = lab.Fiat(lab.MemDevices({'m.fi': s})).build('m.fi')
        except lab.FiatError: p = None
        except Exception as x:
            p = None; odd += 1; print('python:', type(x).__name__, x, repr(s)[-120:]) if odd < 8 else 0
        if isinstance(r, str) or r != p:
            bad += 1
            if bad <= 6: print('---- DIFFER', (r if isinstance(r, str) else r and r.hex()), 'vs', p and p.hex(), e.decode(errors='replace')[:200]); print(s)
        good += p is not None
print(f'{N} programs, {good} assemble, {bad} differ, {odd} upset Python'); sys.exit(bad > 0)
