#!/usr/bin/env python3
"""Extract, summarize and validate structured ISA coverage manifests (`docs/isa/*.json`).

Usage:
  python3 tools/isa_coverage.py                 # print Markdown coverage summary
  python3 tools/isa_coverage.py --check         # validate manifests against lib/*.fi (CI gate)
  python3 tools/isa_coverage.py --missing [ISA] # list missing families & instructions
  python3 tools/isa_coverage.py --extract FILE  # emit starter JSON manifest from a .fi file
  python3 tools/isa_coverage.py --json          # emit machine-readable coverage report
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISA_DIR = os.path.join(ROOT, 'docs', 'isa')

sys.path.insert(0, os.path.join(ROOT, 'tools'))
import lint  # noqa: E402

RULE_RE = re.compile(r'^\s*rule\s+([A-Za-z0-9_.]+)\b')
LET_CLASS_RE = re.compile(r'^\s*let\s+([A-Za-z0-9_.]+)\s*:\s*([A-Za-z0-9_.]+)\s*=')
AT_FROM_RE = re.compile(r'^\s*@from\s+"([^"]+)"')
VALID_KINDS = {'host', 'target'}
VALID_STATUSES = {'complete', 'partial', 'missing'}


def parse_fi(path):
    """Extract rule heads, rule definition counts, register classes and @from strings from a .fi file."""
    text = open(path, encoding='utf-8').read()
    rule_defs = {}
    reg_classes = {}
    froms = []
    for line in text.splitlines():
        m = RULE_RE.match(line)
        if m:
            head = m.group(1)
            rule_defs[head] = rule_defs.get(head, 0) + 1
            continue
        m = LET_CLASS_RE.match(line)
        if m:
            reg, cls = m.group(1), m.group(2)
            reg_classes.setdefault(cls, []).append(reg)
            continue
        m = AT_FROM_RE.match(line)
        if m:
            froms.append(m.group(1))
    return {
        'rule_defs': rule_defs,
        'rule_heads': sorted(rule_defs.keys()),
        'total_rule_defs': sum(rule_defs.values()),
        'reg_classes': {k: sorted(v) for k, v in sorted(reg_classes.items())},
        'from_count': len(froms),
        'unique_from': sorted(set(froms)),
    }


def is_internal(head, internal_prefixes, internal_rules):
    if head in internal_rules:
        return True
    return any(head.startswith(p) for p in internal_prefixes)


def load_manifests():
    manifests = []
    if not os.path.isdir(ISA_DIR):
        return manifests
    for name in sorted(os.listdir(ISA_DIR)):
        if name.endswith('.json'):
            p = os.path.join(ISA_DIR, name)
            manifests.append((p, json.load(open(p, encoding='utf-8'))))
    return manifests


def validate_all():
    errors = []
    manifests = load_manifests()
    by_lib = {}

    for path, doc in manifests:
        rel = os.path.relpath(path, ROOT)
        for req in ('isa', 'name', 'kind', 'library', 'oracle', 'manuals', 'register_classes', 'families'):
            if req not in doc:
                errors.append(f'{rel}: missing required key {req!r}')
        if doc.get('kind') not in VALID_KINDS:
            errors.append(f'{rel}: invalid kind {doc.get("kind")!r} (expected {sorted(VALID_KINDS)})')

        lib_rel = doc.get('library', '')
        lib_abs = os.path.join(ROOT, lib_rel)
        if not os.path.isfile(lib_abs):
            errors.append(f'{rel}: library file not found: {lib_rel}')
            continue
        by_lib[lib_rel] = rel

        lira_rel = doc.get('lira_library')
        if doc.get('kind') == 'host':
            if not lira_rel or not os.path.isfile(os.path.join(ROOT, lira_rel)):
                errors.append(f'{rel}: host ISA missing valid lira_library ({lira_rel!r})')
        elif lira_rel is not None and not os.path.isfile(os.path.join(ROOT, lira_rel)):
            errors.append(f'{rel}: lira_library not found: {lira_rel}')

        manuals = doc.get('manuals', [])
        if not manuals:
            errors.append(f'{rel}: manuals list must not be empty')
        manual_ids = set()
        for m in manuals:
            for k in ('id', 'title', 'url'):
                if not m.get(k):
                    errors.append(f'{rel}: manual entry missing {k!r}')
            if m.get('id'):
                manual_ids.add(m['id'])

        parsed = parse_fi(lib_abs)
        actual_heads = set(parsed['rule_heads'])
        internal_prefixes = doc.get('internal_prefixes', [])
        internal_rules = set(doc.get('internal_rules', []))
        public_heads = {h for h in actual_heads if not is_internal(h, internal_prefixes, internal_rules)}

        for ir in internal_rules:
            if ir not in actual_heads:
                errors.append(f'{rel}: internal_rules lists {ir!r} which is not in {lib_rel}')

        rc = doc.get('register_classes', {})
        impl_classes = set(rc.get('implemented', {}).keys())
        actual_classes = set(parsed['reg_classes'].keys())
        if impl_classes != actual_classes:
            errors.append(
                f'{rel}: register_classes.implemented {sorted(impl_classes)} != '
                f'actual in {lib_rel} {sorted(actual_classes)}'
            )

        seen_impl = {}
        for fam in doc.get('families', []):
            fid = fam.get('id', '<unnamed>')
            if fam.get('status') not in VALID_STATUSES:
                errors.append(f'{rel}: family {fid!r} invalid status {fam.get("status")!r}')
            mref = fam.get('manual_ref', '')
            mid = mref.split(':', 1)[0].strip() if mref else ''
            if mid and mid not in manual_ids:
                errors.append(f'{rel}: family {fid!r} manual_ref {mref!r} references unknown manual id {mid!r}')
            impl = fam.get('implemented', [])
            miss = fam.get('missing', [])
            if fam.get('status') == 'missing' and impl:
                errors.append(f'{rel}: family {fid!r} has status "missing" but non-empty implemented list')
            if fam.get('status') == 'complete' and miss:
                errors.append(f'{rel}: family {fid!r} has status "complete" but non-empty missing list')
            overlap = set(impl) & set(miss)
            if overlap:
                errors.append(f'{rel}: family {fid!r} has rules in both implemented and missing: {sorted(overlap)}')
            for head in impl:
                if head not in actual_heads:
                    errors.append(f'{rel}: family {fid!r} lists {head!r} not found in {lib_rel}')
                if head in seen_impl:
                    errors.append(f'{rel}: rule {head!r} duplicated in families {seen_impl[head]!r} and {fid!r}')
                seen_impl[head] = fid

        uncovered = sorted(public_heads - set(seen_impl.keys()))
        if uncovered:
            errors.append(f'{rel}: public rules in {lib_rel} not listed in any family: {uncovered}')

    for lib_rel in lint.DEFAULT_FILES:
        if lib_rel not in by_lib:
            errors.append(f'missing coverage manifest in docs/isa/ for {lib_rel}')

    return errors


def build_report():
    rows = []
    for path, doc in load_manifests():
        lib_abs = os.path.join(ROOT, doc['library'])
        parsed = parse_fi(lib_abs)
        internal_prefixes = doc.get('internal_prefixes', [])
        internal_rules = set(doc.get('internal_rules', []))
        public_heads = [h for h in parsed['rule_heads'] if not is_internal(h, internal_prefixes, internal_rules)]
        fams = doc.get('families', [])
        counts = {s: sum(1 for f in fams if f['status'] == s) for s in ('complete', 'partial', 'missing')}
        rows.append({
            'isa': doc['isa'],
            'name': doc['name'],
            'kind': doc['kind'],
            'library': doc['library'],
            'public_mnemonics': len(public_heads),
            'rule_definitions': parsed['total_rule_defs'],
            'register_classes': sorted(parsed['reg_classes'].keys()),
            'families': counts,
            'oracle': doc['oracle'].get('tool', ''),
            'spike': doc['oracle'].get('spike', ''),
            'manuals': doc['manuals'],
            'missing_families': [
                {'id': f['id'], 'name': f['name'], 'status': f['status'], 'missing': f.get('missing', [])}
                for f in fams if f['status'] in ('partial', 'missing')
            ],
        })
    return rows


def print_summary(rows):
    print('| ISA | Kind | Library | Public rules | Rule defs | Reg classes | Families (complete / partial / missing) | Oracle |')
    print('|---|---|---|---:|---:|---|---|---|')
    for r in rows:
        f = r['families']
        rc = ', '.join(r['register_classes']) or '–'
        print(
            f"| `{r['isa']}` | {r['kind']} | `{r['library']}` | {r['public_mnemonics']} | "
            f"{r['rule_definitions']} | {rc} | {f['complete']} / {f['partial']} / {f['missing']} | {r['oracle']} |"
        )


def print_missing(rows, target_isa=None):
    for r in rows:
        if target_isa and r['isa'] != target_isa:
            continue
        print(f"## {r['isa']} – {r['name']} (`{r['library']}`)")
        if not r['missing_families']:
            print('  (no missing families listed)')
            continue
        for f in r['missing_families']:
            items = ', '.join(f['missing']) if f['missing'] else '(unenumerated)'
            print(f"  - [{f['status']}] `{f['id']}` ({f['name']}): {items}")


def extract_starter(fi_path):
    parsed = parse_fi(fi_path)
    rel = os.path.relpath(os.path.abspath(fi_path), ROOT)
    base = os.path.splitext(os.path.basename(fi_path))[0]
    starter = {
        'isa': base,
        'name': f'<Full architecture name for {base}>',
        'kind': 'target',
        'library': rel,
        'lira_library': None,
        'internal_prefixes': [],
        'internal_rules': [],
        'oracle': {
            'tool': '<black-box oracle tool>',
            'spike': f'spikes/{base}_check.py',
            'dis_roundtrip': False,
            'semantics_spike': None,
            'smt_prover': None,
        },
        'manuals': [
            {
                'id': f'{base}-manual',
                'title': '<Official ISA Manual Title>',
                'revision': '<Revision / Year>',
                'url': 'https://<official-manual-url>',
            }
        ],
        'register_classes': {
            'implemented': {cls: f'{len(regs)} regs ({regs[0]}..{regs[-1]})' for cls, regs in parsed['reg_classes'].items()},
            'missing': [],
        },
        'families': [
            {
                'id': 'extracted',
                'name': 'Extracted rules (group into manual families)',
                'manual_ref': f'{base}-manual: <section>',
                'status': 'partial',
                'implemented': parsed['rule_heads'],
                'missing': [],
            }
        ],
    }
    print(json.dumps(starter, indent=2))


def main():
    ap = argparse.ArgumentParser(description='ISA coverage manifest extractor and validator.')
    ap.add_argument('--check', action='store_true', help='Validate docs/isa/*.json against lib/*.fi')
    ap.add_argument('--missing', nargs='?', const='', help='List missing families/instructions (optional ISA filter)')
    ap.add_argument('--extract', metavar='FILE', help='Emit starter JSON manifest from a .fi file')
    ap.add_argument('--json', action='store_true', help='Print machine-readable JSON report')
    args = ap.parse_args()

    if args.extract:
        extract_starter(args.extract)
        return

    if args.check:
        errs = validate_all()
        if errs:
            for e in errs:
                print(f'ISA-COV {e}', file=sys.stderr)
            sys.exit(1)
        rows = build_report()
        total_pub = sum(r['public_mnemonics'] for r in rows)
        print(f'isa-coverage: {len(rows)} ISAs valid ({total_pub} public rules accounted for)')
        return

    rows = build_report()
    if args.json:
        print(json.dumps(rows, indent=2))
    elif args.missing is not None:
        print_missing(rows, args.missing or None)
    else:
        print_summary(rows)


if __name__ == '__main__':
    main()
