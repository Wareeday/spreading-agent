"""LangGraph pipeline:

  ingest -> classify -> extract -> ground -> validate --(errors, retries left, LLM on)--> extract (repair loop)
                                                   otherwise --> finalize
"""
from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from .config import settings
from .grounding import ground_field
from .llm import llm_available, llm_extract, rules_extract
from .pdf_ingest import PageData, detect_unit_scale, load_pdf
from .schemas import (DOC_TYPES, CitedValue, ExtractionResult, Proposal, RuleResult, TableOut,
                      field_specs)
from .textutil import norm_label
from .validators import RULES, derived_metrics, evaluate


class AgentState(TypedDict, total=False):
    file_path: str
    document_id: str
    filename: str
    doc_type: str
    started: float
    pages: list[PageData]
    classification_confidence: float
    llm_on: bool
    attempt: int
    retry_fields: list[str]
    feedback: dict[str, str]
    proposals: dict[str, Proposal]
    fields: dict[str, CitedValue]
    rules: list[RuleResult]
    audit: Annotated[list[str], operator.add]
    result: ExtractionResult


def ingest(state: AgentState) -> dict:
    pages = load_pdf(state["file_path"])
    mode = settings.extractor_mode
    llm_on = mode == "llm" or (mode == "auto" and llm_available())
    ocr_pages = [p.number for p in pages if p.ocr]
    msg = f"[ingest] {len(pages)} page(s) parsed; mode={mode}; llm_on={llm_on}"
    if ocr_pages:
        msg += f"; OCR used on pages {ocr_pages}"
    return {"pages": pages, "llm_on": llm_on, "attempt": 0, "proposals": {}, "audit": [msg],
            "started": time.time()}


def classify(state: AgentState) -> dict:
    cfg = DOC_TYPES[state["doc_type"]]
    blob = " ".join(norm_label(p.text) for p in state["pages"])
    hits = [a for a in cfg.anchors if a in blob]
    conf = round(len(hits) / len(cfg.anchors), 2)
    return {"classification_confidence": conf,
            "audit": [f"[classify] {state['doc_type']} anchors matched {len(hits)}/{len(cfg.anchors)}"]}


def extract(state: AgentState) -> dict:
    cfg = DOC_TYPES[state["doc_type"]]
    specs = field_specs(cfg.model)
    pages = state["pages"]
    attempt = state.get("attempt", 0)
    proposals = dict(state.get("proposals", {}))
    audit: list[str] = []

    if attempt == 0:
        targets = list(specs)
        if settings.extractor_mode in ("rules", "auto"):
            got = rules_extract(pages, targets, specs)
            proposals.update(got)
            audit.append(f"[extract#0] rules proposed {len(got)}/{len(targets)} fields")
        missing = [f for f in targets if f not in proposals]
        if missing and state["llm_on"]:
            got, note = llm_extract(pages, missing, specs)
            proposals.update(got)
            audit.append(f"[extract#0] {note}")
    else:
        targets = state["retry_fields"]
        got, note = llm_extract(pages, targets, specs, state.get("feedback"), proposals)
        changed = 0
        for f, p in got.items():
            old = proposals.get(f)
            if old is not None:
                if old.value != p.value:
                    p.flags.append("repaired_by_llm")
                    changed += 1
                p.flags = sorted(set(old.flags) | set(p.flags))  # purane flags na kho jayein
            proposals[f] = p
        audit.append(f"[repair#{attempt}] re-asked {targets}; {note}; {changed} value(s) changed")
    return {"proposals": proposals, "audit": audit}


def ground(state: AgentState) -> dict:
    cfg = DOC_TYPES[state["doc_type"]]
    specs = field_specs(cfg.model)
    pages = {p.number: p for p in state["pages"]}
    fields = {n: ground_field(state["proposals"].get(n), pages, specs[n]["synonyms"]) for n in specs}
    c = lambda s: sum(1 for v in fields.values() if v.status == s)  # noqa: E731
    return {"fields": fields,
            "audit": [f"[ground] verified={c('verified')} ungrounded={c('ungrounded')} missing={c('missing')}"]}


def validate(state: AgentState) -> dict:
    fields = state["fields"]
    verified = {n: cv.value for n, cv in fields.items() if cv.status == "verified" and cv.value is not None}
    rules = evaluate(RULES[state["doc_type"]], verified)

    feedback: dict[str, str] = {}
    for n, cv in fields.items():
        if cv.status == "ungrounded":
            feedback[n] = ("answer could not be found in the document (" + ", ".join(cv.flags) +
                           "). Copy the exact line or return null.")
    for r in rules:
        if r.status == "fail" and r.severity == "error":
            for f in r.fields:
                feedback[f] = feedback.get(f, "") + f" Rule failed: {r.description} -> {r.detail}."
    failed = [r.rule_id for r in rules if r.status == "fail"]
    attempt = state.get("attempt", 0) + 1
    return {"rules": rules, "feedback": feedback, "retry_fields": sorted(feedback), "attempt": attempt,
            "audit": [f"[validate] {sum(r.status == 'pass' for r in rules)} passed, failed={failed or 'none'}"]}


def route(state: AgentState) -> str:
    if state["retry_fields"] and state["llm_on"] and state["attempt"] <= settings.max_retries:
        return "extract"
    return "finalize"


def finalize(state: AgentState) -> dict:
    cfg = DOC_TYPES[state["doc_type"]]
    specs = field_specs(cfg.model)
    fields = {n: cv.model_copy(deep=True) for n, cv in state["fields"].items()}
    rules = state["rules"]
    for r in rules:
        if r.status == "fail":
            for f in r.fields:
                fields[f].flags.append(f"failed:{r.rule_id}")

    reasons: list[str] = []
    ungrounded = [n for n, cv in fields.items() if cv.status == "ungrounded"]
    if ungrounded:
        reasons.append("Values rejected (not found in document): " + ", ".join(ungrounded))
    for r in rules:
        if r.status == "fail" and r.severity == "error":
            reasons.append(f"Math check failed: {r.description} ({r.detail})")
    core_missing = [n for n in cfg.core_fields if fields[n].status == "missing"]
    if core_missing:
        reasons.append("Core fields not found: " + ", ".join(core_missing))
    if not any(cv.status == "verified" for cv in fields.values()):
        reasons.append("No field could be verified")
    if state["classification_confidence"] < 0.3:
        reasons.append("Document does not look like a financial statement")
    amb = [n for n, cv in fields.items() if "multiple_values_in_document" in cv.flags]
    if amb:
        reasons.append("Same label appears with different values: " + ", ".join(amb))

    verified = {n: cv.value for n, cv in fields.items() if cv.status == "verified" and cv.value is not None}
    data = cfg.model(**fields).model_dump()
    tables = [TableOut(page=p.number, rows=t[:40]) for p in state["pages"] for t in p.tables][:30]
    result = ExtractionResult(
        document_id=state["document_id"], filename=state["filename"], doc_type=state["doc_type"],
        page_count=len(state["pages"]), classification_confidence=state["classification_confidence"],
        unit_scale=detect_unit_scale(state["pages"]), data=data,
        field_meta={n: {"label": s["label"], "group": s["group"]} for n, s in specs.items()},
        rules=rules, derived_metrics=derived_metrics(verified),
        needs_review=bool(reasons), review_reasons=reasons,
        extractor={"mode": settings.extractor_mode, "llm_used": state["llm_on"],
                   "model": settings.ollama_model if state["llm_on"] else None,
                   "repair_rounds": max(0, state["attempt"] - 1) if state["llm_on"] else 0},
        tables=tables, audit_log=state["audit"],
        elapsed_ms=int((time.time() - state["started"]) * 1000),
    )
    return {"result": result}


def build_graph():
    g = StateGraph(AgentState)
    for name, fn in [("ingest", ingest), ("classify", classify), ("extract", extract),
                     ("ground", ground), ("validate", validate), ("finalize", finalize)]:
        g.add_node(name, fn)
    g.add_edge(START, "ingest")
    g.add_edge("ingest", "classify")
    g.add_edge("classify", "extract")
    g.add_edge("extract", "ground")
    g.add_edge("ground", "validate")
    g.add_conditional_edges("validate", route, {"extract": "extract", "finalize": "finalize"})
    g.add_edge("finalize", END)
    return g.compile()


_GRAPH = None


def run_pipeline(file_path: str, document_id: str, filename: str,
                 doc_type: str = "financial_statement") -> ExtractionResult:
    global _GRAPH
    if doc_type not in DOC_TYPES:
        raise ValueError(f"unknown doc_type '{doc_type}'. Available: {list(DOC_TYPES)}")
    _GRAPH = _GRAPH or build_graph()
    out = _GRAPH.invoke({"file_path": file_path, "document_id": document_id,
                         "filename": filename, "doc_type": doc_type})
    return out["result"]
