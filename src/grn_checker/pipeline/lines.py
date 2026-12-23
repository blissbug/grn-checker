from __future__ import annotations

from ..evidence import (
    build_document_evidence,
    is_line_boundary_span,
    product_tokens_present,
    unique_complete_source_line,
    validate_line_quantities,
)
from ..normalize import issue
from ..quote_fields import looks_like_labelled_grn_row, parse_labelled_grn_quantities
from ..schemas import (
    DocRole,
    DocumentExtraction,
    DocumentOut,
    Evidence,
    Issue,
    LineItemOut,
    QuoteCorrection,
)
from ..units import unit_info


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _problem_code(message: str, role: str) -> str:
    lowered = message.lower()
    if "invoice quantity must be greater" in lowered:
        return "invoice_quantity_not_positive"
    if "grn received quantity cannot" in lowered:
        return "grn_quantity_negative"
    if "accepted quantity cannot" in lowered:
        return "accepted_quantity_negative"
    if "rejected quantity cannot" in lowered:
        return "rejected_quantity_negative"
    if "not present in the quoted" in lowered:
        return "value_not_in_quote"
    if "accepted quantity exceeds" in lowered:
        return "accepted_exceeds_received"
    if "accepted plus rejected" in lowered:
        return "accepted_rejected_exceeds_received"
    if "pack size must" in lowered:
        return "pack_size_invalid"
    if lowered.startswith("unit '"):
        return "unit_not_in_quote"
    return "line_validation"


def build_line_items(
    role: DocRole,
    extraction: DocumentExtraction,
    pages: list[str],
) -> tuple[list[LineItemOut], list[Evidence], list[Issue]]:
    prefix = "inv" if role == "invoice" else "grn"
    all_issues: list[Issue] = []
    evidence_list: list[Evidence] = []
    line_items: list[LineItemOut] = []

    for index, item in enumerate(extraction.items, start=1):
        line_id = f"{prefix}-{index}"
        evidence_id = f"ev-{prefix}-{index}"
        problems: list[Issue] = []

        product_name = _clean(item.product_name)
        sku = _clean(item.sku)
        unit = _clean(item.unit)
        source_quote = _clean(item.source_quote)
        pack_base_unit = _clean(item.pack_base_unit)
        quantity = item.quantity
        accepted = item.accepted_quantity
        rejected = item.rejected_quantity
        pack_size = item.pack_size

        if product_name is None:
            problems.append(issue("product_name_missing", f"{role.upper()} line {index} has no product description.", "product_name"))

        if item.source_page is None:
            problems.append(issue("source_page_missing", f"{role.upper()} line {index} has no source page.", "source_page"))
        elif item.source_page < 1 or item.source_page > len(pages):
            problems.append(
                issue(
                    "source_page_invalid",
                    f"{role.upper()} line {index} cites page {item.source_page}, but the document has {len(pages)} page(s).",
                    "source_page",
                )
            )

        if source_quote is None:
            problems.append(issue("source_quote_missing", f"{role.upper()} line {index} has no source quote.", "source_quote"))

        evidence = build_document_evidence(
            evidence_id=evidence_id,
            role=role,
            line_number=index,
            page=item.source_page,
            quote=source_quote,
            pages=pages,
        )
        evidence_list.append(evidence)
        quote_complete_span = False
        if source_quote and not evidence.valid and item.source_page and 1 <= item.source_page <= len(pages):
            problems.append(
                issue(
                    "source_quote_not_found",
                    f"{role.upper()} line {index} quote could not be found verbatim on page {item.source_page}.",
                    "source_quote",
                )
            )
        if (
            evidence.valid
            and evidence.page is not None
            and evidence.start is not None
            and evidence.end is not None
        ):
            quote_complete_span = is_line_boundary_span(pages[evidence.page - 1], evidence.start, evidence.end)
            if not quote_complete_span:
                problems.append(
                    issue(
                        "source_quote_incomplete",
                        f"{role.upper()} line {index} quoted text only covers part of a source line; "
                        "the complete source row is required.",
                        "source_quote",
                    )
                )

        if evidence.valid and product_name and not product_tokens_present(product_name, evidence.quote):
            problems.append(
                issue(
                    "product_not_in_quote",
                    f"{role.upper()} line {index} quoted text does not mention enough of the product description.",
                    "source_quote",
                )
            )

        quantity_source = "model"
        quote_corrections: list[QuoteCorrection] = []
        if (
            role == "grn"
            and evidence.valid
            and quote_complete_span
            and evidence.page is not None
            and evidence.start is not None
            and evidence.end is not None
            and product_name
            and product_tokens_present(product_name, evidence.quote)
        ):
            source_row = unique_complete_source_line(
                pages[evidence.page - 1], evidence.start, evidence.end
            )
            parsed = parse_labelled_grn_quantities(source_row) if source_row is not None else None
            if parsed is not None:
                for field_name, model_value, quote_value in (
                    ("quantity", quantity, parsed.received),
                    ("accepted_quantity", accepted, parsed.accepted),
                    ("rejected_quantity", rejected, parsed.rejected),
                ):
                    if model_value != quote_value:
                        quote_corrections.append(
                            QuoteCorrection(
                                field=field_name, model_value=model_value, quote_value=quote_value
                            )
                        )
                quantity = parsed.received
                accepted = parsed.accepted
                rejected = parsed.rejected
                quantity_source = "source_quote"
            elif looks_like_labelled_grn_row(evidence.quote):
                problems.append(
                    issue(
                        "quote_quantities_unresolved",
                        f"GRN line {index} has explicit received/accepted/rejected labels, but one complete "
                        "source row could not be parsed confidently; keeping the line for review.",
                        "source_quote",
                    )
                )

        if role == "invoice":
            if accepted is not None or rejected is not None:
                problems.append(
                    issue(
                        "invoice_acceptance_fields_unexpected",
                        f"Invoice line {index} returned accepted/rejected quantities; invoices only carry invoiced quantities.",
                    )
                )
                accepted = None
                rejected = None
            if quantity is None:
                problems.append(issue("invoice_quantity_missing", f"Invoice line {index} has no invoiced quantity.", "quantity"))
        else:
            if quantity is None and accepted is None:
                problems.append(
                    issue(
                        "grn_quantity_missing",
                        f"GRN line {index} has no usable received or accepted quantity; it cannot be calculated.",
                        "quantity",
                    )
                )

        if unit is None:
            problems.append(issue("unit_missing", f"{role.upper()} line {index} has no unit of measure.", "unit"))
        elif unit_info(unit).kind is None:
            problems.append(issue("unit_unrecognised", f"{role.upper()} line {index} unit '{unit}' is not recognised.", "unit"))

        has_pack_size = pack_size is not None
        has_pack_base = pack_base_unit is not None
        if has_pack_size != has_pack_base:
            problems.append(
                issue(
                    "pack_evidence_incomplete",
                    f"{role.upper()} line {index} states only part of a pack conversion; both pack size and base unit are needed.",
                    "pack_size",
                )
            )
        elif has_pack_size:
            if pack_size is not None and pack_size <= 0:
                problems.append(issue("pack_size_invalid", f"{role.upper()} line {index} pack size must be greater than zero.", "pack_size"))
            base_info = unit_info(pack_base_unit)
            if base_info.kind != "count":
                problems.append(
                    issue(
                        "pack_evidence_invalid",
                        f"{role.upper()} line {index} pack base unit '{pack_base_unit}' is not a recognised count unit.",
                        "pack_base_unit",
                    )
                )
            if unit_info(unit).kind != "pack":
                problems.append(
                    issue(
                        "pack_evidence_not_applicable",
                        f"{role.upper()} line {index} states a pack conversion, but its unit '{unit}' is not a pack unit.",
                        "pack_size",
                    )
                )

        if evidence.valid:
            checked_unit = unit if unit and unit_info(unit).kind is not None else None
            for text in validate_line_quantities(
                role=role,
                quote=evidence.quote,
                quantity=quantity,
                accepted_quantity=accepted,
                rejected_quantity=rejected,
                pack_size=pack_size,
                unit=checked_unit,
            ):
                code = _problem_code(text, role)
                # Pack fields already produced explicit issues; avoid duplicate pack-size messages.
                if code == "pack_size_invalid" and any(p.code == "pack_size_invalid" for p in problems):
                    continue
                problems.append(issue(code, f"{role.upper()} line {index}: {text}"))

        # Deduplicate problems by code/message.
        deduped: list[Issue] = []
        seen: set[tuple[str, str]] = set()
        for problem in problems:
            key = (problem.code, problem.message)
            if key not in seen:
                seen.add(key)
                deduped.append(problem)

        effective_quantity = quantity if role == "invoice" else (accepted if accepted is not None else quantity)
        line = LineItemOut(
            id=line_id,
            role=role,
            index=index,
            product_name=product_name,
            sku=sku,
            quantity=quantity,
            effective_quantity=effective_quantity,
            accepted_quantity=accepted if role == "grn" else None,
            rejected_quantity=rejected if role == "grn" else None,
            unit=unit,
            accepted_unit=unit if role == "grn" and accepted is not None else None,
            pack_size=pack_size,
            pack_base_unit=pack_base_unit,
            source_page=item.source_page,
            source_quote=source_quote,
            evidence_id=evidence_id,
            quantity_source=quantity_source,
            quote_corrections=quote_corrections,
            valid=not deduped,
            issues=deduped,
        )
        line_items.append(line)
        all_issues.extend(deduped)

    return line_items, evidence_list, all_issues


def build_document(
    *,
    doc_id: str,
    role: DocRole,
    filename: str,
    sha256: str,
    pages: list[str],
    provider: str | None,
    model: str | None,
    extraction: DocumentExtraction | None,
    evidence: list[Evidence],
) -> DocumentOut:
    from ..reconcile import evidence_out

    return DocumentOut(
        id=doc_id,
        role=role,
        filename=filename,
        sha256=sha256,
        page_count=len(pages),
        pages=pages,
        provider=provider,
        model=model,
        extraction=extraction,
        evidence=[evidence_out(item) for item in evidence],
    )
