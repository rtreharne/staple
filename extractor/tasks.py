import shutil
import tempfile
import zipfile
from pathlib import Path

from celery import shared_task
from django.conf import settings
from django.core.files.base import File
from django.db import transaction
from django.db.models import F
from django.db.models.functions import Least
from django.utils import timezone
import uuid
import redis
from pypdf import PdfMerger

from .canvas import fetch_course_users, match_user_by_digit_code, match_user_by_digit_code_from_models
from .fun_facts import maybe_refresh_fun_fact
from .models import CanvasUser, ExamUpload, PageResult
from .processing import (
    DIGIT_THRESHOLD_DEFAULT,
    LETTER_THRESHOLDS,
    build_digit_code,
    detect_templates,
    extract_answers,
    extract_digit_columns,
    extract_sequence_lines,
    get_pdf_page_count,
    render_pdf_to_pngs_chunked,
    save_annotated_image,
)
from .scoring import compute_score


def _merge_pdfs(pdf_paths: list[Path], output_path: Path) -> None:
    merger = PdfMerger()
    for pdf_path in pdf_paths:
        merger.append(str(pdf_path))
    merger.write(str(output_path))
    merger.close()


def ensure_merged_pdf(exam: ExamUpload) -> None:
    """
    Ensure exam.merged_pdf exists by extracting PDFs from the uploaded ZIP and merging them.
    Runs inside Celery so the upload request can return quickly.
    """
    if exam.merged_pdf and getattr(exam.merged_pdf, "path", None):
        try:
            if Path(exam.merged_pdf.path).exists():
                return
        except Exception:
            pass

    if not exam.zip_file or not getattr(exam.zip_file, "path", None):
        raise RuntimeError("Missing zip_file for exam")

    exam.message = "Preparing PDFs (extract/merge)"
    exam.save(update_fields=["message", "updated_at"])

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        zip_path = Path(exam.zip_file.path)
        with zipfile.ZipFile(zip_path, "r") as zf:
            members = [m for m in zf.namelist() if not m.endswith("/")]
            if not members:
                raise RuntimeError("ZIP is empty")
            for m in members:
                if not m.lower().endswith(".pdf"):
                    raise RuntimeError("ZIP must contain only .pdf files")
            zf.extractall(tmpdir_path)

        pdf_paths = sorted([p for p in tmpdir_path.rglob("*.pdf")])
        if not pdf_paths:
            raise RuntimeError("No PDFs found after extraction")

        merged_path = tmpdir_path / "merged.pdf"
        if len(pdf_paths) == 1:
            merged_path.write_bytes(pdf_paths[0].read_bytes())
        else:
            _merge_pdfs(pdf_paths, merged_path)

        with open(merged_path, "rb") as f:
            exam.merged_pdf.save(f"exam_{exam.id}.pdf", File(f), save=True)


@shared_task
def process_exam_upload(exam_id: int) -> None:
    exam = ExamUpload.objects.get(id=exam_id)
    exam.status = "processing"
    exam.message = "Starting"
    if exam.started_at is None:
        exam.started_at = timezone.now()
    # New run token invalidates any stale queued page tasks.
    exam.run_token = uuid.uuid4()
    exam.save(update_fields=["status", "message", "started_at", "run_token", "updated_at"])
    maybe_refresh_fun_fact(exam.id)

    # Ensure we have a merged PDF to render pages from.
    ensure_merged_pdf(exam)

    templates_dir = settings.BASE_DIR / "templates"
    digit_thresholds = {str(i): float(exam.digit_threshold) for i in range(10)}
    digit_labels = set(digit_thresholds.keys())
    letter_labels = set(LETTER_THRESHOLDS.keys())
    letter_thresholds = {k: float(exam.letter_threshold) for k in letter_labels}
    all_labels = digit_labels | letter_labels
    all_thresholds = {**digit_thresholds, **letter_thresholds}
    canvas_users = []
    if exam.course_id and settings.CANVAS_URL and settings.CANVAS_TOKEN:
        exam.message = "Getting Canvas roster"
        exam.save(update_fields=["message", "updated_at"])
        canvas_users = fetch_course_users(settings.CANVAS_URL, settings.CANVAS_TOKEN, str(exam.course_id))
        CanvasUser.objects.filter(exam=exam).delete()
        exam.message = "Saving Canvas roster"
        exam.save(update_fields=["message", "updated_at"])
        CanvasUser.objects.bulk_create(
            [
                CanvasUser(
                    exam=exam,
                    sis_user_id=(u.get("sis_user_id") or "").strip(),
                    sortable_name=(u.get("sortable_name") or "").strip(),
                    raw=u,
                )
                for u in canvas_users
            ]
        )

    try:
        png_dir = Path(settings.MEDIA_ROOT) / "outputs" / "pages" / f"exam_{exam.id}"
        png_dir.mkdir(parents=True, exist_ok=True)
        total_pages = get_pdf_page_count(Path(exam.merged_pdf.path))
        exam.message = "Rendering PDF pages"
        exam.render_current = 0
        exam.render_total = total_pages
        exam.process_current = 0
        exam.process_total = total_pages
        exam.save(update_fields=["message", "render_current", "render_total", "process_current", "process_total", "updated_at"])

        last_queued_page = 0

        def _render_progress(current, total):
            nonlocal last_queued_page
            exam.render_current = current
            # The renderer may emit a final partial chunk. Track what we've already queued to avoid
            # re-queuing already-rendered pages (which can inflate process_current).
            chunk_start = max(1, last_queued_page + 1)
            chunk_end = max(chunk_start, current)
            last_queued_page = max(last_queued_page, current)

            exam.message = f"Rendered pages {chunk_start}-{chunk_end} of {total}; queued chunk"
            exam.save(update_fields=["render_total", "render_current", "message", "updated_at"])
            maybe_refresh_fun_fact(exam.id)

            for page_num in range(chunk_start, chunk_end + 1):
                if page_num < 1 or page_num > total:
                    continue
                png_path = png_dir / f"page-{page_num:03d}.png"
                if png_path.exists():
                    process_page.delay(exam.id, str(exam.run_token), page_num, str(png_path))

        pngs = render_pdf_to_pngs_chunked(Path(exam.merged_pdf.path), png_dir, dpi=300, chunk_size=5, progress_cb=_render_progress)
        total = len(pngs)
        exam.message = f"All pages rendered ({total}). Processing continues."
        exam.save(update_fields=["message", "updated_at"])

    except Exception as exc:
        exam.status = "error"
        exam.message = str(exc)
        exam.save(update_fields=["status", "message", "updated_at"])
        raise


@shared_task
def process_page(exam_id: int, run_token: str, page_number: int, png_path: str) -> None:
    exam = ExamUpload.objects.get(id=exam_id)
    if str(exam.run_token) != str(run_token):
        return  # stale task from a previous run

    # Idempotency/locking:
    # - If `done` exists, the page already finished successfully.
    # - Otherwise, acquire a short-lived lock so two workers don't process the same page.
    r = None
    done_key = None
    lock_key = None
    try:
        r = redis.Redis.from_url(settings.CELERY_BROKER_URL)
        done_key = f"exam:{exam_id}:{run_token}:page:{page_number}:done"
        lock_key = f"exam:{exam_id}:{run_token}:page:{page_number}:lock"
        if r.exists(done_key):
            return
        if not r.set(lock_key, "1", nx=True, ex=60 * 30):
            return
    except Exception:
        # If Redis is unavailable, continue without idempotency/locking.
        r = None
        done_key = None
        lock_key = None

    templates_dir = settings.BASE_DIR / "templates"
    digit_thresholds = {str(i): float(exam.digit_threshold) for i in range(10)}
    digit_labels = set(digit_thresholds.keys())
    letter_labels = set(LETTER_THRESHOLDS.keys())
    letter_thresholds = {k: float(exam.letter_threshold) for k in letter_labels}
    all_labels = digit_labels | letter_labels
    all_thresholds = {**digit_thresholds, **letter_thresholds}
    canvas_users = list(exam.canvas_users.values_list("sis_user_id", "sortable_name"))

    letter_detections = detect_templates(Path(png_path), templates_dir, letter_labels, letter_thresholds)
    lines = extract_sequence_lines(letter_detections)
    answers = extract_answers(lines, max_questions=70)

    digit_detections = detect_templates(Path(png_path), templates_dir, digit_labels, digit_thresholds)
    digit_cols = extract_digit_columns(digit_detections)
    digit_code = build_digit_code(digit_cols)
    sis_user_id, sortable_name = match_user_by_digit_code_from_models(canvas_users, digit_code)

    annotated_rel_path = Path("outputs/annotated") / f"exam_{exam.id}_page_{page_number:03d}.png"
    annotated_abs_path = Path(settings.MEDIA_ROOT) / annotated_rel_path
    save_annotated_image(Path(png_path), detect_templates(Path(png_path), templates_dir, all_labels, all_thresholds), annotated_abs_path)

    try:
        with transaction.atomic():
            page_result, _ = PageResult.objects.update_or_create(
                exam=exam,
                page_number=page_number,
                defaults={
                    "digit_code": digit_code,
                    "sis_user_id": sis_user_id,
                    "sortable_name": sortable_name,
                    "auto_fixed": False,
                    "answers_json": answers,
                    "digits_json": {"columns": digit_cols},
                },
            )
            with open(annotated_abs_path, "rb") as f:
                page_result.annotated_image.save(annotated_rel_path.name, File(f), save=True)
            # Score if model answers exist.
            if exam.model_page_id:
                try:
                    model_page = PageResult.objects.get(id=exam.model_page_id, exam=exam)
                    score, total = compute_score(page_result.answers_json, model_page.answers_json, max_questions=70)
                    page_result.score = score
                    page_result.score_total = total
                    page_result.save(update_fields=["score", "score_total"])
                except PageResult.DoesNotExist:
                    pass

        # Mark done and only then increment progress (prevents double counting on retries).
        increment = True
        if r is not None and done_key is not None:
            try:
                increment = bool(r.set(done_key, "1", nx=True, ex=60 * 60 * 24))
            except Exception:
                increment = True

        if increment:
            # Cap progress at total as a final safety net against retries / double-queued tasks.
            ExamUpload.objects.filter(id=exam_id).update(
                process_current=Least(F("process_current") + 1, F("process_total")),
                message=f"Processed page {page_number}",
            )
    finally:
        if r is not None and lock_key is not None:
            try:
                r.delete(lock_key)
            except Exception:
                pass
    exam_refresh = ExamUpload.objects.get(id=exam_id)
    if exam_refresh.render_current >= exam_refresh.render_total and exam_refresh.process_current >= exam_refresh.process_total:
        exam_refresh.status = "done"
        exam_refresh.message = "Completed"
        # Normalize counters for display.
        exam_refresh.render_current = exam_refresh.render_total
        exam_refresh.process_current = exam_refresh.process_total
        exam_refresh.save(update_fields=["status", "message", "render_current", "process_current", "updated_at"])
        return
    maybe_refresh_fun_fact(exam_id)
