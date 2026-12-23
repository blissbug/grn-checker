from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..catalogue import Catalogue, load_catalogue
from ..config import Settings
from ..llm import ExtractionFailed, ModelGateway
from ..normalize import (
    absence_scan_tokens,
    fuzzy_score,
    issue,
    normalize_identifier,
    normalize_name,
    raw_text_mentions,
)
from ..pdf import PdfIngestError, extract_pdf
from ..prompts import AGENT_PROMPT_VERSION, EXTRACTION_PROMPT_VERSION
from ..reconcile import (
    build_row,
    catalogue_pack_facts,
    make_evidence_lookup,
    pair_check,
    refresh_report,
)
from ..schemas import (
    DocumentExtraction,
    DocumentOut,
    Issue,
    LineItemOut,
    PairCheckOut,
    ReportOut,
    RowOut,
)
from .agent import investigate_invoice_line
from .lines import build_document, build_line_items

EmitFn = Callable[[str, str, str, dict[str, Any]], None]


class PipelineError(Exception):
    def __init__(self, stage: str, message: str) -> None:
        super().__init__(message)
        self.stage = stage
        self.message = message


@dataclass
class PipelineResult:
    invoice_document: DocumentOut
    grn_document: DocumentOut
    report: ReportOut


def _wrap_emit(emit: EmitFn) -> EmitFn:
    def wrapped(stage: str, kind: str, message: str, data: dict[str, Any]) -> None:
        emit(stage, kind, message, data)

    return wrapped


def _empty_extraction_check(role: str, extraction: DocumentExtraction) -> None:
    if not extraction.items:
        raise PipelineError(
            "Extract",
            f"The {role.upper()} extraction returned zero line items. The PDF may be unsupported or the model failed to read its table.",
        )


def _group_by(lines: list[LineItemOut], key_fn: Callable[[LineItemOut], str]) -> dict[str, list[LineItemOut]]:
    groups: dict[str, list[LineItemOut]] = defaultdict(list)
    for line in lines:
        key = key_fn(line)
        if key:
            groups[key].append(line)
    return groups


IDENTITY_BLOCKING_CODES = {
    "product_name_missing",
    "source_page_missing",
    "source_page_invalid",
    "source_quote_missing",
    "source_quote_not_found",
    "source_quote_incomplete",
    "product_not_in_quote",
}


def _grn_is_matchable(line: LineItemOut) -> bool:
    """A GRN row may be paired when its product identity/evidence is valid.

    Missing/unreadable quantities or units do not hide which product the row is for;
    they create review issues on the row after pairing.
    """
    return bool(line.product_name) and not any(problem.code in IDENTITY_BLOCKING_CODES for problem in line.issues)


def _deterministic_matches(
    invoice_lines: list[LineItemOut],
    grn_lines: list[LineItemOut],
) -> tuple[
    dict[str, tuple[LineItemOut, Literal["exact_sku", "exact_name"]]],
    dict[str, list[Issue]],
    dict[str, list[str]],
    set[str],
]:
    """Unique exact SKU, then unique normalized name. Duplicate groups are blocked to review."""
    auto: dict[str, tuple[LineItemOut, Literal["exact_sku", "exact_name"]]] = {}
    blocked: dict[str, list[Issue]] = {}
    blocked_candidates: dict[str, list[str]] = {}
    reserved_grn: set[str] = set()

    remaining_inv = [line for line in invoice_lines if line.valid]
    remaining_grn = [line for line in grn_lines if _grn_is_matchable(line)]

    def run_pass(
        source: Literal["exact_sku", "exact_name"],
        key_fn: Callable[[LineItemOut], str],
        label: str,
    ) -> None:
        nonlocal remaining_inv, remaining_grn
        inv_groups = _group_by(remaining_inv, key_fn)
        grn_groups = _group_by(remaining_grn, key_fn)
        matched_inv: set[str] = set()
        matched_grn: set[str] = set()
        for key in list(inv_groups):
            inv_group = inv_groups[key]
            grn_group = grn_groups.get(key) or []
            if not grn_group:
                continue
            if len(inv_group) == 1 and len(grn_group) == 1:
                inv_line, grn_line = inv_group[0], grn_group[0]
                auto[inv_line.id] = (grn_line, source)
                matched_inv.add(inv_line.id)
                matched_grn.add(grn_line.id)
            else:
                candidate_ids = [line.id for line in grn_group]
                for inv_line in inv_group:
                    code = "duplicate_sku_rows" if source == "exact_sku" else "duplicate_name_rows"
                    message = (
                        f"Competing {label}-matched rows need review: {len(inv_group)} invoice row(s) and "
                        f"{len(grn_group)} GRN row(s) share {label} '{key}'."
                    )
                    if len(grn_group) > 1:
                        message = (
                            f"{len(grn_group)} GRN rows share {label} '{key}' for one invoice row; "
                            "select the correct row or review a split/duplicate receipt."
                        )
                    blocked[inv_line.id] = [issue(code, message)]
                    blocked_candidates[inv_line.id] = candidate_ids
                for grn_line in grn_group:
                    reserved_grn.add(grn_line.id)
                    matched_grn.add(grn_line.id)
                for inv_line in inv_group:
                    matched_inv.add(inv_line.id)
        remaining_inv = [line for line in remaining_inv if line.id not in matched_inv]
        remaining_grn = [line for line in remaining_grn if line.id not in matched_grn]

    run_pass("exact_sku", lambda line: normalize_identifier(line.sku), "SKU")
    run_pass("exact_name", lambda line: normalize_name(line.product_name), "normalized product name")
    return auto, blocked, blocked_candidates, reserved_grn


def _fuzzy_candidates(
    invoice_line: LineItemOut,
    grn_lines: list[LineItemOut],
    threshold: float,
    *,
    limit: int = 8,
) -> list[tuple[float, LineItemOut]]:
    scored: list[tuple[float, LineItemOut]] = []
    for grn_line in grn_lines:
        score = fuzzy_score(invoice_line.product_name, grn_line.product_name)
        if score >= threshold:
            scored.append((score, grn_line))
    scored.sort(key=lambda pair: (-pair[0], pair[1].index))
    return scored[:limit]


def _initial_unmatched(grn_lines: list[LineItemOut]):
    from ..schemas import UnmatchedGRNRow

    return [UnmatchedGRNRow(grn_line=line) for line in grn_lines]


def run_pipeline(
    *,
    invoice_source: bytes | Path,
    grn_source: bytes | Path,
    invoice_filename: str,
    grn_filename: str,
    settings: Settings,
    emit: EmitFn | None = None,
    catalogue: Catalogue | None = None,
    pair_id: str | None = None,
) -> PipelineResult:
    """Run Ingest → Extract → Validate → Match → Investigate → Calculate → Report."""
    emit = _wrap_emit(emit or (lambda stage, kind, message, data: None))
    catalogue = catalogue or load_catalogue(settings.fixtures_dir)

    # ------------------------------------------------------------------ Ingest
    emit("Ingest", "stage_started", "Reading PDF page text", {})
    try:
        invoice_pdf = extract_pdf(invoice_source, max_pages=settings.max_pdf_pages)
    except PdfIngestError as exc:
        emit("Ingest", "stage_failed", f"Invoice PDF could not be read: {exc}", {"role": "invoice"})
        raise PipelineError("Ingest", f"Invoice PDF: {exc}") from exc
    emit(
        "Ingest",
        "document_ingested",
        f"Invoice: {invoice_pdf.page_count} page(s), SHA-256 {invoice_pdf.sha256[:12]}…",
        {"role": "invoice", "page_count": invoice_pdf.page_count, "sha256": invoice_pdf.sha256},
    )
    try:
        grn_pdf = extract_pdf(grn_source, max_pages=settings.max_pdf_pages)
    except PdfIngestError as exc:
        emit("Ingest", "stage_failed", f"GRN PDF could not be read: {exc}", {"role": "grn"})
        raise PipelineError("Ingest", f"GRN PDF: {exc}") from exc
    emit(
        "Ingest",
        "document_ingested",
        f"GRN: {grn_pdf.page_count} page(s), SHA-256 {grn_pdf.sha256[:12]}…",
        {"role": "grn", "page_count": grn_pdf.page_count, "sha256": grn_pdf.sha256},
    )

    # ----------------------------------------------------------------- Extract
    gateway = ModelGateway(settings, emit)
    context: dict[str, Any] = {"pair_id": pair_id}

    def extract_role(role: str, pages: list[str]) -> tuple[DocumentExtraction, str, str]:
        try:
            extraction, result = gateway.extract_document(role, pages, context)
        except ExtractionFailed as exc:
            emit("Extract", "stage_failed", str(exc), {"role": role})
            raise PipelineError("Extract", str(exc)) from exc
        _empty_extraction_check(role, extraction)
        return extraction, result.provider, result.model

    emit("Extract", "stage_started", "Model is extracting structured line items with page evidence", {})
    invoice_extraction, inv_provider, inv_model = extract_role("invoice", invoice_pdf.pages)
    emit(
        "Extract",
        "document_extracted",
        f"Invoice extraction returned {len(invoice_extraction.items)} line item(s) via {inv_provider} · {inv_model}",
        {"role": "invoice", "items": len(invoice_extraction.items), "provider": inv_provider, "model": inv_model},
    )
    grn_extraction, grn_provider, grn_model = extract_role("grn", grn_pdf.pages)
    emit(
        "Extract",
        "document_extracted",
        f"GRN extraction returned {len(grn_extraction.items)} line item(s) via {grn_provider} · {grn_model}",
        {"role": "grn", "items": len(grn_extraction.items), "provider": grn_provider, "model": grn_model},
    )

    # ---------------------------------------------------------------- Validate
    emit("Validate", "stage_started", "Validating evidence, quantities, units, and document pairing", {})
    invoice_lines, invoice_evidence, _inv_issues = build_line_items("invoice", invoice_extraction, invoice_pdf.pages)
    grn_lines, grn_evidence, _grn_issues = build_line_items("grn", grn_extraction, grn_pdf.pages)

    invoice_doc = build_document(
        doc_id="doc-invoice",
        role="invoice",
        filename=invoice_filename,
        sha256=invoice_pdf.sha256,
        pages=invoice_pdf.pages,
        provider=inv_provider,
        model=inv_model,
        extraction=invoice_extraction,
        evidence=invoice_evidence,
    )
    grn_doc = build_document(
        doc_id="doc-grn",
        role="grn",
        filename=grn_filename,
        sha256=grn_pdf.sha256,
        pages=grn_pdf.pages,
        provider=grn_provider,
        model=grn_model,
        extraction=grn_extraction,
        evidence=grn_evidence,
    )
    documents = [invoice_doc, grn_doc]
    evidence_lookup = make_evidence_lookup(documents, catalogue)
    check: PairCheckOut = pair_check(invoice_extraction, grn_extraction)

    emit(
        "Validate",
        "validation_summary",
        f"Invoice lines valid: {sum(1 for line in invoice_lines if line.valid)}/{len(invoice_lines)}; "
        f"GRN lines valid: {sum(1 for line in grn_lines if line.valid)}/{len(grn_lines)}; "
        f"pair check: {'passed' if check.valid else 'flagged'}",
        {
            "invoice_lines": len(invoice_lines),
            "grn_lines": len(grn_lines),
            "invoice_valid": sum(1 for line in invoice_lines if line.valid),
            "grn_valid": sum(1 for line in grn_lines if line.valid),
            "pair_check": check.model_dump(mode="json"),
            "invoice_issues": [
                problem.model_dump(mode="json") for line in invoice_lines for problem in line.issues
            ],
            "grn_issues": [problem.model_dump(mode="json") for line in grn_lines for problem in line.issues],
        },
    )
    recovered_lines = [line for line in grn_lines if line.quantity_source == "source_quote"]
    if recovered_lines:
        emit(
            "Validate",
            "quote_recovered",
            f"Recovered GRN quantities from validated source quotes on {len(recovered_lines)} line(s); "
            f"{sum(len(line.quote_corrections) for line in recovered_lines)} model value(s) corrected",
            {
                "lines": [
                    {
                        "grn_line_id": line.id,
                        "product_name": line.product_name,
                        "corrected": [item.model_dump(mode="json") for item in line.quote_corrections],
                    }
                    for line in recovered_lines
                ]
            },
        )

    rows_by_invoice: dict[str, RowOut] = {}

    if not check.valid:
        emit(
            "Validate",
            "pair_flagged",
            "Document pair failed validation; every row is routed to Needs review without comparison.",
            {"issues": [problem.model_dump(mode="json") for problem in check.issues]},
        )
        for invoice_line in invoice_lines:
            rows_by_invoice[invoice_line.id] = build_row(
                invoice_line=invoice_line,
                grn_line=None,
                catalogue=catalogue,
                evidence_lookup=evidence_lookup,
                source="none",
                requires_confirmation=False,
                rationale="Document pair failed validation; no comparison was performed.",
                match_issues=check.issues,
            )
        # Matching and investigation are intentionally skipped.
    else:
        # ------------------------------------------------------------------ Match
        emit("Match", "stage_started", "Running exact SKU, then normalized-name matching", {})
        auto, blocked, blocked_candidates, reserved_grn = _deterministic_matches(invoice_lines, grn_lines)

        for inv_id in sorted(auto, key=lambda key: next(line.index for line in invoice_lines if line.id == key)):
            grn_line, source = auto[inv_id]
            inv_line = next(line for line in invoice_lines if line.id == inv_id)
            rows_by_invoice[inv_id] = build_row(
                invoice_line=inv_line,
                grn_line=grn_line,
                catalogue=catalogue,
                evidence_lookup=evidence_lookup,
                source=source,
                requires_confirmation=False,
            )

        deterministic_events = [
            {
                "invoice_line_id": row.invoice_line_id,
                "grn_line_id": row.grn_line_id,
                "source": row.source,
                "status": row.status,
            }
            for row in rows_by_invoice.values()
        ]
        emit(
            "Match",
            "deterministic_matches",
            f"Deterministic matching paired {len(auto)} row(s); {len(blocked)} row(s) have duplicate/competing candidates",
            {
                "auto_matches": deterministic_events,
                "blocked_rows": len(blocked),
                "reserved_grn_rows": sorted(reserved_grn),
            },
        )

        for inv_id, problems in blocked.items():
            inv_line = next(line for line in invoice_lines if line.id == inv_id)
            rows_by_invoice[inv_id] = build_row(
                invoice_line=inv_line,
                grn_line=None,
                catalogue=catalogue,
                evidence_lookup=evidence_lookup,
                source="none",
                requires_confirmation=False,
                match_issues=problems,
                candidates=blocked_candidates.get(inv_id, []),
                rationale="Deterministic matcher found duplicate or competing rows for the same identifier.",
            )

        # ------------------------------------------------------------- Investigate
        remaining_inv = [
            line
            for line in invoice_lines
            if line.valid and line.id not in auto and line.id not in blocked
        ]
        remaining_grn = [
            line
            for line in grn_lines
            if _grn_is_matchable(line)
            and line.id not in {pair[0].id for pair in auto.values()}
            and line.id not in reserved_grn
        ]
        emit("Investigate", "stage_started", "Bounded investigation for rows without a unique deterministic match", {})

        for inv_line in remaining_inv:
            scored = _fuzzy_candidates(inv_line, remaining_grn, settings.fuzzy_threshold, limit=8)
            candidates = [line for _, line in scored]
            candidate_ids = [line.id for line in candidates]

            if candidates:
                emit(
                    "Investigate",
                    "investigation_started",
                    f"Invoice line {inv_line.index} '{inv_line.product_name}' has {len(candidates)} plausible GRN candidate(s)",
                    {
                        "invoice_line_id": inv_line.id,
                        "candidates": [
                            {"grn_line_id": line.id, "product_name": line.product_name, "score": score}
                            for score, line in scored
                        ],
                        "tool_budget": settings.agent_tool_budget,
                    },
                )
                outcome = investigate_invoice_line(
                    gateway=gateway,
                    invoice_line=inv_line,
                    candidates=candidates,
                    invoice_doc=invoice_doc,
                    grn_doc=grn_doc,
                    catalogue=catalogue,
                    pair_id=pair_id,
                    invoice_index=inv_line.index,
                )
                if outcome.outcome == "proposed" and outcome.grn_line_id:
                    target = next((line for line in candidates if line.id == outcome.grn_line_id), None)
                    if target is not None:
                        rows_by_invoice[inv_line.id] = build_row(
                            invoice_line=inv_line,
                            grn_line=target,
                            catalogue=catalogue,
                            evidence_lookup=evidence_lookup,
                            source="agent",
                            requires_confirmation=True,
                            selected_fact_id=outcome.pack_fact_id,
                            rationale=outcome.rationale,
                            confidence=outcome.confidence,
                            candidates=candidate_ids,
                            investigation_trace=outcome.trace,
                        )
                        remaining_grn = [line for line in remaining_grn if line.id != target.id]
                        emit(
                            "Investigate",
                            "investigation_finished",
                            f"Proposal for invoice line {inv_line.index} awaits reviewer confirmation",
                            {
                                "invoice_line_id": inv_line.id,
                                "outcome": "proposed",
                                "grn_line_id": target.id,
                                "pack_fact_id": outcome.pack_fact_id,
                                "stop_reason": outcome.stop_reason,
                                "tool_calls": sum(1 for step in outcome.trace if step.action in ("search_catalogue", "get_document_excerpt")),
                            },
                        )
                        continue
                rows_by_invoice[inv_line.id] = build_row(
                    invoice_line=inv_line,
                    grn_line=None,
                    catalogue=catalogue,
                    evidence_lookup=evidence_lookup,
                    source="none",
                    requires_confirmation=False,
                    match_issues=[
                        issue(
                            "agent_needs_review",
                            f"Investigation could not establish a supported match ({outcome.stop_reason}): {outcome.rationale}",
                        )
                    ],
                    candidates=candidate_ids,
                    rationale=outcome.rationale,
                    investigation_trace=outcome.trace,
                )
                emit(
                    "Investigate",
                    "investigation_finished",
                    f"Investigation routed invoice line {inv_line.index} to Needs review ({outcome.stop_reason})",
                    {
                        "invoice_line_id": inv_line.id,
                        "outcome": "needs_review",
                        "stop_reason": outcome.stop_reason,
                        "rationale": outcome.rationale,
                        "tool_calls": sum(1 for step in outcome.trace if step.action in ("search_catalogue", "get_document_excerpt")),
                    },
                )
                continue

            # No plausible candidate: absence can only become Not on GRN after a complete,
            # source-valid GRN extraction. A missing quantity on another row does not hide its
            # product identity, so only identity/evidence failures block absence confirmation.
            grn_identities_valid = bool(grn_lines) and all(
                line.product_name
                and not any(problem.code in IDENTITY_BLOCKING_CODES for problem in line.issues)
                for line in grn_lines
            )
            tokens = absence_scan_tokens(inv_line.product_name)
            hits = raw_text_mentions(grn_pdf.pages, tokens)
            absence_issues: list[Issue] = []
            if not grn_identities_valid:
                absence_issues.append(
                    issue(
                        "absence_unverified",
                        "Product has no matched GRN candidate, but some GRN rows lack validated product/evidence fields; absence cannot be confirmed.",
                    )
                )
            if hits:
                absence_issues.append(
                    issue(
                        "absence_challenged",
                        "Product has no extracted candidate, but its distinctive token(s) appear in the GRN raw text: "
                        + ", ".join(hits),
                    )
                )
            rows_by_invoice[inv_line.id] = build_row(
                invoice_line=inv_line,
                grn_line=None,
                catalogue=catalogue,
                evidence_lookup=evidence_lookup,
                source="none",
                requires_confirmation=False,
                match_issues=absence_issues,
                rationale=(
                    "No candidate passed the fuzzy threshold; raw GRN text scan also found none of the distinctive product tokens."
                    if not absence_issues
                    else None
                ),
                is_absence=True,
            )
            emit(
                "Investigate",
                "absence_checked",
                f"Invoice line {inv_line.index} has no GRN candidate; checked complete GRN and raw-text tokens → {rows_by_invoice[inv_line.id].status}",
                {
                    "invoice_line_id": inv_line.id,
                    "status": rows_by_invoice[inv_line.id].status,
                    "tokens_checked": tokens,
                    "raw_text_hits": hits,
                    "grn_identities_valid": grn_identities_valid,
                },
            )

        # Invalid invoice rows still need to be visible and reviewable.
        for inv_line in invoice_lines:
            if inv_line.id in rows_by_invoice:
                continue
            available_grn = [
                line
                for line in grn_lines
                if _grn_is_matchable(line)
                and line.id not in {pair[0].id for pair in auto.values()}
                and line.id not in reserved_grn
            ]
            candidates = [line.id for _, line in _fuzzy_candidates(inv_line, available_grn, 0.34, limit=8)]
            rows_by_invoice[inv_line.id] = build_row(
                invoice_line=inv_line,
                grn_line=None,
                catalogue=catalogue,
                evidence_lookup=evidence_lookup,
                source="none",
                requires_confirmation=False,
                candidates=candidates,
                rationale="Invoice extraction failed deterministic validation for this line.",
            )

    # --------------------------------------------------------------- Calculate
    emit("Calculate", "stage_started", "Calculating deterministic differences and statuses", {})
    provider_label = "+".join(gateway.providers_used) or gateway.primary.name
    model_label = ", ".join(gateway.models_used) or gateway.primary.model
    report = ReportOut(
        pair_check=check,
        rows=[rows_by_invoice[line.id] for line in invoice_lines if line.id in rows_by_invoice],
        unmatched_grn=_initial_unmatched(grn_lines),
        summary={"total": 0, "matched": 0, "short": 0, "over_received": 0, "needs_review": 0, "not_on_grn": 0, "reviewable": 0},  # type: ignore[arg-type]
        catalogue_version=catalogue.version,
        catalogue_pack_facts=catalogue_pack_facts(catalogue),
        provider=provider_label,
        model=model_label,
        cloud_used=gateway.cloud_used,
        prompt_versions={"extraction": EXTRACTION_PROMPT_VERSION, "investigation": AGENT_PROMPT_VERSION},
        grn_lines=grn_lines,
    )
    refresh_report(report)
    emit(
        "Calculate",
        "report_ready",
        f"Report ready: {report.summary.matched} matched, {report.summary.short} short, "
        f"{report.summary.over_received} over-received, {report.summary.needs_review} needs review, "
        f"{report.summary.not_on_grn} not on GRN",
        {"summary": report.summary.model_dump(mode="json"), "provider": report.provider, "model": report.model},
    )
    return PipelineResult(invoice_document=invoice_doc, grn_document=grn_doc, report=report)
