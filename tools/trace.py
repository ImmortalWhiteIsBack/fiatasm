#!/usr/bin/env python3
"""Live trace host & trace explorer for Fiat (PLAN M7, SPEC §11).

Subcommands:
  tree  TRACE.jsonl [--kind K] [--at FILE:LINE] [--rule HEAD] [--outcome ok|err]
        Render indented execution tree of the settled round (or all rounds with --all-rounds).
  hist  TRACE.jsonl
        Print rule histogram: rule id, settled hits, total bytes, and total executions across rounds.
  watch SOURCE.fi OUT [--interval 0.2] [--once] [--fiat build/fiat0]
        Resident incremental build loop over `fiat0 --session`, re-building on source changes.
"""
import argparse, json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_FIAT = os.path.join(ROOT, 'build', 'fiat-session')

def load_events(path):
    evs = []
    with open(path) as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                evs.append(json.loads(ln))
    return evs

def cmd_tree(args):
    evs = load_events(args.trace)
    rounds = [e.get('round', 0) for e in evs if 'round' in e]
    max_r = max(rounds) if rounds else 0
    by_id = {}
    kids = {}
    for e in evs:
        if 'id' not in e:
            continue
        if not args.all_rounds and e.get('round') != max_r:
            continue
        eid = e['id']
        by_id[eid] = e
        kids.setdefault(e.get('parent', 0), []).append(eid)

    def matches(e):
        if args.kind and e.get('kind') != args.kind:
            return False
        if args.rule:
            r = e.get('rule', '')
            if not (r == args.rule or r.startswith(args.rule + '@')):
                return False
        if args.at:
            at = f"{e.get('file', '')}:{e.get('line', 0)}"
            if args.at not in at:
                return False
        if args.outcome:
            has_err = bool(e.get('error'))
            if args.outcome == 'err' and not has_err:
                return False
            if args.outcome == 'ok' and has_err:
                return False
        return True

    def subtree_matches(eid):
        e = by_id[eid]
        if matches(e):
            return True
        return any(subtree_matches(c) for c in kids.get(eid, []))

    shown = 0
    def show(eid, depth):
        nonlocal shown
        if not subtree_matches(eid):
            return
        e = by_id[eid]
        indent = '  ' * depth
        loc = f"{e.get('file', '?')}:{e.get('line', 0)}"
        rule = f" [{e['rule']}]" if e.get('rule') else ''
        sz = f" +{e['size']}B" if e.get('size', 0) else ''
        at = f" @0x{e['at']:x}" if 'at' in e else ''
        err = f" ERR:{e['error']}" if e.get('error') else ''
        print(f"{indent}{e.get('kind', '?')}{at}{sz}{rule} ({loc}){err}")
        shown += 1
        for c in kids.get(eid, []):
            show(c, depth + 1)

    for root_id in kids.get(0, []):
        show(root_id, 0)
    if shown == 0:
        print('(no matching events)')
    return 0

def cmd_hist(args):
    evs = load_events(args.trace)
    rounds = [e.get('round', 0) for e in evs if 'round' in e]
    max_r = max(rounds) if rounds else 0
    stats = {}  # rule -> [settled_hits, settled_bytes, total_runs]
    for e in evs:
        rid = e.get('rule')
        if not rid:
            continue
        st = stats.setdefault(rid, [0, 0, 0])
        st[2] += 1
        if e.get('round') == max_r:
            st[0] += 1
            st[1] += int(e.get('size', 0))
    rows = sorted(stats.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))
    print(f"{'RULE':<36} {'HITS':>8} {'BYTES':>8} {'RUNS':>8}")
    for rid, (hits, bsz, runs) in rows:
        print(f"{rid:<36} {hits:>8} {bsz:>8} {runs:>8}")
    return 0

def cmd_watch(args):
    p = subprocess.Popen([args.fiat, '--session'], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    last_mtime = None
    try:
        while True:
            mt = os.path.getmtime(args.source)
            if mt != last_mtime:
                last_mtime = mt
                text = open(args.source, 'rb').read()
                p.stdin.write(f'PUT {args.source} {len(text)}\n'.encode() + text)
                p.stdin.write(f'BUILD {args.source}\n'.encode())
                p.stdin.flush()
                hdr = p.stdout.readline().decode().split()
                status, rds, cells, ex, reused, n = hdr[0], int(hdr[1]), int(hdr[2]), int(hdr[3]), int(hdr[4]), int(hdr[5])
                payload = p.stdout.read(n)
                if status == 'OK':
                    with open(args.out, 'wb') as f:
                        f.write(payload)
                    print(f'ok  {args.source} -> {args.out} ({len(payload)}B, rounds={rds}, cells={cells}, exec={ex}, reused={reused})')
                else:
                    print(f'ERR {args.source} (rounds={rds}, exec={ex}, reused={reused}): {payload.decode(errors="replace").strip()}')
                sys.stdout.flush()
            if args.once:
                return 0
            time.sleep(args.interval)
    finally:
        p.terminate()
        p.wait()

def main():
    ap = argparse.ArgumentParser(description='Fiat live trace host & explorer (M7)')
    sub = ap.add_subparsers(dest='cmd', required=True)

    pt = sub.add_parser('tree', help='Render filtered execution tree')
    pt.add_argument('trace', help='Path to JSONL trace file')
    pt.add_argument('--kind', default=None)
    pt.add_argument('--at', default=None)
    pt.add_argument('--rule', default=None)
    pt.add_argument('--outcome', choices=['ok', 'err'], default=None)
    pt.add_argument('--all-rounds', action='store_true')

    ph = sub.add_parser('hist', help='Rule frequency / byte / re-run histogram')
    ph.add_argument('trace', help='Path to JSONL trace file')

    pw = sub.add_parser('watch', help='Resident incremental watch build')
    pw.add_argument('source', help='Root .fi file')
    pw.add_argument('out', help='Output binary path')
    pw.add_argument('--interval', type=float, default=0.2)
    pw.add_argument('--once', action='store_true')
    pw.add_argument('--fiat', default=DEFAULT_FIAT)

    args = ap.parse_args()
    if args.cmd == 'tree': return cmd_tree(args)
    if args.cmd == 'hist': return cmd_hist(args)
    if args.cmd == 'watch': return cmd_watch(args)
    return 1

if __name__ == '__main__':
    sys.exit(main())
