from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any

from .catalogue import Catalogue, load_catalogue
from .config import Settings
from .pipeline.runner import PipelineError, PipelineResult, run_pipeline
from .reconcile import build_row, finalize_row, make_evidence_lookup, refresh_report
from .schemas import (
    ConversionOut,
    ReviewRequest,
    RunDetailOut,
    SamplePairOut,
)
from .storage import Storage, utc_now
from .units import canonical_unit, unit_info


class ReviewError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class RunNotFound(ReviewError):
    def __init__(self) -> None:
        super().__init__("Run not found.", 404)


def list_samples(settings: Settings) -> list[SamplePairOut]:
    path = settings.fixtures_dir / "pairs.json"
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = raw.get("pairs", raw) if isinstance(raw, dict) else raw
    samples: list[SamplePairOut] = []
    for entry in entries:
        samples.append(
            SamplePairOut(
                id=entry["id"],
                name=entry.get("name") or entry["id"],
                description=entry.get("description") or "",
                cases=entry.get("cases") or [],
                invoice_filename=entry["invoice_filename"],
                grn_filename=entry["grn_filename"],
                expected_note=entry.get("expected_note"),
            )
        )
    return samples


def get_sample(settings: Settings, sample_id: str) -> SamplePairOut | None:
    return next((sample for sample in list_samples(settings) if sample.id == sample_id), None)


def sample_paths(settings: Settings, sample: SamplePairOut) -> tuple[Path, Path]:
    return (
        settings.fixtures_dir / "invoices" / sample.invoice_filename,
        settings.fixtures_dir / "grns" / sample.grn_filename,
    )


class RunService:
    def __init__(self, settings: Settings, storage: Storage) -> None:
        self.settings = settings
        self.storage = storage
        self._review_lock = threading.RLock()

    # ---------------------------------------------------------------- create
    def create_run(
        self,
        *,
        invoice_bytes: bytes,
        invoice_filename: str,
        grn_bytes: bytes,
        grn_filename: str,
        sample_id: str | None = None,
    ) -> RunDetailOut:
        run_id = f"run-{uuid.uuid4().hex[:12]}"
        settings = self.settings
        # Files are stored under a document/run ID before processing starts.
        invoice_path = self.storage.save_pdf(run_id, "invoice", invoice_bytes, invoice_filename)
        grn_path = self.storage.save_pdf(run_id, "grn", grn_bytes, grn_filename)
        detail = self.storage.create_run(
            run_id=run_id,
            invoice_filename=invoice_filename,
            grn_filename=grn_filename,
            sample_id=sample_id,
            provider=settings.model_provider,
            model=settings.active_model,
        )
        thread = threading.Thread(
            target=self._process,
            args=(run_id, invoice_bytes, grn_bytes, invoice_filename, grn_filename, sample_id, {"invoice": invoice_path, "grn": grn_path}),
            name=f"grn-{run_id}",
            daemon=True,
        )
        thread.start()
        return detail

    def create_sample_run(self, sample_id: str) -> RunDetailOut:
        sample = get_sample(self.settings, sample_id)
        if sample is None:
            raise ReviewError(f"Sample pair '{sample_id}' does not exist.", 404)
        invoice_path, grn_path = sample_paths(self.settings, sample)
        if not invoice_path.exists() or not grn_path.exists():
            raise ReviewError(f"Sample pair '{sample_id}' is missing its fixture PDFs.", 500)
        return self.create_run(
            invoice_bytes=invoice_path.read_bytes(),
            invoice_filename=sample.invoice_filename,
            grn_bytes=grn_path.read_bytes(),
            grn_filename=sample.grn_filename,
            sample_id=sample_id,
        )

    def _process(
        self,
        run_id: str,
        invoice_bytes: bytes,
        grn_bytes: bytes,
        invoice_filename: str,
        grn_filename: str,
        sample_id: str | None,
        file_paths: dict[str, str],
    ) -> None:
        self.storage.update_status(run_id, status="processing", stage="Ingest")
        current_stage = ["Ingest"]

        def emit(stage: str, kind: str, message: str, data: dict[str, Any]) -> None:
            current_stage[0] = stage
            self.storage.append_event(run_id, stage=stage, kind=kind, message=message, data=data)
            if kind == "stage_started":
                self.storage.update_status(run_id, stage=stage)

        try:
            result: PipelineResult = run_pipeline(
                invoice_source=invoice_bytes,
                grn_source=grn_bytes,
                invoice_filename=invoice_filename,
                grn_filename=grn_filename,
                settings=self.settings,
                emit=emit,
                pair_id=sample_id,
            )
            # Record the terminal event before exposing the terminal status so a
            # client polling the run never observes "completed" without its final event.
            self.storage.append_event(
                run_id,
                stage="Done",
                kind="run_completed",
                message="Reconciliation report saved.",
                data={
                    "summary": result.report.summary.model_dump(mode="json"),
                    "provider": result.report.provider,
                    "model": result.report.model,
                    "cloud_used": result.report.cloud_used,
                },
            )
            self.storage.complete_run(
                run_id,
                documents=[result.invoice_document, result.grn_document],
                report=result.report,
                file_paths=file_paths,
            )
        except PipelineError as exc:
            self.storage.append_event(
                run_id,
                stage=exc.stage,
                kind="run_failed",
                message=exc.message,
                data={"stage": exc.stage, "error": exc.message},
            )
            self.storage.update_status(run_id, status="failed", stage=exc.stage, error=exc.message)
        except Exception as exc:  # pragma: no cover - defensive background safeguard
            message = f"Unexpected pipeline error in {current_stage[0]}: {exc}"
            self.storage.append_event(
                run_id,
                stage=current_stage[0],
                kind="run_failed",
                message=message,
                data={"stage": current_stage[0], "error": message},
            )
            self.storage.update_status(run_id, status="failed", stage=current_stage[0], error=message)

    # ---------------------------------------------------------------- review
    def apply_review(self, run_id: str, row_id: str, request: ReviewRequest) -> RunDetailOut:
        with self._review_lock:
            detail = self.storage.get_run(run_id)
            if detail is None:
                raise RunNotFound()
            if detail.status != "completed" or detail.report is None:
                raise ReviewError("This run has no completed report to review.", 409)
            report = detail.report
            if not report.pair_check.valid:
                raise ReviewError(
                    "This document pair failed reference validation, so row-level review is disabled. "
                    "Start a new run with matching documents.",
                    409,
                )
            row_index = next((i for i, row in enumerate(report.rows) if row.id == row_id), None)
            if row_index is None:
                raise ReviewError("Row not found in this run.", 404)
            row = report.rows[row_index]
            catalogue: Catalogue = load_catalogue(self.settings.fixtures_dir)
            evidence_lookup = make_evidence_lookup(detail.documents, catalogue)

            before = {
                "status": row.status,
                "grn_line_id": row.grn_line_id,
                "pack_fact_id": row.pack_fact_id,
                "decision_state": row.decision_state,
                "pairing_source": row.source,
                "difference": row.difference,
                "manual_quantity": row.manual_quantity.model_dump() if row.manual_quantity else None,
            }

            if request.action != "edit" and request.manual_quantity is not None:
                raise ReviewError("Manual quantities can only be supplied with Edit.", 422)
            if request.action != "edit" and request.manual_pack_conversion is not None:
                raise ReviewError("Reviewer conversions can only be supplied with Edit.", 422)
            if request.action == "confirm":
                if not row.can_confirm or row.decision_state != "pending" or row.grn_line is None:
                    raise ReviewError(
                        "This row has no pending, valid proposal to confirm. Use Edit to choose a pairing or Reject."
                    )
                new_row = row.model_copy(deep=True)
                new_row.decision_state = "confirmed"
                finalize_row(new_row)
            elif request.action == "reject":
                new_row = row.model_copy(deep=True)
                new_row.decision_state = "rejected"
                finalize_row(new_row)
            else:  # edit
                manual = request.manual_quantity
                manual_pack = request.manual_pack_conversion
                target_id = request.grn_line_id if manual else (request.grn_line_id or row.grn_line_id)
                if manual:
                    manual.reason = manual.reason.strip()
                    if not manual.reason:
                        raise ReviewError("A reason is required for a manual quantity.", 422)
                    expected_unit = (
                        next((line.unit for line in report.grn_lines if line.id == target_id), None)
                        if target_id else row.invoice_line.unit
                    )
                    if not canonical_unit(expected_unit) or canonical_unit(manual.unit) != canonical_unit(expected_unit):
                        raise ReviewError("Manual quantity must use the selected GRN unit, or the invoice unit when no GRN line is selected.", 422)
                if manual_pack:
                    manual_pack.reason = manual_pack.reason.strip()
                    manual_pack.pack_base_unit = manual_pack.pack_base_unit.strip()
                    if not manual_pack.reason or not manual_pack.pack_base_unit:
                        raise ReviewError("A reason and base unit are required for a reviewer conversion.", 422)
                    if canonical_unit(manual_pack.pack_base_unit) is None or (
                        unit_info(manual_pack.pack_base_unit).kind != "count"
                    ):
                        raise ReviewError("Reviewer conversion base unit must be a recognised count unit.", 422)
                if not target_id and not manual:
                    raise ReviewError("Edit requires a GRN line to pair with this invoice line.", 422)
                target = next((line for line in report.grn_lines if line.id == target_id), None)
                if target_id and target is None:
                    raise ReviewError(f"GRN line '{target_id}' does not exist in this run.", 422)
                if manual_pack:
                    count_line = (
                        row.invoice_line
                        if unit_info(row.invoice_line.unit).kind == "count"
                        else target
                    )
                    if count_line is not None and canonical_unit(manual_pack.pack_base_unit) != canonical_unit(count_line.unit):
                        raise ReviewError(
                            f"Reviewer conversion base unit must match the count unit "
                            f"({count_line.unit}) on the other line.",
                            422,
                        )
                for other in report.rows:
                    if other.id == row.id:
                        continue
                    if other.decision_state == "rejected":
                        continue
                    if target_id and other.grn_line_id == target_id:
                        raise ReviewError(
                            f"GRN line {target.index} is already paired with or proposed for invoice line "
                            f"{other.invoice_line.index}. Reject or edit that row first.",
                            409,
                        )
                if request.pack_fact_id and catalogue.fact_by_id(request.pack_fact_id) is None:
                    raise ReviewError(f"Pack fact '{request.pack_fact_id}' is not in catalogue {catalogue.version}.", 422)
                new_row = build_row(
                    invoice_line=row.invoice_line,
                    grn_line=target,
                    catalogue=catalogue,
                    evidence_lookup=evidence_lookup,
                    source="reviewer",
                    requires_confirmation=False,
                    selected_fact_id=request.pack_fact_id,
                    manual_pack_size=manual_pack.pack_size if manual_pack else None,
                    manual_pack_base_unit=manual_pack.pack_base_unit if manual_pack else None,
                    manual_pack_reason=manual_pack.reason if manual_pack else None,
                    rationale=(
                        f"Reviewer selected GRN line {target.index}"
                        + (f" with catalogue pack fact {request.pack_fact_id}." if request.pack_fact_id else ".")
                        if target else "Reviewer recorded a manual receipt without a GRN line."
                    ),
                    confidence=None,
                    candidates=list(dict.fromkeys([*row.candidate_grn_ids, *([target.id] if target else [])])),
                    investigation_trace=row.investigation_trace,
                )
                if request.pack_fact_id:
                    incompatible = next(
                        (problem for problem in (new_row.conversion.issues if new_row.conversion else [])
                         if problem.code in {"pack_fact_product_mismatch", "pack_fact_not_applicable", "pack_fact_unknown"}),
                        None,
                    )
                    if incompatible:
                        raise ReviewError(f"Pack fact: {incompatible.message}", 422)
                if manual_pack and (
                    row.invoice_line.unit is None
                    or target is None
                    or unit_info(row.invoice_line.unit).kind == unit_info(target.unit).kind
                ):
                    raise ReviewError(
                        "Reviewer conversion can only be used when the selected invoice and GRN units are different.",
                        422,
                    )
                if manual:
                    new_row.manual_quantity = manual
                    if target is None:
                        new_row.source = "reviewer"
                        new_row.issues = list(row.invoice_line.issues)
                        new_row.conversion = ConversionOut(
                            kind="same_unit", invoice_factor_to_base=1, grn_factor_to_base=1,
                            base_label=row.invoice_line.unit, description="Manual quantity in invoice unit",
                        )
                    else:
                        new_row.issues = [problem for problem in new_row.issues if problem.code != "grn_quantity_missing"]
                new_row.decision_state = "edited"
                finalize_row(new_row)
                # Any deterministic line/conversion issues from build_row leave the row in Needs review.

            report.rows[row_index] = new_row
            refresh_report(report)
            after = {
                "status": new_row.status,
                "grn_line_id": new_row.grn_line_id,
                "pack_fact_id": new_row.pack_fact_id,
                "decision_state": new_row.decision_state,
                "pairing_source": new_row.source,
                "difference": new_row.difference,
                "issues": [problem.model_dump(mode="json") for problem in new_row.issues],
                "manual_quantity": new_row.manual_quantity.model_dump() if new_row.manual_quantity else None,
            }
            payload = {
                "request": request.model_dump(exclude_none=True),
                "before": before,
                "after": after,
                "reviewed_at": utc_now(),
            }
            self.storage.update_report_with_review(run_id, report, row_id, request.action, payload)
            refreshed = self.storage.get_run(run_id)
            assert refreshed is not None
            return refreshed

    def get_run(self, run_id: str) -> RunDetailOut | None:
        return self.storage.get_run(run_id)
