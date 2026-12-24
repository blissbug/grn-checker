from __future__ import annotations

from typing import Literal

from .catalogue import Catalogue
from .conversion import resolve_conversion
from .normalize import issue, normalize_identifier, normalize_name
from .schemas import (
    AgentStepOut,
    CatalogueFactOut,
    ConversionOut,
    DocumentExtraction,
    DocumentOut,
    Evidence,
    EvidenceOut,
    Issue,
    LineItemOut,
    PairCheckOut,
    ProposalOut,
    ReportOut,
    RowOut,
    StatusPhrase,
    SummaryOut,
    UnmatchedGRNRow,
)

STATUS_SORT_ORDER: dict[str, int] = {
    "Short": 0,
    "Needs review": 1,
    "Not on GRN": 2,
    "Over-received": 3,
    "Matched": 4,
}


def evidence_out(ev: Evidence) -> EvidenceOut:
    return EvidenceOut(
        id=ev.id,
        source_type=ev.source_type,
        role=ev.role,
        label=ev.label,
        page=ev.page,
        quote=ev.quote,
        context_before=ev.context_before,
        context_after=ev.context_after,
        valid=ev.valid,
        note=ev.note,
        catalogue_fact_id=ev.catalogue_fact_id,
    )


def make_evidence_lookup(documents: list[DocumentOut], catalogue: Catalogue) -> dict[str, EvidenceOut]:
    lookup: dict[str, EvidenceOut] = {}
    for doc in documents:
        for evidence in doc.evidence:
            lookup[evidence.id] = evidence
    for fact in catalogue.facts:
        ev = evidence_out(catalogue.evidence_for_fact(fact))
        lookup[ev.id] = ev
    return lookup


def catalogue_pack_facts(catalogue: Catalogue) -> list[CatalogueFactOut]:
    return [
        CatalogueFactOut(
            id=fact.id,
            product_id=fact.product_id,
            product_name=fact.product_name,
            sku=fact.sku,
            pack_unit=fact.pack_unit,
            base_unit=fact.base_unit,
            pack_size=fact.pack_size,
            note=fact.note,
            synthetic=fact.synthetic,
            catalogue_version=catalogue.version,
            evidence_id=fact.evidence_id,
        )
        for fact in catalogue.facts
    ]


def _dedupe_issues(items: list[Issue]) -> list[Issue]:
    seen: set[tuple[str, str]] = set()
    out: list[Issue] = []
    for item in items:
        key = (item.code, item.message)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def format_number(value: float) -> str:
    text = f"{value:,.6f}".rstrip("0").rstrip(".")
    return text or "0"


def pair_check(invoice: DocumentExtraction, grn: DocumentExtraction) -> PairCheckOut:
    problems: list[Issue] = []
    if invoice.document_role != "invoice":
        problems.append(issue("invoice_type_mismatch", f"Invoice document was classified as '{invoice.document_role}'."))
    if grn.document_role != "grn":
        problems.append(issue("grn_type_mismatch", f"GRN document was classified as '{grn.document_role}'."))

    inv_sup, grn_sup = normalize_name(invoice.supplier_name), normalize_name(grn.supplier_name)
    supplier_match: bool | None = None
    if inv_sup and grn_sup:
        supplier_match = inv_sup == grn_sup
        if not supplier_match:
            problems.append(
                issue(
                    "supplier_mismatch",
                    f"Invoice supplier '{invoice.supplier_name}' does not match GRN supplier '{grn.supplier_name}'.",
                )
            )

    inv_no = normalize_identifier(invoice.document_number)
    grn_ref = normalize_identifier(grn.referenced_invoice_number)
    invoice_ref_match: bool | None = None
    if inv_no and grn_ref:
        invoice_ref_match = inv_no == grn_ref
        if not invoice_ref_match:
            problems.append(
                issue(
                    "invoice_reference_mismatch",
                    f"GRN references invoice '{grn.referenced_invoice_number}', not invoice '{invoice.document_number}'.",
                )
            )

    inv_po, grn_po = normalize_identifier(invoice.po_reference), normalize_identifier(grn.po_reference)
    po_match: bool | None = None
    if inv_po and grn_po:
        po_match = inv_po == grn_po
        if not po_match:
            problems.append(
                issue("po_reference_mismatch", f"PO reference '{grn.po_reference}' does not match invoice PO '{invoice.po_reference}'.")
            )

    # Only report "not verifiable" when no shared reference was available at all;
    # concrete mismatches are already explained by their own issues.
    if supplier_match is None and invoice_ref_match is None and po_match is None:
        problems.append(
            issue(
                "pair_not_verifiable",
                "No shared supplier, invoice reference, or PO could be verified between these two documents.",
            )
        )

    return PairCheckOut(
        valid=not problems,
        supplier_match=supplier_match,
        invoice_reference_match=invoice_ref_match,
        po_reference_match=po_match,
        issues=problems,
    )


def build_row(
    *,
    invoice_line: LineItemOut,
    grn_line: LineItemOut | None,
    catalogue: Catalogue,
    evidence_lookup: dict[str, EvidenceOut],
    source: Literal["exact_sku", "exact_name", "agent", "reviewer", "none"],
    requires_confirmation: bool,
    selected_fact_id: str | None = None,
    manual_pack_size: float | None = None,
    manual_pack_base_unit: str | None = None,
    manual_pack_reason: str | None = None,
    rationale: str | None = None,
    confidence: float | None = None,
    match_issues: list[Issue] | None = None,
    candidates: list[str] | None = None,
    investigation_trace: list[AgentStepOut] | None = None,
    is_absence: bool = False,
) -> RowOut:
    match_issues = match_issues or []
    row = RowOut(
        id=f"row-{invoice_line.id}",
        invoice_line_id=invoice_line.id,
        grn_line_id=grn_line.id if grn_line else None,
        grn_line=grn_line,
        invoice_line=invoice_line,
        status="Needs review",
        status_phrase=StatusPhrase(label="Needs review"),
        decision_state="auto",
        source=source if grn_line else "none",
        requires_confirmation=requires_confirmation if grn_line else False,
        rationale=rationale,
        confidence=confidence,
        pack_fact_id=selected_fact_id,
        candidate_grn_ids=candidates or [],
        investigation_trace=investigation_trace or [],
        is_absence=is_absence,
    )
    evidence_ids = [invoice_line.evidence_id] if invoice_line.evidence_id else []
    if grn_line is None:
        row.issues = _dedupe_issues(match_issues)
        row.evidence_ids = evidence_ids
        row.evidence = [evidence_lookup[eid] for eid in evidence_ids if eid in evidence_lookup]
        finalize_row(row)
        return row

    if grn_line.evidence_id:
        evidence_ids.append(grn_line.evidence_id)
    conversion: ConversionOut = resolve_conversion(
        invoice_line=invoice_line,
        grn_line=grn_line,
        catalogue=catalogue,
        selected_fact_id=selected_fact_id,
        manual_pack_size=manual_pack_size,
        manual_pack_base_unit=manual_pack_base_unit,
        manual_pack_reason=manual_pack_reason,
    )
    problems = [*invoice_line.issues, *grn_line.issues, *match_issues, *conversion.issues]
    row.conversion = conversion
    row.issues = _dedupe_issues(problems)
    if selected_fact_id is None and conversion.pack_fact_id:
        row.pack_fact_id = conversion.pack_fact_id
    row.requires_confirmation = requires_confirmation
    row.decision_state = "pending" if requires_confirmation else "auto"
    row.evidence_ids = list(dict.fromkeys([*evidence_ids, *conversion.pack_evidence_ids]))
    row.evidence = [evidence_lookup[eid] for eid in row.evidence_ids if eid in evidence_lookup]
    finalize_row(row)
    return row


def _set_review(row: RowOut, reasons: list[Issue]) -> None:
    row.status = "Needs review"
    row.status_phrase = StatusPhrase(label="Needs review", detail=reasons[0].message if reasons else None)
    row.difference = None
    row.invoiced_base = None
    row.received_base = None
    row.review_reasons = _dedupe_issues(reasons) or [issue("unresolved", "This row could not be resolved.")]
    row.can_confirm = False


def finalize_row(row: RowOut) -> None:
    """Derive status, review reasons, and arithmetic from stored deterministic fields."""
    if row.is_absence and row.manual_quantity is None:
        row.pairing_state = "none"
        row.conversion = None
        row.can_confirm = False
        if row.issues:
            _set_review(row, row.issues)
            row.editable = True
            row.decision_state = "auto"
        else:
            row.status = "Not on GRN"
            row.status_phrase = StatusPhrase(label="Not on GRN", detail="Absent after GRN completeness check")
            row.difference = None
            row.invoiced_base = None
            row.received_base = None
            row.review_reasons = []
            row.editable = False
            row.decision_state = "auto"
        return

    if (row.grn_line is None and row.manual_quantity is None) or row.decision_state == "rejected":
        row.pairing_state = "none"
        reasons: list[Issue] = []
        if row.decision_state == "rejected":
            reasons.append(issue("rejected_by_reviewer", "Reviewer rejected the proposed pairing; row stays unresolved."))
        reasons.extend(row.issues)
        if not reasons:
            reasons.append(issue("unresolved", "No GRN line is currently paired with this invoice line."))
        _set_review(row, reasons)
        row.editable = True
        return

    if row.issues:
        row.pairing_state = "proposed"
        _set_review(row, row.issues)
        row.editable = True
        return

    if row.decision_state == "pending" or (
        row.requires_confirmation and row.decision_state not in ("confirmed", "edited", "auto")
    ):
        row.pairing_state = "proposed"
        _set_review(
            row,
            [
                issue(
                    "confirmation_required",
                    "The proposed match or conversion needs human confirmation before it affects the report.",
                )
            ],
        )
        row.editable = True
        row.can_confirm = True
        return

    conversion = row.conversion
    inv_qty = row.invoice_line.effective_quantity
    grn_qty = row.manual_quantity.quantity if row.manual_quantity else (
        row.grn_line.effective_quantity if row.grn_line else None
    )
    if (
        conversion is None
        or conversion.kind == "unresolved"
        or conversion.invoice_factor_to_base is None
        or conversion.grn_factor_to_base is None
        or inv_qty is None
        or grn_qty is None
    ):
        row.pairing_state = "proposed"
        _set_review(row, [issue("conversion_unresolved", "Units or quantities could not be converted to a common base.")])
        row.editable = True
        return

    invoiced_base = round(inv_qty * conversion.invoice_factor_to_base, 6)
    received_base = round(grn_qty * conversion.grn_factor_to_base, 6)
    diff = round(received_base - invoiced_base, 6)
    base_label = conversion.base_label or "units"
    row.invoiced_base = invoiced_base
    row.received_base = received_base
    row.base_label = base_label
    row.review_reasons = []
    row.can_confirm = False
    row.editable = row.decision_state in ("confirmed", "edited")
    row.pairing_state = "accepted"
    if abs(diff) <= 1e-9:
        row.status = "Matched"
        row.difference = 0.0
        row.status_phrase = StatusPhrase(label="Matched", detail="Quantity fully received")
    elif diff > 0:
        row.status = "Over-received"
        row.difference = diff
        row.status_phrase = StatusPhrase(label="Over-received", detail=f"Over by {format_number(diff)} {base_label}")
    else:
        row.status = "Short"
        row.difference = diff
        row.status_phrase = StatusPhrase(label="Short", detail=f"Short by {format_number(-diff)} {base_label}")
    if row.manual_quantity:
        row.status_phrase.detail = f"{row.status_phrase.detail} (manual quantity)"


def summarize_rows(rows: list[RowOut]) -> SummaryOut:
    def count(status: str) -> int:
        return sum(1 for row in rows if row.status == status)

    needs = count("Needs review")
    reviewable = sum(1 for row in rows if row.status == "Needs review" and row.editable)
    return SummaryOut(
        total=len(rows),
        matched=count("Matched"),
        short=count("Short"),
        over_received=count("Over-received"),
        needs_review=needs,
        not_on_grn=count("Not on GRN"),
        reviewable=reviewable,
    )


def rebuild_unmatched_grn(report: ReportOut) -> None:
    """Recompute unpaired GRN rows and which unresolved invoice rows they are candidates for."""
    used: set[str] = {
        row.grn_line_id
        for row in report.rows
        if row.grn_line_id and row.decision_state != "rejected"
    }
    candidate_for: dict[str, str] = {}
    for row in report.rows:
        if row.grn_line_id is None or row.decision_state == "rejected":
            for gid in row.candidate_grn_ids:
                candidate_for.setdefault(gid, f"line {row.invoice_line.index}")

    unmatched_rows: list[UnmatchedGRNRow] = []
    for line in sorted(report.grn_lines, key=lambda item: item.index):
        if line.id in used:
            continue
        if line.id in candidate_for:
            reason = f"Candidate for invoice {candidate_for[line.id]}; pairing unresolved"
        else:
            reason = "No invoice line matched or proposed"
        unmatched_rows.append(UnmatchedGRNRow(grn_line=line, reason=reason))
    report.unmatched_grn = unmatched_rows


def refresh_report(report: ReportOut) -> ReportOut:
    for row in report.rows:
        finalize_row(row)
    report.rows.sort(key=lambda row: (STATUS_SORT_ORDER.get(row.status, 9), row.invoice_line.index))
    rebuild_unmatched_grn(report)
    report.summary = summarize_rows(report.rows)
    return report


def all_grn_lines(report: ReportOut) -> dict[str, LineItemOut]:
    return {line.id: line for line in report.grn_lines}


def proposal_out(row: RowOut) -> ProposalOut:
    return ProposalOut(
        id=f"prop-{row.invoice_line_id}",
        invoice_line_id=row.invoice_line_id,
        grn_line_id=row.grn_line_id,
        source=row.source,
        conversion=row.conversion,
        rationale=row.rationale,
        confidence=row.confidence,
        valid=not row.issues,
        requires_confirmation=row.requires_confirmation,
        issues=row.issues,
        evidence_ids=row.evidence_ids,
    )
