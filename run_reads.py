"""Read every kit with one model, several times, through OpenRouter. Each read is independent (no shared context).
    OPENROUTER_API_KEY=... python3 run_reads.py <openrouter model id> [--reads 3] [--budget 3.00] [--effort medium] [--workers 3]
Writes reads/<model>/<sheet_id>_r<n>.json. Finished reads are skipped, so a stopped run can be continued.
--budget is a hard stop in USD for this run: a call is started only if the spend so far plus every call still in flight,
each counted at the dearest call seen so far, stays under it."""
import argparse, base64, json, os, re, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
H = os.path.dirname(os.path.abspath(__file__))
PROMPT = open(os.path.join(H, 'prompt.txt')).read()
KEY = os.environ.get('OPENROUTER_API_KEY', '')
lock = threading.Lock(); state = {'usd': 0.0, 'flying': 0, 'dearest': 0.25}

def kit_content(kd, max_words=4000):
    tiles = json.load(open(os.path.join(kd, 'tiles.json')))['tiles']
    names = ['sheet.jpg'] + sorted(f for f in os.listdir(kd) if f.startswith('tile_'))
    parts, desc = [], []
    for n in names:
        b64 = base64.b64encode(open(os.path.join(kd, n), 'rb').read()).decode()
        parts.append({'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{b64}'}})
        if n == 'sheet.jpg':
            desc.append('image 1: sheet.jpg, the whole sheet')
        else:
            box = next(t['page_box_x0_y0_x1_y1'] for t in tiles if t['tile'] == n)
            desc.append(f'image {len(parts)}: {n}, zoomed tile covering page box x0,y0,x1,y1 = {box}')
    words = []
    for l in open(os.path.join(kd, 'words.tsv')).read().splitlines()[1:]:
        p = l.split('\t')
        try: x0, y0, x1, y1 = map(float, p[1:5])
        except (ValueError, IndexError): continue
        words.append(f'{p[0]}\t{(x0 + x1) / 2:.3f}\t{(y0 + y1) / 2:.3f}')
    n = len(words); words = words[:max_words]
    wb = ('\n'.join(words) + (f'\n(... {n - len(words)} more words not shown)' if n > len(words) else '')) if words else '(no text layer: scanned sheet)'
    text = PROMPT.replace('{IMAGES}', '\n'.join(desc)).replace('{WORDS}', wb)
    return [{'type': 'text', 'text': text}] + parts

def parse(text):
    if not text: return None
    m = re.search(r'```(?:json)?\s*(\{.*\})\s*```', text, re.S)
    s = m.group(1) if m else text[text.find('{'): text.rfind('}') + 1]
    try:
        d = json.loads(s); return d if isinstance(d.get('items'), list) else None
    except Exception:
        return None

def read_once(model, sid, r, out, effort, budget):
    with lock:
        if state['usd'] + (state['flying'] + 1) * state['dearest'] > budget:
            print(f'{sid} r{r}: skipped, budget'); return
        state['flying'] += 1
    content = kit_content(os.path.join(H, 'kits', sid)); usd, secs, raw, parsed, err, attempts = 0.0, 0.0, None, None, None, 0
    try:
        while attempts < 2 and parsed is None:  # one retry on unparseable output, as in the published run
            attempts += 1
            body = {'model': model, 'messages': [{'role': 'user', 'content': content}], 'max_tokens': 32000,
                    'reasoning': {'effort': effort}, 'usage': {'include': True}}
            req = urllib.request.Request('https://openrouter.ai/api/v1/chat/completions', data=json.dumps(body).encode(),
                                         headers={'Authorization': f'Bearer {KEY}', 'Content-Type': 'application/json'})
            t0 = time.time()
            try:
                with urllib.request.urlopen(req, timeout=900) as resp: d = json.loads(resp.read())
            except urllib.error.HTTPError as e:
                err = f'HTTP {e.code}: {e.read().decode(errors="ignore")[:300]}'; break
            except Exception as e:
                err = str(e)[:300]; break
            secs += time.time() - t0; c = float((d.get('usage') or {}).get('cost') or 0); usd += c
            with lock:
                state['usd'] += c; state['dearest'] = max(state['dearest'], c)
            ch = (d.get('choices') or [{}])[0]; raw = (ch.get('message') or {}).get('content'); parsed = parse(raw)
            if parsed is None: err = f"unparseable (finish {ch.get('finish_reason')})"
    finally:
        with lock: state['flying'] -= 1
    json.dump({'sheet_id': sid, 'model': model, 'read': r, 'effort': effort, 'attempts': attempts, 'usd': round(usd, 6),
               'secs': round(secs, 1), 'error': None if parsed else err, 'items': (parsed or {}).get('items'), 'raw': None if parsed else raw},
              open(out, 'w'), indent=1)
    print(f"{sid} r{r}: {len((parsed or {}).get('items') or [])} items, ${usd:.4f}, {secs:.0f} s{'' if parsed else ' ERROR ' + str(err)} (run total ${state['usd']:.2f})")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('--reads', type=int, default=3)
    ap.add_argument('--budget', type=float, default=3.0); ap.add_argument('--effort', default='medium'); ap.add_argument('--workers', type=int, default=3)
    a = ap.parse_args()
    if not KEY: raise SystemExit('set OPENROUTER_API_KEY')
    od = os.path.join(H, 'reads', a.model.replace('/', '_')); os.makedirs(od, exist_ok=True)
    jobs = []
    for sid in sorted(os.listdir(os.path.join(H, 'kits'))):
        for r in range(1, a.reads + 1):
            out = os.path.join(od, f'{sid}_r{r}.json')
            if not os.path.exists(out): jobs.append((sid, r, out))
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(lambda j: read_once(a.model, *j, a.effort, a.budget), jobs))
    print(f'done: ${state["usd"]:.2f}')

if __name__ == '__main__':
    main()
