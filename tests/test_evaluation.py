from __future__ import annotations

import argparse
import copy
import json
import shutil
from pathlib import Path

import pytest

import grn_checker.evaluation as evaluation
from grn_checker.config import Settings
from grn_checker.evaluation import (
    _aggregate,
    _apply_review_plan,
    _compare_extraction,
    _evaluate_pair,
    _fmt_ratio,
    _load_suite_entries,
    _num_eq,
    _percentile,
    _ratio,
    _render_markdown,
    _unit_key,
    run_evaluation,
)
from grn_checker.schemas import ExtractedLine


def _args(**overrides) -> argparse.Namespace:
    base = {
        "provider": "replay",
        "suite": "fixtures",
        "pairs": None,
        "out": "unused.json",
        "report": "unused.md",
    }
    base.update(overrides)
    return argparse.Namespace(**base)


@pytest.fixture()
def suite_entry(fixtures_dir: Path) -> dict:
    entries = _load_suite_entries(
        Settings(
            model_provider="replay",
            fixtures_dir=fixtures_dir,
            data_dir=Path("unused"),
        ),
        "fixtures",
        ["pair_04_pack_conversion"],
    )
    assert len(entries) == 1
    return entries[0]


@pytest.fixture()
def mini_suite(tmp_path: Path, fixtures_dir: Path) -> Path:
    """A one-pair fixture suite with a deliberately wrong expected JSON."""
    root = tmp_path / "mini-suite"
    (root / "invoices").mkdir(parents=True)
    (root / "grns").mkdir()
    (root / "expected").mkdir()
    (root / "replay").mkdir()
    shutil.copy2(fixtures_dir / "invoices" / "invoice_51109303.pdf", root / "invoices" / "invoice_51109303.pdf")
    shutil.copy2(fixtures_dir / "grns" / "pair_01_exact_grn.pdf", root / "grns" / "pair_01_exact_grn.pdf")
    shutil.copy2(fixtures_dir / "replay" / "pair_01_exact.json", root / "replay" / "pair_x.json")
    expected = json.loads((fixtures_dir / "expected" / "pair_01_exact.json").read_text(encoding="utf-8"))
    expected["rows"][0]["initial_status"] = "Needs review"
    (root / "expected" / "pair_x.json").write_text(json.dumps(expected), encoding="utf-8")
    (root / "pairs.json").write_text(
        json.dumps(
            [
                {
                    "id": "pair_x",
                    "name": "Deliberately wrong expectation",
                    "cases": ["failure path"],
                    "invoice_filename": "invoice_51109303.pdf",
                    "grn_filename": "pair_01_exact_grn.pdf",
                }
            ]
        ),
        encoding="utf-8",
    )
    return root


# ------------------------------------------------------------------ small helpers
def test_num_eq_and_unit_key_and_ratio_helpers() -> None:
    assert _num_eq(None, None) is True
    assert _num_eq(None, 0.0) is False
    assert _num_eq(0.0, None) is False
    assert _num_eq(1.0000000001, 1.0) is True
    assert _num_eq(1.01, 1.0) is False

    assert _unit_key(None) is None
    assert _unit_key("PCS") == "pcs"
    assert _unit_key("pieces") == "pcs"
    assert _unit_key("bottles") == "bottle"
    assert _unit_key("bottle") == "bottle"
    assert _unit_key("cartons") == _unit_key("carton")
    assert _unit_key("   ") is None

    assert _ratio(1, 4) == 0.25
    assert _ratio(0, 0) is None
    assert _fmt_ratio(0.875) == "87.5%"
    assert _fmt_ratio(None) == "n/a"


def test_percentile_edge_cases() -> None:
    assert _percentile([], 0.5) is None
    assert _percentile([2.0], 0.95) == 2.0
    assert _percentile([3.0, 1.0, 4.0, 2.0], 0.5) == 2.5
    assert _percentile([3.0, 1.0, 4.0, 2.0], 0.0) == 1.0
    assert _percentile([3.0, 1.0, 4.0, 2.0], 1.0) == 4.0
    assert _percentile([1.0, 2.0, 3.0, 4.0], 0.95) == 3.85


def test_compare_extraction_counts_sku_quantity_and_unit() -> None:
    reference = [
        {"sku": None, "quantity": 10, "unit": "pcs"},
        {"sku": "SKU-1", "quantity": 2.5, "unit": "bottles"},
        {"sku": None, "quantity": 3, "unit": "cartons"},
    ]
    actual = [
        ExtractedLine(product_name="A", quantity=10, unit="PCS"),  # matches (case-insensitive unit)
        ExtractedLine(product_name="B", sku="sku 1", quantity=2.5, unit="bottle"),  # matches via normalise
        ExtractedLine(product_name="C", quantity=4, unit="cartons"),  # wrong quantity
    ]
    assert _compare_extraction(actual, reference) == (2, 3)
    # Missing rows count as total but never as correct.
    assert _compare_extraction(actual[:1], reference) == (1, 3)
    assert _compare_extraction(actual, reference[:1]) == (1, 3)


# ------------------------------------------------------------------ review plan
def test_apply_review_plan_confirms_pending_proposal(replay_results) -> None:
    report = copy.deepcopy(replay_results["pair_04_pack_conversion"].report)
    before = next(row for row in report.rows if row.invoice_line.index == 2)
    assert before.decision_state == "pending" and before.can_confirm is True
    ok, failures = _apply_review_plan(
        report,
        [
            {
                "invoice_index": 2,
                "action": "confirm",
                "grn_line_index": 2,
                "pack_fact_id": "pack-sony-zve10-carton",
            }
        ],
    )
    assert ok is True and failures == []
    after = next(row for row in report.rows if row.invoice_line.index == 2)
    assert after.status == "Matched" and after.difference == 0
    assert after.decision_state == "confirmed"
    summary = report.summary.model_dump()
    assert summary["matched"] == 3 and summary["needs_review"] == 1 and summary["reviewable"] == 1


def test_apply_review_plan_confirm_validates_row_expectations(replay_results) -> None:
    def fresh():
        return copy.deepcopy(replay_results["pair_04_pack_conversion"].report)

    # Wrong GRN line index in the plan.
    report = fresh()
    ok, failures = _apply_review_plan(
        report, [{"invoice_index": 2, "action": "confirm", "grn_line_index": 9}]
    )
    assert ok is False and len(failures) == 1
    assert "proposed GRN 2, expected 9" in failures[0]
    # The plan still applies confirmation; the mismatched expectation is recorded as a failure.
    row = next(row for row in report.rows if row.invoice_line.index == 2)
    assert row.decision_state == "confirmed" and row.status == "Matched"

    # Wrong pack fact id in the plan.
    report = fresh()
    ok, failures = _apply_review_plan(
        report,
        [{"invoice_index": 2, "action": "confirm", "pack_fact_id": "pack-other"}],
    )
    assert ok is False and "pack fact 'pack-sony-zve10-carton', expected 'pack-other'" in failures[0]

    # Non-pending / non-confirmable row (auto Short row).
    report = fresh()
    ok, failures = _apply_review_plan(report, [{"invoice_index": 1, "action": "confirm"}])
    assert ok is False and "was not pending/confirmable" in failures[0]

    # Pending-looking row with issues (WD row) cannot be confirmed either.
    report = fresh()
    ok, failures = _apply_review_plan(report, [{"invoice_index": 4, "action": "confirm"}])
    assert ok is False and "was not pending/confirmable" in failures[0]

    # Missing invoice line index.
    report = fresh()
    ok, failures = _apply_review_plan(report, [{"invoice_index": 99, "action": "confirm"}])
    assert ok is False and failures == ["review plan: invoice line 99 not found"]


def test_apply_review_plan_reject_and_unsupported_actions(replay_results) -> None:
    report = copy.deepcopy(replay_results["pair_04_pack_conversion"].report)
    ok, failures = _apply_review_plan(report, [{"invoice_index": 2, "action": "reject"}])
    assert ok is True and failures == []
    row = next(item for item in report.rows if item.invoice_line.index == 2)
    assert row.status == "Needs review" and row.difference is None
    assert row.decision_state == "rejected" and row.pairing_state == "none"
    assert report.summary.matched == 2 and report.summary.needs_review == 2

    report = copy.deepcopy(replay_results["pair_04_pack_conversion"].report)
    ok, failures = _apply_review_plan(
        report, [{"invoice_index": 2, "action": "edit", "grn_line_index": 2}]
    )
    assert ok is False and "edit actions are not supported" in failures[0]
    assert next(item for item in report.rows if item.invoice_line.index == 2).decision_state == "pending"

    ok, failures = _apply_review_plan(report, [{"invoice_index": 2, "action": "dance"}])
    assert ok is False and "unknown action 'dance'" in failures[0]

    # The same row can be rejected after a failed plan entry; final refresh still runs.
    ok, failures = _apply_review_plan(
        report,
        [{"invoice_index": 2, "action": "dance"}, {"invoice_index": 2, "action": "reject"}],
    )
    assert ok is False and len(failures) == 1
    row = next(item for item in report.rows if item.invoice_line.index == 2)
    assert row.decision_state == "rejected"


# ------------------------------------------------------------------ pair evaluation
def test_evaluate_pair_passes_fixture_pair_04(suite_entry: dict, replay_settings: Settings) -> None:
    settings = replay_settings.model_copy(update={"data_dir": replay_settings.data_dir / "eval-test"})
    result = _evaluate_pair(suite_entry, settings=settings)
    assert result["ok"] is True and result["status"] == "passed"
    assert result["error"] is None and result["failures"] == []
    assert result["pair_id"] == "pair_04_pack_conversion" and result["suite"] == "fixtures"
    assert result["provider"] == "replay" and result["model"] == "deterministic-fixture-replay"
    assert result["cloud_used"] is False
    assert result["pair_check"] == {"actual": True, "expected": True}
    assert result["rows"]["total"] == 6
    assert result["rows"]["initial_exact"] == 6 and result["rows"]["final_exact"] == 6
    assert result["rows"]["wrong_auto"] == []
    # pair_04 contains exactly one pending agent proposal (needs review) and one flagged unresolved row.
    assert result["review"] == {
        "should_flag": 2,
        "flagged": 2,
        "true_positive": 2,
        "false_positive": 0,
        "false_negative": 0,
    }
    assert result["review_plan_ok"] is True and result["unmatched_grn_ok"] is True
    assert result["extraction"]["total"] == 12
    assert result["extraction"]["correct"] == result["extraction"]["total"]
    assert result["initial_summary"] == {
        "matched": 2,
        "short": 1,
        "over_received": 1,
        "needs_review": 2,
        "not_on_grn": 0,
        "total": 6,
    }
    assert result["final_summary"]["matched"] == 3
    assert result["final_summary"]["needs_review"] == 1
    assert result["latency_seconds"] >= 0


def test_evaluate_pair_detects_wrong_expected_values(suite_entry: dict, tmp_path: Path, replay_settings: Settings) -> None:
    expected = json.loads(Path(suite_entry["expected_path"]).read_text(encoding="utf-8"))
    expected["expected_pair_check"]["valid"] = False
    expected["expected_unmatched_grn_indices"] = [1, 2, 3]
    for row in expected["rows"]:
        row["final_status"] = "Needs review"
        row["final_difference"] = None
        row["final_decision_state"] = "pending"
        row["paired_after_review"] = False
    expected["expected_summary_after_review"] = {"matched": 0}
    expected["review_plan"] = [{"invoice_index": 1, "action": "edit", "grn_line_index": 1}]
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps(expected), encoding="utf-8")

    entry = dict(suite_entry)
    entry["expected_path"] = wrong
    settings = replay_settings.model_copy(update={"data_dir": tmp_path / "data"})
    result = _evaluate_pair(entry, settings=settings)
    assert result["ok"] is False and result["status"] == "failed"
    joined = "\n".join(result["failures"])
    assert "pair check: got True, expected False" in joined
    assert "unmatched GRN" in joined
    assert "edit actions are not supported" in joined
    assert "final summary" in joined
    assert "final got status=" in joined
    assert result["rows"]["initial_exact"] == 6
    assert result["rows"]["final_exact"] == 0
    assert result["final_summary"]["matched"] == 2  # report itself was not changed to the fake expectation


def test_evaluate_pair_handles_pipeline_error_without_raising(suite_entry: dict, replay_settings: Settings) -> None:
    entry = dict(suite_entry)
    entry["pair"] = {**suite_entry["pair"], "invoice_filename": "missing_invoice.pdf"}
    result = _evaluate_pair(entry, settings=replay_settings)
    assert result["ok"] is False and result["status"] == "error"
    assert result["error"] is not None and "Ingest" in result["error"]
    assert result["failures"] and "pipeline error in Ingest" in result["failures"][0]
    assert result["latency_seconds"] >= 0


# ------------------------------------------------------------------ aggregation / markdown
def test_aggregate_mixed_results_metrics_and_failures(suite_entry: dict, tmp_path: Path, replay_settings: Settings) -> None:
    settings = replay_settings.model_copy(update={"data_dir": tmp_path / "data"})
    passed = _evaluate_pair(suite_entry, settings=settings)
    failed = copy.deepcopy(passed)
    failed.update(
        {
            "pair_id": "pair_failed",
            "ok": False,
            "status": "failed",
            "failures": ["some failure"],
            "latency_seconds": max(3.0, passed["latency_seconds"] + 1.0),
        }
    )
    errored = {
        "pair_id": "pair_error",
        "suite": "fixtures",
        "ok": False,
        "status": "error",
        "error": "Ingest: bad",
        "latency_seconds": 1.0,
        "failures": ["pipeline error in Ingest: bad"],
    }
    payload = _aggregate([passed, failed, errored], suite="fixtures", provider="replay")
    assert payload["suite"] == "fixtures" and payload["provider_requested"] == "replay"
    assert payload["pairs"] == 3 and payload["pairs_correct"] == 1 and payload["pairs_failed"] == 2
    assert payload["errors"] == 1
    # Error results are excluded from executed row/review/extraction metrics but counted in pairs.
    # The failed copy still executed, so row totals include both executed results.
    assert payload["rows"] == passed["rows"]["total"] * 2
    assert payload["auto_computed"] == passed["rows"]["auto_computed_total"] * 2
    assert payload["review_plan_pairs"] == 2 and payload["review_plan_pairs_ok"] == 2
    metrics = payload["metrics"]
    assert metrics["end_to_end_accuracy"] == round(1 / 3, 4)
    assert metrics["extraction_accuracy"] == 1.0
    assert metrics["auto_match_accuracy"] == 1.0
    assert metrics["wrong_auto_confident_rate"] == 0.0
    assert metrics["review_precision"] == 1.0 and metrics["review_recall"] == 1.0
    assert metrics["pair_check_accuracy"] == 1.0 and metrics["unmatched_grn_accuracy"] == 1.0
    assert payload["providers"] == ["replay"] and payload["models"] == ["deterministic-fixture-replay"]
    assert payload["cloud_used_pairs"] == 0
    assert [item["pair_id"] for item in payload["failures"]] == ["pair_failed", "pair_error"]
    assert payload["failures"][1]["reasons"] == ["pipeline error in Ingest: bad"]
    # Latency includes the error result (it has a measured latency).
    assert metrics["max_latency_seconds"] == failed["latency_seconds"]
    assert metrics["median_latency_seconds"] is not None and metrics["p95_latency_seconds"] is not None
    assert payload["generated_at"]


def test_aggregate_empty_results_is_safe() -> None:
    payload = _aggregate([], suite="fixtures", provider="replay")
    assert payload["pairs"] == 0 and payload["metrics"]["end_to_end_accuracy"] is None
    assert payload["metrics"]["extraction_accuracy"] is None
    assert payload["metrics"]["median_latency_seconds"] is None
    assert payload["providers"] == [] and payload["models"] == []
    assert payload["failures"] == []


def test_render_markdown_includes_tables_metrics_and_failures(suite_entry: dict, tmp_path: Path, replay_settings: Settings) -> None:
    settings = replay_settings.model_copy(update={"data_dir": tmp_path / "data"})
    passed = _evaluate_pair(suite_entry, settings=settings)
    passed["cases"] = ["pack conversion", "catalogue fact"]
    payload = _aggregate([passed], suite="fixtures", provider="replay")
    payload["results"] = [passed]
    markdown = _render_markdown(payload)
    assert markdown.startswith("# Evaluation report")
    assert "Generated:" in markdown
    assert "Endpoint" not in markdown  # sanity: no accidental template text
    assert "`replay` is a deterministic fixture provider" in markdown
    assert "| End-to-end pair accuracy | 100.0% (1/1) |" in markdown
    assert "| Extraction accuracy (SKU, quantity, unit) | 100.0% (12/12) |" in markdown
    assert "| `pair_04_pack_conversion` | pack conversion, catalogue fact |" in markdown
    assert "PASS |" in markdown
    assert "No failures in this run." in markdown
    assert "Review plans matched: 1/1." in markdown

    # Error result rendering path.
    error_payload = _aggregate(
        [{"pair_id": "pair_err", "suite": "fixtures", "ok": False, "status": "error", "error": "Ingest: boom", "failures": ["pipeline error in Ingest: boom"], "latency_seconds": 0.2}],
        suite="fixtures",
        provider="replay",
    )
    error_payload["results"] = [
        {"pair_id": "pair_err", "suite": "fixtures", "ok": False, "status": "error", "error": "Ingest: boom", "failures": ["pipeline error in Ingest: boom"]}
    ]
    error_md = _render_markdown(error_payload)
    assert "| `pair_err` | — | — | — | — | — | — | — | ERROR: Ingest: boom |" in error_md
    assert "### `pair_err` (fixtures)" in error_md
    assert "- pipeline error in Ingest: boom" in error_md


# ------------------------------------------------------------------ run_evaluation CLI flow
def test_run_evaluation_full_fixture_suite_passes_24_of_24(tmp_path: Path, capsys) -> None:
    out_path = tmp_path / "evaluation-results.json"
    report_path = tmp_path / "EVALUATION.md"
    code = run_evaluation(
        _args(provider="replay", suite="fixtures", pairs=None, out=str(out_path), report=str(report_path))
    )
    captured = capsys.readouterr().out
    assert code == 0
    assert "Pairs correct: 24/24" in captured
    assert "FAIL" not in captured
    assert "PASS pair_01_exact" in captured
    assert str(out_path) in captured and str(report_path) in captured

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["suite"] == "fixtures" and payload["provider_requested"] == "replay"
    assert payload["pairs"] == 24 and payload["pairs_correct"] == 24 and payload["pairs_failed"] == 0
    assert payload["errors"] == 0 and payload["failures"] == []
    assert payload["providers"] == ["replay"] and payload["models"] == ["deterministic-fixture-replay"]
    assert payload["cloud_used_pairs"] == 0
    assert payload["review_plan_pairs"] == 1 and payload["review_plan_pairs_ok"] == 1
    metrics = payload["metrics"]
    assert metrics["end_to_end_accuracy"] == 1.0
    assert metrics["extraction_accuracy"] == 1.0
    assert metrics["auto_match_accuracy"] == 1.0
    assert metrics["wrong_auto_confident_rate"] == 0.0
    assert metrics["review_precision"] == 1.0 and metrics["review_recall"] == 1.0
    assert metrics["row_initial_exact_accuracy"] == 1.0
    assert metrics["row_final_exact_accuracy"] == 1.0
    assert metrics["pair_check_accuracy"] == 1.0
    assert metrics["unmatched_grn_accuracy"] == 1.0
    assert metrics["median_latency_seconds"] is not None
    assert metrics["p95_latency_seconds"] is not None
    assert metrics["max_latency_seconds"] is not None
    assert payload["rows"] > 100
    assert payload["wrong_auto_confident"] == 0

    results = payload["results"]
    assert len(results) == 24
    assert all(item["ok"] is True and item["status"] == "passed" for item in results)
    assert all(item["failures"] == [] for item in results)
    assert {item["pair_id"] for item in results} >= {
        "pair_01_exact",
        "pair_04_pack_conversion",
        "pair_05_exceptions",
        "pair_13_adversarial_note",
        "pair_24_absence_challenged",
    }
    for item in results:
        assert item["cases"]  # every pair carries labelled case tags into the payload
        assert item["rows"]["initial_exact"] == item["rows"]["total"]
        assert item["rows"]["final_exact"] == item["rows"]["total"]

    report = report_path.read_text(encoding="utf-8")
    assert report.startswith("# Evaluation report")
    assert "Detailed report" not in report
    assert "| End-to-end pair accuracy | 100.0% (24/24) |" in report
    assert "No failures in this run." in report
    assert "## Per-pair results" in report and "## Failure breakdown" in report and "## Notes" in report
    for item in results:
        assert f"| `{item['pair_id']}` |" in report


def test_run_evaluation_pair_subset_and_no_match(tmp_path: Path, capsys) -> None:
    out_path = tmp_path / "subset.json"
    report_path = tmp_path / "subset.md"
    code = run_evaluation(
        _args(
            provider="replay",
            suite="fixtures",
            pairs=["pair_01_exact", "pair_04_pack_conversion"],
            out=str(out_path),
            report=str(report_path),
        )
    )
    captured = capsys.readouterr().out
    assert code == 0
    assert "Pairs correct: 2/2" in captured
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["pairs"] == 2
    assert [item["pair_id"] for item in payload["results"]] == ["pair_01_exact", "pair_04_pack_conversion"]
    assert payload["review_plan_pairs"] == 1 and payload["review_plan_pairs_ok"] == 1
    assert payload["metrics"]["end_to_end_accuracy"] == 1.0

    missing_out = tmp_path / "none.json"
    missing_report = tmp_path / "none.md"
    code = run_evaluation(
        _args(
            provider="replay",
            suite="fixtures",
            pairs=["pair_does_not_exist"],
            out=str(missing_out),
            report=str(missing_report),
        )
    )
    captured = capsys.readouterr().out
    assert code == 2
    assert "No evaluation pairs matched the requested suite/pairs." in captured
    assert "Requested: pair_does_not_exist" in captured
    assert "Available:" in captured and "pair_01_exact" in captured
    assert not missing_out.exists() and not missing_report.exists()


def test_run_evaluation_reports_failures_with_exit_code_1(
    mini_suite: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    settings = Settings(
        model_provider="replay",
        fixtures_dir=mini_suite,
        data_dir=tmp_path / "data",
        cloud_fallback_enabled=False,
    )
    monkeypatch.setattr(evaluation, "get_settings", lambda: settings)
    out_path = tmp_path / "mini-results.json"
    report_path = tmp_path / "mini-report.md"
    code = run_evaluation(
        _args(provider="replay", suite="fixtures", pairs=None, out=str(out_path), report=str(report_path))
    )
    captured = capsys.readouterr().out
    assert code == 1
    assert "FAIL pair_x" in captured
    assert "Pairs correct: 0/1" in captured

    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["pairs"] == 1 and payload["pairs_correct"] == 0 and payload["pairs_failed"] == 1
    assert payload["errors"] == 0
    assert len(payload["failures"]) == 1
    failure = payload["failures"][0]
    assert failure["pair_id"] == "pair_x" and failure["suite"] == "fixtures"
    assert any("invoice line 1: initial got status='Matched'" in reason for reason in failure["reasons"])
    assert payload["metrics"]["end_to_end_accuracy"] == 0.0
    assert payload["metrics"]["pair_check_accuracy"] == 1.0

    report = report_path.read_text(encoding="utf-8")
    assert "| `pair_x` | failure path |" in report
    assert "FAIL |" in report
    assert "### `pair_x` (fixtures)" in report
    assert "- invoice line 1: initial got status='Matched'" in report


def test_run_evaluation_uses_all_suite_by_default_but_reports_missing_eval(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    # "all" combines fixtures + repo eval dir; in the repo only fixtures exists unless eval is added.
    out_path = tmp_path / "all.json"
    report_path = tmp_path / "all.md"
    code = run_evaluation(
        _args(
            provider="replay",
            suite="all",
            pairs=["pair_01_exact"],
            out=str(out_path),
            report=str(report_path),
        )
    )
    assert code == 0
    captured = capsys.readouterr().out
    assert "PASS pair_01_exact" in captured
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["suite"] == "all" and payload["pairs"] == 1
    assert payload["results"][0]["suite"] == "fixtures"

    # The eval suite directory does not exist in this repo, so suite="eval" has no pairs.
    code = run_evaluation(
        _args(provider="replay", suite="eval", pairs=None, out=str(tmp_path / "x.json"), report=str(tmp_path / "x.md"))
    )
    assert code == 2
    assert "No evaluation pairs matched" in capsys.readouterr().out
