from decimal import Decimal

import pytest

from app.textutil import parse_number


@pytest.mark.parametrize("token", ["(1,234", "1,234)", "((1,234)", "(1,234))"])
def test_unmatched_parentheses_are_not_accounting_negatives(token):
    assert parse_number(token) is None


def test_accounting_currency():
    assert parse_number("($1,234.50)") == Decimal("-1234.50")
