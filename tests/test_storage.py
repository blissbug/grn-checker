from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from grn_checker.catalogue import Catalogue
from grn_checker.reconcile import (
    build_row,
    catalogue_pack_facts,
    make_evidence_lookup,
    refresh_report,
)
from grn_checker.schemas import (
    DocumentExtraction,
    DocumentOut,
    EvidenceOut,
    ExtractedLine,
    PairCheckOut,
    ReportOut,
    SummaryOut,
)
from grn_checker.storage import Storage
from tests.helpers import grn_line, inv_line


def _documents() -> tuple[DocumentOut, DocumentOut]:
    inv_ev = EvidenceOut(
        id="ev-inv-1",
        source_type="document",
        role="invoice",
        label="Invoice line 1",
        page=1,
        quote="Widget Pro 10 pcs",
        context_before="INVOICE",
        context_after="Total",
        valid=True,
    )
    grn_ev = EvidenceOut(
        id="ev-grn-1",
        source_type="document",
        role="grn",
        label="GRN line 1",
        page=1,
        quote="Widget Pro 8 pcs",
        valid=True,
    )
    invoice_doc = DocumentOut(
        id="doc-invoice",
        role="invoice",
        filename="invoice.pdf",
        sha256="a" * 64,
        page_count=1,
        pages=["INVOICE\nWidget Pro 10 pcs"],
        provider="replay",
        model="replay-model",
        extraction=DocumentExtraction(
            document_role="invoice",
            document_number="INV-1",
            supplier_name="Supplier",
            items=[
                ExtractedLine(
                    product_name="Widget Pro",
                    quantity=10,
                    unit="pcs",
                    source_page=1,
                    source_quote="Widget Pro 10 pcs",
                )
            ],
        ),
        evidence=[inv_ev],
    )
    grn_doc = DocumentOut(
        id="doc-grn",
        role="grn",
        filename="grn.pdf",
        sha256="b" * 64,
        page_count=1,
        pages=["GRN\nWidget Pro 8 pcs"],
        provider="replay",
        model="replay-model",
        extraction=DocumentExtraction(
            document_role="grn",
            document_number="GRN-1",
            supplier_name="Supplier",
            referenced_invoice_number="INV-1",
            items=[
                ExtractedLine(
                    product_name="Widget Pro",
                    quantity=8,
                    unit="pcs",
                    source_page=1,
                    source_quote="Widget Pro 8 pcs",
                )
            ],
        ),
        evidence=[grn_ev],
    )
    return invoice_doc, grn_doc


def _report_and_docs(catalogue: Catalogue) -> tuple[list[DocumentOut], ReportOut]:
    invoice_doc, grn_doc = _documents()
    docs = [invoice_doc, grn_doc]
    lookup = make_evidence_lookup(docs, catalogue)
    paired_grn = grn_line(1, "Widget Pro", 8, unit="pcs", evidence_id="ev-grn-1")
    unused_grn = grn_line(2, "Unused Item", 3, unit="pcs", evidence_id="ev-grn-2")
    invoice_line = inv_line(1, "Widget Pro", 10, unit="pcs", evidence_id="ev-inv-1")
    row = build_row(
        invoice_line=invoice_line,
        grn_line=paired_grn,
        catalogue=catalogue,
        evidence_lookup=lookup,
        source="exact_name",
        requires_confirmation=False,
    )
    report = ReportOut(
        pair_check=PairCheckOut(valid=True, supplier_match=True, invoice_reference_match=True),
        rows=[row],
        unmatched_grn=[],
        summary=SummaryOut(
            total=0, matched=0, short=0, over_received=0, needs_review=0, not_on_grn=0, reviewable=0
        ),
        catalogue_version=catalogue.version,
        catalogue_pack_facts=catalogue_pack_facts(catalogue),
        provider="replay",
        model="deterministic-fixture-replay",
        prompt_versions={"extraction": "extract-v3", "investigation": "investigate-v1"},
        grn_lines=[paired_grn, unused_grn],
    )
    refresh_report(report)
    return docs, report


def _fetch(db_path: Path, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


# ------------------------------------------------------------------ basics
def test_storage_initialises_directories_and_schema(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "data")
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "data" / "runs").is_dir()
    assert storage.db_path.exists()
    tables = {
        row["name"]
        for row in _fetch(
            storage.db_path, "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    assert {
        "runs",
        "run_events",
        "review_events",
        "documents",
        "evidence",
        "line_items",
        "proposals",
        "reconciliation_rows",
    }.issubset(tables)


def test_save_pdf_stores_bytes_under_run_directory(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "data")
    path = storage.save_pdf("run-abc", "invoice", b"%PDF-1.4 invoice", "Upload.PDF")
    saved = Path(path)
    assert saved.exists()
    assert saved.name == "invoice.pdf"
    assert saved.parent == storage.data_dir / "runs" / "run-abc"
    assert saved.read_bytes() == b"%PDF-1.4 invoice"

    grn_path = Path(storage.save_pdf("run-abc", "grn", b"%PDF-1.4 grn", "goods.pdf"))
    assert grn_path.name == "grn.pdf"
    assert grn_path.read_bytes() == b"%PDF-1.4 grn"
    assert saved.read_bytes() == b"%PDF-1.4 invoice"  # roles do not overwrite each other

    replaced = storage.save_pdf("run-abc", "invoice", b"%PDF-2.0 new", "again.PdF")
    assert Path(replaced).read_bytes() == b"%PDF-2.0 new"


# ------------------------------------------------------------------ runs
def test_create_update_get_run_and_list_summaries(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "data")
    detail = storage.create_run(
        run_id="run-1",
        invoice_filename="invoice.pdf",
        grn_filename="grn.pdf",
        sample_id="pair_01_exact",
        provider="replay",
        model="fixture-replay",
    )
    assert detail.id == "run-1"
    assert detail.status == "queued"
    assert detail.stage is None and detail.error is None
    assert detail.sample_id == "pair_01_exact"
    assert detail.provider == "replay" and detail.model == "fixture-replay"
    assert detail.invoice_filename == "invoice.pdf" and detail.grn_filename == "grn.pdf"
    assert detail.documents == [] and detail.report is None
    assert detail.events == [] and detail.review_events == []

    fetched = storage.get_run("run-1")
    assert fetched is not None and fetched.id == "run-1"
    assert fetched.created_at == detail.created_at

    assert storage.get_run("missing") is None
    listed = storage.list_runs()
    assert [item.id for item in listed] == ["run-1"]
    assert listed[0].summary is None
    assert listed[0].status == "queued"

    storage.update_status("run-1", status="processing", stage="Extract")
    updated = storage.get_run("run-1")
    assert updated is not None
    assert updated.status == "processing" and updated.stage == "Extract" and updated.error is None

    storage.update_status("run-1", stage="Investigate")
    updated = storage.get_run("run-1")
    assert updated is not None and updated.stage == "Investigate" and updated.status == "processing"

    storage.update_status("run-1", status="failed", stage="Extract", error="model exploded")
    updated = storage.get_run("run-1")
    assert updated is not None
    assert updated.status == "failed" and updated.stage == "Extract" and updated.error == "model exploded"

    # Unknown run ids are a no-op, not an exception.
    storage.update_status("run-unknown", status="failed", error="x")
    assert storage.get_run("run-unknown") is None


def test_append_event_increments_sequence_per_run(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "data")
    for run_id in ("run-a", "run-b"):
        storage.create_run(
            run_id=run_id,
            invoice_filename="i.pdf",
            grn_filename="g.pdf",
            sample_id=None,
            provider="replay",
            model="m",
        )

    first = storage.append_event("run-a", stage="Ingest", kind="stage_started", message="Reading", data={"x": 1})
    second = storage.append_event("run-a", stage="Extract", kind="model_call", message="Calling", data={"y": [1, 2]})
    third = storage.append_event("run-a", stage="Done", kind="run_completed", message="Done")
    assert [first.seq, second.seq, third.seq] == [1, 2, 3]
    assert third.data == {}
    assert first.created_at

    other = storage.append_event("run-b", stage="Ingest", kind="stage_started", message="Start")
    assert other.seq == 1

    detail = storage.get_run("run-a")
    assert detail is not None
    assert [event.seq for event in detail.events] == [1, 2, 3]
    assert [event.kind for event in detail.events] == ["stage_started", "model_call", "run_completed"]
    assert detail.events[0].data == {"x": 1}
    assert detail.events[1].data == {"y": [1, 2]}
    assert detail.events[2].message == "Done"


# --------------------------------------------------------------- artifacts
def test_complete_run_persists_report_documents_and_artifacts(tmp_path: Path, catalogue: Catalogue) -> None:
    storage = Storage(tmp_path / "data")
    storage.create_run(
        run_id="run-1",
        invoice_filename="invoice.pdf",
        grn_filename="grn.pdf",
        sample_id="pair_01_exact",
        provider="replay",
        model="pending-model",
    )
    docs, report = _report_and_docs(catalogue)
    storage.complete_run(
        "run-1",
        documents=docs,
        report=report,
        file_paths={"invoice": "C:/data/runs/run-1/invoice.pdf", "grn": "C:/data/runs/run-1/grn.pdf"},
    )
    detail = storage.get_run("run-1")
    assert detail is not None
    assert detail.status == "completed" and detail.stage == "Done" and detail.error is None
    assert detail.provider == "replay" and detail.model == "deterministic-fixture-replay"
    assert detail.report is not None
    assert detail.report.rows[0].status == "Short"
    assert len(detail.documents) == 2
    assert [doc.role for doc in detail.documents] == ["invoice", "grn"]

    docs_rows = _fetch(storage.db_path, "SELECT * FROM documents WHERE run_id = ? ORDER BY role", ("run-1",))
    assert len(docs_rows) == 2
    by_role = {row["role"]: row for row in docs_rows}
    assert by_role["invoice"]["sha256"] == "a" * 64
    assert by_role["invoice"]["file_path"] == "C:/data/runs/run-1/invoice.pdf"
    assert by_role["grn"]["file_path"] == "C:/data/runs/run-1/grn.pdf"
    assert json.loads(by_role["invoice"]["pages_json"]) == ["INVOICE\nWidget Pro 10 pcs"]
    assert json.loads(by_role["invoice"]["extraction_json"])["document_number"] == "INV-1"
    assert by_role["invoice"]["provider"] == "replay" and by_role["invoice"]["model"] == "replay-model"

    evidence_rows = _fetch(storage.db_path, "SELECT * FROM evidence WHERE run_id = ?", ("run-1",))
    evidence_by_id = {row["id"]: row for row in evidence_rows}
    assert {"ev-inv-1", "ev-grn-1", "ev-cat-pack-sony-zve10-carton"}.issubset(evidence_by_id)
    assert evidence_by_id["ev-inv-1"]["source_type"] == "document"
    assert evidence_by_id["ev-inv-1"]["valid"] == 1
    assert evidence_by_id["ev-inv-1"]["role"] == "invoice" and evidence_by_id["ev-inv-1"]["page"] == 1
    cat = evidence_by_id["ev-cat-pack-sony-zve10-carton"]
    assert cat["source_type"] == "catalogue" and cat["catalogue_fact_id"] == "pack-sony-zve10-carton"
    assert cat["page"] is None and cat["doc_id"] is None and cat["valid"] == 1
    assert cat["quote"] == "1 carton = 5 pcs"

    line_rows = _fetch(storage.db_path, "SELECT * FROM line_items WHERE run_id = ?", ("run-1",))
    line_by_id = {row["id"]: row for row in line_rows}
    assert set(line_by_id) == {"inv-1", "grn-1", "grn-2"}  # paired GRN line + unmatched GRN line
    assert line_by_id["inv-1"]["role"] == "invoice" and line_by_id["inv-1"]["quantity"] == 10
    assert line_by_id["grn-1"]["role"] == "grn" and line_by_id["grn-1"]["doc_id"] == "doc-grn"
    assert line_by_id["grn-2"]["idx"] == 2 and line_by_id["grn-2"]["product_name"] == "Unused Item"
    assert json.loads(line_by_id["inv-1"]["issues_json"]) == []

    recon_rows = _fetch(storage.db_path, "SELECT * FROM reconciliation_rows WHERE run_id = ?", ("run-1",))
    assert len(recon_rows) == 1
    assert recon_rows[0]["row_id"] == "row-inv-1"
    assert recon_rows[0]["status"] == "Short"
    assert recon_rows[0]["difference"] == -2.0
    parsed_row = json.loads(recon_rows[0]["row_json"])
    assert parsed_row["invoice_line"]["index"] == 1
    assert parsed_row["status"] == "Short"

    proposal_rows = _fetch(storage.db_path, "SELECT * FROM proposals WHERE run_id = ?", ("run-1",))
    assert len(proposal_rows) == 1
    proposal = proposal_rows[0]
    assert proposal["proposal_id"] == "prop-inv-1"
    assert proposal["proposal_id"] == f"prop-{proposal['invoice_line_id']}"
    assert proposal["source"] == "exact_name"
    assert proposal["valid"] == 1 and proposal["requires_confirmation"] == 0
    assert proposal["decision_state"] == "auto"
    assert json.loads(proposal["conversion_json"])["kind"] == "same_unit"
    assert json.loads(proposal["issues_json"]) == []
    assert "ev-inv-1" in json.loads(proposal["evidence_ids_json"])

    listed = storage.list_runs()
    assert listed[0].summary is not None
    assert listed[0].summary.short == 1 and listed[0].summary.total == 1
    assert listed[0].provider == "replay" and listed[0].model == "deterministic-fixture-replay"


def test_complete_run_and_update_report_unknown_run_raise_keyerror(tmp_path: Path, catalogue: Catalogue) -> None:
    storage = Storage(tmp_path / "data")
    docs, report = _report_and_docs(catalogue)
    with pytest.raises(KeyError):
        storage.complete_run("missing", documents=docs, report=report)
    with pytest.raises(KeyError):
        storage.update_report("missing", report)


def test_update_report_rewrites_row_artifacts_and_keeps_documents_and_reviews(
    tmp_path: Path, catalogue: Catalogue
) -> None:
    storage = Storage(tmp_path / "data")
    storage.create_run(
        run_id="run-1",
        invoice_filename="invoice.pdf",
        grn_filename="grn.pdf",
        sample_id="pair_01_exact",
        provider="replay",
        model="pending-model",
    )
    docs, report = _report_and_docs(catalogue)
    storage.complete_run(
        "run-1",
        documents=docs,
        report=report,
        file_paths={"invoice": "C:/data/runs/run-1/invoice.pdf", "grn": "C:/data/runs/run-1/grn.pdf"},
    )
    storage.add_review_event("run-1", "row-inv-1", "confirm", {"note": "kept"})

    # Reviewer rejects the row then the report is refreshed.
    changed = report.model_copy(deep=True)
    changed.rows[0].decision_state = "rejected"
    refresh_report(changed)
    assert changed.rows[0].status == "Needs review" and changed.rows[0].difference is None

    updated = storage.update_report("run-1", changed)
    assert updated.status == "completed"
    assert updated.report is not None
    row = updated.report.rows[0]
    assert row.status == "Needs review" and row.difference is None
    assert row.decision_state == "rejected" and row.pairing_state == "none"
    assert [event.action for event in updated.review_events] == ["confirm"]

    # Documents and their saved file paths are untouched.
    docs_rows = _fetch(storage.db_path, "SELECT * FROM documents WHERE run_id = ?", ("run-1",))
    assert len(docs_rows) == 2
    assert {row["file_path"] for row in docs_rows} == {
        "C:/data/runs/run-1/invoice.pdf",
        "C:/data/runs/run-1/grn.pdf",
    }

    recon = _fetch(storage.db_path, "SELECT * FROM reconciliation_rows WHERE run_id = ?", ("run-1",))
    assert len(recon) == 1
    assert recon[0]["status"] == "Needs review" and recon[0]["difference"] is None
    assert json.loads(recon[0]["row_json"])["decision_state"] == "rejected"

    proposals = _fetch(storage.db_path, "SELECT * FROM proposals WHERE run_id = ?", ("run-1",))
    assert len(proposals) == 1
    assert proposals[0]["decision_state"] == "rejected"
    # Unpaired/rejected proposal ids are still reconciled from the invoice line id.
    assert proposals[0]["proposal_id"] == "prop-inv-1"

    line_rows = _fetch(storage.db_path, "SELECT * FROM line_items WHERE run_id = ?", ("run-1",))
    assert {row["id"] for row in line_rows} == {"inv-1", "grn-1", "grn-2"}
    evidence_rows = _fetch(storage.db_path, "SELECT id FROM evidence WHERE run_id = ?", ("run-1",))
    assert {row["id"] for row in evidence_rows} >= {"ev-inv-1", "ev-grn-1", "ev-cat-pack-sony-zve10-carton"}
    assert len(evidence_rows) == 3  # no duplicate leftover rows from the first write


def test_add_review_event_persists_ordered_events(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "data")
    storage.create_run(
        run_id="run-1",
        invoice_filename="i.pdf",
        grn_filename="g.pdf",
        sample_id=None,
        provider="replay",
        model="m",
    )
    first = storage.add_review_event("run-1", "row-inv-1", "confirm", {"before": {"status": "Needs review"}})
    second = storage.add_review_event("run-1", "row-inv-1", "reject", {"after": {"status": "Needs review"}})
    assert first.action == "confirm" and second.action == "reject"
    assert second.id > first.id
    assert first.payload == {"before": {"status": "Needs review"}}

    detail = storage.get_run("run-1")
    assert detail is not None
    assert [event.action for event in detail.review_events] == ["confirm", "reject"]
    assert detail.review_events[1].payload == {"after": {"status": "Needs review"}}
    assert detail.review_events[0].row_id == "row-inv-1"
    for event in detail.review_events:
        assert event.created_at


def test_list_runs_orders_and_limits_and_survives_new_storage_instance(
    tmp_path: Path, catalogue: Catalogue
) -> None:
    storage = Storage(tmp_path / "data")
    for run_id in ("run-a", "run-b", "run-c"):
        storage.create_run(
            run_id=run_id,
            invoice_filename=f"{run_id}-invoice.pdf",
            grn_filename=f"{run_id}-grn.pdf",
            sample_id=None,
            provider="replay",
            model="m",
        )
    docs, report = _report_and_docs(catalogue)
    storage.append_event("run-a", stage="Ingest", kind="stage_started", message="hello")
    storage.complete_run("run-b", documents=docs, report=report)

    ordered = storage.list_runs()
    assert [item.id for item in ordered] == ["run-c", "run-b", "run-a"]
    assert ordered[0].summary is None
    assert ordered[1].summary is not None and ordered[1].summary.total == 1
    assert ordered[1].status == "completed"
    assert [item.id for item in storage.list_runs(limit=2)] == ["run-c", "run-b"]
    assert [item.id for item in storage.list_runs(limit=1)] == ["run-c"]

    reopened = Storage(tmp_path / "data")
    detail = reopened.get_run("run-b")
    assert detail is not None and detail.report is not None
    assert detail.report.rows[0].status == "Short"
    events = reopened.get_run("run-a")
    assert events is not None and len(events.events) == 1
    assert events.events[0].message == "hello"
