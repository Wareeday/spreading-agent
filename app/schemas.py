"""Pydantic schemas: har field value ke saath page citation + evidence aati hai."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field


class CitedValue(BaseModel):
    value: float | None = None
    page: int | None = Field(None, description="1-based page number jahan value mili")
    evidence: str | None = Field(None, description="Page ki verbatim line jisme value hai")
    status: Literal["verified", "ungrounded", "missing"] = "missing"
    source: Literal["rules", "llm"] | None = None
    flags: list[str] = Field(default_factory=list)


class Proposal(BaseModel):
    """Extractor (rules ya LLM) ka *unverified* jawab. Grounding ke baad hi CitedValue banta hai."""

    value: float | None = None
    page: int | None = None
    quote: str | None = None
    source: Literal["rules", "llm"] = "rules"
    flags: list[str] = Field(default_factory=list)
    alternatives: list[float] = Field(default_factory=list)


def F(group: str, label: str, *synonyms: str) -> Any:
    return Field(
        default_factory=CitedValue,
        description=label,
        json_schema_extra={"group": group, "synonyms": list(synonyms)},
    )


IS, BS = "Income statement", "Balance sheet"


class FinancialStatement(BaseModel):
    # ---- Income statement
    revenue: CitedValue = F(IS, "Revenue / net sales", "revenue", "total revenue", "total revenues",
                            "net revenue", "net sales", "sales", "total net sales")
    cost_of_goods_sold: CitedValue = F(IS, "Cost of goods sold", "cost of goods sold", "cost of sales",
                                       "cost of revenue", "total cost of revenue", "cogs")
    gross_profit: CitedValue = F(IS, "Gross profit", "gross profit")
    operating_expenses: CitedValue = F(IS, "Operating expenses", "total operating expenses",
                                       "operating expenses")
    operating_income: CitedValue = F(IS, "Operating income", "operating income", "income from operations",
                                     "operating profit")
    interest_expense: CitedValue = F(IS, "Interest expense", "interest expense")
    income_before_tax: CitedValue = F(IS, "Income before tax", "income before income taxes",
                                      "income before tax", "profit before tax", "earnings before tax",
                                      "income before provision for income taxes")
    income_tax: CitedValue = F(IS, "Income tax expense", "income tax expense", "provision for income taxes",
                               "income taxes", "tax expense")
    net_income: CitedValue = F(IS, "Net income", "net income", "net profit", "net earnings",
                               "net income loss", "net profit for the year")
    # ---- Balance sheet
    cash: CitedValue = F(BS, "Cash & equivalents", "cash and cash equivalents", "cash")
    accounts_receivable: CitedValue = F(BS, "Accounts receivable", "accounts receivable",
                                        "accounts receivable net", "trade receivables", "trade and other receivables")
    inventory: CitedValue = F(BS, "Inventory", "inventory", "inventories")
    total_current_assets: CitedValue = F(BS, "Total current assets", "total current assets")
    total_assets: CitedValue = F(BS, "Total assets", "total assets")
    accounts_payable: CitedValue = F(BS, "Accounts payable", "accounts payable", "trade payables",
                                     "trade and other payables")
    total_current_liabilities: CitedValue = F(BS, "Total current liabilities", "total current liabilities")
    total_liabilities: CitedValue = F(BS, "Total liabilities", "total liabilities")
    total_equity: CitedValue = F(BS, "Total equity", "total stockholders equity", "total shareholders equity",
                                 "total equity", "total stockholders equity deficit", "stockholders equity",
                                 "shareholders equity")
    total_liabilities_and_equity: CitedValue = F(
        BS, "Total liabilities & equity", "total liabilities and stockholders equity",
        "total liabilities and shareholders equity", "total liabilities and equity",
        "total liabilities equity")


def field_specs(model: type[BaseModel]) -> dict[str, dict]:
    return {
        name: {
            "label": f.description or name,
            "group": (f.json_schema_extra or {}).get("group", ""),
            "synonyms": (f.json_schema_extra or {}).get("synonyms", []),
        }
        for name, f in model.model_fields.items()
    }


@dataclass(frozen=True)
class DocTypeConfig:
    model: type[BaseModel]
    anchors: tuple[str, ...]  # classification ke liye keywords
    core_fields: tuple[str, ...] = ()  # inme se koi missing ho to human review


DOC_TYPES: dict[str, DocTypeConfig] = {
    "financial_statement": DocTypeConfig(
        FinancialStatement,
        ("total assets", "total liabilities", "net income", "revenue", "balance sheet",
         "income statement", "statement of operations", "gross profit", "total equity"),
        core_fields=("revenue", "net_income", "total_assets", "total_liabilities", "total_equity"),
    ),
    # Naya doc type add karne ke liye: ek BaseModel (CitedValue fields) + rules list + yahan entry.
}


class RuleResult(BaseModel):
    rule_id: str
    description: str
    severity: Literal["error", "warning"]
    status: Literal["pass", "fail", "skipped"]
    expected: float | None = None
    actual: float | None = None
    difference: float | None = None
    fields: list[str] = Field(default_factory=list)
    detail: str = ""


class TableOut(BaseModel):
    page: int
    rows: list[list[str]]


class ExtractionResult(BaseModel):
    document_id: str
    filename: str
    doc_type: str
    page_count: int
    classification_confidence: float
    unit_scale: str
    data: dict[str, CitedValue]
    field_meta: dict[str, dict]
    rules: list[RuleResult]
    derived_metrics: dict[str, float | None]
    needs_review: bool
    review_reasons: list[str]
    extractor: dict[str, Any]
    tables: list[TableOut] = Field(default_factory=list)
    audit_log: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
