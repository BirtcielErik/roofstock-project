from decimal import Decimal

import pytest

from core.templatetags.money import usd


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("42.5"), "$42.50"),
        (Decimal("0"), "$0.00"),
        (Decimal("1234567.891"), "$1,234,567.89"),
        (Decimal("-127.50"), "-$127.50"),
        (None, ""),
    ],
)
def test_usd(value, expected):
    assert usd(value) == expected
