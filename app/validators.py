"""Deterministic math validators. Yahan koi LLM nahi -- sirf Decimal arithmetic."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Callable

from .config import settings
from .schemas import RuleResult

V = dict[str, Decimal]


@dataclass(frozen=True)
class Rule:
    id: str
    description: str
    severity: str  # error | warning
    kind: str  # eq: lhs == rhs ; le: lhs <= rhs
    fields: tuple[str, ...]
    lhs: Callable[[V], Decimal]
    rhs: Callable[[V], Decimal]
    optional: tuple[str, ...] = ()


def _sum(v: V, *keys: str) -> Decimal:
    return sum((v[k] for k in keys if k in v), Decimal(0))


FINANCIAL_RULES: list[Rule] = [
    Rule("GP_IDENTITY", "Gross profit = Revenue − COGS", "error", "eq",
         ("gross_profit", "revenue", "cost_of_goods_sold"),
         lambda v: v["gross_profit"], lambda v: v["revenue"] - v["cost_of_goods_sold"]),
    Rule("OPINC_IDENTITY", "Operating income = Gross profit − Operating expenses", "warning", "eq",
         ("operating_income", "gross_profit", "operating_expenses"),
         lambda v: v["operating_income"], lambda v: v["gross_profit"] - v["operating_expenses"]),
    Rule("NI_IDENTITY", "Net income = Income before tax − Income tax", "error", "eq",
         ("net_income", "income_before_tax", "income_tax"),
         lambda v: v["net_income"], lambda v: v["income_before_tax"] - v["income_tax"]),
    Rule("BS_EQUATION", "Total assets = Total liabilities + Total equity", "error", "eq",
         ("total_assets", "total_liabilities", "total_equity"),
         lambda v: v["total_assets"], lambda v: v["total_liabilities"] + v["total_equity"]),
    Rule("LE_EQ_ASSETS", "Total liabilities & equity = Total assets", "error", "eq",
         ("total_liabilities_and_equity", "total_assets"),
         lambda v: v["total_liabilities_and_equity"], lambda v: v["total_assets"]),
    Rule("LE_SUM", "Total liabilities & equity = Total liabilities + Total equity", "error", "eq",
         ("total_liabilities_and_equity", "total_liabilities", "total_equity"),
         lambda v: v["total_liabilities_and_equity"], lambda v: v["total_liabilities"] + v["total_equity"]),
    Rule("CA_COMPONENTS", "Cash + Receivables + Inventory ≤ Total current assets", "error", "le",
         ("total_current_assets", "cash", "accounts_receivable", "inventory"),
         lambda v: _sum(v, "cash", "accounts_receivable", "inventory"), lambda v: v["total_current_assets"],
         optional=("cash", "accounts_receivable", "inventory")),
    Rule("CA_LE_TA", "Total current assets ≤ Total assets", "error", "le",
         ("total_current_assets", "total_assets"),
         lambda v: v["total_current_assets"], lambda v: v["total_assets"]),
    Rule("CL_LE_TL", "Total current liabilities ≤ Total liabilities", "error", "le",
         ("total_current_liabilities", "total_liabilities"),
         lambda v: v["total_current_liabilities"], lambda v: v["total_liabilities"]),
]

RULES: dict[str, list[Rule]] = {"financial_statement": FINANCIAL_RULES}


def evaluate(rules: list[Rule], verified: dict[str, float]) -> list[RuleResult]:
    v: V = {k: Decimal(str(x)) for k, x in verified.items()}
    out: list[RuleResult] = []
    for r in rules:
        required = [f for f in r.fields if f not in r.optional]
        missing = [f for f in required if f not in v]
        if missing or (r.optional and not any(f in v for f in r.optional)):
            need = missing or list(r.optional)
            out.append(RuleResult(rule_id=r.id, description=r.description, severity=r.severity,
                                  status="skipped", fields=list(r.fields),
                                  detail="verified value missing: " + ", ".join(need)))
            continue
        lhs, rhs = r.lhs(v), r.rhs(v)
        tol = max(Decimal(str(settings.tol_abs)), Decimal(str(settings.tol_rel)) * max(abs(lhs), abs(rhs)))
        ok = abs(lhs - rhs) <= tol if r.kind == "eq" else lhs <= rhs + tol
        sym = "=" if r.kind == "eq" else "≤"
        out.append(RuleResult(
            rule_id=r.id, description=r.description, severity=r.severity,
            status="pass" if ok else "fail",
            actual=float(lhs), expected=float(rhs), difference=float(lhs - rhs),
            fields=[f for f in r.fields if f in v],
            detail=f"{lhs:,.2f} {sym} {rhs:,.2f} (tolerance ±{tol:,.2f})",
        ))
    return out


def derived_metrics(verified: dict[str, float]) -> dict[str, float | None]:
    v = {k: Decimal(str(x)) for k, x in verified.items()}

    def ratio(a: str, b: str) -> float | None:
        if a in v and b in v and v[b] != 0:
            return float(round(v[a] / v[b], 4))
        return None

    return {
        "gross_margin": ratio("gross_profit", "revenue"),
        "net_margin": ratio("net_income", "revenue"),
        "current_ratio": ratio("total_current_assets", "total_current_liabilities"),
        "debt_to_equity": ratio("total_liabilities", "total_equity"),
        "asset_turnover": ratio("revenue", "total_assets"),
    }
