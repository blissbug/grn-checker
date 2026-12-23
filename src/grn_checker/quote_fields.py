from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .units import unit_info

_LABEL_RE = re.compile(r"\b(?P<label>received|accepted|rejected)\b", re.IGNORECASE)
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_VALUE_RE = re.compile(
    rf"^(?:(?P<number>{_NUMBER})(?:\s+(?P<unit>[A-Za-z][A-Za-z.]*))?|(?P<dash>[-\u2013\u2014])|)$"
)


@dataclass(frozen=True)
class ParsedQuoteQuantities:
    received: float | None
    accepted: float | None
    rejected: float | None


def _parse_value(raw: str) -> tuple[bool, float | None]:
    """Parse one labelled field value. Returns (ok, value)."""
    text = raw.strip()
    if text.startswith(":"):
        text = text[1:].strip()
    text = text.rstrip("|;,").strip()
    match = _VALUE_RE.fullmatch(text)
    if match is None:
        return False, None
    if match.group("dash"):
        return True, None
    if match.group("number") is None:
        # Empty value means blank/unreadable -> null.
        return True, None
    unit = match.group("unit")
    if unit and unit_info(unit).kind is None:
        return False, None
    try:
        value = Decimal(match.group("number").replace(",", ""))
    except InvalidOperation:
        return False, None
    if not value.is_finite() or value < 0:
        return False, None
    return True, float(value)


def looks_like_labelled_grn_row(quote: str | None) -> bool:
    """True when text contains all three explicit GRN quantity labels."""
    if not quote:
        return False
    return {match.group("label").lower() for match in _LABEL_RE.finditer(quote)} == {
        "received",
        "accepted",
        "rejected",
    }


def parse_labelled_grn_quantities(quote: str | None) -> ParsedQuoteQuantities | None:
    """Parse received/accepted/rejected values from one labelled GRN quote row.

    Applies only when the quote is a single line containing each of the three
    explicit labels exactly once and every field has a clear numeric, dash, or
    empty value. Any ambiguity returns None so the caller keeps normal validation.
    """
    if not quote or "\n" in quote or "\r" in quote:
        return None
    labels = list(_LABEL_RE.finditer(quote))
    if len(labels) != 3:
        return None
    seen: dict[str, float | None] = {}
    for index, label_match in enumerate(labels):
        label = label_match.group("label").lower()
        if label in seen:
            return None
        next_start = labels[index + 1].start() if index + 1 < len(labels) else len(quote)
        raw_value = quote[label_match.end() : next_start]
        ok, value = _parse_value(raw_value)
        if not ok:
            return None
        seen[label] = value
    if set(seen) != {"received", "accepted", "rejected"}:
        return None
    return ParsedQuoteQuantities(
        received=seen["received"],
        accepted=seen["accepted"],
        rejected=seen["rejected"],
    )
