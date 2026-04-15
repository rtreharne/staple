import io
import json
import re
import shutil
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.files.base import File
from django.http import FileResponse
from django.http import HttpResponse
from django.http import JsonResponse, Http404
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from django.utils import timezone

from .forms import UploadForm
from .models import ChunkedUpload, ExamUpload, PageResult
from .tasks import process_exam_upload
from .canvas import match_user_by_digit_code_from_models, extract_digit_codes_from_sis_user_id
from .scoring import compute_score


CHUNK_DIR = Path(settings.MEDIA_ROOT) / "uploads" / "chunks"

def _get_exam_or_404(request, exam_id: int) -> ExamUpload:
    exam = get_object_or_404(ExamUpload, id=exam_id)
    if exam.owner_id != request.user.id:
        raise Http404
    return exam

@login_required
def home_view(request):
    exams = (
        ExamUpload.objects.filter(owner=request.user)
        .order_by("-created_at")
        .only("id", "exam_name", "status", "message", "created_at", "render_current", "render_total", "process_current", "process_total")
    )
    return render(request, "extractor/home.html", {"exams": exams})


@login_required
def delete_exam(request, exam_id: int):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    exam = _get_exam_or_404(request, exam_id)

    # Best-effort cleanup of stored files.
    try:
        if exam.zip_file:
            exam.zip_file.delete(save=False)
    except Exception:
        pass
    try:
        if exam.merged_pdf:
            exam.merged_pdf.delete(save=False)
    except Exception:
        pass
    try:
        for p in exam.pages.all().only("annotated_image"):
            try:
                if p.annotated_image:
                    p.annotated_image.delete(save=False)
            except Exception:
                pass
    except Exception:
        pass

    exam.delete()
    return redirect(reverse("home"))

@login_required
def upload_view(request):
    if request.method == "POST":
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            exam = ExamUpload.objects.create(
                owner=request.user,
                exam_name=form.cleaned_data["exam_name"],
                course_id=form.cleaned_data.get("course_id") or "",
                letter_threshold=form.cleaned_data.get("letter_threshold") or 0.8,
                digit_threshold=form.cleaned_data.get("digit_threshold") or 0.8,
                zip_file=form.cleaned_data["zip_file"],
                status="queued",
                message="Uploaded; queued for processing",
            )

            process_exam_upload.delay(exam.id)
            return redirect(reverse("results", args=[exam.id]))
    else:
        form = UploadForm()

    return render(request, "extractor/upload.html", {"form": form})


@login_required
def upload_init(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    # Required fields
    original_name = (request.POST.get("original_name") or "").strip()
    try:
        size_bytes = int(request.POST.get("size_bytes") or "0")
        chunk_size_bytes = int(request.POST.get("chunk_size_bytes") or "0")
    except ValueError:
        return JsonResponse({"error": "Invalid size/chunk size"}, status=400)
    if not original_name or size_bytes <= 0 or chunk_size_bytes <= 0:
        return JsonResponse({"error": "Missing upload metadata"}, status=400)

    total_chunks = (size_bytes + chunk_size_bytes - 1) // chunk_size_bytes
    if total_chunks <= 0 or total_chunks > 10_000:
        return JsonResponse({"error": "Invalid total_chunks"}, status=400)

    exam_name = (request.POST.get("exam_name") or "").strip() or "Exam"
    course_id = (request.POST.get("course_id") or "").strip()
    try:
        letter_threshold = float(request.POST.get("letter_threshold") or 0.8)
        digit_threshold = float(request.POST.get("digit_threshold") or 0.8)
    except ValueError:
        return JsonResponse({"error": "Invalid thresholds"}, status=400)

    cu = ChunkedUpload.objects.create(
        owner=request.user,
        original_name=original_name,
        size_bytes=size_bytes,
        chunk_size_bytes=chunk_size_bytes,
        total_chunks=total_chunks,
        exam_name=exam_name,
        course_id=course_id,
        letter_threshold=letter_threshold,
        digit_threshold=digit_threshold,
        status="uploading",
        message="Initialized",
    )

    # Create chunk dir
    (CHUNK_DIR / str(cu.upload_id)).mkdir(parents=True, exist_ok=True)
    return JsonResponse({"ok": True, "upload_id": str(cu.upload_id), "total_chunks": total_chunks})


@login_required
def upload_chunk(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    upload_id = (request.POST.get("upload_id") or "").strip()
    try:
        chunk_index = int(request.POST.get("chunk_index") or "-1")
    except ValueError:
        return JsonResponse({"error": "Invalid chunk_index"}, status=400)
    f = request.FILES.get("chunk")
    if not upload_id or chunk_index < 0 or f is None:
        return JsonResponse({"error": "Missing chunk params"}, status=400)

    cu = get_object_or_404(ChunkedUpload, upload_id=upload_id, owner=request.user)
    if cu.status not in {"uploading"}:
        return JsonResponse({"error": f"Upload is {cu.status}"}, status=400)
    if chunk_index >= cu.total_chunks:
        return JsonResponse({"error": "chunk_index out of range"}, status=400)

    out_dir = CHUNK_DIR / str(cu.upload_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"chunk_{chunk_index:06d}.part"
    if not out_path.exists():
        with out_path.open("wb") as out:
            for chunk in f.chunks():
                out.write(chunk)

    # Recalculate received chunks by counting files (idempotent).
    received = len(list(out_dir.glob("chunk_*.part")))
    if received != cu.received_chunks:
        cu.received_chunks = received
        cu.message = f"Received {received}/{cu.total_chunks}"
        cu.save(update_fields=["received_chunks", "message", "updated_at"])
    return JsonResponse({"ok": True, "received_chunks": received, "total_chunks": cu.total_chunks})


@login_required
def upload_complete(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    upload_id = (request.POST.get("upload_id") or "").strip()
    if not upload_id:
        return JsonResponse({"error": "upload_id required"}, status=400)

    cu = get_object_or_404(ChunkedUpload, upload_id=upload_id, owner=request.user)
    out_dir = CHUNK_DIR / str(cu.upload_id)
    if not out_dir.exists():
        return JsonResponse({"error": "Upload chunks missing"}, status=400)

    # Ensure all chunks exist.
    missing = []
    for i in range(cu.total_chunks):
        if not (out_dir / f"chunk_{i:06d}.part").exists():
            missing.append(i)
            if len(missing) > 10:
                break
    if missing:
        return JsonResponse({"error": f"Missing chunks: {missing[:10]}..."}, status=400)

    cu.status = "assembling"
    cu.message = "Assembling ZIP"
    cu.save(update_fields=["status", "message", "updated_at"])

    assembled_path = out_dir / "assembled.zip"
    with assembled_path.open("wb") as out:
        for i in range(cu.total_chunks):
            part = out_dir / f"chunk_{i:06d}.part"
            with part.open("rb") as inp:
                shutil.copyfileobj(inp, out, length=1024 * 1024)

    # Create exam with the assembled ZIP and queue background processing.
    exam = ExamUpload.objects.create(
        owner=request.user,
        exam_name=cu.exam_name,
        course_id=cu.course_id or "",
        letter_threshold=cu.letter_threshold,
        digit_threshold=cu.digit_threshold,
        status="queued",
        message="Uploaded (chunked); queued for processing",
    )
    with assembled_path.open("rb") as f:
        exam.zip_file.save(cu.original_name, File(f), save=True)

    cu.status = "done"
    cu.message = "Upload complete"
    cu.exam = exam
    cu.save(update_fields=["status", "message", "exam", "updated_at"])

    # Cleanup chunk parts to save disk space; keep assembled zip until saved.
    try:
        for p in out_dir.glob("chunk_*.part"):
            p.unlink(missing_ok=True)
        assembled_path.unlink(missing_ok=True)
        out_dir.rmdir()
    except Exception:
        pass

    process_exam_upload.delay(exam.id)
    return JsonResponse({"ok": True, "redirect": reverse("results", args=[exam.id])})


@login_required
def progress_view(request, exam_id: int):
    exam = _get_exam_or_404(request, exam_id)

    return render(request, "extractor/progress.html", {"exam": exam})


@login_required
def progress_api(request, exam_id: int):
    exam = _get_exam_or_404(request, exam_id)

    data = {
        "id": exam.id,
        "status": exam.status,
        "message": exam.message,
        "render_current": exam.render_current,
        "render_total": exam.render_total,
        "process_current": exam.process_current,
        "process_total": exam.process_total,
        "started_at": exam.started_at.isoformat() if exam.started_at else None,
        "fun_fact": exam.fun_fact,
    }
    return JsonResponse(data)


@login_required
def results_view(request, exam_id: int):
    exam = _get_exam_or_404(request, exam_id)

    pages = PageResult.objects.filter(exam=exam).order_by("page_number")
    return render(request, "extractor/results.html", {"exam": exam, "pages": pages})


@login_required
def export_csv(request, exam_id: int):
    exam = _get_exam_or_404(request, exam_id)

    pages = PageResult.objects.filter(exam=exam).order_by("page_number")
    rows = []
    for p in pages:
        score_percent = ""
        if p.score_total:
            score_percent = str(int(round((p.score / p.score_total) * 100)))
        rows.append({
            "page": p.page_number,
            "digit_code": p.digit_code,
            "sortable_name": p.sortable_name,
            "score": p.score,
            "score_total": p.score_total,
            "score_percent": score_percent,
            "answers_json": json.dumps(p.answers_json, sort_keys=True),
        })

    header = ["page", "digit_code", "sortable_name", "score", "score_total", "score_percent", "answers_json"]
    out = io.StringIO()
    out.write(",".join(header) + "\n")
    for r in rows:
        # simple CSV escaping
        vals = []
        for k in header:
            v = str(r.get(k, ""))
            if any(c in v for c in [",", "\"", "\n", "\r"]):
                v = "\"" + v.replace("\"", "\"\"") + "\""
            vals.append(v)
        out.write(",".join(vals) + "\n")

    resp = HttpResponse(out.getvalue(), content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename=\"exam_{exam.id}_export.csv\"'
    return resp

@login_required
def results_api(request, exam_id: int):
    exam = _get_exam_or_404(request, exam_id)

    pages = PageResult.objects.filter(exam=exam).order_by("page_number")
    data = {
        "exam": {
            "id": exam.id,
            "status": exam.status,
            "message": exam.message,
            "render_current": exam.render_current,
            "render_total": exam.render_total,
            "process_current": exam.process_current,
            "process_total": exam.process_total,
            "started_at": exam.started_at.isoformat() if exam.started_at else None,
            "fun_fact": exam.fun_fact,
            "model_page_id": exam.model_page_id,
        },
        "pages": [
            {
                "id": p.id,
                "page_number": p.page_number,
                "digit_code": p.digit_code,
                "sortable_name": p.sortable_name,
                "annotated_url": reverse("annotated_image", args=[exam.id, p.id]) if p.annotated_image else "",
                "answers_json": p.answers_json,
                "score": p.score,
                "score_total": p.score_total,
                "score_percent": (int(round((p.score / p.score_total) * 100)) if p.score_total else None),
                "auto_fixed": p.auto_fixed,
            }
            for p in pages
        ],
    }
    return JsonResponse(data)


@login_required
def reupload_exam(request, exam_id: int):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    exam = _get_exam_or_404(request, exam_id)

    if "zip_file" not in request.FILES:
        return JsonResponse({"error": "zip_file required"}, status=400)

    # reset previous results
    exam.pages.all().delete()
    exam.status = "queued"
    exam.message = "Re-uploaded, queued for processing"
    exam.render_current = 0
    exam.render_total = 0
    exam.process_current = 0
    exam.process_total = 0
    exam.started_at = None
    exam.fun_fact = ""
    exam.fun_fact_updated_at = None
    exam.fun_fact_history = []
    exam.model_page = None
    # Invalidate any in-flight tasks from the previous run immediately.
    try:
        import uuid
        exam.run_token = uuid.uuid4()
    except Exception:
        pass

    exam.zip_file = request.FILES["zip_file"]
    exam.merged_pdf = None
    exam.save()

    # Reuse same processing flow by calling upload_view logic
    # Extract + merge directly here
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmpdir_path = Path(tmpdir)
            zip_path = Path(exam.zip_file.path)
            with zipfile.ZipFile(zip_path, "r") as zf:
                members = [m for m in zf.namelist() if not m.endswith("/")]
                if not members:
                    raise ValueError("ZIP is empty")
                for m in members:
                    if not m.lower().endswith(".pdf"):
                        raise ValueError("ZIP must contain only .pdf files")
                zf.extractall(tmpdir_path)

            pdf_paths = sorted([p for p in tmpdir_path.rglob("*.pdf")])
            if not pdf_paths:
                raise ValueError("No PDFs found after extraction")

            merged_path = tmpdir_path / "merged.pdf"
            if len(pdf_paths) == 1:
                merged_path.write_bytes(pdf_paths[0].read_bytes())
            else:
                _merge_pdfs(pdf_paths, merged_path)

            with open(merged_path, "rb") as f:
                exam.merged_pdf.save(f"exam_{exam.id}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.pdf", f)

        exam.status = "queued"
        exam.message = "Queued for processing"
        exam.save(update_fields=["status", "message", "merged_pdf", "updated_at"])
    except Exception as exc:
        exam.status = "error"
        exam.message = str(exc)
        exam.save(update_fields=["status", "message", "updated_at"])
        return JsonResponse({"error": str(exc)}, status=400)

    process_exam_upload.delay(exam.id)
    return JsonResponse({"ok": True, "redirect": reverse("progress", args=[exam.id])})

@login_required
def update_digit_code(request, exam_id: int, page_id: int):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        exam = _get_exam_or_404(request, exam_id)
        page = PageResult.objects.get(id=page_id, exam=exam)
    except (ExamUpload.DoesNotExist, PageResult.DoesNotExist):
        raise Http404

    digit_code = (request.POST.get("digit_code") or "").strip()
    answers_json_raw = (request.POST.get("answers_json") or "").strip()
    answers_text_raw = (request.POST.get("answers_text") or "").strip()
    set_model = (request.POST.get("set_model") or "").strip() in {"1", "true", "True", "yes"}

    if not digit_code and not answers_json_raw and not answers_text_raw and not set_model:
        return JsonResponse({"error": "No updates provided"}, status=400)

    users = list(exam.canvas_users.values_list("sis_user_id", "sortable_name"))
    sis_user_id, sortable_name = ("", "")
    if digit_code:
        sis_user_id, sortable_name = match_user_by_digit_code_from_models(users, digit_code)

    updates = {}
    answers_updated = False
    if digit_code:
        updates["digit_code"] = digit_code
        updates["sis_user_id"] = sis_user_id
        updates["sortable_name"] = sortable_name
        updates["auto_fixed"] = False

    # Optional answer updates.
    if answers_json_raw:
        try:
            parsed = json.loads(answers_json_raw)
            if not isinstance(parsed, dict):
                raise ValueError("answers_json must be an object/dict")
            normalized = {}
            for k, v in parsed.items():
                sk = str(k)
                sv = (v or "").strip().upper() if isinstance(v, str) else str(v).strip().upper()
                if sv and sv not in {"A", "B", "C", "D", "E", "-"}:
                    raise ValueError(f"invalid answer value for {sk!r}: {sv!r}")
                if sv:
                    normalized[sk] = sv
            updates["answers_json"] = normalized
            answers_updated = True
            updates["auto_fixed"] = False
        except Exception as exc:
            return JsonResponse({"error": f"Invalid answers_json: {exc}"}, status=400)
    elif answers_text_raw:
        # Expected format: lines like "1: B" or "1,B"
        parsed: dict[str, str] = {}
        for line in answers_text_raw.splitlines():
            line = line.strip()
            if not line:
                continue
            m = re.match(r"^(\\d{1,3})\\s*[: ,\\t]+\\s*([A-E\\-])\\s*$", line, flags=re.IGNORECASE)
            if not m:
                return JsonResponse({"error": f"Invalid answers_text line: {line!r}"}, status=400)
            qnum = m.group(1)
            ans = m.group(2).upper()
            parsed[qnum] = ans
        updates["answers_json"] = parsed
        answers_updated = True
        updates["auto_fixed"] = False

    for k, v in updates.items():
        setattr(page, k, v)
    page.save(update_fields=list(updates.keys()))

    model_changed = False
    if set_model:
        exam.model_page = page
        exam.save(update_fields=["model_page"])
        model_changed = True

    # Recompute scores.
    if exam.model_page_id:
        try:
            model_page = PageResult.objects.get(id=exam.model_page_id, exam=exam)
        except PageResult.DoesNotExist:
            model_page = None
        if model_page is not None:
            if model_changed or answers_updated:
                # Model changed OR any answers updated: recompute all scores immediately.
                for p in PageResult.objects.filter(exam=exam).only("id", "answers_json"):
                    s, t = compute_score(p.answers_json, model_page.answers_json, max_questions=70)
                    PageResult.objects.filter(id=p.id).update(score=s, score_total=t)
                # Ensure response reflects updated model page score too.
                page.refresh_from_db(fields=["score", "score_total"])
            else:
                s, t = compute_score(page.answers_json, model_page.answers_json, max_questions=70)
                page.score = s
                page.score_total = t
                page.save(update_fields=["score", "score_total"])

    return JsonResponse({
        "ok": True,
        "digit_code": page.digit_code,
        "sis_user_id": page.sis_user_id,
        "sortable_name": page.sortable_name,
        "answers_json": page.answers_json,
        "score": page.score,
        "score_total": page.score_total,
        "is_model": exam.model_page_id == page.id,
    })


@login_required
def annotated_image(request, exam_id: int, page_id: int):
    exam = _get_exam_or_404(request, exam_id)
    page = get_object_or_404(PageResult, id=page_id, exam=exam)
    if not page.annotated_image:
        raise Http404
    # Stream file from storage; avoids exposing MEDIA_URL publicly.
    return FileResponse(page.annotated_image.open("rb"), content_type="image/png")


@login_required
def fix_digit_codes(request, exam_id: int):
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    exam = _get_exam_or_404(request, exam_id)

    # Build mapping from candidate 9-digit codes -> (sis_user_id, sortable_name).
    # If duplicates exist, mark as ambiguous and skip fixing with that code.
    code_to_user: dict[str, tuple[str, str]] = {}
    ambiguous: set[str] = set()
    for u in exam.canvas_users.all().only("sis_user_id", "sortable_name"):
        for code in extract_digit_codes_from_sis_user_id(u.sis_user_id):
            if code in ambiguous:
                continue
            existing = code_to_user.get(code)
            if existing and existing != (u.sis_user_id, u.sortable_name):
                ambiguous.add(code)
                code_to_user.pop(code, None)
                continue
            code_to_user[code] = (u.sis_user_id, u.sortable_name)

    def _hamming(a: str, b: str) -> int:
        return sum(1 for x, y in zip(a, b) if x != y)

    def try_fix(code: str) -> str | None:
        c = (code or "").strip()
        if len(c) != 9:
            return None
        # If first digit missing, it's always a 2.
        if c[0] == "X":
            c = "2" + c[1:]
        xcount = c.count("X")
        # Up to 2 unknown digits can still be uniquely identified from the roster.
        if xcount in {1, 2}:
            matches = []
            for roster_code in code_to_user.keys():
                ok = True
                for i, ch in enumerate(c):
                    if ch == "X":
                        continue
                    if roster_code[i] != ch:
                        ok = False
                        break
                if ok:
                    matches.append(roster_code)
                    if len(matches) > 1:
                        break
            return matches[0] if len(matches) == 1 else None

        if xcount == 0:
            if c in code_to_user:
                return c
            matches = []
            for roster_code in code_to_user.keys():
                if _hamming(c, roster_code) == 1:
                    matches.append(roster_code)
                    if len(matches) > 1:
                        break
            return matches[0] if len(matches) == 1 else None

        return None

    # Avoid assigning the same code twice.
    assigned = set()
    for dc in (
        PageResult.objects.filter(exam=exam)
        .exclude(sortable_name="")
        .values_list("digit_code", flat=True)
    ):
        dc = (dc or "").strip()
        if len(dc) == 9 and "X" not in dc:
            assigned.add(dc)

    fixed = 0
    newly_identified = 0

    for p in PageResult.objects.filter(exam=exam).only("id", "digit_code", "sis_user_id", "sortable_name", "auto_fixed"):
        before_name = p.sortable_name or ""
        candidate = try_fix(p.digit_code)
        if not candidate:
            continue
        if candidate in assigned and candidate != (p.digit_code or "").strip():
            continue
        sis, name = code_to_user.get(candidate, ("", ""))
        if not name:
            continue
        updates = {}
        if (p.digit_code or "").strip() != candidate:
            updates["digit_code"] = candidate
        if (p.sis_user_id or "").strip() != (sis or "").strip():
            updates["sis_user_id"] = sis
        if (p.sortable_name or "").strip() != (name or "").strip():
            updates["sortable_name"] = name
        if updates:
            updates["auto_fixed"] = True
        if not updates:
            continue
        PageResult.objects.filter(id=p.id).update(**updates)
        fixed += 1
        assigned.add(candidate)
        if not before_name and name:
            newly_identified += 1

    return JsonResponse({"ok": True, "fixed": fixed, "newly_identified": newly_identified})
