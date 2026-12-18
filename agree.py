"""Run-to-run agreement of repeated reads of the same sheet by the same model. No answer key is needed.
    python3 agree.py [reads_dir] [--sheets ELEC,MECH,...]      (default reads_dir: reads)
Two items from two reads are the same item when their printed labels match (letters and digits only, case-folded) and
they are measured the same way, or, failing that, when any of their evidence points lie within 0.02 of the page of
each other. Matching is one-to-one and greedy, labels first.
Per model, over every sheet and every pair of reads of that sheet:
  items matched   matched items / items in either read (Jaccard)
  same quantity   of the matched items, the share with an identical quantity
  row swing       (largest read - smallest read) / mean, in rows per read
  identical       items found in EVERY read with the same quantity / every distinct item seen in any read
  empty reads     reads with no items on a sheet where another read by the same model found items
A read that failed (timeout, HTTP error, unparseable) is left out; such reads are counted in the 'failed' column."""
import glob, itertools, json, os, re, statistics as st, sys
from collections import defaultdict
args = [a for a in sys.argv[1:] if not a.startswith('--')]
D = args[0] if args else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reads')
ONLY = next((a.split('=', 1)[1].split(',') for a in sys.argv[1:] if a.startswith('--sheets=')), None)

def norm(s): return re.sub(r'[^A-Z0-9]', '', str(s or '').upper())
def pts(it): return [(float(e['x']), float(e['y'])) for e in it.get('evidence') or [] if isinstance(e, dict) and isinstance(e.get('x'), (int, float)) and isinstance(e.get('y'), (int, float))]
def qty(it):
    try: return round(float(it.get('quantity')), 3)
    except (TypeError, ValueError): return None

def match(A, B):
    used, pairs = set(), []
    for i, a in enumerate(A):
        la = norm(a.get('label_as_printed'))
        if not la: continue
        for j, b in enumerate(B):
            if j not in used and la == norm(b.get('label_as_printed')) and a.get('measure') == b.get('measure'):
                used.add(j); pairs.append((i, j)); break
    done = {i for i, _ in pairs}
    for i, a in enumerate(A):
        if i in done: continue
        pa = pts(a)
        for j, b in enumerate(B):
            if j not in used and any(abs(x - u) <= 0.02 and abs(y - v) <= 0.02 for x, y in pa for u, v in pts(b)):
                used.add(j); pairs.append((i, j)); break
    return pairs

reads, failed, cost, secs = defaultdict(lambda: defaultdict(list)), defaultdict(int), defaultdict(list), defaultdict(list)
for f in sorted(glob.glob(os.path.join(D, '*', '*.json'))):
    d = json.load(open(f))
    if ONLY and d['sheet_id'] not in ONLY: continue
    cost[d['model']].append(float(d.get('usd') or 0)); secs[d['model']].append(float(d.get('secs') or 0))
    if d.get('items') is None: failed[d['model']] += 1; continue
    reads[d['model']][d['sheet_id']].append(d['items'])

print(f"{'model':30} reads failed  matched  same-qty  row-swing  identical  empty  $/read  median s")
for m in sorted(reads):
    jac, sameq, swing, ident, empty, n_ok = [], [], [], [], 0, 0
    for sh, rs in sorted(reads[m].items()):
        n_ok += len(rs)
        if len(rs) < 2: continue
        n = [len(r) for r in rs]
        if max(n): swing.append((max(n) - min(n)) / st.mean(n))
        empty += sum(1 for x in n if x == 0 and max(n) > 0)
        for A, B in itertools.combinations(rs, 2):
            if not A and not B: continue
            p = match(A, B); jac.append(len(p) / (len(A) + len(B) - len(p)))
            sameq += [qty(A[i]) == qty(B[j]) for i, j in p if qty(A[i]) is not None or qty(B[j]) is not None]
        base, union = rs[0], len(rs[0]); keep = {i: [qty(it)] for i, it in enumerate(base)}
        for r in rs[1:]:
            p = dict(match(base, r)); union += len(r) - len(p)
            for i in keep: keep[i].append(qty(r[p[i]]) if i in p else 'MISSING')
        ident.append(sum(1 for v in keep.values() if 'MISSING' not in v and len(set(v)) == 1) / union if union else 1.0)
    pc = lambda v: '    -' if not v else f'{st.mean(v) * 100:4.0f}%'
    print(f"{m:30} {n_ok:5} {failed[m]:6}   {pc(jac):>6}   {(f'{sum(sameq) / len(sameq) * 100:4.0f}%' if sameq else '    -'):>7}   {pc(swing):>8}   {pc(ident):>8}   {empty:4}   {st.mean(cost[m]):5.3f}  {st.median(secs[m]):7.0f}")
