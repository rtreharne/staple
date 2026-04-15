import argparse
import csv
import subprocess
import time
from pathlib import Path

import cv2
import numpy as np

THRESHOLDS = {"A": 0.80, "B": 0.85, "C": 0.80, "D": 0.80, "E": 0.80}
DIGIT_LABELS = {str(i) for i in range(10)}
PATTERN = "ABCDE"

def _page_number(path: Path) -> int | None:
    name = path.stem
    if not name.startswith("page-"):
        return None
    try:
        return int(name.split("-")[1])
    except (IndexError, ValueError):
        return None

def _filter_pages(pngs: list[Path], first_page: int | None, last_page: int | None) -> list[Path]:
    if first_page is None and last_page is None:
        return pngs
    filtered: list[Path] = []
    for p in pngs:
        n = _page_number(p)
        if n is None:
            continue
        if first_page is not None and n < first_page:
            continue
        if last_page is not None and n > last_page:
            continue
        filtered.append(p)
    return sorted(filtered)


def render_pdf_to_pngs(
    pdf_path: Path,
    out_dir: Path,
    dpi: int,
    first_page: int | None,
    last_page: int | None,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "page"
    cmd = ["pdftoppm", "-r", str(dpi), "-png"]
    if first_page is not None:
        cmd += ["-f", str(first_page)]
    if last_page is not None:
        cmd += ["-l", str(last_page)]
    cmd += [str(pdf_path), str(prefix)]
    subprocess.run(cmd, check=True)
    pngs = sorted(out_dir.glob("page-*.png"))
    return _filter_pages(pngs, first_page, last_page)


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


def detect_templates(
    image_path: Path,
    labels: set[str],
    thresholds: dict[str, float],
) -> list[tuple[int, int, int, int, float, str]]:
    img = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Failed to read {image_path}")
    img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    all_detections: list[tuple[int, int, int, int, float, str]] = []
    for tpl_path in sorted(Path("templates").glob("*.png")):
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

    final = _consolidate_detections(all_detections)
    return final


def extract_sequence_lines(
    image_path: Path,
    labels: set[str],
    thresholds: dict[str, float],
) -> list[str]:
    final = detect_templates(image_path, labels, thresholds)
    if not final:
        return []

    heights = [d[3] for d in final]
    line_tol = max(5, int(np.median(heights) * 0.6))

    final_sorted = sorted(final, key=lambda d: (d[1], d[0]))
    rows: list[dict] = []
    for det in final_sorted:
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


def extract_digit_columns(
    image_path: Path,
    labels: set[str],
    thresholds: dict[str, float],
) -> list[str]:
    final = detect_templates(image_path, labels, thresholds)
    if not final:
        return []

    widths = [d[2] for d in final]
    col_tol = max(5, int(np.median(widths) * 0.6))

    final_sorted = sorted(final, key=lambda d: (d[0], d[1]))
    cols: list[dict] = []
    for det in final_sorted:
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
        col["items"].sort(key=lambda d: d[1])  # sort by y
        col_strings.append("".join(d[5] for d in col["items"]))

    return col_strings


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
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), img)


def _normalize_digit_column(col_value: str) -> str:
    digits = "0123456789"
    seen = []
    for ch in col_value:
        if ch in digits and ch not in seen:
            seen.append(ch)
        if len(seen) == 9:
            break
    return "".join(seen)


def _missing_digit(col_value: str) -> str:
    digits = "0123456789"
    normalized = _normalize_digit_column(col_value)
    if len(normalized) != 9:
        return "X"
    missing = [d for d in digits if d not in normalized]
    return missing[0] if len(missing) == 1 else "X"


def build_digit_code(col_values: list[str]) -> str:
    return "".join(_missing_digit(col) for col in col_values)


def _split_into_groups(line: str, max_groups: int = 4) -> list[str]:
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
        groups = _split_into_groups(line, max_groups=4)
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pdf", required=True, type=Path, help="Input PDF")
    parser.add_argument("--out-dir", type=Path, default=Path("pages_300dpi"), help="PNG output directory")
    parser.add_argument("--dpi", type=int, default=300)
    parser.add_argument("--csv", type=Path, default=Path("answers.csv"))
    parser.add_argument("--digits-csv", type=Path, default=Path("digits.csv"))
    parser.add_argument("--max-questions", type=int, default=70)
    parser.add_argument("--first-page", type=int, default=None, help="First PDF page to render (1-based)")
    parser.add_argument("--last-page", type=int, default=None, help="Last PDF page to render (1-based)")
    parser.add_argument("--skip-render", action="store_true", help="Use existing PNGs in out-dir")
    parser.add_argument("--digit-threshold", type=float, default=0.7)
    parser.add_argument("--no-digits", action="store_true", help="Skip digit extraction")
    parser.add_argument("--annotate-dir", type=Path, default=None, help="Write annotated PNGs here")
    parser.add_argument("--no-progress", action="store_true", help="Disable progress output")
    args = parser.parse_args()

    if args.skip_render:
        pngs = _filter_pages(sorted(args.out_dir.glob("page-*.png")), args.first_page, args.last_page)
    else:
        pngs = render_pdf_to_pngs(args.pdf, args.out_dir, args.dpi, args.first_page, args.last_page)
    if not pngs:
        raise SystemExit("No PNGs rendered")

    rows = []
    digit_rows = []
    page_digit_code: dict[int, str] = {}
    digit_thresholds = {str(i): args.digit_threshold for i in range(10)}
    letter_labels = set(THRESHOLDS.keys())
    digit_labels = set(digit_thresholds.keys())
    all_labels = letter_labels | digit_labels
    all_thresholds = {**THRESHOLDS, **digit_thresholds}
    total_pages = len(pngs)
    start_time = time.time()
    for page_idx, png_path in enumerate(pngs, start=1):
        page_start = time.time()
        lines = extract_sequence_lines(png_path, letter_labels, THRESHOLDS)
        answers = extract_answers(lines, max_questions=args.max_questions)
        for qnum in range(1, args.max_questions + 1):
            rows.append({
                "page": page_idx,
                "question": qnum,
                "answer": answers.get(qnum, "?"),
            })
        if not args.no_digits:
            digit_cols = extract_digit_columns(png_path, digit_labels, digit_thresholds)
            page_digit_code[page_idx] = build_digit_code(digit_cols)
            digit_rows.append({
                "page": page_idx,
                "digit_cols": digit_cols,
            })
        if args.annotate_dir is not None:
            detections = detect_templates(png_path, all_labels, all_thresholds)
            out_path = args.annotate_dir / f"annotated_page_{page_idx:03d}.png"
            save_annotated_image(png_path, detections, out_path)
        if not args.no_progress:
            elapsed = time.time() - start_time
            per_page = elapsed / page_idx
            remaining = per_page * (total_pages - page_idx)
            bar_len = 30
            filled = int(bar_len * page_idx / total_pages)
            bar = "#" * filled + "-" * (bar_len - filled)
            msg = (
                f"[{bar}] {page_idx}/{total_pages} "
                f"page_time={time.time() - page_start:.1f}s "
                f"eta={remaining:.1f}s"
            )
            print(msg, end="\r", flush=True)
    if not args.no_progress:
        print()

    with args.csv.open("w", newline="", encoding="utf-8") as f:
        fieldnames = ["page", "question", "answer"]
        if not args.no_digits:
            fieldnames.append("digit_code")
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            if not args.no_digits:
                row["digit_code"] = page_digit_code.get(row["page"], "")
            writer.writerow(row)

    if not args.no_digits:
        max_cols = max((len(r["digit_cols"]) for r in digit_rows), default=0)
        fieldnames = ["page"] + [f"col{i}" for i in range(1, max_cols + 1)]
        with args.digits_csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in digit_rows:
                out_row = {"page": row["page"]}
                for i, value in enumerate(row["digit_cols"], start=1):
                    out_row[f"col{i}"] = value
                writer.writerow(out_row)

    print(f"wrote {args.csv}")
    if not args.no_digits:
        print(f"wrote {args.digits_csv}")


if __name__ == "__main__":
    main()
