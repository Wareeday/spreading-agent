"""Symbolic grounding: har proposal ko document ke against verify karo.

Rule: value tabhi 'verified' hai jab
  1. page exist kare,
  2. quote us page ke text me literally maujood ho,
  3. value quote ke andar chhapi hui kisi number se exactly match kare.
Warna value reject (ungrounded) -- chahe LLM kitna hi confident ho.
"""
from __future__ import annotations

from decimal import Decimal

from .pdf_ingest import PageData
from .schemas import CitedValue, Proposal
from .textutil import norm_label, norm_ws, numbers_in, parse_line


def ground_field(prop: Proposal | None, pages: dict[int, PageData], synonyms: list[str]) -> CitedValue:
    if prop is None or prop.value is None:
        return CitedValue(status="missing")

    base = dict(source=prop.source, flags=list(prop.flags))
    cite = dict(page=prop.page, evidence=prop.quote)

    def reject(reason: str) -> CitedValue:
        return CitedValue(value=None, status="ungrounded", flags=base["flags"] + [reason],
                          source=prop.source, page=prop.page, evidence=prop.quote)

    page = pages.get(prop.page) if prop.page is not None else None
    if page is None:
        return reject("page_not_found")
    if not prop.quote or norm_ws(prop.quote) not in norm_ws(page.text):
        return reject("quote_not_on_page")
    if Decimal(str(prop.value)) not in numbers_in(prop.quote):
        return reject("value_not_in_quote")

    flags = base["flags"]
    parsed = parse_line(prop.quote)
    if parsed and norm_label(parsed[0]) not in {norm_label(s) for s in synonyms}:
        flags.append("label_not_recognised")
    if prop.alternatives:
        flags.append("multiple_values_in_document")
    if page.ocr:
        flags.append("ocr_source")
    return CitedValue(value=prop.value, status="verified", source=prop.source, flags=flags, **cite)
