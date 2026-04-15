import requests


def fetch_did_you_know_fact(api_key: str, model: str, avoid_facts: list[str] | None = None) -> str:
    if not api_key:
        return ""

    avoid_text = ""
    if avoid_facts:
        avoid_facts = [f.strip() for f in avoid_facts if f and f.strip()]
        if avoid_facts:
            # Keep this short to avoid inflating tokens.
            avoid_text = " Do not repeat any of these recent facts: " + " | ".join(avoid_facts[:10])

    prompt = (
        "Write exactly one sentence of unusual but true general-knowledge. "
        "Start the sentence with 'Did you know' and keep it under 25 words. "
        "Avoid politics, medical advice, and sensationalism."
        + avoid_text
    )

    try:
        resp = requests.post(
            "https://api.openai.com/v1/responses",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "input": prompt,
                "max_output_tokens": 60,
                "temperature": 0.9,
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["output"][0]["content"][0]["text"].strip()
        if not text.lower().startswith("did you know"):
            text = "Did you know " + text.lstrip(". ").strip()
        return text
    except Exception:
        return ""
