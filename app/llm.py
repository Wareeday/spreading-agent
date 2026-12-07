"""Extractors: (1) deterministic rules  (2) local LLM via Ollama (open-source, free).

Dono sirf *proposals* dete hain -- verification grounding.py karta hai.
"""
from __future__ import annotations

import json

import httpx

from .config import settings
from .pdf_ingest import PageData
from .schemas import Proposal
from .textutil import norm_label, parse_line, pick_period_value


# --------------------------------------------------------------------------- rules
def rules_extract(pages: list[PageData], fields: list[str], specs: dict[str, dict]) -> dict[str, Proposal]:
    syn = {f: {norm_label(s) for s in specs[f]["synonyms"]} for f in fields}
    found: dict[str, list[tuple]] = {}
    for p in pages:
        for line in p.text.splitlines():
            parsed = parse_line(line)
            if not parsed:
                continue
            label = norm_label(parsed[0])
            for f in fields:
                if label in syn[f]:
                    val = pick_period_value(parsed[1], settings.period_column)
                    found.setdefault(f, []).append((val, p.number, line.strip()))
    out: dict[str, Proposal] = {}
    for f, cands in found.items():
        val, page, quote = cands[0]
        alts = sorted({float(c[0]) for c in cands[1:] if c[0] != val})
        out[f] = Proposal(value=float(val), page=page, quote=quote, source="rules", alternatives=alts)
    return out


# --------------------------------------------------------------------------- LLM
def llm_available() -> bool:
    try:
        r = httpx.get(f"{settings.ollama_url}/api/tags", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def _select_pages(pages: list[PageData], fields: list[str], specs: dict[str, dict]) -> list[PageData]:
    """Context chhota rakhne ke liye sirf woh pages jinme field labels aate hain."""
    labels = {norm_label(s) for f in fields for s in specs[f]["synonyms"]}
    scored = []
    for p in pages:
        t = " ".join(norm_label(l) for l in p.text.splitlines())
        scored.append((sum(1 for lb in labels if lb in t), p))
    scored.sort(key=lambda x: -x[0])
    chosen, size = [], 0
    for score, p in scored:
        if score == 0 and chosen:
            break
        if size + len(p.text) > settings.llm_max_chars and chosen:
            continue
        chosen.append(p)
        size += len(p.text)
    return sorted(chosen, key=lambda p: p.number)


def _schema(fields: list[str]) -> dict:
    item = {
        "type": "object",
        "properties": {
            "value": {"anyOf": [{"type": "number"}, {"type": "null"}]},
            "page": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
            "quote": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        },
        "required": ["value", "page", "quote"],
    }
    return {"type": "object", "properties": {f: item for f in fields}, "required": list(fields)}


SYSTEM = (
    "You are a strict financial-data extraction engine. Extract ONLY values that are explicitly printed "
    "in the document text. For every requested field return: value (the number exactly as printed; "
    "negative if shown in parentheses; no currency symbols), page (the integer from the '=== PAGE n ===' "
    "marker), and quote (the verbatim line copied character-for-character from the document that contains "
    "the number). If a field is not present, return null for value, page and quote. NEVER calculate, "
    "estimate, round or infer. Use the first numeric column (most recent period)."
)


def llm_extract(
    pages: list[PageData],
    fields: list[str],
    specs: dict[str, dict],
    feedback: dict[str, str] | None = None,
    previous: dict[str, Proposal] | None = None,
) -> tuple[dict[str, Proposal], str]:
    if not fields:
        return {}, "no fields requested"
    chosen = _select_pages(pages, fields, specs)
    doc = "\n\n".join(f"=== PAGE {p.number} ===\n{p.text}" for p in chosen)
    req = "\n".join(f'- "{f}": {specs[f]["label"]} (typical labels: {", ".join(specs[f]["synonyms"][:4])})'
                    for f in fields)
    user = f"Fields to extract:\n{req}\n\nDOCUMENT:\n{doc}"
    if feedback:
        fb = "\n".join(
            f'- "{f}": {msg}' + (f' (previous answer: {previous[f].value} on page {previous[f].page})'
                                 if previous and f in previous and previous[f].value is not None else "")
            for f, msg in feedback.items() if f in fields)
        user += f"\n\nYour previous answers were REJECTED by automatic checks. Re-read the document and fix:\n{fb}"
    try:
        r = httpx.post(
            f"{settings.ollama_url}/api/chat",
            json={
                "model": settings.ollama_model, "stream": False, "format": _schema(fields),
                "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                "options": {"temperature": 0, "num_ctx": settings.llm_num_ctx},
            },
            timeout=settings.llm_timeout,
        )
        r.raise_for_status()
        raw = json.loads(r.json()["message"]["content"])
    except Exception as e:  # network / JSON error -> koi proposal nahi, pipeline phir bhi safe
        return {}, f"LLM call failed: {type(e).__name__}: {e}"
    out: dict[str, Proposal] = {}
    for f in fields:
        item = raw.get(f) or {}
        v = item.get("value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[f] = Proposal(value=float(v), page=item.get("page"), quote=item.get("quote"), source="llm")
    return out, f"LLM ({settings.ollama_model}) proposed {len(out)}/{len(fields)} fields from {len(chosen)} page(s)"
