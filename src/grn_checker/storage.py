from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .schemas import (
    DocumentOut,
    ReportOut,
    ReviewAction,
    ReviewEventOut,
    RunDetailOut,
    RunEventOut,
    RunSummaryOut,
    SummaryOut,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    status TEXT NOT NULL,
    stage TEXT,
    error TEXT,
    sample_id TEXT,
    provider TEXT,
    model TEXT,
    invoice_filename TEXT,
    grn_filename TEXT,
    detail_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    stage TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS review_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    row_id TEXT NOT NULL,
    action TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_review_events_run ON review_events(run_id);
CREATE TABLE IF NOT EXISTS documents (
    run_id TEXT NOT NULL,
    id TEXT NOT NULL,
    role TEXT NOT NULL,
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    page_count INTEGER NOT NULL,
    provider TEXT,
    model TEXT,
    file_path TEXT,
    pages_json TEXT NOT NULL,
    extraction_json TEXT,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS evidence (
    run_id TEXT NOT NULL,
    id TEXT NOT NULL,
    doc_id TEXT,
    source_type TEXT NOT NULL,
    role TEXT NOT NULL,
    label TEXT NOT NULL,
    page INTEGER,
    quote TEXT NOT NULL,
    start INTEGER,
    end INTEGER,
    context_before TEXT,
    context_after TEXT,
    valid INTEGER NOT NULL,
    note TEXT,
    catalogue_fact_id TEXT,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS line_items (
    run_id TEXT NOT NULL,
    id TEXT NOT NULL,
    doc_id TEXT,
    role TEXT NOT NULL,
    idx INTEGER NOT NULL,
    product_name TEXT,
    sku TEXT,
    quantity REAL,
    effective_quantity REAL,
    accepted_quantity REAL,
    rejected_quantity REAL,
    unit TEXT,
    accepted_unit TEXT,
    pack_size REAL,
    pack_base_unit TEXT,
    source_page INTEGER,
    source_quote TEXT,
    evidence_id TEXT,
    valid INTEGER NOT NULL,
    issues_json TEXT NOT NULL,
    PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS proposals (
    run_id TEXT NOT NULL,
    proposal_id TEXT NOT NULL,
    invoice_line_id TEXT NOT NULL,
    grn_line_id TEXT,
    source TEXT NOT NULL,
    conversion_json TEXT,
    rationale TEXT,
    confidence REAL,
    valid INTEGER NOT NULL,
    requires_confirmation INTEGER NOT NULL,
    issues_json TEXT NOT NULL,
    evidence_ids_json TEXT NOT NULL,
    decision_state TEXT NOT NULL,
    PRIMARY KEY (run_id, proposal_id)
);
CREATE TABLE IF NOT EXISTS reconciliation_rows (
    run_id TEXT NOT NULL,
    row_id TEXT NOT NULL,
    invoice_line_id TEXT NOT NULL,
    grn_line_id TEXT,
    status TEXT NOT NULL,
    difference REAL,
    row_json TEXT NOT NULL,
    PRIMARY KEY (run_id, row_id)
);
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Storage:
    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "runs").mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "grn_checker.sqlite3"
        self._lock = threading.RLock()
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------ files
    def save_pdf(self, run_id: str, role: str, data: bytes, filename: str) -> str:
        directory = self.data_dir / "runs" / run_id
        directory.mkdir(parents=True, exist_ok=True)
        suffix = Path(filename).suffix or ".pdf"
        target = directory / f"{role}{suffix.lower()}"
        target.write_bytes(data)
        return str(target)

    # ------------------------------------------------------------------- runs
    def create_run(
        self,
        *,
        run_id: str,
        invoice_filename: str,
        grn_filename: str,
        sample_id: str | None,
        provider: str,
        model: str,
    ) -> RunDetailOut:
        now = utc_now()
        detail = RunDetailOut(
            id=run_id,
            created_at=now,
            updated_at=now,
            status="queued",
            sample_id=sample_id,
            provider=provider,
            model=model,
            invoice_filename=invoice_filename,
            grn_filename=grn_filename,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO runs (id, created_at, updated_at, status, stage, error, sample_id, provider, model, "
                "invoice_filename, grn_filename, detail_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    now,
                    now,
                    "queued",
                    None,
                    None,
                    sample_id,
                    provider,
                    model,
                    invoice_filename,
                    grn_filename,
                    detail.model_dump_json(),
                ),
            )
        return detail

    def update_status(
        self,
        run_id: str,
        *,
        status: str | None = None,
        stage: str | None = None,
        error: str | None = None,
    ) -> None:
        now = utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT detail_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                return
            detail = RunDetailOut.model_validate_json(row["detail_json"])
            if status is not None:
                detail.status = status  # type: ignore[assignment]
            if stage is not None:
                detail.stage = stage
            if error is not None:
                detail.error = error
            detail.updated_at = now
            conn.execute(
                "UPDATE runs SET updated_at = ?, status = ?, stage = ?, error = ?, detail_json = ? WHERE id = ?",
                (now, detail.status, detail.stage, detail.error, detail.model_dump_json(), run_id),
            )

    def complete_run(
        self,
        run_id: str,
        *,
        documents: list[DocumentOut],
        report: ReportOut,
        file_paths: dict[str, str] | None = None,
    ) -> None:
        now = utc_now()
        file_paths = file_paths or {}
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT detail_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown run {run_id}")
            detail = RunDetailOut.model_validate_json(row["detail_json"])
            detail.documents = documents
            detail.report = report
            detail.provider = report.provider
            detail.model = report.model
            detail.status = "completed"
            detail.stage = "Done"
            detail.error = None
            detail.updated_at = now
            conn.execute(
                "UPDATE runs SET status = 'completed', stage = 'Done', error = NULL, provider = ?, model = ?, "
                "updated_at = ?, detail_json = ? WHERE id = ?",
                (report.provider, report.model, now, detail.model_dump_json(), run_id),
            )
            self._write_artifacts(conn, run_id, documents, report, file_paths)

    def update_report(self, run_id: str, report: ReportOut) -> RunDetailOut:
        now = utc_now()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT detail_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown run {run_id}")
            detail = RunDetailOut.model_validate_json(row["detail_json"])
            detail.report = report
            detail.updated_at = now
            conn.execute(
                "UPDATE runs SET updated_at = ?, detail_json = ? WHERE id = ?",
                (now, detail.model_dump_json(), run_id),
            )
            self._write_artifacts(conn, run_id, detail.documents, report, None, replace_only=True)
        result = self.get_run(run_id)
        assert result is not None
        return result

    def update_report_with_review(
        self, run_id: str, report: ReportOut, row_id: str, action: ReviewAction, payload: dict[str, Any]
    ) -> None:
        """Commit report and its audit record together."""
        now = utc_now()
        with self._lock, self._connect() as conn:
            stored = conn.execute("SELECT detail_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            if stored is None:
                raise KeyError(f"Unknown run {run_id}")
            detail = RunDetailOut.model_validate_json(stored["detail_json"])
            detail.report = report
            detail.updated_at = now
            conn.execute("UPDATE runs SET updated_at = ?, detail_json = ? WHERE id = ?",
                         (now, detail.model_dump_json(), run_id))
            self._write_artifacts(conn, run_id, detail.documents, report, None, replace_only=True)
            conn.execute(
                "INSERT INTO review_events (run_id, row_id, action, payload_json, created_at) VALUES (?,?,?,?,?)",
                (run_id, row_id, action, json.dumps(payload, ensure_ascii=False, default=str), now),
            )

    def get_run(self, run_id: str) -> RunDetailOut | None:
        with self._connect() as conn:
            row = conn.execute("SELECT detail_json FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                return None
            detail = RunDetailOut.model_validate_json(row["detail_json"])
            event_rows = conn.execute(
                "SELECT seq, stage, kind, message, data_json, created_at FROM run_events WHERE run_id = ? ORDER BY seq",
                (run_id,),
            ).fetchall()
            detail.events = [
                RunEventOut(
                    seq=item["seq"],
                    stage=item["stage"],
                    kind=item["kind"],
                    message=item["message"],
                    data=json.loads(item["data_json"]),
                    created_at=item["created_at"],
                )
                for item in event_rows
            ]
            review_rows = conn.execute(
                "SELECT id, row_id, action, payload_json, created_at FROM review_events WHERE run_id = ? ORDER BY id",
                (run_id,),
            ).fetchall()
            detail.review_events = [
                ReviewEventOut(
                    id=item["id"],
                    row_id=item["row_id"],
                    action=item["action"],
                    payload=json.loads(item["payload_json"]),
                    created_at=item["created_at"],
                )
                for item in review_rows
            ]
            return detail

    def list_runs(self, limit: int = 50) -> list[RunSummaryOut]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, created_at, status, stage, error, sample_id, provider, model, invoice_filename, "
                "grn_filename, detail_json FROM runs ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        summaries: list[RunSummaryOut] = []
        for row in rows:
            detail = RunDetailOut.model_validate_json(row["detail_json"])
            summary = detail.report.summary if detail.report is not None else None
            summaries.append(
                RunSummaryOut(
                    id=detail.id,
                    created_at=detail.created_at,
                    status=detail.status,
                    stage=detail.stage,
                    error=detail.error,
                    sample_id=detail.sample_id,
                    invoice_filename=detail.invoice_filename,
                    grn_filename=detail.grn_filename,
                    provider=detail.provider,
                    model=detail.model,
                    summary=summary,
                )
            )
        return summaries

    def append_event(
        self,
        run_id: str,
        *,
        stage: str,
        kind: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> RunEventOut:
        now = utc_now()
        payload = data or {}
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM run_events WHERE run_id = ?", (run_id,)
            ).fetchone()
            seq = int(row["max_seq"]) + 1
            conn.execute(
                "INSERT INTO run_events (run_id, seq, stage, kind, message, data_json, created_at) VALUES (?,?,?,?,?,?,?)",
                (run_id, seq, stage, kind, message, json.dumps(payload, ensure_ascii=False, default=str), now),
            )
        return RunEventOut(seq=seq, stage=stage, kind=kind, message=message, data=payload, created_at=now)

    def add_review_event(self, run_id: str, row_id: str, action: ReviewAction, payload: dict[str, Any]) -> ReviewEventOut:
        now = utc_now()
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                "INSERT INTO review_events (run_id, row_id, action, payload_json, created_at) VALUES (?,?,?,?,?)",
                (run_id, row_id, action, json.dumps(payload, ensure_ascii=False, default=str), now),
            )
            event_id = int(cursor.lastrowid)
        return ReviewEventOut(id=event_id, row_id=row_id, action=action, payload=payload, created_at=now)

    # -------------------------------------------------------------- artifacts
    def _write_artifacts(
        self,
        conn: sqlite3.Connection,
        run_id: str,
        documents: list[DocumentOut],
        report: ReportOut,
        file_paths: dict[str, str] | None,
        *,
        replace_only: bool = False,
    ) -> None:
        if replace_only:
            for table in ("reconciliation_rows", "proposals", "evidence", "line_items"):
                conn.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
        else:
            conn.execute("DELETE FROM documents WHERE run_id = ?", (run_id,))
            for table in ("reconciliation_rows", "proposals", "evidence", "line_items"):
                conn.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))

        if not replace_only:
            for doc in documents:
                path = (file_paths or {}).get(doc.role)
                conn.execute(
                    "INSERT OR REPLACE INTO documents (run_id, id, role, filename, sha256, page_count, provider, model, "
                    "file_path, pages_json, extraction_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        run_id,
                        doc.id,
                        doc.role,
                        doc.filename,
                        doc.sha256,
                        doc.page_count,
                        doc.provider,
                        doc.model,
                        path,
                        json.dumps(doc.pages, ensure_ascii=False),
                        doc.extraction.model_dump_json() if doc.extraction else None,
                    ),
                )
            for doc in documents:
                for ev in doc.evidence:
                    conn.execute(
                        "INSERT OR REPLACE INTO evidence (run_id, id, doc_id, source_type, role, label, page, quote, "
                        "start, end, context_before, context_after, valid, note, catalogue_fact_id) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            run_id,
                            ev.id,
                            doc.id,
                            ev.source_type,
                            ev.role,
                            ev.label,
                            ev.page,
                            ev.quote,
                            None,
                            None,
                            ev.context_before,
                            ev.context_after,
                            int(ev.valid),
                            ev.note,
                            ev.catalogue_fact_id,
                        ),
                    )

        # Catalogue evidence cited by this report is recorded even after report-only updates.
        for fact in report.catalogue_pack_facts:
            conn.execute(
                "INSERT OR REPLACE INTO evidence (run_id, id, doc_id, source_type, role, label, page, quote, "
                "start, end, context_before, context_after, valid, note, catalogue_fact_id) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    fact.evidence_id,
                    None,
                    "catalogue",
                    "catalogue",
                    f"Synthetic catalogue · {fact.product_name}",
                    None,
                    f"1 {fact.pack_unit} = {fact.pack_size:g} {fact.base_unit}",
                    None,
                    None,
                    f"{fact.product_name} — ",
                    f" ({fact.id}; catalogue {fact.catalogue_version})",
                    1,
                    fact.note,
                    fact.id,
                ),
            )

        for row in report.rows:
            insertion_lines: list[tuple[str, str, Any]] = [("invoice", "doc-invoice", row.invoice_line)]
            if row.grn_line is not None:
                insertion_lines.append(("grn", "doc-grn", row.grn_line))
            for _role, doc_id, line in insertion_lines:
                conn.execute(
                    "INSERT OR REPLACE INTO line_items (run_id, id, doc_id, role, idx, product_name, sku, quantity, "
                    "effective_quantity, accepted_quantity, rejected_quantity, unit, accepted_unit, pack_size, "
                    "pack_base_unit, source_page, source_quote, evidence_id, valid, issues_json) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        run_id,
                        line.id,
                        doc_id,
                        line.role,
                        line.index,
                        line.product_name,
                        line.sku,
                        line.quantity,
                        line.effective_quantity,
                        line.accepted_quantity,
                        line.rejected_quantity,
                        line.unit,
                        line.accepted_unit,
                        line.pack_size,
                        line.pack_base_unit,
                        line.source_page,
                        line.source_quote,
                        line.evidence_id,
                        int(line.valid),
                        json.dumps([problem.model_dump(mode="json") for problem in line.issues], ensure_ascii=False),
                    ),
                )
            # Ensure unmatched GRN lines are also present in line_items.
            conn.execute(
                "INSERT OR REPLACE INTO reconciliation_rows (run_id, row_id, invoice_line_id, grn_line_id, status, difference, row_json) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    run_id,
                    row.id,
                    row.invoice_line_id,
                    row.grn_line_id,
                    row.status,
                    row.difference,
                    row.model_dump_json(),
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO proposals (run_id, proposal_id, invoice_line_id, grn_line_id, source, conversion_json, "
                "rationale, confidence, valid, requires_confirmation, issues_json, evidence_ids_json, decision_state) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    f"prop-{row.invoice_line_id}",
                    row.invoice_line_id,
                    row.grn_line_id,
                    row.source,
                    row.conversion.model_dump_json() if row.conversion else None,
                    row.rationale,
                    row.confidence,
                    int(not row.issues),
                    int(row.requires_confirmation),
                    json.dumps([problem.model_dump(mode="json") for problem in row.issues], ensure_ascii=False),
                    json.dumps(row.evidence_ids, ensure_ascii=False),
                    row.decision_state,
                ),
            )
            for ev in row.evidence:
                conn.execute(
                    "INSERT OR IGNORE INTO evidence (run_id, id, doc_id, source_type, role, label, page, quote, "
                    "start, end, context_before, context_after, valid, note, catalogue_fact_id) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        run_id,
                        ev.id,
                        None,
                        ev.source_type,
                        ev.role,
                        ev.label,
                        ev.page,
                        ev.quote,
                        None,
                        None,
                        ev.context_before,
                        ev.context_after,
                        int(ev.valid),
                        ev.note,
                        ev.catalogue_fact_id,
                    ),
                )

        # Every GRN line, including unpaired ones, is available for inspection.
        for line in report.grn_lines:
            conn.execute(
                "INSERT OR REPLACE INTO line_items (run_id, id, doc_id, role, idx, product_name, sku, quantity, "
                "effective_quantity, accepted_quantity, rejected_quantity, unit, accepted_unit, pack_size, "
                "pack_base_unit, source_page, source_quote, evidence_id, valid, issues_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    line.id,
                    "doc-grn",
                    "grn",
                    line.index,
                    line.product_name,
                    line.sku,
                    line.quantity,
                    line.effective_quantity,
                    line.accepted_quantity,
                    line.rejected_quantity,
                    line.unit,
                    line.accepted_unit,
                    line.pack_size,
                    line.pack_base_unit,
                    line.source_page,
                    line.source_quote,
                    line.evidence_id,
                    int(line.valid),
                    json.dumps([problem.model_dump(mode="json") for problem in line.issues], ensure_ascii=False),
                ),
            )


def summarize_or_none(summary: SummaryOut | None) -> dict[str, Any] | None:
    return summary.model_dump(mode="json") if summary else None
