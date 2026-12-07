"""Chhote deterministic helpers: number parsing, label normalisation."""
from __future__ import annotations

import re
from decimal import Decimal

CURRENCY = "$€£¥₹"
DASHES = {"-", "—", "–"}
_NUM_RE = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$|^\d+(?:\.\d+)?$")


def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip().lower()


def norm_label(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\(\s*notes?\s*[\d\w, ]*\)", " ", s)  # "(Note 3)"
    s = re.sub(r"[^a-z0-9 ]", " ", s)  # punctuation + apostrophes hata do
    return re.sub(r"\s+", " ", s).strip()


def parse_number(tok: str) -> Decimal | None:
    """'(1,234)' -> -1234, '$5,000.50' -> 5000.50, '—' -> 0, 'abc' -> None."""
    t = tok.strip().replace("−", "-")
    t = t.strip(CURRENCY).strip()
    if t in DASHES:
        return Decimal(0)
    neg = False
    if t.startswith("(") or t.endswith(")"):
        neg = True
        t = t.strip("()").strip()
    t = t.strip(CURRENCY).strip()
    if t.startswith("-"):
        neg = True
        t = t[1:]
    if not _NUM_RE.match(t):
        return None
    v = Decimal(t.replace(",", ""))
    return -v if neg else v


def numbers_in(text: str) -> list[Decimal]:
    out = []
    for tok in text.split():
        n = parse_number(tok)
        if n is not None:
            out.append(n)
    return out


def parse_line(line: str) -> tuple[str, list[Decimal]] | None:
    """Line ko (label, [numbers...]) me todta hai. Numbers hamesha line ke end me hote hain."""
    toks = line.split()
    while toks and toks[-1].endswith("%"):
        toks.pop()
    nums: list[Decimal] = []
    i = len(toks)
    while i > 0:
        t = toks[i - 1]
        if t in set(CURRENCY):
            i -= 1
            continue
        n = parse_number(t)
        if n is None:
            break
        nums.append(n)
        i -= 1
    if not nums or i == 0:
        return None
    nums.reverse()
    return " ".join(toks[:i]), nums


def pick_period_value(nums: list[Decimal], period_col: int) -> Decimal:
    """Note-reference column (e.g. 'Revenue 3 1,000 900') ko skip karke required period ka number chuno."""
    offset = 0
    if (
        len(nums) >= 3
        and nums[0] == nums[0].to_integral_value()
        and 0 < nums[0] <= 40
        and min(abs(n) for n in nums[1:]) >= 100
    ):
        offset = 1
    idx = min(period_col + offset, len(nums) - 1)
    return nums[idx]
