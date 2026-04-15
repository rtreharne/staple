import subprocess
from pathlib import Path

import cv2
import numpy as np

PATTERN = "ABCDE"
LETTER_THRESHOLDS = {"A": 0.80, "B": 0.80, "C": 0.80, "D": 0.80, "E": 0.80}
DIGIT_THRESHOLD_DEFAULT = 0.8


def render_pdf_to_pngs(pdf_path: Path, out_dir: Path, dpi: int = 300) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "page"
    cmd = ["pdftoppm", "-r", str(dpi), "-png", str(pdf_path), str(prefix)]
    subprocess.run(cmd, check=True)
    return sorted(out_dir.glob("page-*.png"))


def get_pdf_page_count(pdf_path: Path) -> int:
    result = subprocess.run(["pdfinfo", str(pdf_path)], check=True, capture_output=True, text=True)
    for line in result.stdout.splitlines():
        if line.lower().startswith("pages:"):
            return int(line.split(":")[1].strip())
    raise RuntimeError("Failed to read page count from pdfinfo")


def render_pdf_to_pngs_with_progress(pdf_path: Path, out_dir: Path, dpi: int, progress_cb) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    total = get_pdf_page_count(pdf_path)
    output_paths = []
    for page in range(1, total + 1):
        existing = {p.name for p in out_dir.glob("page-*.png")}
        prefix = out_dir / "page"
        subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-png", "-f", str(page), "-l", str(page), str(pdf_path), str(prefix)],
            check=True,
        )
        target = out_dir / f"page-{page:03d}.png"
        candidates = [p for p in out_dir.glob("page-*.png") if p.name not in existing]
        generated = None
        if candidates:
            generated = max(candidates, key=lambda p: p.stat().st_mtime)
        else:
            fallback = out_dir / "page-1.png"
            if fallback.exists():
                generated = fallback
        if generated is not None:
            generated.replace(target)
            output_paths.append(target)
        progress_cb(page, total)
    return output_paths


def render_pdf_to_pngs_chunked(pdf_path: Path, out_dir: Path, dpi: int, chunk_size: int, progress_cb) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    total = get_pdf_page_count(pdf_path)
    for start in range(1, total + 1, chunk_size):
        end = min(total, start + chunk_size - 1)
        existing = {p.name for p in out_dir.glob("page-*.png")}
        prefix = out_dir / "page"
        subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-png", "-f", str(start), "-l", str(end), str(pdf_path), str(prefix)],
            check=True,
        )
        new_files = [p for p in out_dir.glob("page-*.png") if p.name not in existing]
        new_files.sort(key=lambda p: p.name)
        page_num = start
        for p in new_files:
            target = out_dir / f"page-{page_num:03d}.png"
            p.replace(target)
            page_num += 1
        progress_cb(end, total)
    return sorted(out_dir.glob("page-*.png"))


def detect_templates(
    image_path: Path,
    templates_dir: Path,
    labels: set[str],
    thresholds: dict[str, float],
) -> list[tuple[int, int, int, int, float, str]]:
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Failed to read {image_path}")
    img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    all_detections: list[tuple[int, int, int, int, float, str]] = []
    for tpl_path in sorted(templates_dir.glob("*.png")):
        label = tpl_path.stem
        if label not in labels:
            continue
        tpl = cv2.imread(str(tpl_path), cv2.IMREAD_COLOR)
        if tpl is None:
            continue
        tpl_gray = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
        th, tw = tpl_gray.shape[:2]
        res = cv2.matchTemplate(img_gray, tpl_gray, cv2.TM_CCOEFF_NORMED)
        ys, xs = np.where(res >= thresholds[label])
        candidates = sorted(
            [(int(x), int(y), float(res[y, x])) for x, y in zip(xs, ys)],
            key=lambda t: t[2],
            reverse=True,
        )

        picked: list[tuple[int, int, float]] = []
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

    return _consolidate_detections(all_detections)


def _consolidate_detections(detections: list[tuple[int, int, int, int, float, str]]) -> list[tuple[int, int, int, int, float, str]]:
    detections.sort(key=lambda d: d[4], reverse=True)
    final: list[tuple[int, int, int, int, float, str]] = []

    def overlaps(a, b) -> bool:
        ax, ay, aw, ah, *_ = a
        bx, by, bw, bh, *_ = b
        if ax >= bx + bw or bx >= ax + aw:
            return False
        if ay >= by + bh or by >= ay + ah:
            return False
        return True

    for det in detections:
        if any(overlaps(det, kept) for kept in final):
            continue
        final.append(det)

    return final


def extract_sequence_lines(detections: list[tuple[int, int, int, int, float, str]]) -> list[str]:
    if not detections:
        return []
    heights = [d[3] for d in detections]
    line_tol = max(5, int(np.median(heights) * 0.6))
    sorted_det = sorted(detections, key=lambda d: (d[1], d[0]))

    rows: list[dict] = []
    for det in sorted_det:
        x, y, w, h, score, label = det
        placed = False
        for row in rows:
            if abs(y - row["y"]) <= line_tol:
                row["items"].append(det)
                row["y"] = int(round((row["y"] * (len(row["items"]) - 1) + y) / len(row["items"])))
                placed = True
                break
        if not placed:
            rows.append({"y": y, "items": [det]})

    rows.sort(key=lambda r: r["y"])
    lines: list[str] = []
    for row in rows:
        row["items"].sort(key=lambda d: d[0])
        lines.append("".join(d[5] for d in row["items"]))
    return lines


def extract_digit_columns(detections: list[tuple[int, int, int, int, float, str]]) -> list[str]:
    if not detections:
        return []
    widths = [d[2] for d in detections]
    col_tol = max(5, int(np.median(widths) * 0.6))
    sorted_det = sorted(detections, key=lambda d: (d[0], d[1]))

    cols: list[dict] = []
    for det in sorted_det:
        x, y, w, h, score, label = det
        placed = False
        for col in cols:
            if abs(x - col["x"]) <= col_tol:
                col["items"].append(det)
                col["x"] = int(round((col["x"] * (len(col["items"]) - 1) + x) / len(col["items"])))
                placed = True
                break
        if not placed:
            cols.append({"x": x, "items": [det]})

    cols.sort(key=lambda c: c["x"])
    col_strings: list[str] = []
    for col in cols:
        col["items"].sort(key=lambda d: d[1])
        col_strings.append("".join(d[5] for d in col["items"]))
    return col_strings


def split_into_groups(line: str, max_groups: int = 4) -> list[str]:
    groups: list[str] = []
    pos = 0
    for _ in range(max_groups):
        if pos >= len(line):
            break
        if line[pos : pos + 5] == PATTERN:
            groups.append(line[pos : pos + 5])
            pos += 5
        else:
            groups.append(line[pos : pos + 4])
            pos += 4
    return groups


def extract_answers(lines: list[str], max_questions: int = 70) -> dict[int, str]:
    answers: dict[int, str] = {}
    for row_idx, line in enumerate(lines, start=1):
        groups = split_into_groups(line, max_groups=4)
        for col_idx, group in enumerate(groups):
            qnum = row_idx + col_idx * 30
            if qnum > max_questions:
                continue
            if group == PATTERN:
                missing = "-"
            else:
                missing_list = [ch for ch in PATTERN if ch not in group]
                missing = missing_list[0] if missing_list else "-"
            answers[qnum] = missing
    return answers


def _normalize_digit_column(col_value: str) -> str:
    digits = "0123456789"
    seen = []
    for ch in col_value:
        if ch in digits and ch not in seen:
            seen.append(ch)
        if len(seen) == 9:
            break
    return "".join(seen)


def missing_digit(col_value: str) -> str:
    digits = "0123456789"
    normalized = _normalize_digit_column(col_value)
    if len(normalized) != 9:
        return "X"
    missing = [d for d in digits if d not in normalized]
    return missing[0] if len(missing) == 1 else "X"


def build_digit_code(col_values: list[str]) -> str:
    return "".join(missing_digit(col) for col in col_values)


def save_annotated_image(
    image_path: Path,
    detections: list[tuple[int, int, int, int, float, str]],
    out_path: Path,
) -> None:
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Failed to read {image_path}")
    for x, y, w, h, score, label in detections:
        cv2.rectangle(img, (x, y), (x + w, y + h), (0, 0, 255), 2)
        cv2.putText(
            img,
            f"{label}:{score:.2f}",
            (x, max(0, y - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 0, 255),
            1,
            cv2.LINE_AA,
        )

    # Crop large blank right margin for a better UX in the modal viewer.
    # We only crop on the right so the top-left origin stays stable.
    try:
        h, w = img.shape[:2]
        if w > 200:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            strip_w = min(60, w)
            bg_strip = float(np.median(gray[:, w - strip_w : w]))
            bg_global = float(np.percentile(gray, 98))
            bg = max(bg_strip, bg_global)
            thresh = max(0.0, bg - 18.0)
            mask = gray < thresh
            cols = np.where(mask.any(axis=0))[0]
            if cols.size:
                max_x = int(cols[-1])
                pad = 12
                crop_w = min(w, max_x + pad)
                if crop_w < w - 10:
                    img = img[:, :crop_w]
    except Exception:
        # Cropping is best-effort; never fail the pipeline due to display-only concerns.
        pass

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), img)
