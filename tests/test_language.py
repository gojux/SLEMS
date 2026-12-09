"""Language and number format of the texts SLEMS builds itself."""

import pytest

from custom_components.slems.language import format_number, text_language


@pytest.mark.parametrize(
    ("language", "expected"),
    [("de", "de"), ("de-AT", "de"), ("en", "en"), ("en-GB", "en"), ("fr", "en"), ("", "en"), (None, "en")],
)
def test_text_language(language, expected):
    assert text_language(language) == expected


def test_format_number_decimal_sign():
    assert format_number("en", 12.34, 1) == "12.3"
    assert format_number("de", 12.34, 1) == "12,3"
    assert format_number("de", -0.5, 2) == "-0,50"
    assert format_number("fr", 3, 0) == "3"


def test_format_number_groups_thousands_only_when_asked():
    assert format_number("en", 1234.5, 1) == "1234.5"
    assert format_number("de", 1234.5, 1) == "1234,5"
    assert format_number("en", 1234567.891, 2, grouping=True) == "1,234,567.89"
    assert format_number("de", 1234567.891, 2, grouping=True) == "1 234 567,89"
