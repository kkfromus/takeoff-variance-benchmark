"""Download the six public sheets from the State of Missouri, check them, and build the model inputs ("kits").
    python3 build_kits.py            -> sources/ (the State's PDFs) and kits/<sheet_id>/
A kit is: sheet.jpg (whole sheet, 2400 px long side), 12 overlapping zoomed tiles (4 x 3, 1600 px long side),
tiles.json (each tile's box on the page, in page fractions) and words.tsv (the PDF text layer with positions).
Needs PyMuPDF (pip install pymupdf). The drawings are not redistributed here; they are fetched from the State's site."""
import csv, hashlib, json, os, sys, urllib.request
import fitz  # PyMuPDF
H = os.path.dirname(os.path.abspath(__file__))
SRC, KITS = os.path.join(H, 'sources'), os.path.join(H, 'kits')
os.makedirs(SRC, exist_ok=True); os.makedirs(KITS, exist_ok=True)

def fetch(url, sha, size):
    path = os.path.join(SRC, sha[:16] + '.pdf')
    if not os.path.exists(path):
        print(f'downloading {url} ({size / 1e6:.1f} MB)')
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (takeoff-variance benchmark)'})
        with urllib.request.urlopen(req, timeout=600) as r, open(path + '.part', 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        os.replace(path + '.part', path)
    got = hashlib.sha256(open(path, 'rb').read()).hexdigest()
    if got != sha:
        sys.exit(f'{url}: sha256 {got} does not match {sha}; the State may have replaced the file')
    return path

def build(page, sid):
    W, H_ = page.rect.width, page.rect.height
    od = os.path.join(KITS, sid); os.makedirs(od, exist_ok=True)
    def render(clip, long_px, name):
        z = long_px / max(clip.width, clip.height)
        page.get_pixmap(matrix=fitz.Matrix(z, z), clip=clip, alpha=False).save(os.path.join(od, name), jpg_quality=85)
    render(page.rect, 2400, 'sheet.jpg')
    cols, rows, ox, oy, tiles = 4, 3, 0.03, 0.04, []
    for r in range(rows):
        for c in range(cols):
            x0, x1 = max(0, c / cols - ox), min(1, (c + 1) / cols + ox)
            y0, y1 = max(0, r / rows - oy), min(1, (r + 1) / rows + oy)
            n = f'tile_r{r + 1}c{c + 1}.jpg'
            render(fitz.Rect(x0 * W, y0 * H_, x1 * W, y1 * H_), 1600, n)
            tiles.append({'tile': n, 'row': r + 1, 'col': c + 1, 'page_box_x0_y0_x1_y1': [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]})
    json.dump({'sheet_id': sid, 'page_size_pt': [round(W), round(H_)], 'grid_cols_rows': [cols, rows], 'tiles': tiles},
              open(os.path.join(od, 'tiles.json'), 'w'), indent=1)
    with open(os.path.join(od, 'words.tsv'), 'w') as f:
        f.write('word\tx0\ty0\tx1\ty1  (page fractions, top-left origin)\n')
        for w in page.get_text('words'):
            f.write(f'{w[4]}\t{w[0] / W:.4f}\t{w[1] / H_:.4f}\t{w[2] / W:.4f}\t{w[3] / H_:.4f}\n')

for row in csv.DictReader(open(os.path.join(H, 'sheets.csv'))):
    pdf = fitz.open(fetch(row['source_url'], row['sha256'], int(row['bytes'])))
    build(pdf[int(row['page']) - 1], row['sheet_id'])
    print(f"kit {row['sheet_id']}: {row['sheet_number']} {row['sheet_title']}")
