from __future__ import annotations

from typing import Any


def _normalize_answers(raw: Any) -> dict[int, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[int, str] = {}
    for k, v in raw.items():
        try:
            ik = int(k)
        except Exception:
            continue
        if isinstance(v, str):
            out[ik] = v.strip().upper()
        else:
            out[ik] = str(v).strip().upper()
    return out


def compute_score(student_answers_raw: Any, model_answers_raw: Any, max_questions: int = 70) -> tuple[int, int]:
    """Returns (score, score_total).

    Scoring rule:
    - Only questions where model answer is A-E are counted.
    - Student must match exactly to be correct.
    """
    student = _normalize_answers(student_answers_raw)
    model = _normalize_answers(model_answers_raw)

    total = 0
    score = 0
    for q in range(1, max_questions + 1):
        m = model.get(q, "")
        if m not in {"A", "B", "C", "D", "E"}:
            continue
        total += 1
        if student.get(q, "") == m:
            score += 1
    return score, total
