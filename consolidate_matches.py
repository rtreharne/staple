import cv2
import numpy as np
from pathlib import Path

# Config: per-template thresholds
THRESHOLDS = {
    "A": 0.80,
    "B": 0.85,
    "C": 0.80,
    "D": 0.80,
    "E": 0.80,
}

# Colors per template (BGR)
COLORS = {
    "A": (0, 0, 255),      # red
    "B": (0, 165, 255),    # orange
    "C": (0, 255, 255),    # yellow
    "D": (0, 255, 0),      # green
    "E": (255, 0, 0),      # blue
}

img_path = Path("test.png")
img = cv2.imread(str(img_path), cv2.IMREAD_COLOR)
if img is None:
    raise SystemExit(f"Failed to read {img_path}")
img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

all_detections = []  # (x, y, w, h, score, label)

for tpl_path in sorted(Path("templates").glob("*.png")):
    label = tpl_path.stem
    if label not in THRESHOLDS:
        continue
    tpl = cv2.imread(str(tpl_path), cv2.IMREAD_COLOR)
    if tpl is None:
        print(f"skip {tpl_path}: failed to read")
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

    # Simple NMS within this template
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
# Overlap check: if rectangles overlap by any area, keep highest score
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

annotated = img.copy()
for x, y, w, h, score, label in final:
    color = COLORS.get(label, (255, 255, 255))
    cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
    cv2.putText(
        annotated,
        f"{label}:{score:.2f}",
        (x, max(0, y - 5)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        color,
        1,
        cv2.LINE_AA,
    )

out_path = Path("annotated_matches_all.png")
cv2.imwrite(str(out_path), annotated)

print("thresholds", THRESHOLDS)
print("total detections", len(all_detections))
print("final detections", len(final))
print("annotated", out_path)
