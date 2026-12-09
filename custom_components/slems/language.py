"""Language of the texts SLEMS builds itself, outside the translation files.

These texts exist in German and English; every other language gets English.
"""

from __future__ import annotations

# Narrow no-break space between the thousands in German.
_GERMAN_GROUPING = " "


def text_language(language: str | None) -> str:
    """Key of the texts for a Home Assistant language: ``de`` or ``en``."""
    return "de" if (language or "").startswith("de") else "en"


def format_number(language: str | None, value: float, digits: int, *, grouping: bool = False) -> str:
    """``value`` with ``digits`` decimals and the decimal comma in German;
    ``grouping`` separates the thousands."""
    text = f"{value:,.{digits}f}" if grouping else f"{value:.{digits}f}"
    if text_language(language) == "de":
        text = text.replace(",", _GERMAN_GROUPING).replace(".", ",")
    return text
