from __future__ import annotations

from datetime import timedelta

import redis
from django.conf import settings
from django.utils import timezone

from .models import ExamUpload
from .openai_facts import fetch_did_you_know_fact

FACT_INTERVAL_SECONDS = 15


def maybe_refresh_fun_fact(exam_id: int) -> None:
    """Refresh fun fact at most once per minute per exam while processing."""
    if not settings.OPENAI_API_KEY:
        return

    try:
        r = redis.Redis.from_url(settings.CELERY_BROKER_URL)
    except Exception:
        r = None

    lock_key = f"exam:{exam_id}:fun_fact_lock"
    if r is not None:
        # Prevent multiple workers from calling OpenAI at the same time.
        if not r.set(lock_key, "1", nx=True, ex=10):
            return

    try:
        exam = ExamUpload.objects.get(id=exam_id)
        if exam.status != "processing":
            return

        now = timezone.now()
        if exam.fun_fact_updated_at and now - exam.fun_fact_updated_at < timedelta(seconds=FACT_INTERVAL_SECONDS):
            return

        history = exam.fun_fact_history or []
        history_norm = {h.strip().lower() for h in history if isinstance(h, str)}

        fact = ""
        for _ in range(3):
            candidate = fetch_did_you_know_fact(settings.OPENAI_API_KEY, settings.OPENAI_MODEL, avoid_facts=history[-10:])
            candidate_norm = candidate.strip().lower()
            if candidate and candidate_norm not in history_norm:
                fact = candidate
                break

        if not fact:
            return

        history.append(fact)
        history = history[-20:]
        exam.fun_fact = fact
        exam.fun_fact_history = history
        exam.fun_fact_updated_at = now
        exam.save(update_fields=["fun_fact", "fun_fact_history", "fun_fact_updated_at", "updated_at"])
    finally:
        if r is not None:
            try:
                r.delete(lock_key)
            except Exception:
                pass
