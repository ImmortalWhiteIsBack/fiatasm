#!/usr/bin/env python3
"""M7 gate verification:
1. One-line edit to src/fiat-x64.fi executes < 1% of its cells and is byte-identical to cold.
2. Extended edit fuzzing across rules, shapes, classes, includes, and local names
   (default 2,000 edits in CI; pass N on argv for up to 100,000) with 0 differences from cold.
3. Bounded memo memory under LRU eviction (MAXAGE + MEMO_COUNT).
4. Live trace host (tools/trace.py tree, hist, watch --once).
"""
import os, random, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIAT = os.path.join(ROOT, 'build', 'fiat')
FIAT_SESSION = os.path.join(ROOT, 'build', 'fiat-session')
TRACE_TOOL = os.path.join(ROOT, 'tools', 'trace.py')

class Session:
    def __init__(self):
        self.p = subprocess.Popen([FIAT_SESSION, '--session'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def put(self, path, text):
        b = text.encode()
        self.p.stdin.write(f'PUT {path} {len(b)}\n'.encode() + b)
        self.p.stdin.flush()
    def reset(self):
        self.p.stdin.write(b'RESET\n')
        self.p.stdin.flush()
    def maxage(self, n):
        self.p.stdin.write(f'MAXAGE {n}\n'.encode())
        self.p.stdin.flush()
    def memo_count(self):
        self.p.stdin.write(b'MEMO_COUNT\n')
        self.p.stdin.flush()
        return int(self.p.stdout.readline().decode().split()[1])
    def build(self, root):
        self.p.stdin.write(f'BUILD {root}\n'.encode())
        self.p.stdin.flush()
        hdr = self.p.stdout.readline().decode().split()
        n = int(hdr[5])
        data = self.p.stdout.read(n)
        return hdr[0], int(hdr[1]), int(hdr[2]), int(hdr[3]), int(hdr[4]), data
    def close(self):
        self.p.terminate()
        self.p.wait()

def check_one_line_edit():
    inc = Session()
    cold = Session()
    try:
        s0 = inc.build('src/fiat-x64.fi')
        assert s0[0] == 'OK'
        orig = open(os.path.join(ROOT, 'src', 'main.fi')).read()
        edited = orig.replace('cannot write output', 'cannot write outpuT')
        inc.put('src/main.fi', edited)
        s1 = inc.build('src/fiat-x64.fi')
        cold.put('src/main.fi', edited)
        cold.reset()
        sc = cold.build('src/fiat-x64.fi')
        assert s1[0] == 'OK' and sc[0] == 'OK'
        assert s1[5] == sc[5], '1-line edit incremental != cold'
        pct = 100.0 * s1[3] / max(1, s1[2])
        assert pct < 1.0, f'1-line edit executed {pct:.3f}% >= 1%'
        print(f'ok  m7 1-line edit src/fiat-x64.fi: {s1[3]}/{s1[2]} cells ({pct:.3f}% < 1%), byte-identical to cold')
    finally:
        inc.close(); cold.close()

def gen_program(rng, step):
    """Generate a program exercising rules, shapes, classes, includes, and local names."""
    k1 = rng.choice([1, 2, 3, 4])
    k2 = rng.choice([10, 20, 30])
    use_shape = rng.choice([True, False])
    use_alt_rule = rng.choice([True, False])
    cls_val = rng.choice([0, 1, 2])
    inc_text = f'let r0 : reg = {cls_val}\nlet r1 : reg = {cls_val + 1}\n'
    if use_alt_rule:
        inc_text += f'rule op d:reg, v => emit 1, d + 0x10, v + {k1}\n'
    else:
        inc_text += f'rule op d:reg, v => emit 1, d + 0x20, v\n'
    shape_block = ''
    if use_shape:
        shape_block = '''rule
    op a:reg, 0
    op b:reg, 0
=>
    emit 1, 0xFF, a, b
end
'''
    n_ops = rng.randint(4, 12)
    body = [f'include "m7_inc.fi"', shape_block, 'org 0x1000', 'top:']
    for i in range(n_ops):
        if i % 3 == 0:
            body.append(f'fn_{i}:')
            body.append(f'    emit 1, .loc - fn_{i}')
        v = rng.choice([0, 1, k2, step & 7])
        r = rng.choice(['r0', 'r1'])
        body.append(f'    op {r}, {v}')
        if i % 3 == 0:
            body.append('.loc:')
    return inc_text, '\n'.join(body) + '\n'

def check_edit_fuzz(n_edits):
    inc = Session()
    cold = Session()
    rng = random.Random(20261210)
    mismatches = 0
    inc_exec = 0
    cold_exec = 0
    try:
        for i in range(n_edits):
            inc_text, main_text = gen_program(rng, i)
            inc.put('m7_inc.fi', inc_text); inc.put('m7_main.fi', main_text)
            cold.put('m7_inc.fi', inc_text); cold.put('m7_main.fi', main_text)
            cold.reset()
            ri = inc.build('m7_main.fi')
            rc = cold.build('m7_main.fi')
            inc_exec += ri[3]
            cold_exec += rc[3]
            if ri[0] != rc[0] or ri[5] != rc[5]:
                mismatches += 1
                print(f'BAD fuzz #{i}: inc={ri[:5]} cold={rc[:5]}')
                break
        assert mismatches == 0
        print(f'ok  m7 edit fuzz (rules/shapes/classes/includes/locals): {n_edits} edits, 0 diffs (exec {inc_exec} vs cold {cold_exec})')
    finally:
        inc.close(); cold.close()

def check_eviction():
    s = Session()
    try:
        s.maxage(4)
        for i in range(40):
            # Each build uses distinct unique constants so entries age out
            lines = [f'let v_{i}_{j} = {i * 100 + j}\nemit 4, v_{i}_{j}' for j in range(10)]
            s.put('evict.fi', '\n'.join(lines) + '\n')
            r = s.build('evict.fi')
            assert r[0] == 'OK'
        cnt = s.memo_count()
        # With MAXAGE 4 and ~20 cells/build, retained entries should be <= 5 builds (~120) not 40 builds (~800)
        assert cnt <= 200, f'eviction failed: memo_count={cnt} (expected <= 200)'
        print(f'ok  m7 LRU eviction: after 40 distinct builds (maxage=4), memo_count={cnt} (bounded)')
    finally:
        s.close()

def check_trace_tool():
    with tempfile.TemporaryDirectory() as tmp:
        tr = os.path.join(tmp, 'lux.trace')
        out_bin = os.path.join(tmp, 'lux')
        src = os.path.join(ROOT, 'spikes', 'lux-x64.fi')
        subprocess.run([FIAT, '--trace', tr, src, out_bin], check=True)
        t_out = subprocess.check_output([sys.executable, TRACE_TOOL, 'tree', tr, '--rule', 'mov'], text=True)
        assert 'mov@' in t_out, f'tree filter missing mov@:\n{t_out}'
        h_out = subprocess.check_output([sys.executable, TRACE_TOOL, 'hist', tr], text=True)
        assert 'RULE' in h_out and 'mov@' in h_out, f'hist missing mov@:\n{h_out}'
        w_bin = os.path.join(tmp, 'watch_out')
        w_out = subprocess.check_output([sys.executable, TRACE_TOOL, 'watch', src, w_bin, '--once', '--fiat', FIAT_SESSION], text=True)
        assert w_out.startswith('ok  ') and os.path.getsize(w_bin) == os.path.getsize(out_bin)
        print('ok  m7 tools/trace.py: tree (filtered), hist, and watch --once verified')

n_edits = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
check_one_line_edit()
check_edit_fuzz(n_edits)
check_eviction()
check_trace_tool()
