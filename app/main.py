"""FastAPI server: upload PDF -> LangGraph pipeline -> cited JSON. Frontend bhi yahi serve hota hai."""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .config import settings
from .graph import run_pipeline
from .schemas import DOC_TYPES, field_specs

BASE = Path(__file__).parent
DATA = Path(settings.data_dir)
(DATA / "uploads").mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Neuro-Symbolic Financial Spreading Agent", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok", "mode": settings.extractor_mode}


@app.get("/api/doc-types")
def doc_types():
    return {k: field_specs(v.model) for k, v in DOC_TYPES.items()}


@app.post("/api/extract")
def extract(file: UploadFile = File(...), doc_type: str = Form("financial_statement")):
    if doc_type not in DOC_TYPES:
        raise HTTPException(422, f"Unknown doc_type. Available: {list(DOC_TYPES)}")
    content = file.file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File {settings.max_upload_mb} MB se bari hai")
    if not content.startswith(b"%PDF"):
        raise HTTPException(415, "Sirf PDF file upload karein")
    doc_id = uuid.uuid4().hex
    path = DATA / "uploads" / f"{doc_id}.pdf"
    path.write_bytes(content)
    try:
        result = run_pipeline(str(path), doc_id, file.filename or "document.pdf", doc_type)
    except Exception as e:
        raise HTTPException(422, f"PDF process nahi ho saki: {type(e).__name__}: {e}")
    (DATA / "uploads" / f"{doc_id}.json").write_text(result.model_dump_json(indent=2))
    return result


def _safe_id(doc_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", doc_id):
        raise HTTPException(404, "not found")
    return doc_id


@app.get("/api/documents/{doc_id}/file")
def document_file(doc_id: str):
    p = DATA / "uploads" / f"{_safe_id(doc_id)}.pdf"
    if not p.exists():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": "inline"})


@app.get("/api/documents/{doc_id}/result")
def document_result(doc_id: str):
    p = DATA / "uploads" / f"{_safe_id(doc_id)}.json"
    if not p.exists():
        raise HTTPException(404, "not found")
    return json.loads(p.read_text())


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")
