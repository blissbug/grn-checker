from __future__ import annotations

from grn_checker.catalogue import Catalogue
from grn_checker.normalize import issue
from grn_checker.reconcile import (
    STATUS_SORT_ORDER,
    build_row,
    catalogue_pack_facts,
    evidence_out,
    finalize_row,
    format_number,
    make_evidence_lookup,
    pair_check,
    proposal_out,
    refresh_report,
    summarize_rows,
)
from grn_checker.schemas import (
    DocumentExtraction,
    PairCheckOut,
    ReportOut,
    SummaryOut,
)
from tests.helpers import grn_line, inv_line, make_line

SONY = "Sony Alpha ZV-E10 Mirrorless Kit 16-50"
BELKIN = "Belkin MagSafe 3-in-1 Wireless Charger"
SUPPLIER = "TechVision Distributors Pvt Ltd"


def _extraction(role: str, **overrides) -> DocumentExtraction:
    data = {
        "document_role": role,
        "document_number": "51109303" if role == "invoice" else "GRN-2024-1000",
        "supplier_name": SUPPLIER,
        "referenced_invoice_number": None if role == "invoice" else "51109303",
        "po_reference": None,
    }
    data.update(overrides)
    return DocumentExtraction(**data)


def _lookup(catalogue: Catalogue, documents=None):
    return make_evidence_lookup(documents or [], catalogue)


def _row(
    catalogue: Catalogue,
    invoice_line,
    grn_line_,
    *,
    source: str = "exact_name",
    requires_confirmation: bool = False,
    selected_fact_id: str | None = None,
    rationale: str | None = None,
    confidence: float | None = None,
    match_issues=None,
    candidates=None,
    is_absence: bool = False,
):
    return build_row(
        invoice_line=invoice_line,
        grn_line=grn_line_,
        catalogue=catalogue,
        evidence_lookup=_lookup(catalogue),
        source=source,  # type: ignore[arg-type]
        requires_confirmation=requires_confirmation,
        selected_fact_id=selected_fact_id,
        rationale=rationale,
        confidence=confidence,
        match_issues=match_issues,
        candidates=candidates,
        is_absence=is_absence,
    )


def _report(rows, grn_lines) -> ReportOut:
    return ReportOut(
        pair_check=PairCheckOut(valid=True, supplier_match=True, invoice_reference_match=True),
        rows=list(rows),
        unmatched_grn=[],
        summary=SummaryOut(
            total=0,
            matched=0,
            short=0,
            over_received=0,
            needs_review=0,
            not_on_grn=0,
            reviewable=0,
        ),
        grn_lines=list(grn_lines),
    )


# --------------------------------------------------------------------- pair check
def test_pair_check_valid_when_supplier_and_reference_match() -> None:
    check = pair_check(_extraction("invoice"), _extraction("grn"))
    assert check.valid is True
    assert check.supplier_match is True
    assert check.invoice_reference_match is True
    assert check.po_reference_match is None
    assert check.issues == []


def test_pair_check_normalizes_supplier_and_invoice_reference() -> None:
    invoice = _extraction("invoice")
    grn = _extraction(
        "grn",
        supplier_name="   techvision   distributors pvt. ltd. ",
        referenced_invoice_number=" 511 09303 ",
    )
    check = pair_check(invoice, grn)
    assert check.valid is True
    assert check.supplier_match is True
    assert check.invoice_reference_match is True


def test_pair_check_supplier_mismatch_invalid() -> None:
    check = pair_check(_extraction("invoice"), _extraction("grn", supplier_name="Orion Office Supplies Ltd"))
    assert check.valid is False
    assert check.supplier_match is False
    assert check.invoice_reference_match is True
    assert [item.code for item in check.issues] == ["supplier_mismatch"]


def test_pair_check_invoice_reference_mismatch_invalid() -> None:
    check = pair_check(_extraction("invoice"), _extraction("grn", referenced_invoice_number="51109999"))
    assert check.valid is False
    assert check.invoice_reference_match is False
    assert [item.code for item in check.issues] == ["invoice_reference_mismatch"]


def test_pair_check_reports_multiple_mismatches() -> None:
    check = pair_check(
        _extraction("invoice"),
        _extraction("grn", supplier_name="Other Co", referenced_invoice_number="99999999"),
    )
    assert check.valid is False
    assert {item.code for item in check.issues} == {"supplier_mismatch", "invoice_reference_mismatch"}


def test_pair_check_po_reference_mismatch_invalid() -> None:
    invoice = _extraction("invoice", po_reference="PO-100")
    grn = _extraction("grn", po_reference="PO-200")
    check = pair_check(invoice, grn)
    assert check.valid is False
    assert check.po_reference_match is False
    assert [item.code for item in check.issues] == ["po_reference_mismatch"]


def test_pair_check_valid_with_matching_po_alone() -> None:
    invoice = _extraction("invoice", supplier_name=None, document_number=None, po_reference="PO-100")
    grn = _extraction("grn", supplier_name=None, referenced_invoice_number=None, po_reference="PO 100")
    check = pair_check(invoice, grn)
    assert check.valid is True
    assert check.po_reference_match is True
    assert check.supplier_match is None
    assert check.invoice_reference_match is None


def test_pair_check_unverifiable_pair_is_invalid() -> None:
    invoice = _extraction("invoice", supplier_name=None, document_number=None)
    grn = _extraction("grn", supplier_name=None, referenced_invoice_number=None)
    check = pair_check(invoice, grn)
    assert check.valid is False
    assert [item.code for item in check.issues] == ["pair_not_verifiable"]


def test_pair_check_wrong_document_roles_are_invalid() -> None:
    check = pair_check(
        _extraction("unknown"),
        _extraction("invoice"),
    )
    codes = {item.code for item in check.issues}
    assert "invoice_type_mismatch" in codes
    assert "grn_type_mismatch" in codes
    assert check.valid is False


# ------------------------------------------------------------------ build/finalize
def test_matched_row_arithmetic_and_fields(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 10), grn_line(1, "Widget Pro", 10))
    assert row.status == "Matched"
    assert row.difference == 0.0
    assert row.invoiced_base == 10.0
    assert row.received_base == 10.0
    assert row.base_label == "pcs"
    assert row.status_phrase.label == "Matched"
    assert row.decision_state == "auto"
    assert row.pairing_state == "accepted"
    assert row.can_confirm is False
    assert row.editable is False
    assert row.requires_confirmation is False
    assert row.review_reasons == []
    assert row.issues == []
    assert row.evidence_ids == ["ev-inv-1", "ev-grn-1"]
    assert row.grn_line_id == "grn-1"


def test_short_row_has_negative_deterministic_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 9), grn_line(1, "Widget Pro", 7))
    assert row.status == "Short"
    assert row.difference == -2.0
    assert row.invoiced_base == 9.0
    assert row.received_base == 7.0
    assert row.status_phrase.label == "Short"
    assert row.status_phrase.detail == "Short by 2 pcs"


def test_over_received_row_has_positive_deterministic_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 4), grn_line(1, "Widget Pro", 6))
    assert row.status == "Over-received"
    assert row.difference == 2.0
    assert row.invoiced_base == 4.0
    assert row.received_base == 6.0
    assert row.status_phrase.detail == "Over by 2 pcs"


def test_fractional_quantities_are_calculated_then_formatted(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 2.5, unit="bottles"),
        grn_line(1, "Widget Pro", 1.25, unit="bottle"),
    )
    assert row.status == "Short"
    assert row.difference == -1.25
    assert row.base_label == "bottles"
    assert row.status_phrase.detail == "Short by 1.25 bottles"


def test_grn_quantity_zero_is_valid_and_short(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 4), grn_line(1, "Widget Pro", 0))
    assert row.status == "Short"
    assert row.difference == -4.0
    assert row.received_base == 0.0
    assert row.invoiced_base == 4.0
    assert row.grn_line is not None and row.grn_line.quantity == 0.0


def test_accepted_quantity_takes_precedence_over_received(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 10),
        grn_line(1, "Widget Pro", 10, accepted_quantity=8, rejected_quantity=2),
    )
    assert row.status == "Short"
    assert row.difference == -2.0
    assert row.received_base == 8.0
    assert row.grn_line is not None
    assert row.grn_line.quantity == 10.0
    assert row.grn_line.accepted_quantity == 8.0
    assert row.grn_line.rejected_quantity == 2.0
    assert row.grn_line.effective_quantity == 8.0


def test_zero_accepted_quantity_governs_even_when_received_is_positive(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 4),
        grn_line(1, "Widget Pro", 7, accepted_quantity=0, rejected_quantity=7),
    )
    assert row.status == "Short"
    assert row.difference == -4.0
    assert row.received_base == 0.0


def test_missing_accepted_falls_back_to_received_quantity(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 7),
        grn_line(1, "Widget Pro", 7, accepted_quantity=None, rejected_quantity=None),
    )
    assert row.status == "Matched"
    assert row.difference == 0.0
    assert row.received_base == 7.0


def test_catalogue_pack_conversion_is_calculated_by_python(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, SONY, 10, unit="pcs"), grn_line(1, SONY, 2, unit="cartons"))
    assert row.status == "Matched"
    assert row.difference == 0.0
    assert row.invoiced_base == 10.0
    assert row.received_base == 10.0
    assert row.base_label == "pcs"
    assert row.pack_fact_id == "pack-sony-zve10-carton"
    assert row.conversion is not None
    assert row.conversion.kind == "converted"
    assert row.conversion.grn_factor_to_base == 5.0
    assert "ev-cat-pack-sony-zve10-carton" in row.evidence_ids
    assert any(ev.id == "ev-cat-pack-sony-zve10-carton" and ev.valid for ev in row.evidence)


def test_catalogue_pack_conversion_can_over_receive(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, SONY, 9, unit="pcs"), grn_line(1, SONY, 2, unit="cartons"))
    assert row.status == "Over-received"
    assert row.difference == 1.0
    assert row.invoiced_base == 9.0
    assert row.received_base == 10.0


def test_document_inline_pack_conversion_marks_matched_without_catalogue_fact(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line(1, BELKIN, 2, unit="boxes", pack_size=3, pack_base_unit="pcs"),
    )
    assert row.status == "Matched"
    assert row.difference == 0.0
    assert row.received_base == 6.0
    assert row.base_label == "pcs"
    assert row.pack_fact_id is None
    assert row.conversion is not None and row.conversion.kind == "converted"
    assert "ev-grn-1" in row.evidence_ids


def test_unresolved_pack_conversion_becomes_needs_review_without_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, BELKIN, 6, unit="pcs"), grn_line(1, BELKIN, 2, unit="cartons"))
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.pairing_state == "proposed"
    assert row.editable is True
    assert row.can_confirm is False
    assert row.decision_state == "auto"
    assert "pack_fact_missing" in {problem.code for problem in row.issues}
    assert row.review_reasons
    assert row.grn_line_id == "grn-1"


def test_model_confidence_never_auto_accepts_a_proposal(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, SONY, 10, unit="pcs"),
        grn_line(1, SONY, 2, unit="cartons"),
        source="agent",
        requires_confirmation=True,
        confidence=1.0,
        rationale="The model is completely certain.",
    )
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.decision_state == "pending"
    assert row.requires_confirmation is True
    assert row.can_confirm is True
    assert row.editable is True
    assert row.pairing_state == "proposed"
    assert row.issues == []
    assert [problem.code for problem in row.review_reasons] == ["confirmation_required"]
    assert row.confidence == 1.0
    assert row.source == "agent"

    row.decision_state = "confirmed"
    finalize_row(row)
    assert row.status == "Matched"
    assert row.difference == 0.0
    assert row.invoiced_base == 10.0
    assert row.received_base == 10.0
    assert row.can_confirm is False
    assert row.editable is True
    assert row.pairing_state == "accepted"
    assert row.review_reasons == []


def test_pending_proposal_with_conversion_issue_cannot_be_confirmed(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, BELKIN, 6, unit="pcs"),
        grn_line(1, BELKIN, 2, unit="cartons"),
        source="agent",
        requires_confirmation=True,
        confidence=0.99,
    )
    assert row.status == "Needs review"
    assert row.decision_state == "pending"
    assert row.can_confirm is False
    assert row.difference is None
    assert "pack_fact_missing" in {problem.code for problem in row.issues}


def test_confirmed_row_missing_invoice_quantity_stays_in_review(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", None),
        grn_line(1, "Widget Pro", 5),
        source="agent",
        requires_confirmation=True,
    )
    row.decision_state = "confirmed"
    finalize_row(row)
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.pairing_state == "proposed"
    assert row.can_confirm is False
    assert row.editable is True
    assert [problem.code for problem in row.review_reasons] == ["conversion_unresolved"]


def test_blank_grn_quantity_issue_goes_to_review_without_numeric_shortage(catalogue: Catalogue) -> None:
    blank = grn_line(
        1,
        "Widget Pro",
        None,
        valid=False,
        issues=[issue("grn_quantity_missing", "GRN line 1 has no usable received or accepted quantity.")],
    )
    row = _row(catalogue, inv_line(1, "Widget Pro", 6), blank)
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.editable is True
    assert row.can_confirm is False
    assert row.pairing_state == "proposed"
    assert "grn_quantity_missing" in {problem.code for problem in row.issues}
    assert "grn_quantity_missing" in {problem.code for problem in row.review_reasons}


def test_invalid_invoice_line_issue_goes_to_review(catalogue: Catalogue) -> None:
    bad = inv_line(
        1,
        "Widget Pro",
        0,
        valid=False,
        issues=[issue("invoice_quantity_not_positive", "Invoice quantity must be greater than zero.")],
    )
    row = _row(catalogue, bad, grn_line(1, "Widget Pro", 0))
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.editable is True
    assert "invoice_quantity_not_positive" in {problem.code for problem in row.issues}


def test_rejected_row_returns_to_review_without_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 10), grn_line(1, "Widget Pro", 8))
    assert row.status == "Short"
    assert row.difference == -2.0

    row.decision_state = "rejected"
    finalize_row(row)
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.pairing_state == "none"
    assert row.editable is True
    assert row.can_confirm is False
    assert [problem.code for problem in row.review_reasons] == ["rejected_by_reviewer"]
    assert row.grn_line_id == "grn-1"  # preserved for traceability; pairing_state marks it unpaired


def test_row_without_grn_line_is_reviewable_needs_review(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 10), None, source="none")
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.grn_line is None
    assert row.pairing_state == "none"
    assert row.editable is True
    assert row.can_confirm is False
    assert [problem.code for problem in row.review_reasons] == ["unresolved"]
    assert row.evidence_ids == ["ev-inv-1"]


def test_row_without_grn_line_keeps_match_issues_and_candidates(catalogue: Catalogue) -> None:
    problems = [issue("duplicate_name_rows", "Two GRN rows compete.")]
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 10),
        None,
        source="none",
        match_issues=problems,
        candidates=["grn-1", "grn-2"],
    )
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.candidate_grn_ids == ["grn-1", "grn-2"]
    assert [problem.code for problem in row.issues] == ["duplicate_name_rows"]
    assert [problem.code for problem in row.review_reasons] == ["duplicate_name_rows"]
    assert row.editable is True


def test_absence_row_is_not_on_grn_without_numeric_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Widget Pro", 10), None, source="none", is_absence=True)
    assert row.status == "Not on GRN"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert row.pairing_state == "none"
    assert row.editable is False
    assert row.can_confirm is False
    assert row.decision_state == "auto"
    assert row.is_absence is True
    assert row.review_reasons == []
    assert row.issues == []
    assert row.evidence_ids == ["ev-inv-1"]
    assert row.conversion is None


def test_challenged_absence_row_goes_to_review_without_numeric_difference(catalogue: Catalogue) -> None:
    problems = [issue("absence_challenged", "Token appears in the raw GRN text.")]
    row = _row(
        catalogue,
        inv_line(1, "Widget Pro", 10),
        None,
        source="none",
        is_absence=True,
        match_issues=problems,
    )
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.pairing_state == "none"
    assert row.editable is True
    assert row.can_confirm is False
    assert row.is_absence is True
    assert [problem.code for problem in row.review_reasons] == ["absence_challenged"]


def test_finalize_row_recalculates_after_quantity_change(catalogue: Catalogue) -> None:
    grn = grn_line(1, "Widget Pro", 10)
    row = _row(catalogue, inv_line(1, "Widget Pro", 10), grn)
    assert row.status == "Matched"
    assert row.grn_line is not None

    row.grn_line.effective_quantity = 12.0
    finalize_row(row)
    assert row.status == "Over-received"
    assert row.difference == 2.0
    assert row.received_base == 12.0

    row.grn_line.effective_quantity = 7.0
    finalize_row(row)
    assert row.status == "Short"
    assert row.difference == -3.0
    assert row.received_base == 7.0


def test_unresolved_conversion_result_never_shows_difference(catalogue: Catalogue) -> None:
    row = _row(catalogue, inv_line(1, "Weird Item", 5, unit="kg"), grn_line(1, "Weird Item", 2, unit="cartons"))
    assert row.status == "Needs review"
    assert row.difference is None
    assert row.invoiced_base is None
    assert row.received_base is None
    assert {item.code for item in row.issues} == {"unit_unrecognised"}


# ------------------------------------------------------------------- report-level
def test_summarize_rows_counts_and_reviewable(catalogue: Catalogue) -> None:
    matched = _row(catalogue, inv_line(1, "Widget Pro", 10), grn_line(1, "Widget Pro", 10))
    short = _row(catalogue, inv_line(2, "Widget Pro", 9), grn_line(2, "Widget Pro", 7))
    over = _row(catalogue, inv_line(3, "Widget Pro", 4), grn_line(3, "Widget Pro", 6))
    pending = _row(
        catalogue,
        inv_line(4, "Widget Pro", 5),
        grn_line(4, "Widget Pro", 5),
        source="agent",
        requires_confirmation=True,
    )
    absent = _row(catalogue, inv_line(5, "Widget Pro", 1), None, source="none", is_absence=True)
    locked = _row(catalogue, inv_line(6, "Widget Pro", 1), None, source="none")
    locked.editable = False
    summary = summarize_rows([matched, short, over, pending, absent, locked])
    assert summary.model_dump() == {
        "total": 6,
        "matched": 1,
        "short": 1,
        "over_received": 1,
        "needs_review": 2,
        "not_on_grn": 1,
        "reviewable": 1,
    }


def test_refresh_report_sorts_by_status_priority_then_invoice_index(catalogue: Catalogue) -> None:
    rows = [
        _row(catalogue, inv_line(3, "Widget Pro", 10), grn_line(3, "Widget Pro", 10)),  # Matched
        _row(catalogue, inv_line(4, "Widget Pro", 4), grn_line(4, "Widget Pro", 6)),  # Over
        _row(catalogue, inv_line(2, "Widget Pro", 1), None, source="none", is_absence=True),  # Not on GRN
        _row(catalogue, inv_line(5, "Widget Pro", 10), None, source="none"),  # Needs review
        _row(catalogue, inv_line(1, "Widget Pro", 9), grn_line(1, "Widget Pro", 7)),  # Short
        _row(catalogue, inv_line(6, "Widget Pro", 10), None, source="none"),  # Needs review
    ]
    grn_lines = [line for row in rows if row.grn_line is not None for line in [row.grn_line]]
    report = _report(rows, grn_lines)
    refresh_report(report)
    assert [row.invoice_line.index for row in report.rows] == [1, 5, 6, 2, 4, 3]
    assert [row.status for row in report.rows] == [
        "Short",
        "Needs review",
        "Needs review",
        "Not on GRN",
        "Over-received",
        "Matched",
    ]
    assert STATUS_SORT_ORDER["Short"] < STATUS_SORT_ORDER["Needs review"] < STATUS_SORT_ORDER["Over-received"]
    assert report.summary.total == 6
    assert report.summary.reviewable == 2


def test_refresh_report_rebuilds_unmatched_grn_with_candidate_reasons(catalogue: Catalogue) -> None:
    paired = grn_line(1, "Widget Pro", 10)
    candidate = grn_line(2, "Gadget", 5)
    unused = grn_line(3, "Leftover", 2)
    row_one = _row(catalogue, inv_line(1, "Widget Pro", 10), paired)
    row_two = _row(
        catalogue,
        inv_line(2, "Gadget", 5),
        None,
        source="none",
        candidates=["grn-2"],
        match_issues=[issue("duplicate_name_rows", "competing")],
    )
    report = _report([row_one, row_two], [paired, candidate, unused])
    refresh_report(report)
    unmatched = {item.grn_line.id: item.reason for item in report.unmatched_grn}
    assert set(unmatched) == {"grn-2", "grn-3"}
    assert unmatched["grn-2"] == "Candidate for invoice line 2; pairing unresolved"
    assert unmatched["grn-3"] == "No invoice line matched or proposed"


def test_rejecting_row_frees_grn_line_for_unmatched_and_other_row(catalogue: Catalogue) -> None:
    paired = grn_line(1, "Widget Pro", 10)
    other = grn_line(2, "Gadget", 5)
    row_one = _row(catalogue, inv_line(1, "Widget Pro", 10), paired)
    row_two = _row(
        catalogue,
        inv_line(2, "Gadget", 5),
        None,
        source="none",
        candidates=["grn-1", "grn-2"],
        match_issues=[issue("duplicate_name_rows", "competing")],
    )
    report = _report([row_one, row_two], [paired, other])
    refresh_report(report)
    assert [item.grn_line.id for item in report.unmatched_grn] == ["grn-2"]

    row_one_now = next(row for row in report.rows if row.invoice_line_id == "inv-1")
    row_one_now.decision_state = "rejected"
    refresh_report(report)
    rejected_row = next(row for row in report.rows if row.invoice_line_id == "inv-1")
    assert rejected_row.status == "Needs review"
    assert rejected_row.difference is None
    unmatched = {item.grn_line.id: item.reason for item in report.unmatched_grn}
    assert set(unmatched) == {"grn-1", "grn-2"}
    assert unmatched["grn-1"] == "Candidate for invoice line 2; pairing unresolved"


def test_proposal_out_maps_row_fields(catalogue: Catalogue) -> None:
    row = _row(
        catalogue,
        inv_line(1, SONY, 10, unit="pcs"),
        grn_line(1, SONY, 2, unit="cartons"),
        source="agent",
        requires_confirmation=True,
        confidence=0.93,
        rationale="Catalogue pack fact supports 2 cartons = 10 pcs.",
    )
    proposal = proposal_out(row)
    assert proposal.id == "prop-inv-1"
    assert proposal.invoice_line_id == "inv-1"
    assert proposal.grn_line_id == "grn-1"
    assert proposal.source == "agent"
    assert proposal.rationale == "Catalogue pack fact supports 2 cartons = 10 pcs."
    assert proposal.confidence == 0.93
    assert proposal.valid is True
    assert proposal.requires_confirmation is True
    assert proposal.issues == []
    assert proposal.conversion is not None and proposal.conversion.kind == "converted"
    assert "ev-cat-pack-sony-zve10-carton" in proposal.evidence_ids


def test_catalogue_pack_facts_and_evidence_lookup(catalogue: Catalogue) -> None:
    facts = catalogue_pack_facts(catalogue)
    assert len(facts) == 1
    fact = facts[0]
    assert fact.id == "pack-sony-zve10-carton"
    assert fact.catalogue_version == "fixture-catalogue-v1"
    assert fact.evidence_id == "ev-cat-pack-sony-zve10-carton"
    assert fact.pack_unit == "carton" and fact.base_unit == "pcs" and fact.pack_size == 5

    lookup = make_evidence_lookup([], catalogue)
    assert set(lookup) == {"ev-cat-pack-sony-zve10-carton"}
    evidence = lookup["ev-cat-pack-sony-zve10-carton"]
    assert evidence.source_type == "catalogue"
    assert evidence.valid is True
    assert evidence.quote == "1 carton = 5 pcs"
    out = evidence_out(catalogue.evidence_for_fact(catalogue.facts[0]))
    assert out.catalogue_fact_id == "pack-sony-zve10-carton"
    assert out.id == "ev-cat-pack-sony-zve10-carton"


def test_format_number() -> None:
    assert format_number(0) == "0"
    assert format_number(2.0) == "2"
    assert format_number(2.5) == "2.5"
    assert format_number(1000) == "1,000"
    assert format_number(1234.5) == "1,234.5"
    assert format_number(0.000001) == "0.000001"


def test_build_row_accepts_custom_line_identity_and_evidence_ids(catalogue: Catalogue) -> None:
    inv = make_line(id="inv-7", role="invoice", index=7, product_name="Widget Pro", quantity=3, evidence_id="ev-x")
    grn = make_line(id="grn-9", role="grn", index=9, product_name="Widget Pro", quantity=3, evidence_id="ev-y")
    row = build_row(
        invoice_line=inv,
        grn_line=grn,
        catalogue=catalogue,
        evidence_lookup=_lookup(catalogue),
        source="reviewer",
        requires_confirmation=False,
    )
    assert row.id == "row-inv-7"
    assert row.invoice_line_id == "inv-7"
    assert row.grn_line_id == "grn-9"
    assert row.source == "reviewer"
    assert row.evidence_ids == ["ev-x", "ev-y"]
    assert row.status == "Matched"
