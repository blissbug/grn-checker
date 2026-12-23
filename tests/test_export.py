from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import pytest

from grn_checker.catalogue import Catalogue
from grn_checker.export import CSV_COLUMNS, csv_filename, report_to_csv, row_to_csv_record
from grn_checker.reconcile import (
    build_row,
    catalogue_pack_facts,
    finalize_row,
    refresh_report,
)
from grn_checker.schemas import (
    EvidenceOut,
    PairCheckOut,
    ReportOut,
    RowOut,
    RunDetailOut,
    SummaryOut,
)
from tests.helpers import expected_for, grn_line, inv_line

SONY = "Sony Alpha ZV-E10 Mirrorless Kit 16-50"
BELKIN = "Belkin MagSafe 3-in-1 Wireless Charger"
NOW = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC).isoformat()


def _evidence() -> dict[str, EvidenceOut]:
    items = []
    for role, prefix in (("invoice", "inv"), ("grn", "grn")):
        for number in range(1, 9):
            items.append(
                EvidenceOut(
                    id=f"ev-{prefix}-{number}",
                    source_type="document",
                    role=role,  # type: ignore[arg-type]
                    label=f"{'Invoice' if role == 'invoice' else 'GRN'} line {number}",
                    page=1,
                    quote=f"{role} quote {number}",
                    valid=True,
                )
            )
    items.append(
        EvidenceOut(
            id="ev-cat-pack-sony-zve10-carton",
            source_type="catalogue",
            role="catalogue",
            label="Catalogue pack fact",
            page=None,
            quote="1 carton = 5 pcs",
            valid=True,
            catalogue_fact_id="pack-sony-zve10-carton",
        )
    )
    return {item.id: item for item in items}


def _row(inv, grn, catalogue: Catalogue, **kwargs) -> RowOut:
    lookup = _evidence()
    return build_row(
        invoice_line=inv,
        grn_line=grn,
        catalogue=catalogue,
        evidence_lookup=lookup,
        source=kwargs.pop("source", "exact_name" if grn is not None else "none"),
        requires_confirmation=kwargs.pop("requires_confirmation", False),
        **kwargs,
    )


def _sample_rows(catalogue: Catalogue) -> list[RowOut]:
    matched = _row(inv_line(1, "Widget A", 10), grn_line(1, "Widget A", 10, accepted_quantity=10, rejected_quantity=0), catalogue)
    short = _row(
        inv_line(2, "Widget B", 9),
        grn_line(2, "Widget B", 7, accepted_quantity=6, rejected_quantity=1),
        catalogue,
    )
    over = _row(inv_line(3, "Widget C", 4), grn_line(3, "Widget C", 6), catalogue)
    unresolved_pack = _row(
        inv_line(4, BELKIN, 6, unit="pcs"),
        grn_line(4, BELKIN, 2, unit="cartons"),
        catalogue,
    )
    absence = _row(inv_line(5, "Widget E", 1), None, catalogue, is_absence=True)
    rejected = _row(inv_line(6, "Widget F", 5), grn_line(6, "Widget F", 5), catalogue)
    rejected.decision_state = "rejected"
    finalize_row(rejected)
    pending = _row(
        inv_line(7, SONY, 10, unit="pcs"),
        grn_line(7, SONY, 2, unit="cartons"),
        catalogue,
        source="agent",
        requires_confirmation=True,
        selected_fact_id="pack-sony-zve10-carton",
        rationale="Catalogue fact supports 2 cartons.",
        confidence=0.9,
    )
    return [matched, short, over, unresolved_pack, absence, rejected, pending]


def _report(rows: list[RowOut], catalogue: Catalogue) -> ReportOut:
    report = ReportOut(
        pair_check=PairCheckOut(valid=True, supplier_match=True, invoice_reference_match=True),
        rows=list(rows),
        unmatched_grn=[],
        summary=SummaryOut(
            total=0, matched=0, short=0, over_received=0, needs_review=0, not_on_grn=0, reviewable=0
        ),
        catalogue_version=catalogue.version,
        catalogue_pack_facts=catalogue_pack_facts(catalogue),
        provider="replay",
        model="deterministic-fixture-replay",
    )
    refresh_report(report)
    return report


def _detail(report: ReportOut | None, *, sample_id: str | None = "pair 04", run_id: str = "run-1") -> RunDetailOut:
    return RunDetailOut(
        id=run_id,
        created_at=NOW,
        updated_at=NOW,
        status="completed",
        sample_id=sample_id,
        provider="replay",
        model="deterministic-fixture-replay",
        report=report,
    )


def _parse(body: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(body.lstrip("\ufeff")))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


# ------------------------------------------------------------------ row records
def test_row_to_csv_record_computed_status(catalogue: Catalogue) -> None:
    rows = {row.invoice_line.index: row for row in _sample_rows(catalogue)}
    record = row_to_csv_record(rows[2])
    assert list(record) == CSV_COLUMNS
    assert record["invoice_line"] == 2
    assert record["invoice_product"] == "Widget B"
    assert record["invoice_sku"] == ""
    assert record["invoiced_quantity"] == "9"
    assert record["invoice_unit"] == "pcs"
    assert record["grn_line"] == 2
    assert record["grn_product"] == "Widget B"
    assert record["grn_sku"] == ""
    assert record["received_quantity"] == "7"
    assert record["accepted_quantity"] == "6"
    assert record["rejected_quantity"] == "1"
    assert record["grn_unit"] == "pcs"
    assert record["invoiced_base"] == "9"
    assert record["received_base"] == "6"
    assert record["base_unit"] == "pcs"
    assert record["difference"] == "-3"
    assert record["status"] == "Short"
    assert record["status_detail"] == "Short by 3 pcs"
    assert record["pairing_source"] == "exact_name"
    assert record["decision_state"] == "auto"
    assert record["evidence_references"] == "Invoice line 2 (p.1): invoice quote 2 | GRN line 2 (p.1): grn quote 2"


def test_row_to_csv_record_unresolved_rows_have_no_numeric_difference_or_base(catalogue: Catalogue) -> None:
    rows = {row.invoice_line.index: row for row in _sample_rows(catalogue)}

    unresolved = row_to_csv_record(rows[4])
    assert unresolved["status"] == "Needs review"
    assert unresolved["difference"] == ""
    assert unresolved["invoiced_base"] == ""
    assert unresolved["received_base"] == ""
    assert unresolved["base_unit"] == ""
    assert "No pack size evidence for GRN unit 'cartons'" in unresolved["status_detail"]
    # Load-bearing quantities stay visible even though the row is unresolved.
    assert unresolved["grn_line"] == 4
    assert unresolved["received_quantity"] == "2"
    assert unresolved["accepted_quantity"] == ""
    assert unresolved["rejected_quantity"] == ""
    assert unresolved["grn_unit"] == "cartons"
    assert unresolved["invoiced_quantity"] == "6"

    absence = row_to_csv_record(rows[5])
    assert absence["status"] == "Not on GRN"
    assert absence["difference"] == "" and absence["invoiced_base"] == "" and absence["received_base"] == ""
    assert absence["grn_line"] == "" and absence["grn_product"] == "" and absence["received_quantity"] == ""
    assert absence["grn_unit"] == ""
    assert absence["invoiced_quantity"] == "1"
    assert absence["status_detail"] == "Absent after GRN completeness check"
    assert absence["evidence_references"].startswith("Invoice line 5 (p.1): invoice quote 5")

    rejected = row_to_csv_record(rows[6])
    assert rejected["status"] == "Needs review"
    assert rejected["difference"] == "" and rejected["invoiced_base"] == ""
    assert rejected["decision_state"] == "rejected"
    # Rejected rows show no GRN pairing even though the line reference is retained internally.
    assert rejected["grn_line"] == "" and rejected["grn_product"] == "" and rejected["received_quantity"] == ""
    assert rejected["status_detail"] == "Reviewer rejected the proposed pairing; row stays unresolved."

    pending = row_to_csv_record(rows[7])
    assert pending["status"] == "Needs review"
    assert pending["difference"] == "" and pending["invoiced_base"] == "" and pending["received_base"] == ""
    assert pending["grn_line"] == 7 and pending["received_quantity"] == "2" and pending["grn_unit"] == "cartons"
    assert pending["decision_state"] == "pending"
    assert pending["pairing_source"] == "agent"
    assert (
        "catalogue pack-sony-zve10-carton: 1 carton = 5 pcs" in pending["evidence_references"]
    ), pending["evidence_references"]
    assert "GRN line 7 (p.1): grn quote 7" in pending["evidence_references"]


def test_row_to_csv_record_marks_invalid_and_pageless_evidence(catalogue: Catalogue) -> None:
    row = _sample_rows(catalogue)[0]
    row.evidence = [
        EvidenceOut(
            id="ev-bad",
            source_type="document",
            role="invoice",
            label="Invoice line 1",
            page=None,
            quote="garbled",
            valid=False,
        ),
        EvidenceOut(
            id="ev-cat",
            source_type="catalogue",
            role="catalogue",
            label="ignored label",
            page=None,
            quote="1 carton = 5 pcs",
            valid=False,
            catalogue_fact_id="pack-sony-zve10-carton",
        ),
    ]
    record = row_to_csv_record(row)
    assert record["evidence_references"] == (
        "Invoice line 1 (page ?): garbled [INVALID EVIDENCE] | catalogue pack-sony-zve10-carton: 1 carton = 5 pcs"
    )


# ------------------------------------------------------------------ full CSV
def test_report_to_csv_bom_header_order_and_escaping(catalogue: Catalogue) -> None:
    report = _report(_sample_rows(catalogue), catalogue)
    body = report_to_csv(_detail(report))
    assert body.startswith("\ufeff")
    header, records = _parse(body)
    assert header == CSV_COLUMNS
    assert len(records) == len(report.rows) == 7
    # Row order follows the deterministic report sort: Short, Needs review, Not on GRN, Over-received, Matched.
    assert [record["status"] for record in records] == [
        "Short",
        "Needs review",
        "Needs review",
        "Needs review",
        "Not on GRN",
        "Over-received",
        "Matched",
    ]
    assert [record["invoice_line"] for record in records] == ["2", "4", "6", "7", "5", "3", "1"]
    assert records[0]["difference"] == "-3"
    for record in records:
        if record["status"] == "Needs review":
            assert record["difference"] == ""
            assert record["invoiced_base"] == "" and record["received_base"] == ""
            assert record["base_unit"] == ""
        elif record["status"] == "Not on GRN":
            assert record["difference"] == ""
        else:
            assert record["difference"] != ""
            assert record["invoiced_base"] != "" and record["received_base"] != ""
            assert record["base_unit"] == "pcs"


def test_report_to_csv_quotes_commas_newlines_and_unicode(catalogue: Catalogue) -> None:
    inv = inv_line(1, 'Widget, "Pro" 2-pack\nline two', 2.5, unit="bottles")
    grn = grn_line(1, "Widget, Pro", 1.25, unit="bottles")
    row = _row(inv, grn, catalogue)
    report = _report([row], catalogue)
    body = report_to_csv(_detail(report))
    header, records = _parse(body)
    assert records[0]["invoice_product"] == 'Widget, "Pro" 2-pack\nline two'
    assert records[0]["invoiced_quantity"] == "2.5"
    assert records[0]["received_quantity"] == "1.25"
    assert records[0]["base_unit"] == "bottles"
    assert records[0]["difference"] == "-1.25"
    assert records[0]["status"] == "Short"
    assert records[0]["status_detail"] == "Short by 1.25 bottles"
    # Re-parse to be sure quoting round-tripped.
    assert len(records) == 1 and header == CSV_COLUMNS


def test_report_to_csv_requires_report() -> None:
    detail = _detail(None)
    with pytest.raises(ValueError) as exc:
        report_to_csv(detail)
    assert "no completed report" in str(exc.value)


def test_csv_filename_variants() -> None:
    report = ReportOut(
        pair_check=PairCheckOut(valid=True),
        rows=[],
        unmatched_grn=[],
        summary=SummaryOut(
            total=0, matched=0, short=0, over_received=0, needs_review=0, not_on_grn=0, reviewable=0
        ),
    )
    assert csv_filename(_detail(report, sample_id="pair 04 pack")) == "grn-check-pair_04_pack.csv"
    assert csv_filename(_detail(report, sample_id=None, run_id="run-abc")) == "grn-check-run-abc.csv"
    assert csv_filename(_detail(report, sample_id="", run_id="run-xyz")) == "grn-check-run-xyz.csv"


def test_report_to_csv_from_replay_pair_04_keeps_unresolved_rows_blank(
    replay_results, fixtures_dir
) -> None:
    report = replay_results["pair_04_pack_conversion"].report
    detail = _detail(report, sample_id="pair_04_pack_conversion")
    body = report_to_csv(detail)
    header, records = _parse(body)
    assert header == CSV_COLUMNS
    expected = expected_for(fixtures_dir, "pair_04_pack_conversion")
    assert len(records) == len(expected["rows"]) == 6
    by_invoice = {int(record["invoice_line"]): record for record in records}

    sony = by_invoice[2]
    assert sony["status"] == "Needs review"
    assert sony["difference"] == "" and sony["invoiced_base"] == "" and sony["received_base"] == ""
    assert sony["decision_state"] == "pending"
    assert sony["received_quantity"] == "2" and sony["accepted_quantity"] == "2"
    assert sony["grn_unit"] == "cartons"
    assert "catalogue pack-sony-zve10-carton: 1 carton = 5 pcs" in sony["evidence_references"]

    wd = by_invoice[4]
    assert wd["status"] == "Needs review" and wd["difference"] == ""
    assert wd["received_quantity"] == "1" and wd["grn_unit"] == "carton"
    assert wd["accepted_quantity"] == "1" and wd["rejected_quantity"] == "0"
    assert "catalogue" not in wd["evidence_references"]

    short = by_invoice[1]
    assert short["status"] == "Short" and short["difference"] == "-2"
    assert short["received_quantity"] == "7" and short["accepted_quantity"] == "7"
    assert short["invoiced_base"] == "9" and short["received_base"] == "7" and short["base_unit"] == "pcs"

    over = by_invoice[3]
    assert over["status"] == "Over-received" and over["difference"] == "2"
    assert over["invoiced_base"] == "4" and over["received_base"] == "6"

    for index in (5, 6):
        matched = by_invoice[index]
        assert matched["status"] == "Matched" and matched["difference"] == "0"
        assert matched["invoiced_base"] == matched["received_base"] and matched["base_unit"] == "pcs"


def test_report_to_csv_for_invalid_pair_still_exports_unresolved_rows(replay_results) -> None:
    report = replay_results["pair_09_supplier_mismatch"].report
    body = report_to_csv(_detail(report, sample_id="pair_09_supplier_mismatch"))
    _, records = _parse(body)
    assert len(records) == 4
    for record in records:
        assert record["status"] == "Needs review"
        assert record["difference"] == ""
        assert record["grn_line"] == ""
        assert record["invoiced_base"] == "" and record["received_base"] == ""
