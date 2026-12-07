# Neuro-Symbolic Financial Spreading Agent

Multi-page PDF -> structured JSON, jahan **har number ke saath exact page + verbatim evidence line** aati hai,
aur har total/subtotal **deterministic Python math** se check hota hai. 100% open-source, 0 cost.

## Architecture (LangGraph)

```
PDF -> ingest -> classify -> extract -> ground -> validate -+-> finalize -> JSON (+ needs_review)
        (pdfplumber  (keyword   (rules  (symbolic  (Decimal  |
         + Tesseract  anchors)   + local  citation   math     +-- errors? -> repair loop (LLM ko exact
         OCR)                    LLM)     check)     rules)       failure feedback, max 2 rounds)
```

* **extract** sirf *proposals* deta hai (value, page, verbatim quote). LLM ko trust nahi kiya jata.
* **ground** har proposal reject kar deta hai agar: page nahi mila / quote us page ke text me literally nahi hai /
  value quote ke number se match nahi karti. Rejected value kabhi math ya output me nahi jati.
* **validate** accounting identities (Assets = Liabilities + Equity, Gross profit = Revenue - COGS, ...) `Decimal` me
  chalata hai. Fail hone par involved fields par `failed:<RULE_ID>` flag lagta hai.
* Kuch bhi suspicious ho to `needs_review: true` + wajah. Silent pass nahi.

## Run

```bash
cp .env.example .env
docker compose up --build        # UI + API: http://localhost:8000   (Swagger: /docs)
docker compose up --build api    # sirf rules-mode (LLM/Ollama ke baghair, bahut halka)
```

Bina Docker:
```bash
pip install -r requirements-dev.txt && sudo apt install tesseract-ocr
EXTRACTOR_MODE=rules uvicorn app.main:app --reload
pytest -q
```

`samples/` me do PDFs hain: `sample_good.pdf` (sab pass) aur `sample_math_error.pdf` (Total assets me typo - validator pakadta hai).

## API

`POST /api/extract` (multipart: `file`, optional `doc_type=financial_statement`) ->
```json
{"data": {"total_assets": {"value": 1500000, "page": 3, "evidence": "Total assets 1,500,000 1,350,000",
                           "status": "verified", "source": "rules", "flags": []}, ...},
 "rules": [{"rule_id": "BS_EQUATION", "status": "pass", ...}],
 "derived_metrics": {"current_ratio": 2.1667, ...}, "needs_review": false, "audit_log": [...]}
```
Baqi: `GET /api/doc-types`, `GET /api/documents/{id}/file|result`, `GET /health`.

## Extractor modes (`EXTRACTOR_MODE`)

| mode  | kya hota hai |
|-------|--------------|
| rules | sirf deterministic label+number parsing. Clean text-PDFs ke liye, LLM nahi |
| auto  | rules pehle; jo fields na milein ya math fail ho unke liye Ollama (agar chal raha ho) |
| llm   | sirf local LLM (Ollama, JSON-schema constrained output) |

## Naya document type add karna (tender, COA, tax return...)

1. `app/schemas.py`: naya `BaseModel` (fields `F(group, label, *synonyms)` se) + `DOC_TYPES` me entry
   (anchors, core_fields).
2. `app/validators.py`: us type ke `Rule` list + `RULES` me entry.
3. Bas. Pipeline, grounding, API aur UI generic hain.

## Known limitations

* Pehla numeric column = latest period (`PERIOD_COLUMN` se badlein). Multi-period/segment tables ke liye custom logic chahiye.
* Rules-mode label-matching par chalta hai; unusual labels ya wrapped lines ke liye LLM mode (ya synonyms) chahiye.
* OCR digits galat padh sakta hai; aisi ghalti math rules pakadte hain, isi liye OCR fields `ocr_source` flag ke saath aate hain.
* Citation page-level + verbatim line hai (bounding-box highlight abhi nahi).
* Auth / multi-user / DB nahi hai (results `DATA_DIR` me JSON files). Production se pehle add karein.
# spreading-agent
