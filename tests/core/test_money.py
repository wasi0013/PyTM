from decimal import Decimal

import pytest

from PyTM.core import money


@pytest.mark.parametrize("code, expected", [("usd", "USD"), (" Eur ", "EUR")])
def test_currency_codes_are_capitals(code, expected):
    assert money.currency(code) == expected


@pytest.mark.parametrize("code", ["EUE", "", "euro", "€"])
def test_unknown_currencies_are_refused(code):
    with pytest.raises(ValueError):
        money.currency(code)


@pytest.mark.parametrize(
    "value, code, expected",
    [
        ("2.345", "USD", "2.35"),  # halves up, not to even
        ("2.335", "USD", "2.34"),
        ("6648.67", "JPY", "6649"),
        ("1.2345", "KWD", "1.235"),
        ("-0.005", "EUR", "-0.01"),
    ],
)
def test_rounded_to_the_currencys_smallest_unit(value, code, expected):
    assert money.rounded(Decimal(value), code) == Decimal(expected)


@pytest.mark.parametrize(
    "value, code, expected",
    [("1234.5", "USD", "1,234.50"), ("1234.5", "JPY", "1,235"), ("2", "BHD", "2.000")],
)
def test_formatted(value, code, expected):
    assert money.formatted(Decimal(value), code) == expected


@pytest.mark.parametrize("value", ["abc", "nan", "inf", ""])
def test_amount_refuses_what_isnt_a_number(value):
    with pytest.raises(ValueError):
        money.amount(value)


@pytest.mark.parametrize("value, expected", [("19", "19"), ("7.50", "7.5"), ("0", "0")])
def test_percent_is_written_without_trailing_zeros(value, expected):
    assert money.percent(Decimal(value)) == expected
