"""PDF -> page-wise text + tables (pdfplumber). Scanned pages ke liye Tesseract OCR fallback."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pdfplumber

from .config import settings


@dataclass
class PageData:
    number: int  # 1-based
    text: str
    tables: list[list[list[str]]] = field(default_factory=list)
    ocr: bool = False


def _ocr(page) -> str:
    try:
        import pytesseract

        img = page.to_image(resolution=200).original
        return pytesseract.image_to_string(img, config="--psm 6") or ""  # psm 6: columns line-wise rehte hain
    except Exception:
        return ""


def load_pdf(path: str) -> list[PageData]:
    pages: list[PageData] = []
    with pdfplumber.open(path) as pdf:
        for i, p in enumerate(pdf.pages[: settings.max_pages], start=1):
            text = p.extract_text() or ""
            ocr = False
            if len(text.strip()) < 20:  # image-only page
                o = _ocr(p)
                if o.strip():
                    text, ocr = o, True
            tables: list[list[list[str]]] = []
            if not ocr:
                try:
                    tables = [[[(c or "").strip() for c in row] for row in t] for t in p.extract_tables()]
                except Exception:
                    tables = []
            pages.append(PageData(i, text, tables, ocr))
    return pages


def detect_unit_scale(pages: list[PageData]) -> str:
    blob = " ".join(p.text for p in pages[:10]).lower()
    if re.search(r"in millions|\(millions\)|millions of", blob):
        return "millions"
    if re.search(r"in thousands|\(thousands\)|\(000s?\)|thousands of", blob):
        return "thousands"
    return "units"
