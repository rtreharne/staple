from pathlib import Path
import cv2
import numpy as np

THRESHOLDS = {"A": 0.80, "B": 0.85, "C": 0.80, "D": 0.80, "E": 0.80}

img = cv2.imread('test.png', cv2.IMREAD_COLOR)
if img is None:
    raise SystemExit('Failed to read test.png')
img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

all_detections = []  # (x, y, w, h, score, label)
for tpl_path in sorted(Path('templates').glob('*.png')):
    label = tpl_path.stem
    if label not in THRESHOLDS:
        continue
    tpl = cv2.imread(str(tpl_path), cv2.IMREAD_COLOR)
    if tpl is None:
        continue
    tpl_gray = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
    th, tw = tpl_gray.shape[:2]
    res = cv2.matchTemplate(img_gray, tpl_gray, cv2.TM_CCOEFF_NORMED)
    ys, xs = np.where(res >= THRESHOLDS[label])
    candidates = sorted(
        [(int(x), int(y), float(res[y, x])) for x, y in zip(xs, ys)],
        key=lambda t: t[2],
        reverse=True,
    )

    picked = []
    for x, y, score in candidates:
        keep = True
        for px, py, _ in picked:
            if abs(x - px) < tw and abs(y - py) < th:
                keep = False
                break
        if keep:
            picked.append((x, y, score))

    for x, y, score in picked:
        all_detections.append((x, y, tw, th, score, label))

# Consolidate overlaps across templates by highest score
all_detections.sort(key=lambda d: d[4], reverse=True)
final = []

def overlaps(a, b):
    ax, ay, aw, ah, *_ = a
    bx, by, bw, bh, *_ = b
    if ax >= bx + bw or bx >= ax + aw:
        return False
    if ay >= by + bh or by >= ay + ah:
        return False
    return True

for det in all_detections:
    if any(overlaps(det, kept) for kept in final):
        continue
    final.append(det)

# Reading order: row grouping by y, then x
if not final:
    Path('missing_string.txt').write_text('', encoding='utf-8')
    raise SystemExit(0)

heights = [d[3] for d in final]
line_tol = max(5, int(np.median(heights) * 0.6))

final_sorted = sorted(final, key=lambda d: (d[1], d[0]))
rows = []
for det in final_sorted:
    x, y, w, h, score, label = det
    placed = False
    for row in rows:
        if abs(y - row['y']) <= line_tol:
            row['items'].append(det)
            row['y'] = int(round((row['y'] * (len(row['items']) - 1) + y) / len(row['items'])))
            placed = True
            break
    if not placed:
        rows.append({'y': y, 'items': [det]})

rows.sort(key=lambda r: r['y'])
seq = ''.join(''.join(d[5] for d in sorted(r['items'], key=lambda d: d[0])) for r in rows)

order = 'ABCDE'
idx = {c: i for i, c in enumerate(order)}

out = []
for i in range(len(seq) - 1):
    a = seq[i]
    b = seq[i + 1]
    ia = idx[a]
    ib = idx[b]
    steps = (ib - ia) % 5
    if steps == 1:
        out.append('-')
    elif steps == 2:
        out.append(order[(ia + 1) % 5])
    else:
        out.append('?')

missing_string = ''.join(out)
Path('missing_string.txt').write_text(missing_string, encoding='utf-8')
print('wrote missing_string.txt')
