import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

import pytest
from fastapi.testclient import TestClient

from app import graph
from app.config import settings
from app.main import app
from app.schemas import Proposal
from app.textutil import parse_line, parse_number
from tests.make_sample_pdf import build


@pytest.fixture(autouse=True)
def rules_mode(monkeypatch):
    monkeypatch.setattr(settings, "extractor_mode", "rules")


@pytest.fixture
def good_pdf(tmp_path):
    p = tmp_path / "good.pdf"
    build(str(p))
    return str(p)


@pytest.fixture
def bad_pdf(tmp_path):
    p = tmp_path / "bad.pdf"
    build(str(p), total_assets_typo=True)
    return str(p)


def test_number_parsing():
    from decimal import Decimal as D
    assert parse_number("(1,234)") == D(-1234)
    assert parse_number("$5,000.50") == D("5000.50")
    assert parse_number("—") == D(0)
    assert parse_number("abc") is None
    assert parse_line("Revenue 3 1,000 900")[1] == [D(3), D(1000), D(900)]


def test_clean_document_all_verified_with_page_citations(good_pdf):
    r = graph.run_pipeline(good_pdf, "a" * 32, "good.pdf")
    assert all(cv.status == "verified" for cv in r.data.values())
    assert r.data["revenue"].page == 2 and r.data["revenue"].value == 1_250_000
    assert r.data["total_assets"].page == 3
    assert "Total assets" in r.data["total_assets"].evidence
    assert r.data["total_liabilities_and_equity"].value == 1_500_000  # 'total liabilities' se confuse nahi hua
    assert all(x.status == "pass" for x in r.rules), [x for x in r.rules if x.status != "pass"]
    assert r.derived_metrics["gross_margin"] == 0.4
    assert r.needs_review is False


def test_silent_math_error_is_caught(bad_pdf):
    r = graph.run_pipeline(bad_pdf, "b" * 32, "bad.pdf")
    by_id = {x.rule_id: x for x in r.rules}
    assert by_id["BS_EQUATION"].status == "fail" and by_id["BS_EQUATION"].difference == 20_000
    assert by_id["LE_SUM"].status == "pass"  # triangulation: ghalti total_assets me hai
    assert "failed:BS_EQUATION" in r.data["total_assets"].flags
    assert r.needs_review is True


def test_hallucination_blocked_and_repair_loop(good_pdf, monkeypatch):
    monkeypatch.setattr(settings, "extractor_mode", "llm")
    monkeypatch.setattr(graph, "llm_available", lambda: True)
    calls = []

    def fake_llm(pages, fields, specs, feedback=None, previous=None):
        calls.append(list(fields))
        if feedback is None:  # pehla jawab: do hallucinations
            return {
                "revenue": Proposal(value=1_250_000, page=2, quote="Revenue $1,250,000 $1,100,000", source="llm"),
                "total_assets": Proposal(value=9_999_999, page=3, quote="Total assets 9,999,999", source="llm"),
                "net_income": Proposal(value=121_000, page=2, quote="Net income 120,000 84,000", source="llm"),
            }, "fake"
        fixes = {"total_assets": Proposal(value=1_500_000, page=3, quote="Total assets 1,500,000 1,350,000",
                                          source="llm")}
        return {k: v for k, v in fixes.items() if k in fields}, "fake-repair"

    monkeypatch.setattr(graph, "llm_extract", fake_llm)
    r = graph.run_pipeline(good_pdf, "c" * 32, "good.pdf")
    assert r.data["revenue"].status == "verified"
    assert r.data["net_income"].status == "ungrounded"  # value quote me nahi
    assert "value_not_in_quote" in r.data["net_income"].flags
    assert r.data["total_assets"].status == "verified"  # repair loop ne theek kiya
    assert "repaired_by_llm" in r.data["total_assets"].flags
    assert len(calls) >= 2
    assert r.needs_review is True  # net_income ab bhi reject hai


def test_ambiguous_label_flagged(tmp_path):
    p = tmp_path / "amb.pdf"
    build(str(p), tax_paid_note=True)
    r = graph.run_pipeline(str(p), "d" * 32, "amb.pdf")
    assert "multiple_values_in_document" in r.data["income_tax"].flags
    assert r.needs_review is True


def test_api_end_to_end(good_pdf):
    c = TestClient(app)
    with open(good_pdf, "rb") as f:
        res = c.post("/api/extract", files={"file": ("good.pdf", f, "application/pdf")})
    assert res.status_code == 200
    body = res.json()
    assert body["data"]["total_assets"]["page"] == 3
    assert c.get(f"/api/documents/{body['document_id']}/file").headers["content-type"] == "application/pdf"
    assert c.get(f"/api/documents/{body['document_id']}/result").json()["needs_review"] is False
    assert c.post("/api/extract", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}).status_code == 415
    assert c.get("/").status_code == 200


@pytest.mark.skipif(__import__("shutil").which("tesseract") is None, reason="tesseract not installed")
def test_scanned_pdf_uses_ocr_and_still_validates(good_pdf, tmp_path):
    import pdfplumber
    with pdfplumber.open(good_pdf) as pdf:
        imgs = [p.to_image(resolution=200).original.convert("RGB") for p in pdf.pages]
    scanned = tmp_path / "scan.pdf"
    imgs[0].save(str(scanned), save_all=True, append_images=imgs[1:])
    r = graph.run_pipeline(str(scanned), "f" * 32, "scan.pdf")
    assert r.data["net_income"].value == 120_000 and r.data["net_income"].page == 2
    assert "ocr_source" in r.data["net_income"].flags
    # OCR kabhi digit galat padh sakta hai (e.g. 750,000 -> 730,000). Zaroori yeh hai ke aisi ghalti
    # kabhi chup-chaap pass na ho: ya to saare rules pass hon, ya needs_review=True ho.
    assert r.needs_review == any(x.status == "fail" and x.severity == "error" for x in r.rules)


def test_missing_core_field_triggers_review(tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / "partial.pdf"
    c = canvas.Canvas(str(p))
    c.drawString(60, 700, "Balance Sheet")
    c.drawString(60, 680, "Total assets")
    c.drawRightString(400, 680, "1,000")
    c.save()
    r = graph.run_pipeline(str(p), "9" * 32, "partial.pdf")
    assert r.needs_review and any("Core fields not found" in x for x in r.review_reasons)
