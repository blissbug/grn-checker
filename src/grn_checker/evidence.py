from __future__ import annotations

import re
from decimal import Decimal

from .schemas import Evidence
from .units import unit_mentioned_in_quote


def _norm_ws_with_map(text: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    indexes: list[int] = []
    in_ws = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if chars and not in_ws:
                chars.append(" ")
                indexes.append(i)
            in_ws = True
        else:
            chars.append(ch)
            indexes.append(i)
            in_ws = False
    while chars and chars[-1] == " ":
        chars.pop()
        indexes.pop()
    return "".join(chars), indexes


def locate_quote(page_text: str, quote: str | None) -> tuple[int, int] | None:
    """Locate an exact or whitespace-normalized quote and return original offsets."""
    if not quote:
        return None
    stripped = quote.strip()
    if not stripped:
        return None
    direct = page_text.find(stripped)
    if direct >= 0:
        return direct, direct + len(stripped)
    norm_text, map_text = _norm_ws_with_map(page_text)
    norm_quote, _ = _norm_ws_with_map(stripped)
    if not norm_quote:
        return None
    pos = norm_text.find(norm_quote)
    if pos < 0:
        return None
    start = map_text[pos]
    end = map_text[pos + len(norm_quote) - 1] + 1
    return start, end


def locate_in_pages(pages: list[str], page: int | None, quote: str | None) -> tuple[int, int, int] | None:
    if page is None or page < 1 or page > len(pages):
        return None
    span = locate_quote(pages[page - 1], quote)
    if span is None:
        return None
    return page, span[0], span[1]


def _line_bounds(page_text: str, start: int, end: int) -> tuple[int, int]:
    line_start = page_text.rfind("\n", 0, start) + 1
    line_end = page_text.find("\n", end)
    if line_end == -1:
        line_end = len(page_text)
    return line_start, line_end


def is_line_boundary_span(page_text: str, start: int, end: int) -> bool:
    """True when a located span starts and ends at physical line boundaries."""
    if start < 0 or end < start or end > len(page_text):
        return False
    line_start, line_end = _line_bounds(page_text, start, end)
    return not page_text[line_start:start].strip() and not page_text[end:line_end].strip()


def unique_complete_source_line(page_text: str, start: int, end: int) -> str | None:
    """Return the single source line matched by a span, or None if partial/ambiguous."""
    if start < 0 or end < start or end > len(page_text):
        return None
    located = page_text[start:end]
    if "\n" in located or "\r" in located:
        return None
    if not is_line_boundary_span(page_text, start, end):
        return None
    line_start, line_end = _line_bounds(page_text, start, end)
    line = page_text[line_start:line_end]
    norm_line, _ = _norm_ws_with_map(line)
    if not norm_line:
        return None
    matches = sum(1 for candidate in page_text.split("\n") if _norm_ws_with_map(candidate)[0] == norm_line)
    return line if matches == 1 else None


def numeric_variants(value: float | int) -> list[str]:
    dec = Decimal(str(abs(value)))
    text = format(dec, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if "." in text:
        variants = {text, text + "0", text + "00"}
    else:
        variants = {text, text + ".0", text + ".00", text + ".000"}
    return sorted(variants, key=len, reverse=True)


def number_in_text(value: float | int, text: str | None) -> bool:
    if text is None:
        return False
    cleaned = text.replace(",", "")
    variants = numeric_variants(value)
    pattern = r"(?<![A-Za-z0-9.])(?:" + "|".join(re.escape(v) for v in variants) + r")(?![A-Za-z0-9.])"
    return re.search(pattern, cleaned) is not None


def product_tokens_present(product_name: str | None, quote: str | None) -> bool:
    """At least 60% of distinctive product tokens must appear in the quote."""
    if not product_name or not quote:
        return False
    from .normalize import name_tokens, normalize_name

    tokens = [t for t in name_tokens(product_name) if len(t) >= 2]
    if not tokens:
        return False
    quote_tokens = set(normalize_name(quote).split())
    present = sum(1 for token in tokens if token in quote_tokens)
    return present / len(tokens) >= 0.6


def quantity_evidence_issue(value: float | None, quote: str | None, field: str, label: str) -> str | None:
    if value is None:
        return None
    if not number_in_text(value, quote):
        return f"{label} {value:g} is not present in the quoted source text"
    return None


def build_document_evidence(
    *,
    evidence_id: str,
    role: str,
    line_number: int,
    page: int | None,
    quote: str | None,
    pages: list[str],
) -> Evidence:
    label = f"{'Invoice' if role == 'invoice' else 'GRN'} line {line_number}"
    located = locate_in_pages(pages, page, quote) if quote else None
    if located is None:
        return Evidence(
            id=evidence_id,
            source_type="document",
            role=role,  # type: ignore[arg-type]
            label=label,
            page=page,
            quote=(quote or "").strip() or "(no source quote returned)",
            valid=False,
            note="Source quote could not be found on the cited page.",
        )
    located_page, start, end = located
    page_text = pages[located_page - 1]
    before = page_text[max(0, start - 95) : start].strip()
    after = page_text[end : end + 95].strip()
    return Evidence(
        id=evidence_id,
        source_type="document",
        role=role,  # type: ignore[arg-type]
        label=label,
        page=located_page,
        quote=page_text[start:end],
        start=start,
        end=end,
        context_before=before,
        context_after=after,
        valid=True,
        note=None,
    )


def validate_line_quantities(
    *,
    role: str,
    quote: str | None,
    quantity: float | None,
    accepted_quantity: float | None,
    rejected_quantity: float | None,
    pack_size: float | None,
    unit: str | None,
) -> list[str]:
    """Return human-readable evidence/semantic problems for a line."""
    problems: list[str] = []
    if not quote:
        problems.append("Source quote is missing.")
        return problems
    if quantity is not None:
        if role == "invoice" and quantity <= 0:
            problems.append("Invoice quantity must be greater than zero.")
        if role == "grn" and quantity < 0:
            problems.append("GRN received quantity cannot be negative.")
        if not number_in_text(quantity, quote):
            problems.append(f"Quantity {quantity:g} is not present in the quoted source text.")
    if role == "grn":
        if accepted_quantity is not None:
            if accepted_quantity < 0:
                problems.append("Accepted quantity cannot be negative.")
            if not number_in_text(accepted_quantity, quote):
                problems.append(f"Accepted quantity {accepted_quantity:g} is not present in the quoted source text.")
        if rejected_quantity is not None:
            if rejected_quantity < 0:
                problems.append("Rejected quantity cannot be negative.")
            if not number_in_text(rejected_quantity, quote):
                problems.append(f"Rejected quantity {rejected_quantity:g} is not present in the quoted source text.")
        if quantity is not None and accepted_quantity is not None and accepted_quantity > quantity + 1e-9:
            problems.append("Accepted quantity exceeds received quantity.")
        if (
            quantity is not None
            and accepted_quantity is not None
            and rejected_quantity is not None
            and accepted_quantity + rejected_quantity > quantity + 1e-9
        ):
            problems.append("Accepted plus rejected quantity exceeds received quantity.")
    if pack_size is not None:
        if pack_size <= 0:
            problems.append("Pack size must be greater than zero.")
        elif not number_in_text(pack_size, quote):
            problems.append(f"Pack size {pack_size:g} is not present in the quoted source text.")
    if unit and not unit_mentioned_in_quote(unit, quote):
        problems.append(f"Unit '{unit}' is not present in the quoted source text.")
    return problems
