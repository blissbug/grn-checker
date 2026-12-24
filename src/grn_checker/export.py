from __future__ import annotations

import csv
import io
from typing import Any

from .reconcile import format_number
from .schemas import RowOut, RunDetailOut

CSV_COLUMNS = [
    "report_state",
    "invoice_line",
    "invoice_product",
    "invoice_sku",
    "invoiced_quantity",
    "invoice_unit",
    "grn_line",
    "grn_product",
    "grn_sku",
    "received_quantity",
    "accepted_quantity",
    "rejected_quantity",
    "manual_quantity",
    "manual_quantity_unit",
    "manual_quantity_reason",
    "grn_unit",
    "invoiced_base",
    "received_base",
    "base_unit",
    "difference",
    "status",
    "status_detail",
    "pairing_source",
    "decision_state",
    "evidence_references",
]


def _number(value: float | None) -> str:
    return "" if value is None else format_number(value)


def _quantity(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:g}"


def _evidence_refs(row: RowOut) -> str:
    refs: list[str] = []
    for ev in row.evidence:
        if ev.source_type == "catalogue":
            refs.append(f"catalogue {ev.catalogue_fact_id or ev.id}: {ev.quote}")
        else:
            page = f"p.{ev.page}" if ev.page is not None else "page ?"
            flag = "" if ev.valid else " [INVALID EVIDENCE]"
            refs.append(f"{ev.label} ({page}): {ev.quote}{flag}")
    return " | ".join(refs)


def row_to_csv_record(row: RowOut, *, report_state: str = "") -> dict[str, Any]:
    inv = row.invoice_line
    grn = row.grn_line if row.pairing_state != "none" else None
    computed = row.status in ("Matched", "Short", "Over-received")
    return {
        "report_state": report_state,
        "invoice_line": inv.index,
        "invoice_product": inv.product_name or "",
        "invoice_sku": inv.sku or "",
        "invoiced_quantity": _quantity(inv.quantity),
        "invoice_unit": inv.unit or "",
        "grn_line": (grn.index if grn is not None else ""),
        "grn_product": (grn.product_name or "") if grn is not None else "",
        "grn_sku": (grn.sku or "") if grn is not None else "",
        "received_quantity": _quantity(grn.quantity) if grn is not None else "",
        "accepted_quantity": _quantity(grn.accepted_quantity) if grn is not None else "",
        "rejected_quantity": _quantity(grn.rejected_quantity) if grn is not None else "",
        "manual_quantity": _quantity(row.manual_quantity.quantity) if row.manual_quantity else "",
        "manual_quantity_unit": row.manual_quantity.unit if row.manual_quantity else "",
        "manual_quantity_reason": row.manual_quantity.reason if row.manual_quantity else "",
        "grn_unit": (grn.unit or "") if grn is not None else "",
        "invoiced_base": _number(row.invoiced_base) if computed else "",
        "received_base": _number(row.received_base) if computed else "",
        "base_unit": (row.base_label or "") if computed else "",
        "difference": _number(row.difference) if computed and row.difference is not None else "",
        "status": row.status,
        "status_detail": row.status_phrase.detail or "",
        "pairing_source": row.source,
        "decision_state": row.decision_state,
        "evidence_references": _evidence_refs(row),
    }


def report_to_csv(detail: RunDetailOut) -> str:
    if detail.report is None:
        raise ValueError("Run has no completed report to export.")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    report_state = "draft" if not detail.report.pair_check.valid or any(
        row.status == "Needs review" for row in detail.report.rows
    ) else "no pending decisions"
    for row in detail.report.rows:
        writer.writerow(row_to_csv_record(row, report_state=report_state))
    # UTF-8 BOM keeps Excel happy while remaining readable UTF-8.
    return "\ufeff" + buffer.getvalue()


def csv_filename(detail: RunDetailOut) -> str:
    base = (detail.sample_id or detail.id or "report").replace(" ", "_")
    draft = detail.report is not None and (
        not detail.report.pair_check.valid or any(row.status == "Needs review" for row in detail.report.rows)
    )
    return f"grn-check-{base}{'-draft' if draft else ''}.csv"
