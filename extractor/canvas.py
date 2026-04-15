import requests
import re


def _parse_next_link(link_header: str) -> str | None:
    if not link_header:
        return None
    parts = [p.strip() for p in link_header.split(",")]
    for part in parts:
        if 'rel="next"' in part:
            url = part.split(";")[0].strip().strip("<>")
            return url
    return None


def fetch_course_users(canvas_url: str, token: str, course_sis_id: str) -> list[dict]:
    if not canvas_url or not token or not course_sis_id:
        return []
    url = f"{canvas_url}/api/v1/courses/sis_course_id:{course_sis_id}/users"
    params = {
        "per_page": 100,
        "include[]": ["sis_user_id", "sortable_name"],
    }
    headers = {"Authorization": f"Bearer {token}"}

    users = []
    while url:
        resp = requests.get(url, headers=headers, params=params, timeout=30)
        resp.raise_for_status()
        users.extend(resp.json())
        url = _parse_next_link(resp.headers.get("Link", ""))
        params = None
    return users


def match_user_by_digit_code(users: list[dict], digit_code: str) -> tuple[str, str]:
    if not digit_code or "X" in digit_code:
        return "", ""
    exact = None
    contains = None
    for u in users:
        sis = (u.get("sis_user_id") or "").strip()
        name = (u.get("sortable_name") or "").strip()
        if not sis:
            continue
        if sis == digit_code:
            exact = (sis, name)
            break
        if digit_code in sis and contains is None:
            contains = (sis, name)
    if exact:
        return exact
    if contains:
        return contains
    return "", ""


def match_user_by_digit_code_from_models(users: list[tuple[str, str]], digit_code: str) -> tuple[str, str]:
    if not digit_code or "X" in digit_code:
        return "", ""
    exact = None
    contains = None
    for sis, name in users:
        sis = (sis or "").strip()
        name = (name or "").strip()
        if not sis:
            continue
        if sis == digit_code:
            exact = (sis, name)
            break
        if digit_code in sis and contains is None:
            contains = (sis, name)
    if exact:
        return exact
    if contains:
        return contains
    return "", ""


_CODE_RE = re.compile(r"(?<!\d)(2\d{8})(?!\d)")


def extract_digit_codes_from_sis_user_id(sis_user_id: str) -> set[str]:
    """
    Extract plausible 9-digit student codes from a Canvas SIS user id.
    We constrain to codes starting with '2' per local convention.
    """
    sis = (sis_user_id or "").strip()
    if not sis:
        return set()
    return set(_CODE_RE.findall(sis))
