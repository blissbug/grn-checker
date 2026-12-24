from __future__ import annotations

from pathlib import Path

import pytest

from grn_checker.config import Settings
from grn_checker.export import row_to_csv_record
from grn_checker.schemas import ReviewRequest, RowOut, RunDetailOut
from grn_checker.service import (
    ReviewError,
    RunNotFound,
    RunService,
    get_sample,
    list_samples,
    sample_paths,
)
from grn_checker.storage import Storage
from tests.helpers import expected_for


class Env:
    def __init__(self, settings: Settings, storage: Storage, service: RunService, waiter, fixtures_dir: Path):
        self.settings = settings
        self.storage = storage
        self.service = service
        self.waiter = waiter
        self.fixtures_dir = fixtures_dir

    def run_sample(self, pair_id: str) -> RunDetailOut:
        created = self.service.create_sample_run(pair_id)
        assert created.status in ("queued", "processing", "completed")
        return self.waiter(self.storage).wait(created.id)

    def wait(self, run_id: str) -> RunDetailOut:
        return self.waiter(self.storage).wait(run_id)


def test_manual_quantity_on_missing_grn_is_audited_and_persisted(env: Env) -> None:
    detail = env.run_sample("pair_05_exceptions")
    before = next(row for row in detail.report.rows if row.status == "Not on GRN")
    quantity = before.invoice_line.quantity
    unit = before.invoice_line.unit
    out = env.service.apply_review(
        detail.id, before.id,
        ReviewRequest(action="edit", manual_quantity={"quantity": quantity, "unit": unit, "reason": "Counted by hand"}),
    )
    row = next(row for row in out.report.rows if row.id == before.id)
    assert row.status == "Matched" and row.difference == 0
    assert row.grn_line is None and row.manual_quantity.reason == "Counted by hand"
    assert row.source == "reviewer" and "manual" in row.status_phrase.detail
    assert row_to_csv_record(row)["manual_quantity_reason"] == "Counted by hand"
    reloaded = Storage(env.settings.data_path).get_run(detail.id)
    assert reloaded.review_events[-1].payload["after"]["manual_quantity"]["quantity"] == quantity
    assert next(row for row in reloaded.report.rows if row.id == before.id).manual_quantity is not None


def test_manual_quantity_preserves_printed_grn_and_requires_reason(env: Env) -> None:
    detail = env.run_sample("pair_01_exact")
    before = _row(detail, 1)
    out = env.service.apply_review(
        detail.id, before.id,
        ReviewRequest(action="edit", grn_line_id=before.grn_line_id,
                      manual_quantity={"quantity": 0, "unit": before.grn_line.unit, "reason": "Not delivered"}),
    )
    row = _row(out, 1)
    assert row.status == "Short" and row.received_base == 0
    assert row.grn_line.quantity == before.grn_line.quantity
    assert row.grn_line.accepted_quantity == before.grn_line.accepted_quantity
    assert row.manual_quantity.quantity == 0
    with pytest.raises(ReviewError):
        env.service.apply_review(
            detail.id, before.id,
            ReviewRequest(action="edit", grn_line_id=before.grn_line_id,
                          manual_quantity={"quantity": 2, "unit": before.grn_line.unit, "reason": "  "}),
        )
    assert len(env.storage.get_run(detail.id).review_events) == 1


def test_manual_missing_grn_quantity_resolves_without_changing_original(env: Env) -> None:
    detail = env.run_sample("pair_14_blank_and_zero")
    before = next(row for row in detail.report.rows if row.grn_line and any(
        problem.code == "grn_quantity_missing" for problem in row.issues
    ))
    out = env.service.apply_review(
        detail.id, before.id,
        ReviewRequest(action="edit", grn_line_id=before.grn_line_id,
                      manual_quantity={"quantity": 0, "unit": before.grn_line.unit, "reason": "Counted zero"}),
    )
    row = next(row for row in out.report.rows if row.id == before.id)
    assert row.status == "Short" and row.grn_line.quantity is None
    assert row.manual_quantity.quantity == 0
    assert row.grn_line.source_quote == before.grn_line.source_quote


def test_manual_quantity_rejects_wrong_unit(env: Env) -> None:
    detail = env.run_sample("pair_01_exact")
    before = _row(detail, 1)
    with pytest.raises(ReviewError):
        env.service.apply_review(
            detail.id, before.id,
            ReviewRequest(action="edit", grn_line_id=before.grn_line_id,
                          manual_quantity={"quantity": 1, "unit": "cartons", "reason": "Counted"}),
        )
    assert env.storage.get_run(detail.id).review_events == []


@pytest.fixture()
def env(tmp_path: Path, fixtures_dir: Path, waiter) -> Env:
    settings = Settings(
        model_provider="replay",
        data_dir=tmp_path / "data",
        fixtures_dir=fixtures_dir,
        cloud_fallback_enabled=False,
    )
    storage = Storage(settings.data_path)
    return Env(settings, storage, RunService(settings, storage), waiter, fixtures_dir)


def _row(detail: RunDetailOut, invoice_index: int) -> RowOut:
    assert detail.report is not None
    return next(row for row in detail.report.rows if row.invoice_line.index == invoice_index)


def _summary(detail: RunDetailOut) -> dict:
    assert detail.report is not None
    return detail.report.summary.model_dump()


# ------------------------------------------------------------------ samples
def test_list_samples_reads_fixture_pairs_manifest(env: Env) -> None:
    samples = list_samples(env.settings)
    assert len(samples) == 24
    by_id = {sample.id: sample for sample in samples}
    first = by_id["pair_01_exact"]
    assert first.name == "All items received in full"
    assert first.description
    assert first.cases == ["exact match", "multi-item", "accepted quantities visible"]
    assert first.invoice_filename == "invoice_51109303.pdf"
    assert first.grn_filename == "pair_01_exact_grn.pdf"
    assert first.expected_note
    assert len({sample.id for sample in samples}) == 24
    for sample in samples:
        assert sample.invoice_filename.endswith(".pdf")
        assert sample.grn_filename.endswith(".pdf")


def test_get_sample_and_sample_paths(env: Env) -> None:
    sample = get_sample(env.settings, "pair_04_pack_conversion")
    assert sample is not None
    invoice_path, grn_path = sample_paths(env.settings, sample)
    assert invoice_path.parent == env.fixtures_dir / "invoices"
    assert grn_path.parent == env.fixtures_dir / "grns"
    assert invoice_path.exists() and grn_path.exists()
    assert get_sample(env.settings, "nope") is None


def test_list_samples_without_manifest_returns_empty(tmp_path: Path) -> None:
    settings = Settings(model_provider="replay", data_dir=tmp_path / "data", fixtures_dir=tmp_path / "missing")
    assert list_samples(settings) == []


def test_create_sample_run_unknown_sample_raises_404(env: Env) -> None:
    with pytest.raises(ReviewError) as exc:
        env.service.create_sample_run("pair_does_not_exist")
    assert exc.value.status_code == 404
    assert "does not exist" in exc.value.message


def test_create_sample_run_missing_fixture_pdfs_raises_500(tmp_path: Path, fixtures_dir: Path) -> None:
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "pairs.json").write_text(
        '[{"id": "pair_x", "name": "X", "invoice_filename": "missing_invoice.pdf", '
        '"grn_filename": "missing_grn.pdf"}]',
        encoding="utf-8",
    )
    settings = Settings(model_provider="replay", data_dir=tmp_path / "data", fixtures_dir=fixtures)
    storage = Storage(settings.data_path)
    service = RunService(settings, storage)
    with pytest.raises(ReviewError) as exc:
        service.create_sample_run("pair_x")
    assert exc.value.status_code == 500
    assert "missing its fixture PDFs" in exc.value.message


# ------------------------------------------------------------------ run lifecycle
def test_sample_run_completes_with_events_files_and_report(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    assert detail.status == "completed"
    assert detail.stage == "Done" and detail.error is None
    assert detail.sample_id == "pair_04_pack_conversion"
    assert detail.provider == "replay" and detail.model == "deterministic-fixture-replay"
    assert detail.invoice_filename == "invoice_51109305.pdf"
    assert detail.grn_filename == "pair_04_pack_conversion_grn.pdf"
    assert detail.report is not None
    assert detail.report.provider == "replay"
    assert detail.report.prompt_versions == {"extraction": "extract-v3", "investigation": "investigate-v1"}
    assert [doc.role for doc in detail.documents] == ["invoice", "grn"]
    assert len(detail.documents) == 2
    assert all(doc.sha256 and len(doc.sha256) == 64 for doc in detail.documents)

    # Run events are stored in order, start with stage_started and end with run_completed.
    kinds = [event.kind for event in detail.events]
    assert [event.seq for event in detail.events] == list(range(1, len(detail.events) + 1))
    assert kinds[0] == "stage_started"
    assert kinds[-1] == "run_completed"
    assert "model_call" in kinds and "model_result" in kinds and "tool_call" in kinds
    completed = detail.events[-1]
    assert completed.stage == "Done"
    assert completed.data["summary"] == detail.report.summary.model_dump(mode="json")
    assert completed.data["provider"] == "replay"
    assert completed.data["model"] == "deterministic-fixture-replay"
    assert completed.data["cloud_used"] is False

    # Stored uploads stay in the run directory after processing.
    run_dir = Path(env.settings.data_path) / "runs" / detail.id
    assert (run_dir / "invoice.pdf").exists()
    assert (run_dir / "grn.pdf").exists()
    assert (run_dir / "invoice.pdf").read_bytes().startswith(b"%PDF-")

    # Uploaded files are also discoverable via storage and persisted across instances.
    reopened = Storage(env.settings.data_path).get_run(detail.id)
    assert reopened is not None and reopened.status == "completed"
    assert reopened.report is not None and len(reopened.report.rows) == 6
    assert reopened.review_events == []


def test_sample_run_matches_expected_initial_report(env: Env) -> None:
    expected = expected_for(env.fixtures_dir, "pair_05_exceptions")
    detail = env.run_sample("pair_05_exceptions")
    report = detail.report
    assert report is not None
    assert len(report.rows) == len(expected["rows"]) == 6
    for exp in expected["rows"]:
        row = _row(detail, exp["invoice_index"])
        assert row.status == exp["initial_status"]
        assert row.difference == exp["initial_difference"]
        assert (row.grn_line.index if row.grn_line else None) == exp["grn_line_index"]
    assert [item.grn_line.index for item in report.unmatched_grn] == expected["expected_unmatched_grn_indices"]
    for key, value in expected["expected_summary"].items():
        assert _summary(detail)[key] == value
    listed = env.storage.list_runs()
    assert listed[0].id == detail.id
    assert listed[0].summary is not None and listed[0].summary.total == 6


def test_failed_pipeline_run_records_error_event_and_no_report(env: Env) -> None:
    # The replay provider refuses uploads that are not a known fixture pair.
    created = env.service.create_run(
        invoice_bytes=(env.fixtures_dir / "invoices" / "invoice_51109303.pdf").read_bytes(),
        invoice_filename="invoice.pdf",
        grn_bytes=(env.fixtures_dir / "grns" / "pair_01_exact_grn.pdf").read_bytes(),
        grn_filename="grn.pdf",
    )
    assert created.status == "queued"
    detail = env.wait(created.id)
    assert detail.status == "failed"
    assert detail.error is not None and "replay" in detail.error.lower()
    assert detail.report is None
    assert detail.events[-1].kind == "run_failed"
    assert detail.events[-1].message == detail.error
    assert detail.events[-1].data["error"] == detail.error
    # An invalid PDF fails during Ingest with a readable message.
    bad = env.service.create_run(
        invoice_bytes=b"not a pdf at all",
        invoice_filename="invoice.pdf",
        grn_bytes=b"also not a pdf",
        grn_filename="grn.pdf",
    )
    bad_detail = env.wait(bad.id)
    assert bad_detail.status == "failed"
    assert bad_detail.error and "invoice pdf" in bad_detail.error.lower()
    assert bad_detail.stage == "Ingest"
    assert bad_detail.report is None
    assert bad_detail.events[-1].kind == "run_failed"


def test_upload_run_without_sample_id_rejects_replay_cleanly(env: Env) -> None:
    invoice = (env.fixtures_dir / "invoices" / "invoice_51109303.pdf").read_bytes()
    grn = (env.fixtures_dir / "grns" / "pair_01_exact_grn.pdf").read_bytes()
    created = env.service.create_run(
        invoice_bytes=invoice,
        invoice_filename="renamed-invoice.pdf",
        grn_bytes=grn,
        grn_filename="renamed-grn.pdf",
    )
    detail = env.wait(created.id)
    assert detail.status == "failed"
    assert detail.sample_id is None
    assert detail.error is not None and "only works with fixture pairs" in detail.error
    assert detail.report is None
    # Uploaded files are saved under the run folder even when processing fails.
    run_dir = Path(env.settings.data_path) / "runs" / detail.id
    assert (run_dir / "invoice.pdf").read_bytes() == invoice
    assert (run_dir / "grn.pdf").read_bytes() == grn


def test_get_run_unknown_returns_none_and_review_raises_not_found(env: Env) -> None:
    assert env.service.get_run("run-missing") is None
    with pytest.raises(RunNotFound) as exc:
        env.service.apply_review("run-missing", "row-inv-1", ReviewRequest(action="confirm"))
    assert exc.value.status_code == 404


# ------------------------------------------------------------------ confirm / reject
def test_confirm_pending_agent_proposal_recalculates_and_audits(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    before = _row(detail, 2)
    assert before.id == "row-inv-2"
    assert before.status == "Needs review" and before.difference is None
    assert before.decision_state == "pending"
    assert before.can_confirm is True
    assert before.source == "agent"
    assert before.pack_fact_id == "pack-sony-zve10-carton"
    assert before.grn_line is not None and before.grn_line.index == 2
    assert before.confidence == 0.93

    out = env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="confirm"))
    after = _row(out, 2)
    assert after.status == "Matched" and after.difference == 0
    assert after.decision_state == "confirmed"
    assert after.can_confirm is False
    assert after.source == "agent"
    assert after.pairing_state == "accepted"
    assert after.review_reasons == []
    assert after.issues == []
    assert after.status_phrase.detail == "Quantity fully received"
    assert after.grn_line is not None and after.grn_line.index == 2
    assert after.pack_fact_id == "pack-sony-zve10-carton"
    assert "ev-cat-pack-sony-zve10-carton" in after.evidence_ids

    summary = _summary(out)
    assert summary == {
        "total": 6,
        "matched": 3,
        "short": 1,
        "over_received": 1,
        "needs_review": 1,
        "not_on_grn": 0,
        "reviewable": 1,
    }
    # Only the reviewed row changed; the other Needs review row is untouched.
    wd = _row(out, 4)
    assert wd.status == "Needs review" and wd.decision_state == "auto"

    assert len(out.review_events) == 1
    event = out.review_events[0]
    assert event.row_id == "row-inv-2" and event.action == "confirm"
    assert event.payload["request"] == {"action": "confirm"}
    assert event.payload["before"]["status"] == "Needs review"
    assert event.payload["before"]["decision_state"] == "pending"
    assert event.payload["before"]["difference"] is None
    assert event.payload["after"]["status"] == "Matched"
    assert event.payload["after"]["difference"] == 0
    assert event.payload["after"]["decision_state"] == "confirmed"
    assert event.payload["after"]["pairing_source"] == "agent"
    assert event.payload["after"]["grn_line_id"] == "grn-2"
    assert event.payload["after"]["issues"] == []
    assert event.payload["reviewed_at"]

    # Persisted: reload from a fresh Storage instance and check stored report + event.
    reloaded = Storage(env.settings.data_path).get_run(detail.id)
    assert reloaded is not None and reloaded.report is not None
    assert _row(reloaded, 2).status == "Matched"
    assert len(reloaded.review_events) == 1
    assert reloaded.review_events[0].action == "confirm"

    # Confirming again is rejected as there is no pending proposal anymore.
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="confirm"))
    assert exc.value.status_code == 409
    assert "no pending, valid proposal" in exc.value.message.lower()


def test_confirm_is_rejected_for_rows_without_pending_proposal(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    # Short row (auto computed) and the unresolved WD row (pending but issues) are not confirmable.
    for invoice_index in (1, 4):
        row = _row(detail, invoice_index)
        assert row.can_confirm is False
        with pytest.raises(ReviewError) as exc:
            env.service.apply_review(detail.id, row.id, ReviewRequest(action="confirm"))
        assert exc.value.status_code == 409
    # Rejecting the agent proposal then trying to confirm must fail: confirm only applies to pending rows.
    rejected = env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="reject"))
    row = _row(rejected, 2)
    assert row.decision_state == "rejected" and row.can_confirm is False
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="confirm"))
    assert exc.value.status_code == 409


def test_reject_pending_proposal_keeps_row_unresolved_and_records_audit(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    out = env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="reject"))
    row = _row(out, 2)
    assert row.status == "Needs review" and row.difference is None
    assert row.invoiced_base is None and row.received_base is None
    assert row.decision_state == "rejected"
    assert row.pairing_state == "none"
    assert row.can_confirm is False
    assert row.editable is True
    assert row.source == "agent"
    assert row.grn_line is not None and row.grn_line.index == 2  # internal reference retained
    codes = [problem.code for problem in row.review_reasons]
    assert "rejected_by_reviewer" in codes
    assert "confirmation_required" not in codes
    assert "Reviewer rejected" in row.status_phrase.detail

    summary = _summary(out)
    # Rejected pairings do not free the invoice as matched, and unmatched GRN is rebuilt
    # from non-rejected rows only; the rejected pair's GRN line becomes unmatched in the view.
    assert summary["needs_review"] == 2
    assert summary["matched"] == 2
    assert out.report is not None
    assert [item.grn_line.index for item in out.report.unmatched_grn] == [2]

    event = out.review_events[-1]
    assert event.action == "reject"
    assert event.payload["before"]["status"] == "Needs review"
    assert event.payload["after"]["status"] == "Needs review"
    assert event.payload["after"]["decision_state"] == "rejected"
    assert event.payload["after"]["difference"] is None
    # The internal GRN reference is retained for audit, while pairing_state none hides it in reports.
    assert event.payload["after"]["grn_line_id"] == "grn-2"


# ------------------------------------------------------------------ edit flows
def test_edit_pairs_row_with_another_free_grn_line_and_recalculates(env: Env) -> None:
    detail = env.run_sample("pair_05_exceptions")
    tab = _row(detail, 3)
    assert tab.status == "Needs review"
    assert tab.candidate_grn_ids == ["grn-3", "grn-4"]
    assert [item.grn_line.index for item in detail.report.unmatched_grn] == [3, 4]

    out = env.service.apply_review(detail.id, "row-inv-3", ReviewRequest(action="edit", grn_line_id="grn-3"))
    row = _row(out, 3)
    assert row.status == "Matched" and row.difference == 0
    assert row.decision_state == "edited"
    assert row.source == "reviewer"
    assert row.grn_line is not None and row.grn_line.index == 3
    assert row.pairing_state == "accepted"
    assert row.can_confirm is False
    assert row.rationale == "Reviewer selected GRN line 3."
    assert row.investigation_trace  # prior agent investigation is kept for context
    assert "grn-3" in row.candidate_grn_ids
    assert row.review_reasons == []
    assert [item.grn_line.index for item in out.report.unmatched_grn] == [4]

    event = out.review_events[-1]
    assert event.action == "edit"
    assert event.payload["request"] == {"action": "edit", "grn_line_id": "grn-3"}
    assert event.payload["before"]["grn_line_id"] is None
    assert event.payload["after"]["grn_line_id"] == "grn-3"
    assert event.payload["after"]["pairing_source"] == "reviewer"
    assert event.payload["after"]["status"] == "Matched"


def test_edit_to_already_paired_grn_line_is_blocked_until_other_row_is_rejected(env: Env) -> None:
    detail = env.run_sample("pair_05_exceptions")
    lg = _row(detail, 4)
    assert lg.grn_line is not None and lg.grn_line.index == 5
    assert lg.status == "Needs review"
    assert [problem.code for problem in lg.issues] == ["grn_quantity_missing"]

    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail.id, "row-inv-3", ReviewRequest(action="edit", grn_line_id="grn-5"))
    assert exc.value.status_code == 409
    assert "GRN line 5 is already paired with or proposed for invoice line 4" in exc.value.message
    assert "Reject or edit that row first." in exc.value.message
    # Nothing changed after the blocked edit.
    unchanged = env.service.get_run(detail.id)
    assert unchanged is not None
    assert _row(unchanged, 3).status == "Needs review"
    assert [item.grn_line.index for item in unchanged.report.unmatched_grn] == [3, 4]
    assert unchanged.review_events == []

    # Reject the LG row, freeing grn-5 for the Tab row.
    rejected = env.service.apply_review(detail.id, "row-inv-4", ReviewRequest(action="reject"))
    lg_after = _row(rejected, 4)
    assert lg_after.status == "Needs review" and lg_after.difference is None
    assert lg_after.decision_state == "rejected"
    assert lg_after.pairing_state == "none"
    codes = [problem.code for problem in lg_after.review_reasons]
    assert "rejected_by_reviewer" in codes and "grn_quantity_missing" in codes
    assert [item.grn_line.index for item in rejected.report.unmatched_grn] == [3, 4, 5]

    # grn-5 has a missing quantity, so the edit is allowed but stays Needs review deterministically.
    edited = env.service.apply_review(detail.id, "row-inv-3", ReviewRequest(action="edit", grn_line_id="grn-5"))
    tab = _row(edited, 3)
    assert tab.status == "Needs review" and tab.difference is None
    assert tab.decision_state == "edited"
    assert tab.source == "reviewer"
    assert tab.grn_line is not None and tab.grn_line.index == 5
    assert [problem.code for problem in tab.issues] == ["grn_quantity_missing"]
    assert tab.can_confirm is False
    assert tab.rationale == "Reviewer selected GRN line 5."
    assert edited.report is not None
    assert [item.grn_line.index for item in edited.report.unmatched_grn] == [3, 4]
    assert [event.action for event in edited.review_events] == ["reject", "edit"]


def test_edit_with_pack_fact_resolves_or_flags_conversion(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    # Sony row: same GRN line, explicit catalogue pack fact resolves 2 cartons = 10 pcs.
    out = env.service.apply_review(
        detail.id,
        "row-inv-2",
        ReviewRequest(action="edit", grn_line_id="grn-2", pack_fact_id="pack-sony-zve10-carton"),
    )
    sony = _row(out, 2)
    assert sony.status == "Matched" and sony.difference == 0
    assert sony.decision_state == "edited"
    assert sony.source == "reviewer"
    assert sony.pack_fact_id == "pack-sony-zve10-carton"
    assert sony.pairing_state == "accepted"
    assert sony.rationale == (
        "Reviewer selected GRN line 2 with catalogue pack fact pack-sony-zve10-carton."
    )
    assert sony.conversion is not None and sony.conversion.kind == "converted"
    assert sony.conversion.pack_fact_id == "pack-sony-zve10-carton"
    assert sony.issues == []
    assert "ev-cat-pack-sony-zve10-carton" in sony.evidence_ids
    event = out.review_events[-1]
    assert event.payload["request"] == {
        "action": "edit",
        "grn_line_id": "grn-2",
        "pack_fact_id": "pack-sony-zve10-carton",
    }
    assert event.payload["after"]["pack_fact_id"] == "pack-sony-zve10-carton"

    # WD row: catalogue has no pack fact for this product; applying the Sony fact must be guarded.
    wd = _row(out, 4)
    assert wd.grn_line is not None and wd.grn_line.index == 4
    assert [problem.code for problem in wd.issues] == ["pack_fact_missing"]
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(
            detail.id, "row-inv-4",
            ReviewRequest(action="edit", grn_line_id="grn-4", pack_fact_id="pack-sony-zve10-carton"),
        )
    assert exc.value.status_code == 422
    assert "does not match" in exc.value.message
    unchanged = env.service.get_run(detail.id)
    assert _row(unchanged, 4) == wd
    assert [event.action for event in unchanged.review_events] == ["edit"]


def test_edit_with_reviewer_pack_conversion_resolves_unknown_pack_size(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")

    # Western Digital is printed as pieces on the invoice and cartons on the GRN,
    # but has no catalogue fact. The reviewer supplies the explicit product fact.
    out = env.service.apply_review(
        detail.id,
        "row-inv-4",
        ReviewRequest(
            action="edit",
            grn_line_id="grn-4",
            manual_pack_conversion={
                "pack_size": 9,
                "pack_base_unit": "pcs",
                "reason": "Confirmed on the product packaging",
            },
        ),
    )
    row = _row(out, 4)
    assert row.status == "Matched" and row.difference == 0
    assert row.decision_state == "edited"
    assert row.conversion is not None and row.conversion.kind == "converted"
    assert "reviewer: 1 carton = 9 pcs" in (row.conversion.description or "")
    assert row.pack_fact_id is None
    assert row.issues == []
    assert out.review_events[-1].payload["request"]["manual_pack_conversion"] == {
        "pack_size": 9,
        "pack_base_unit": "pcs",
        "reason": "Confirmed on the product packaging",
    }


def test_edit_validation_errors(env: Env) -> None:
    detail_04 = env.run_sample("pair_04_pack_conversion")
    detail_05 = env.run_sample("pair_05_exceptions")
    detail_07 = env.run_sample("pair_07_split_rows")

    # Unknown row id in a completed run.
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail_05.id, "row-inv-99", ReviewRequest(action="reject"))
    assert exc.value.status_code == 404 and "Row not found" in exc.value.message

    # Edit without any GRN target on a row with no current pairing.
    row_without_grn = _row(detail_07, 1)
    assert row_without_grn.grn_line is None
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail_07.id, row_without_grn.id, ReviewRequest(action="edit"))
    assert exc.value.status_code == 422
    assert exc.value.message == "Edit requires a GRN line to pair with this invoice line."

    # Unknown target GRN line.
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(
            detail_05.id, "row-inv-3", ReviewRequest(action="edit", grn_line_id="grn-nope")
        )
    assert exc.value.status_code == 422
    assert "does not exist in this run" in exc.value.message

    # Unknown pack fact on an otherwise free target.
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(
            detail_05.id,
            "row-inv-3",
            ReviewRequest(action="edit", grn_line_id="grn-3", pack_fact_id="pack-nope"),
        )
    assert exc.value.status_code == 422
    assert "not in catalogue" in exc.value.message and "fixture-catalogue-v1" in exc.value.message

    # Unknown edit target against the Sony row (current pairing exists, explicit target does not).
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(
            detail_04.id, "row-inv-2", ReviewRequest(action="edit", grn_line_id="grn-404")
        )
    assert exc.value.status_code == 422

    # None of the failed calls wrote an audit event or changed the report.
    for run_id, untouched in ((detail_04.id, detail_04), (detail_05.id, detail_05), (detail_07.id, detail_07)):
        stored = env.service.get_run(run_id)
        assert stored is not None
        assert stored.review_events == []
        assert stored.report is not None and untouched.report is not None
        assert [row.id for row in stored.report.rows] == [row.id for row in untouched.report.rows]
        assert [row.status for row in stored.report.rows] == [row.status for row in untouched.report.rows]


def test_edit_can_reject_a_free_row_by_rejecting_its_proposal(env: Env) -> None:
    # Rejecting the Tab row before editing keeps the row unresolved with no pairing.
    detail = env.run_sample("pair_05_exceptions")
    out = env.service.apply_review(detail.id, "row-inv-3", ReviewRequest(action="reject"))
    tab = _row(out, 3)
    assert tab.status == "Needs review" and tab.difference is None
    assert tab.decision_state == "rejected"
    assert tab.pairing_state == "none"
    assert out.report is not None
    assert [item.grn_line.index for item in out.report.unmatched_grn] == [3, 4]
    assert out.review_events[-1].action == "reject"


def test_review_disabled_for_invalid_document_pair(env: Env) -> None:
    detail = env.run_sample("pair_08_mismatched_reference")
    assert detail.report is not None
    assert detail.report.pair_check.valid is False
    row = detail.report.rows[0]
    for action in ("confirm", "reject"):
        with pytest.raises(ReviewError) as exc:
            env.service.apply_review(detail.id, row.id, ReviewRequest(action=action))
        assert exc.value.status_code == 409
        assert "failed reference validation" in exc.value.message
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(detail.id, row.id, ReviewRequest(action="edit", grn_line_id="grn-1"))
    assert exc.value.status_code == 409
    led = env.storage.get_run(detail.id)
    assert led is not None and led.review_events == []


def test_review_requires_completed_report(env: Env) -> None:
    import time

    created = env.service.create_run(
        invoice_bytes=b"%PDF-1.4\ninvoice text",
        invoice_filename="invoice.pdf",
        grn_bytes=b"%PDF-1.4\ngrn text",
        grn_filename="grn.pdf",
    )
    # Immediately after creation the run is queued or processing; it has no report yet.
    with pytest.raises(ReviewError) as exc:
        env.service.apply_review(created.id, "row-inv-1", ReviewRequest(action="confirm"))
    assert exc.value.status_code == 409
    assert "no completed report" in exc.value.message or exc.value.status_code == 409
    # Wait for failure and retry: still blocked.
    detail = env.wait(created.id)
    assert detail.status == "failed"
    for _ in range(100):
        if detail.status == "failed":
            break
        time.sleep(0.01)
    with pytest.raises(ReviewError) as exc2:
        env.service.apply_review(created.id, "row-inv-1", ReviewRequest(action="confirm"))
    assert exc2.value.status_code == 409
    assert "no completed report" in exc2.value.message


def test_shared_service_applies_reviews_in_sequence(env: Env) -> None:
    detail = env.run_sample("pair_04_pack_conversion")
    first = env.service.apply_review(detail.id, "row-inv-2", ReviewRequest(action="confirm"))
    assert _row(first, 2).status == "Matched"
    second = env.service.apply_review(detail.id, "row-inv-4", ReviewRequest(action="reject"))
    wd = _row(second, 4)
    assert wd.status == "Needs review" and wd.decision_state == "rejected" and wd.difference is None
    assert [event.action for event in second.review_events] == ["confirm", "reject"]
    assert _summary(second)["needs_review"] == 1
    assert _summary(second)["matched"] == 3
