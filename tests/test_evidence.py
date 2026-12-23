from __future__ import annotations

import pytest

from grn_checker.evidence import (
    build_document_evidence,
    locate_in_pages,
    locate_quote,
    number_in_text,
    numeric_variants,
    product_tokens_present,
    validate_line_quantities,
)


def test_locate_quote_exact_and_whitespace_normalized() -> None:
    page = "INVOICE 511\n1. Widget Pro   10 pcs\nTotal 10 pcs"
    exact = locate_quote(page, "Widget Pro   10 pcs")
    assert exact is not None
    assert page[exact[0] : exact[1]] == "Widget Pro   10 pcs"

    weird_page = "Header\n  Widget\n\t  Pro 10 pcs\nFooter"
    normalized = locate_quote(weird_page, "Widget Pro 10 pcs")
    assert normalized is not None
    assert weird_page[normalized[0] : normalized[1]] == "Widget\n\t  Pro 10 pcs"


def test_locate_quote_rejects_missing_or_empty() -> None:
    page = "Line one\nLine two"
    assert locate_quote(page, "Line three") is None
    assert locate_quote(page, None) is None
    assert locate_quote(page, "   ") is None


def test_locate_in_pages_checks_page_bounds() -> None:
    pages = ["page one text", "page two Widget 4 pcs"]
    found = locate_in_pages(pages, 2, "Widget 4 pcs")
    assert found is not None
    page_number, start, end = found
    assert page_number == 2
    assert pages[1][start:end] == "Widget 4 pcs"
    assert locate_in_pages(pages, 1, "Widget 4 pcs") is None
    assert locate_in_pages(pages, 0, "page one") is None
    assert locate_in_pages(pages, 3, "page two") is None
    assert locate_in_pages(pages, None, "page one") is None


def test_build_document_evidence_valid_and_invalid() -> None:
    pages = ["INVOICE\n1. Widget Pro 10 pcs\nTotal 10 pcs\nThank you"]
    valid = build_document_evidence(
        evidence_id="ev-inv-1",
        role="invoice",
        line_number=1,
        page=1,
        quote="Widget Pro 10 pcs",
        pages=pages,
    )
    assert valid.valid is True
    assert valid.id == "ev-inv-1"
    assert valid.source_type == "document"
    assert valid.role == "invoice"
    assert valid.page == 1
    assert valid.quote == "Widget Pro 10 pcs"
    assert valid.start is not None and valid.end is not None
    assert "INVOICE" in (valid.context_before or "")
    assert "Total" in (valid.context_after or "")

    missing = build_document_evidence(
        evidence_id="ev-inv-2",
        role="invoice",
        line_number=1,
        page=1,
        quote="Not on this page",
        pages=pages,
    )
    assert missing.valid is False
    assert missing.note and "could not be found" in missing.note
    assert missing.quote == "Not on this page"

    bad_page = build_document_evidence(
        evidence_id="ev-grn-1",
        role="grn",
        line_number=1,
        page=7,
        quote="Widget",
        pages=pages,
    )
    assert bad_page.valid is False
    assert bad_page.label == "GRN line 1"


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        (4, "Widget 4 pcs", True),
        (4, "Widget 4.0 pcs", True),
        (4, "Widget 4.00 pcs", True),
        (4, "Widget 40 pcs", False),
        (4, "Widget 14 pcs", False),
        (4, "Widget 4.5 pcs", False),
        (4.5, "Widget 4.5 pcs", True),
        (4.5, "Widget 4.50 pcs", True),
        (4.5, "Widget 4.5kg", False),
        (1000, "Qty 1,000 pcs", True),
        (1000, "Qty 1000 pcs", True),
        (10, "Row 10.5", False),
        (0, "Received 0", True),
        (0, "Received -0", True),
        (3, "Row 13A", False),
        (4, None, False),
    ],
)
def test_number_in_text(value: float, text: str | None, expected: bool) -> None:
    assert number_in_text(value, text) is expected


def test_numeric_variants() -> None:
    assert numeric_variants(4) == ["4.000", "4.00", "4.0", "4"]
    assert numeric_variants(2.5) == ["2.500", "2.50", "2.5"]
    assert numeric_variants(-7) == ["7.000", "7.00", "7.0", "7"]


def test_product_tokens_present_requires_sixty_percent() -> None:
    assert product_tokens_present("Samsung Galaxy S24 256GB", "Samsung Galaxy S24 256GB 6 pcs") is True
    assert product_tokens_present("Samsung Galaxy S24 256GB", "Samsung Galaxy S24") is True  # 3/4
    assert product_tokens_present("Samsung Galaxy S24 256GB", "Samsung Galaxy Tab") is False  # 2/4
    assert product_tokens_present("Samsung Galaxy S24 256GB", "unrelated") is False
    assert product_tokens_present(None, "anything") is False
    assert product_tokens_present("Widget", None) is False


def test_validate_line_quantities_accepts_consistent_grn() -> None:
    problems = validate_line_quantities(
        role="grn",
        quote="Widget Pro 10 pcs received 10 accepted 8 rejected 2",
        quantity=10,
        accepted_quantity=8,
        rejected_quantity=2,
        pack_size=None,
        unit="pcs",
    )
    assert problems == []


def test_validate_line_quantities_accepts_zero_grn_and_zero_accepted() -> None:
    assert (
        validate_line_quantities(
            role="grn",
            quote="Widget 0 pcs",
            quantity=0,
            accepted_quantity=0,
            rejected_quantity=0,
            pack_size=None,
            unit="pcs",
        )
        == []
    )


def test_validate_line_quantities_flags_missing_quote() -> None:
    assert validate_line_quantities(
        role="grn",
        quote=None,
        quantity=1,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=None,
        unit="pcs",
    ) == ["Source quote is missing."]


def test_validate_line_quantities_invoice_must_be_positive() -> None:
    zero = validate_line_quantities(
        role="invoice",
        quote="Widget 0 pcs",
        quantity=0,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=None,
        unit="pcs",
    )
    assert any("greater than zero" in item for item in zero)
    negative = validate_line_quantities(
        role="invoice",
        quote="Widget -2 pcs",
        quantity=-2,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=None,
        unit="pcs",
    )
    assert any("greater than zero" in item for item in negative)


def test_validate_line_quantities_grn_rejects_negative_values() -> None:
    problems = validate_line_quantities(
        role="grn",
        quote="Widget -1 pcs accepted -1 rejected -1",
        quantity=-1,
        accepted_quantity=-1,
        rejected_quantity=-1,
        pack_size=None,
        unit="pcs",
    )
    assert any("GRN received quantity cannot be negative" in item for item in problems)
    assert any("Accepted quantity cannot be negative" in item for item in problems)
    assert any("Rejected quantity cannot be negative" in item for item in problems)


def test_validate_line_quantities_detects_values_not_in_quote() -> None:
    problems = validate_line_quantities(
        role="grn",
        quote="Widget Pro 5 pcs accepted 5 rejected 0",
        quantity=6,
        accepted_quantity=4,
        rejected_quantity=1,
        pack_size=None,
        unit="pcs",
    )
    assert any("Quantity 6 is not present" in item for item in problems)
    assert any("Accepted quantity 4 is not present" in item for item in problems)
    assert any("Rejected quantity 1 is not present" in item for item in problems)


def test_validate_line_quantities_detects_inconsistent_acceptance() -> None:
    problems = validate_line_quantities(
        role="grn",
        quote="Widget Pro 10 pcs accepted 8 rejected 5",
        quantity=10,
        accepted_quantity=8,
        rejected_quantity=5,
        pack_size=None,
        unit="pcs",
    )
    assert any("Accepted plus rejected quantity exceeds received" in item for item in problems)

    accepted_too_high = validate_line_quantities(
        role="grn",
        quote="Widget Pro 10 pcs accepted 11",
        quantity=10,
        accepted_quantity=11,
        rejected_quantity=None,
        pack_size=None,
        unit="pcs",
    )
    assert any("Accepted quantity exceeds received quantity" in item for item in accepted_too_high)


def test_validate_line_quantities_pack_size_and_unit() -> None:
    problems = validate_line_quantities(
        role="grn",
        quote="Widget 3 cartons; 1 carton = 4 pcs",
        quantity=3,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=5,
        unit="cartons",
    )
    assert any("Pack size 5 is not present" in item for item in problems)

    non_positive = validate_line_quantities(
        role="grn",
        quote="Widget 3 cartons",
        quantity=3,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=0,
        unit="cartons",
    )
    assert any("Pack size must be greater than zero" in item for item in non_positive)

    unit_missing = validate_line_quantities(
        role="grn",
        quote="Widget 3 cartons",
        quantity=3,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=None,
        unit="kg",
    )
    assert any("Unit 'kg' is not present" in item for item in unit_missing)

    unit_present = validate_line_quantities(
        role="grn",
        quote="Widget 3 cartons",
        quantity=3,
        accepted_quantity=None,
        rejected_quantity=None,
        pack_size=None,
        unit="cartons",
    )
    assert unit_present == []
