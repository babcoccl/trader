"""P7.4 paper timestamp and decimal formatting tests."""

from decimal import Decimal

from trader.ledger import accounting


def test_fmt_decimal_removes_trailing_zeros_without_scientific_notation() -> None:
    assert accounting.fmt_decimal(Decimal("0.004137310000000000")) == "0.00413731"
    assert accounting.fmt_decimal(Decimal("1000.000000000000000000")) == "1000"
    assert accounting.fmt_decimal(Decimal("0.000000010000000000")) == "0.00000001"
    assert accounting.fmt_decimal(Decimal("-0.000000000000000000")) == "0"
