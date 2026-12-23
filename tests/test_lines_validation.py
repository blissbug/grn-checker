from __future__ import annotations

from grn_checker.pipeline.lines import build_document, build_line_items
from grn_checker.schemas import DocumentExtraction, ExtractedLine


def _extraction(role: str, *items: ExtractedLine, **overrides) -> DocumentExtraction:
    data = {
        "document_role": role,
        "document_number": "INV-1" if role == "invoice" else "GRN-1",
        "supplier_name": "TechVision Distributors Pvt Ltd",
        "items": list(items),
    }
    data.update(overrides)
    return DocumentExtraction(**data)


def _invoice_item(**overrides) -> ExtractedLine:
    data = {
        "product_name": "Widget Pro",
        "quantity": 10.0,
        "unit": "pcs",
        "source_page": 1,
        "source_quote": "Widget Pro 10 pcs",
    }
    data.update(overrides)
    return ExtractedLine(**data)


def _grn_item(**overrides) -> ExtractedLine:
    data = {
        "product_name": "Widget Pro",
        "quantity": 8.0,
        "unit": "pcs",
        "accepted_quantity": 8.0,
        "rejected_quantity": 0.0,
        "source_page": 1,
        "source_quote": "Widget Pro 8 8 0 pcs",
    }
    data.update(overrides)
    return ExtractedLine(**data)


def _codes(line) -> set[str]:
    return {problem.code for problem in line.issues}


def test_valid_invoice_line_has_evidence_and_no_issues() -> None:
    pages = ["INVOICE 511\nWidget Pro 10 pcs\nTotal 10 pcs"]
    lines, evidence, issues = build_line_items("invoice", _extraction("invoice", _invoice_item()), pages)
    assert len(lines) == 1
    line = lines[0]
    assert line.id == "inv-1"
    assert line.index == 1
    assert line.valid is True
    assert line.issues == []
    assert issues == []
    assert line.effective_quantity == 10.0
    assert line.evidence_id == "ev-inv-1"
    assert line.accepted_quantity is None and line.rejected_quantity is None
    assert evidence[0].valid is True
    assert evidence[0].quote == "Widget Pro 10 pcs"


def test_valid_grn_line_uses_accepted_quantity_when_present() -> None:
    pages = ["GRN-1\nWidget Pro 8 8 0 pcs"]
    lines, evidence, _ = build_line_items("grn", _extraction("grn", _grn_item()), pages)
    line = lines[0]
    assert line.id == "grn-1"
    assert line.valid is True
    assert line.quantity == 8.0
    assert line.accepted_quantity == 8.0
    assert line.rejected_quantity == 0.0
    assert line.effective_quantity == 8.0
    assert line.accepted_unit == "pcs"
    assert evidence[0].valid is True


def test_grn_line_with_zero_accepted_uses_zero_effective_quantity() -> None:
    pages = ["GRN-1\nWidget Pro 7 0 7 pcs"]
    item = _grn_item(quantity=7, accepted_quantity=0, rejected_quantity=7, source_quote="Widget Pro 7 0 7 pcs")
    lines, _, _ = build_line_items("grn", _extraction("grn", item), pages)
    line = lines[0]
    assert line.valid is True
    assert line.quantity == 7.0
    assert line.accepted_quantity == 0.0
    assert line.effective_quantity == 0.0


def test_grn_line_without_accepted_falls_back_to_received() -> None:
    pages = ["GRN-1\nWidget Pro 8 pcs"]
    item = _grn_item(quantity=8, accepted_quantity=None, rejected_quantity=None, source_quote="Widget Pro 8 pcs")
    lines, _, _ = build_line_items("grn", _extraction("grn", item), pages)
    line = lines[0]
    assert line.valid is True
    assert line.accepted_quantity is None
    assert line.effective_quantity == 8.0


def test_grn_line_accepts_zero_received() -> None:
    pages = ["GRN-1\nWidget Pro 0 pcs"]
    item = _grn_item(quantity=0, accepted_quantity=0, rejected_quantity=0, source_quote="Widget Pro 0 pcs")
    lines, _, _ = build_line_items("grn", _extraction("grn", item), pages)
    line = lines[0]
    assert line.valid is True
    assert line.quantity == 0.0
    assert line.effective_quantity == 0.0


def test_invoice_quantity_must_be_positive() -> None:
    pages = ["INVOICE\nWidget Pro 0 pcs", "INVOICE\nWidget Pro -2 pcs"]
    zero = build_line_items(
        "invoice",
        _extraction("invoice", _invoice_item(quantity=0, source_quote="Widget Pro 0 pcs")),
        [pages[0]],
    )[0][0]
    assert "invoice_quantity_not_positive" in _codes(zero)
    assert zero.valid is False

    negative = build_line_items(
        "invoice",
        _extraction("invoice", _invoice_item(quantity=-2, source_quote="Widget Pro -2 pcs")),
        [pages[1]],
    )[0][0]
    assert "invoice_quantity_not_positive" in _codes(negative)


def test_invoice_quantity_missing_is_flagged() -> None:
    pages = ["INVOICE\nWidget Pro pcs"]
    item = _invoice_item(quantity=None, source_quote="Widget Pro pcs")
    line = build_line_items("invoice", _extraction("invoice", item), pages)[0][0]
    assert "invoice_quantity_missing" in _codes(line)
    assert line.effective_quantity is None
    assert line.valid is False


def test_invoice_with_acceptance_fields_is_flagged_and_cleared() -> None:
    pages = ["INVOICE\nWidget Pro 10 accepted 9 rejected 1 pcs"]
    item = _invoice_item(
        accepted_quantity=9,
        rejected_quantity=1,
        source_quote="Widget Pro 10 accepted 9 rejected 1 pcs",
    )
    line = build_line_items("invoice", _extraction("invoice", item), pages)[0][0]
    assert "invoice_acceptance_fields_unexpected" in _codes(line)
    assert line.accepted_quantity is None
    assert line.rejected_quantity is None
    assert line.effective_quantity == 10.0


def test_grn_blank_quantity_is_flagged_but_zero_quantity_is_not() -> None:
    pages = ["GRN\nWidget Pro pcs"]
    item = _grn_item(quantity=None, accepted_quantity=None, rejected_quantity=None, source_quote="Widget Pro pcs")
    line = build_line_items("grn", _extraction("grn", item), pages)[0][0]
    assert "grn_quantity_missing" in _codes(line)
    assert line.quantity is None
    assert line.effective_quantity is None
    assert line.valid is False


def test_grn_negative_quantities_are_flagged() -> None:
    pages = ["GRN\nWidget Pro -3 -2 -1 pcs"]
    item = _grn_item(quantity=-3, accepted_quantity=-2, rejected_quantity=-1, source_quote="Widget Pro -3 -2 -1 pcs")
    line = build_line_items("grn", _extraction("grn", item), pages)[0][0]
    codes = _codes(line)
    assert "grn_quantity_negative" in codes
    assert "accepted_quantity_negative" in codes
    assert "rejected_quantity_negative" in codes


def test_grn_accepted_exceeding_received_is_flagged() -> None:
    pages = ["GRN\nWidget Pro 10 11 0 pcs"]
    item = _grn_item(quantity=10, accepted_quantity=11, rejected_quantity=0, source_quote="Widget Pro 10 11 0 pcs")
    line = build_line_items("grn", _extraction("grn", item), pages)[0][0]
    assert "accepted_exceeds_received" in _codes(line)


def test_grn_accepted_plus_rejected_exceeding_received_is_flagged() -> None:
    pages = ["GRN\nWidget Pro 10 8 5 pcs"]
    item = _grn_item(quantity=10, accepted_quantity=8, rejected_quantity=5, source_quote="Widget Pro 10 8 5 pcs")
    line = build_line_items("grn", _extraction("grn", item), pages)[0][0]
    assert "accepted_rejected_exceeds_received" in _codes(line)


def test_quote_not_found_on_cited_page_is_flagged() -> None:
    pages = ["GRN page one has no matching text", "GRN page two\nWidget Pro 8 8 0 pcs"]
    # The quote exists on page 2, but the line cites page 1.
    line = build_line_items("grn", _extraction("grn", _grn_item(source_page=1)), pages)[0][0]
    assert "source_quote_not_found" in _codes(line)
    assert line.valid is False


def test_quote_with_normalized_whitespace_is_accepted() -> None:
    pages = ["GRN\nWidget\n   Pro  8 8 0 pcs"]
    item = _grn_item(source_quote="Widget Pro 8 8 0 pcs")
    lines, evidence_list, _ = build_line_items("grn", _extraction("grn", item), pages)
    line = lines[0]
    assert line.valid is True
    assert evidence_list[0].valid is True
    assert evidence_list[0].quote == "Widget\n   Pro  8 8 0 pcs"


def test_product_not_mentioned_in_quote_is_flagged() -> None:
    pages = ["INVOICE\nUnrelated Product 10 pcs"]
    item = _invoice_item(source_quote="Unrelated Product 10 pcs")
    line = build_line_items("invoice", _extraction("invoice", item), pages)[0][0]
    assert "product_not_in_quote" in _codes(line)


def test_missing_identity_fields_are_flagged() -> None:
    pages = ["INVOICE\nWidget Pro 10 pcs"]
    item = _invoice_item(product_name=None)
    line = build_line_items("invoice", _extraction("invoice", item), pages)[0][0]
    assert "product_name_missing" in _codes(line)
    assert line.product_name is None

    no_page = _invoice_item(source_page=None)
    line = build_line_items("invoice", _extraction("invoice", no_page), pages)[0][0]
    assert "source_page_missing" in _codes(line)

    bad_page = _invoice_item(source_page=4)
    line = build_line_items("invoice", _extraction("invoice", bad_page), pages)[0][0]
    assert "source_page_invalid" in _codes(line)

    no_quote = _invoice_item(source_quote=None)
    line = build_line_items("invoice", _extraction("invoice", no_quote), pages)[0][0]
    assert "source_quote_missing" in _codes(line)


def test_unit_validation() -> None:
    pages = ["INVOICE\nWidget Pro 10", "INVOICE\nWidget Pro 10 kg"]
    missing = build_line_items(
        "invoice",
        _extraction("invoice", _invoice_item(unit=None, source_quote="Widget Pro 10")),
        [pages[0]],
    )[0][0]
    assert "unit_missing" in _codes(missing)

    unknown = build_line_items(
        "invoice",
        _extraction("invoice", _invoice_item(unit="kg", source_quote="Widget Pro 10 kg")),
        [pages[1]],
    )[0][0]
    assert "unit_unrecognised" in _codes(unknown)


def test_inline_pack_fact_valid() -> None:
    pages = ["GRN\nWidget Pro 3 boxes; 1 box = 3 pcs"]
    item = _grn_item(
        quantity=3,
        accepted_quantity=3,
        rejected_quantity=None,
        unit="boxes",
        pack_size=3,
        pack_base_unit="pcs",
        source_quote="Widget Pro 3 boxes; 1 box = 3 pcs",
    )
    line = build_line_items("grn", _extraction("grn", item), pages)[0][0]
    assert line.valid is True
    assert line.pack_size == 3.0
    assert line.pack_base_unit == "pcs"


def test_inline_pack_fact_requires_number_in_quote_and_complete_pair() -> None:
    pages = ["GRN\nWidget Pro 3 boxes; pack size recorded", "GRN\nWidget Pro 3 boxes; 1 box = 4 pcs"]
    incomplete = build_line_items(
        "grn",
        _extraction(
            "grn",
            _grn_item(
                quantity=3,
                accepted_quantity=3,
                rejected_quantity=0,
                unit="boxes",
                pack_size=3,
                pack_base_unit=None,
                source_quote="Widget Pro 3 boxes; pack size recorded",
            ),
        ),
        [pages[0]],
    )[0][0]
    assert "pack_evidence_incomplete" in _codes(incomplete)

    missing_number = build_line_items(
        "grn",
        _extraction(
            "grn",
            _grn_item(
                quantity=3,
                accepted_quantity=3,
                rejected_quantity=0,
                unit="boxes",
                pack_size=5,
                pack_base_unit="pcs",
                source_quote="Widget Pro 3 boxes; 1 box = 4 pcs",
            ),
        ),
        [pages[1]],
    )[0][0]
    assert "value_not_in_quote" in _codes(missing_number)


def test_inline_pack_fact_rejects_invalid_base_and_non_pack_unit() -> None:
    pages = ["GRN\nWidget Pro 3 boxes; 1 box = 3 kg", "GRN\nWidget Pro 3 pcs; 1 pack = 3 pcs"]
    bad_base = build_line_items(
        "grn",
        _extraction(
            "grn",
            _grn_item(
                quantity=3,
                accepted_quantity=3,
                rejected_quantity=0,
                unit="boxes",
                pack_size=3,
                pack_base_unit="kg",
                source_quote="Widget Pro 3 boxes; 1 box = 3 kg",
            ),
        ),
        [pages[0]],
    )[0][0]
    assert "pack_evidence_invalid" in _codes(bad_base)

    not_applicable = build_line_items(
        "grn",
        _extraction(
            "grn",
            _grn_item(
                quantity=3,
                accepted_quantity=3,
                rejected_quantity=0,
                unit="pcs",
                pack_size=3,
                pack_base_unit="pcs",
                source_quote="Widget Pro 3 pcs; 1 pack = 3 pcs",
            ),
        ),
        [pages[1]],
    )[0][0]
    assert "pack_evidence_not_applicable" in _codes(not_applicable)


def test_build_document_wraps_evidence_and_extraction() -> None:
    pages = ["INVOICE\nWidget Pro 10 pcs"]
    extraction = _extraction("invoice", _invoice_item())
    lines, evidence, _ = build_line_items("invoice", extraction, pages)
    document = build_document(
        doc_id="doc-invoice",
        role="invoice",
        filename="invoice.pdf",
        sha256="abc123",
        pages=pages,
        provider="replay",
        model="deterministic-fixture-replay",
        extraction=extraction,
        evidence=evidence,
    )
    assert document.id == "doc-invoice"
    assert document.role == "invoice"
    assert document.page_count == 1
    assert document.sha256 == "abc123"
    assert document.extraction is not None
    assert len(document.extraction.items) == 1
    assert len(document.evidence) == 1
    assert document.evidence[0].valid is True
    assert lines[0].valid is True
