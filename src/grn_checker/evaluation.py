"""Evaluation runner for the labelled fixture suite and any extra eval suite.

Run with:
    uv run grn-checker evaluate --provider replay
    uv run grn-checker evaluate --provider ollama --suite fixtures

Deterministic unit/golden tests live under ``tests/``. This runner is the benchmark
harness: it supports the deterministic ``replay`` provider (validates the fixture
suite, matching, calculation and review flow) and live providers (Ollama/Gemini).
"""

from __future__ import annotations

import json
import math
import statistics
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import REPO_ROOT, Settings, get_settings
from .evidence import number_in_text  # noqa: F401  (kept for parity with fixture docs)
from .normalize import normalize_identifier
from .pipeline.runner import PipelineError, run_pipeline
from .reconcile import finalize_row, refresh_report
from .units import unit_info

TOLERANCE = 1e-6


# --------------------------------------------------------------------------- helpers
def _num_eq(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return math.isclose(float(left), float(right), abs_tol=TOLERANCE)


def _unit_key(value: str | None) -> str | None:
    if value is None:
        return None
    info = unit_info(value)
    return info.canonical or value.strip().casefold() or None


def _pair_dirs(settings: Settings, suite: str) -> list[tuple[str, Path]]:
    dirs: list[tuple[str, Path]] = []
    if suite in ("fixtures", "all"):
        if (settings.fixtures_dir / "pairs.json").exists():
            dirs.append(("fixtures", settings.fixtures_dir))
    if suite in ("eval", "all"):
        eval_dir = REPO_ROOT / "eval"
        if (eval_dir / "pairs.json").exists():
            dirs.append(("eval", eval_dir))
    return dirs


def _load_suite_entries(settings: Settings, suite: str, only: list[str] | None) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for suite_name, directory in _pair_dirs(settings, suite):
        raw = json.loads((directory / "pairs.json").read_text(encoding="utf-8"))
        pairs = raw.get("pairs", raw) if isinstance(raw, dict) else raw
        for pair in pairs:
            pair_id = pair["id"]
            if only and pair_id not in only:
                continue
            expected_rel = pair.get("expected_file") or f"expected/{pair_id}.json"
            replay_rel = pair.get("replay_file") or f"replay/{pair_id}.json"
            entries.append(
                {
                    "suite": suite_name,
                    "suite_dir": directory,
                    "pair": pair,
                    "pair_id": pair_id,
                    "expected_path": directory / expected_rel,
                    "replay_path": directory / replay_rel,
                }
            )
    return entries


def _compare_extraction(
    actual_items: list[Any], reference_items: list[dict[str, Any]]
) -> tuple[int, int]:
    """Return (correct, total): SKU, quantity and canonical unit at each index."""
    total = max(len(actual_items), len(reference_items))
    correct = 0
    for index in range(total):
        if index >= len(actual_items) or index >= len(reference_items):
            continue
        actual = actual_items[index]
        ref = reference_items[index]
        sku_ok = normalize_identifier(actual.sku) == normalize_identifier(ref.get("sku"))
        qty_ok = _num_eq(actual.quantity, ref.get("quantity"))
        unit_ok = _unit_key(actual.unit) == _unit_key(ref.get("unit"))
        if sku_ok and qty_ok and unit_ok:
            correct += 1
    return correct, total


def _apply_review_plan(report: Any, plan: list[dict[str, Any]]) -> tuple[bool, list[str]]:
    """Apply expected reviewer confirmations in memory; return (ok, failures)."""
    ok = True
    failures: list[str] = []
    for action in plan:
        invoice_index = action.get("invoice_index")
        kind = action.get("action")
        row = next((item for item in report.rows if item.invoice_line.index == invoice_index), None)
        if row is None:
            ok = False
            failures.append(f"review plan: invoice line {invoice_index} not found")
            continue
        if kind == "confirm":
            if not row.can_confirm or row.decision_state != "pending":
                ok = False
                failures.append(
                    f"review plan: invoice line {invoice_index} was not pending/confirmable "
                    f"(status={row.status}, state={row.decision_state})"
                )
                continue
            if action.get("grn_line_index") is not None:
                actual_grn = row.grn_line.index if row.grn_line else None
                if actual_grn != action["grn_line_index"]:
                    ok = False
                    failures.append(
                        f"review plan: invoice line {invoice_index} proposed GRN "
                        f"{actual_grn}, expected {action['grn_line_index']}"
                    )
            if action.get("pack_fact_id") and row.pack_fact_id != action["pack_fact_id"]:
                ok = False
                failures.append(
                    f"review plan: invoice line {invoice_index} pack fact "
                    f"{row.pack_fact_id!r}, expected {action['pack_fact_id']!r}"
                )
            row.decision_state = "confirmed"
            finalize_row(row)
        elif kind == "reject":
            row.decision_state = "rejected"
            finalize_row(row)
        elif kind == "edit":
            target = next((line for line in report.grn_lines if line.index == action.get("grn_line_index")), None)
            if target is None:
                ok = False
                failures.append(f"review plan: edit target GRN line {action.get('grn_line_index')} missing")
                continue
            # The evaluation fixtures do not currently use edit plans; record an explicit failure.
            ok = False
            failures.append("review plan: edit actions are not supported by the evaluation runner")
        else:
            ok = False
            failures.append(f"review plan: unknown action {kind!r}")
    refresh_report(report)
    return ok, failures


def _evaluate_pair(
    entry: dict[str, Any],
    *,
    settings: Settings,
) -> dict[str, Any]:
    pair_id = entry["pair_id"]
    pair = entry["pair"]
    directory: Path = entry["suite_dir"]
    expected = json.loads(entry["expected_path"].read_text(encoding="utf-8"))
    replay_ref: dict[str, Any] | None = None
    if entry["replay_path"].exists():
        replay_ref = json.loads(entry["replay_path"].read_text(encoding="utf-8"))

    failures: list[str] = []
    started = time.perf_counter()
    try:
        result = run_pipeline(
            invoice_source=directory / "invoices" / pair["invoice_filename"],
            grn_source=directory / "grns" / pair["grn_filename"],
            invoice_filename=pair["invoice_filename"],
            grn_filename=pair["grn_filename"],
            settings=settings,
            pair_id=pair_id,
        )
    except PipelineError as exc:
        latency = time.perf_counter() - started
        return {
            "pair_id": pair_id,
            "suite": entry["suite"],
            "ok": False,
            "status": "error",
            "error": f"{exc.stage}: {exc.message}",
            "latency_seconds": round(latency, 4),
            "failures": [f"pipeline error in {exc.stage}: {exc.message}"],
        }
    latency = time.perf_counter() - started
    report = result.report

    # ------------------------------------------------------------ extraction
    extraction_total = 0
    extraction_correct = 0
    if replay_ref:
        inv_ref = (replay_ref.get("invoice") or {}).get("items") or []
        grn_ref = (replay_ref.get("grn") or {}).get("items") or []
        actual_inv = result.invoice_document.extraction.items if result.invoice_document.extraction else []
        actual_grn = result.grn_document.extraction.items if result.grn_document.extraction else []
        inv_ok, inv_total = _compare_extraction(actual_inv, inv_ref)
        grn_ok, grn_total = _compare_extraction(actual_grn, grn_ref)
        extraction_correct = inv_ok + grn_ok
        extraction_total = inv_total + grn_total

    # ------------------------------------------------------------ initial rows
    expected_rows = {row["invoice_index"]: row for row in expected["rows"]}
    actual_by_inv = {row.invoice_line.index: row for row in report.rows}

    row_actual_initial: dict[int, dict[str, Any]] = {}
    auto_total = 0
    auto_correct = 0
    wrong_auto: list[dict[str, Any]] = []
    should_review = 0
    flagged_review = 0
    true_positive = 0
    false_positive = 0
    false_negative = 0

    for inv_index, exp in expected_rows.items():
        row = actual_by_inv.get(inv_index)
        if row is None:
            failures.append(f"invoice line {inv_index}: missing from report")
            continue
        grn_index = row.grn_line.index if row.grn_line else None
        initial_ok = (
            row.status == exp["initial_status"]
            and _num_eq(row.difference, exp["initial_difference"])
            and grn_index == exp["grn_line_index"]
        )
        row_actual_initial[inv_index] = {
            "row": row,
            # Snapshot the pre-review status now: review plans below mutate rows in place.
            "initial_status": row.status,
            "initial_exact": initial_ok,
            "grn_index": grn_index,
        }
        if not initial_ok:
            failures.append(
                f"invoice line {inv_index}: initial got status={row.status!r} diff={row.difference!r} "
                f"grn={grn_index!r}; expected status={exp['initial_status']!r} "
                f"diff={exp['initial_difference']!r} grn={exp['grn_line_index']!r}"
            )

        exp_needs = exp["initial_status"] == "Needs review"
        act_needs = row.status == "Needs review"
        should_review += int(exp_needs)
        flagged_review += int(act_needs)
        if exp_needs and act_needs:
            true_positive += 1
        elif not exp_needs and act_needs:
            false_positive += 1
        elif exp_needs and not act_needs:
            false_negative += 1

        auto_computed = (
            row.decision_state == "auto" and row.status in ("Matched", "Short", "Over-received")
        )
        if auto_computed:
            auto_total += 1
            if initial_ok:
                auto_correct += 1
            else:
                wrong_auto.append(
                    {
                        "invoice_index": inv_index,
                        "actual_status": row.status,
                        "actual_difference": row.difference,
                        "actual_grn_index": grn_index,
                        "expected_status": exp["initial_status"],
                        "expected_difference": exp["initial_difference"],
                        "expected_grn_index": exp["grn_line_index"],
                    }
                )

    pair_check_ok = report.pair_check.valid == expected["expected_pair_check"]["valid"]
    if not pair_check_ok:
        failures.append(
            f"pair check: got {report.pair_check.valid}, expected {expected['expected_pair_check']['valid']}"
        )

    unmatched_actual = [u.grn_line.index for u in report.unmatched_grn]
    unmatched_ok = unmatched_actual == expected["expected_unmatched_grn_indices"]
    if not unmatched_ok:
        failures.append(
            f"unmatched GRN: got {unmatched_actual}, expected {expected['expected_unmatched_grn_indices']}"
        )

    # ------------------------------------------------------------ review plan and final rows
    review_plan_ok, plan_failures = _apply_review_plan(report, expected.get("review_plan") or [])
    if not review_plan_ok:
        failures.extend(plan_failures)

    final_exact_count = 0
    for inv_index, exp in expected_rows.items():
        row = actual_by_inv.get(inv_index)
        if row is None:
            continue
        grn_index = row.grn_line.index if row.grn_line else None
        paired_after_review = row.grn_line is not None and row.decision_state != "rejected"
        final_ok = (
            row.status == exp["final_status"]
            and _num_eq(row.difference, exp["final_difference"])
            and grn_index == exp["grn_line_index"]
            and row.decision_state == exp["final_decision_state"]
            and paired_after_review == exp["paired_after_review"]
        )
        if final_ok:
            final_exact_count += 1
        else:
            failures.append(
                f"invoice line {inv_index}: final got status={row.status!r} diff={row.difference!r} "
                f"grn={grn_index!r} state={row.decision_state!r}; expected status={exp['final_status']!r} "
                f"diff={exp['final_difference']!r} grn={exp['grn_line_index']!r} "
                f"state={exp['final_decision_state']!r}"
            )

    final_summary = report.summary.model_dump()
    expected_final_summary = expected["expected_summary_after_review"]
    summary_ok = all(
        final_summary.get(key) == value for key, value in expected_final_summary.items()
    )
    if not summary_ok:
        failures.append(f"final summary: got {final_summary}, expected {expected_final_summary}")

    initial_summary_actual = {
        "matched": sum(1 for v in row_actual_initial.values() if v["initial_status"] == "Matched"),
        "short": sum(1 for v in row_actual_initial.values() if v["initial_status"] == "Short"),
        "over_received": sum(1 for v in row_actual_initial.values() if v["initial_status"] == "Over-received"),
        "needs_review": sum(1 for v in row_actual_initial.values() if v["initial_status"] == "Needs review"),
        "not_on_grn": sum(1 for v in row_actual_initial.values() if v["initial_status"] == "Not on GRN"),
    }

    ok = len(failures) == 0
    return {
        "pair_id": pair_id,
        "suite": entry["suite"],
        "ok": ok,
        "status": "passed" if ok else "failed",
        "error": None,
        "latency_seconds": round(latency, 4),
        "provider": report.provider,
        "model": report.model,
        "cloud_used": report.cloud_used,
        "pair_check": {"actual": report.pair_check.valid, "expected": expected["expected_pair_check"]["valid"]},
        "initial_summary": {**initial_summary_actual, "total": len(report.rows)},
        "expected_initial_summary": expected["expected_summary"],
        "final_summary": final_summary,
        "expected_final_summary": expected_final_summary,
        "rows": {
            "total": len(expected_rows),
            "initial_exact": sum(1 for v in row_actual_initial.values() if v["initial_exact"]),
            "final_exact": final_exact_count,
            "auto_computed_total": auto_total,
            "auto_computed_correct": auto_correct,
            "wrong_auto": wrong_auto,
        },
        "review": {
            "should_flag": should_review,
            "flagged": flagged_review,
            "true_positive": true_positive,
            "false_positive": false_positive,
            "false_negative": false_negative,
        },
        "extraction": {"correct": extraction_correct, "total": extraction_total},
        "unmatched_grn_ok": unmatched_ok,
        "review_plan_ok": review_plan_ok,
        "review_plan_actions": len(expected.get("review_plan") or []),
        "failures": failures,
    }


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 4)
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return round(ordered[lower], 4)
    weight = position - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 4)


def _aggregate(results: list[dict[str, Any]], *, suite: str, provider: str) -> dict[str, Any]:
    executed = [item for item in results if item.get("error") is None]
    latencies = [item["latency_seconds"] for item in results if "latency_seconds" in item]

    pairs_total = len(results)
    pairs_correct = sum(1 for item in results if item["ok"])
    errors = sum(1 for item in results if item.get("status") == "error")

    rows_total = sum(item["rows"]["total"] for item in executed)
    initial_exact = sum(item["rows"]["initial_exact"] for item in executed)
    final_exact = sum(item["rows"]["final_exact"] for item in executed)

    auto_total = sum(item["rows"]["auto_computed_total"] for item in executed)
    auto_correct = sum(item["rows"]["auto_computed_correct"] for item in executed)
    wrong_auto_total = sum(len(item["rows"]["wrong_auto"]) for item in executed)

    should_flag = sum(item["review"]["should_flag"] for item in executed)
    flagged = sum(item["review"]["flagged"] for item in executed)
    tp = sum(item["review"]["true_positive"] for item in executed)
    fp = sum(item["review"]["false_positive"] for item in executed)
    fn = sum(item["review"]["false_negative"] for item in executed)

    extraction_total = sum(item["extraction"]["total"] for item in executed)
    extraction_correct = sum(item["extraction"]["correct"] for item in executed)

    pair_check_correct = sum(1 for item in executed if item["pair_check"]["actual"] == item["pair_check"]["expected"])
    unmatched_correct = sum(1 for item in executed if item["unmatched_grn_ok"])
    # Count only pairs that actually exercise a reviewer plan (most pairs have none).
    review_plans = [item for item in executed if item.get("review_plan_actions", 0) > 0]
    review_plans_ok = sum(1 for item in review_plans if item["review_plan_ok"])

    providers = sorted({item.get("provider") for item in executed if item.get("provider")})
    models = sorted({item.get("model") for item in executed if item.get("model")})

    metrics = {
        "end_to_end_accuracy": _ratio(pairs_correct, pairs_total),
        "extraction_accuracy": _ratio(extraction_correct, extraction_total),
        "auto_match_accuracy": _ratio(auto_correct, auto_total),
        "wrong_auto_confident_rate": _ratio(wrong_auto_total, rows_total),
        "review_precision": _ratio(tp, flagged),
        "review_recall": _ratio(tp, should_flag),
        "row_initial_exact_accuracy": _ratio(initial_exact, rows_total),
        "row_final_exact_accuracy": _ratio(final_exact, rows_total),
        "pair_check_accuracy": _ratio(pair_check_correct, len(executed)),
        "unmatched_grn_accuracy": _ratio(unmatched_correct, len(executed)),
        "median_latency_seconds": round(statistics.median(latencies), 4) if latencies else None,
        "p95_latency_seconds": _percentile(latencies, 0.95),
        "max_latency_seconds": round(max(latencies), 4) if latencies else None,
    }
    totals = {
        "pairs": pairs_total,
        "pairs_correct": pairs_correct,
        "pairs_failed": pairs_total - pairs_correct,
        "errors": errors,
        "rows": rows_total,
        "rows_initial_exact": initial_exact,
        "rows_final_exact": final_exact,
        "auto_computed": auto_total,
        "auto_computed_correct": auto_correct,
        "wrong_auto_confident": wrong_auto_total,
        "should_flag": should_flag,
        "flagged": flagged,
        "review_tp": tp,
        "review_fp": fp,
        "review_fn": fn,
        "extraction_total": extraction_total,
        "extraction_correct": extraction_correct,
        "pair_check_correct": pair_check_correct,
        "unmatched_grn_correct": unmatched_correct,
        "review_plan_pairs": len(review_plans),
        "review_plan_pairs_ok": review_plans_ok,
        "cloud_used_pairs": sum(1 for item in executed if item.get("cloud_used")),
    }
    failures = [
        {"pair_id": item["pair_id"], "suite": item["suite"], "reasons": item["failures"]}
        for item in results
        if not item["ok"]
    ]
    return {
        "suite": suite,
        "provider_requested": provider,
        **totals,
        "metrics": metrics,
        "providers": providers,
        "models": models,
        "failures": failures,
        "generated_at": datetime.now(UTC).isoformat(),
    }


# --------------------------------------------------------------------------- report
def _fmt_ratio(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def _render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    lines: list[str] = []
    lines.append("# Evaluation report")
    lines.append("")
    lines.append(f"Generated: {payload['generated_at']}")
    lines.append("")
    lines.append(
        f"- Suite: `{payload['suite']}` · provider requested: `{payload['provider_requested']}` · "
        f"recorded provider(s): {', '.join(f'`{p}`' for p in payload['providers']) or 'n/a'} · "
        f"model(s): {', '.join(f'`{m}`' for m in payload['models']) or 'n/a'}"
    )
    lines.append(
        f"- Pairs: {payload['pairs_correct']}/{payload['pairs']} end-to-end correct · "
        f"rows: {payload['rows_final_exact']}/{payload['rows']} final rows exact · "
        f"cloud fallback used on {payload['cloud_used_pairs']} pair(s)"
    )
    lines.append("")
    lines.append(
        "> `replay` is a deterministic fixture provider: it verifies fixtures, schemas, matching, "
        "calculation, review flow and the evaluation harness. It is not a live model benchmark. "
        "Use `--provider ollama` or `--provider gemini` for live benchmarks; live numbers are "
        "recorded separately from deterministic tests."
    )
    lines.append("")
    lines.append("## Metrics")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| End-to-end pair accuracy | {_fmt_ratio(metrics['end_to_end_accuracy'])} ({payload['pairs_correct']}/{payload['pairs']}) |")
    lines.append(f"| Extraction accuracy (SKU, quantity, unit) | {_fmt_ratio(metrics['extraction_accuracy'])} ({payload['extraction_correct']}/{payload['extraction_total']}) |")
    lines.append(f"| Auto-match accuracy | {_fmt_ratio(metrics['auto_match_accuracy'])} ({payload['auto_computed_correct']}/{payload['auto_computed']}) |")
    lines.append(f"| Wrong auto-confident rate | {_fmt_ratio(metrics['wrong_auto_confident_rate'])} ({payload['wrong_auto_confident']}/{payload['rows']} rows) |")
    lines.append(f"| Review precision | {_fmt_ratio(metrics['review_precision'])} (TP {payload['review_tp']} / flagged {payload['flagged']}) |")
    lines.append(f"| Review recall | {_fmt_ratio(metrics['review_recall'])} (TP {payload['review_tp']} / should flag {payload['should_flag']}) |")
    lines.append(f"| Row initial exact accuracy | {_fmt_ratio(metrics['row_initial_exact_accuracy'])} ({payload['rows_initial_exact']}/{payload['rows']}) |")
    lines.append(f"| Row final exact accuracy | {_fmt_ratio(metrics['row_final_exact_accuracy'])} ({payload['rows_final_exact']}/{payload['rows']}) |")
    lines.append(f"| Pair-check accuracy | {_fmt_ratio(metrics['pair_check_accuracy'])} ({payload['pair_check_correct']}/{payload['pairs']}) |")
    lines.append(f"| Unmatched GRN accuracy | {_fmt_ratio(metrics['unmatched_grn_accuracy'])} ({payload['unmatched_grn_correct']}/{payload['pairs']}) |")
    lines.append(
        f"| Latency (median / p95 / max) | {metrics['median_latency_seconds']} s / "
        f"{metrics['p95_latency_seconds']} s / {metrics['max_latency_seconds']} s |"
    )
    lines.append("")
    lines.append("Review confusion counts: "
                 f"TP {payload['review_tp']}, FP {payload['review_fp']}, FN {payload['review_fn']}, "
                 f"should-flag {payload['should_flag']}, flagged {payload['flagged']}. "
                 f"Review plans matched: {payload['review_plan_pairs_ok']}/{payload['review_plan_pairs']}.")
    lines.append("")
    lines.append("## Per-pair results")
    lines.append("")
    lines.append("| Pair | Cases | Rows exact (initial/final) | Initial summary | Final summary | Auto correct | Review TP/FP/FN | Extraction | Result |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for item in payload["results"]:
        if item.get("error"):
            lines.append(f"| `{item['pair_id']}` | — | — | — | — | — | — | — | ERROR: {item['error']} |")
            continue
        initial = item["initial_summary"]
        final = item["final_summary"]
        rows = item["rows"]
        review = item["review"]
        extraction = item["extraction"]
        cases = item.get("cases") or []
        lines.append(
            f"| `{item['pair_id']}` | {', '.join(cases)} | "
            f"{rows['initial_exact']}/{rows['total']} · {rows['final_exact']}/{rows['total']} | "
            f"M {initial['matched']} · S {initial['short']} · O {initial['over_received']} · "
            f"R {initial['needs_review']} · N {initial['not_on_grn']} | "
            f"M {final['matched']} · S {final['short']} · O {final['over_received']} · "
            f"R {final['needs_review']} · N {final['not_on_grn']} | "
            f"{rows['auto_computed_correct']}/{rows['auto_computed_total']} | "
            f"{review['true_positive']}/{review['false_positive']}/{review['false_negative']} | "
            f"{extraction['correct']}/{extraction['total']} | "
            f"{'PASS' if item['ok'] else 'FAIL'} |"
        )
    lines.append("")
    lines.append("Initial/final summary letters: M Matched, S Short, O Over-received, R Needs review, N Not on GRN.")
    lines.append("")
    lines.append("## Failure breakdown")
    lines.append("")
    if not payload["failures"]:
        lines.append("No failures in this run.")
    else:
        for failure in payload["failures"]:
            lines.append(f"### `{failure['pair_id']}` ({failure['suite']})")
            lines.append("")
            for reason in failure["reasons"]:
                lines.append(f"- {reason}")
            lines.append("")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    lines.append("- Deterministic tests live in `tests/` and never call a live model; live model benchmarks use this runner with `--provider ollama` or `--provider gemini`.")
    lines.append("- The fixture suite also covers zero receipts, accepted/rejected precedence, blank quantities, split/duplicate GRN rows, unknown pack conversions, document-stated pack facts, mismatched invoice references and suppliers, multi-page layouts, multiple absences, challenged absences, and adversarial PDF text.")
    lines.append("- Expected results and hashes are recorded in `fixtures/manifest.json`, `fixtures/expected/` and `fixtures/catalogue/catalogue.json`.")
    lines.append("")
    return "\n".join(lines)


def run_evaluation(args: Any) -> int:
    settings = get_settings().model_copy(update={"model_provider": args.provider})
    only = getattr(args, "pairs", None) or None
    entries = _load_suite_entries(settings, getattr(args, "suite", "all"), only)
    if not entries:
        available = [entry["pair_id"] for entry in _load_suite_entries(settings, "all", None)]
        print("No evaluation pairs matched the requested suite/pairs.")
        if only:
            print(f"Requested: {', '.join(only)}")
        print(f"Available: {', '.join(available) or 'none'}")
        return 2

    results: list[dict[str, Any]] = []
    for entry in entries:
        result = _evaluate_pair(entry, settings=settings)
        result["cases"] = entry["pair"].get("cases") or []
        results.append(result)
        marker = "PASS" if result["ok"] else "FAIL"
        rows_note = (
            f"initial {result['rows']['initial_exact']}/{result['rows']['total']}, "
            f"final {result['rows']['final_exact']}/{result['rows']['total']}"
            if result.get("error") is None
            else "error"
        )
        print(
            f"{marker} {result['pair_id']:<32} {rows_note:<28} {result['latency_seconds']:.3f}s"
            + (f"  ({result['error']})" if result.get("error") else "")
        )

    payload = _aggregate(results, suite=getattr(args, "suite", "all"), provider=args.provider)
    payload["results"] = results
    metrics = payload["metrics"]

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = REPO_ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    report_path = Path(args.report)
    if not report_path.is_absolute():
        report_path = REPO_ROOT / report_path
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_markdown(payload) + "\n", encoding="utf-8")

    print("")
    print(
        f"Pairs correct: {payload['pairs_correct']}/{payload['pairs']} "
        f"(end-to-end {_fmt_ratio(metrics['end_to_end_accuracy'])}); "
        f"auto-match accuracy {_fmt_ratio(metrics['auto_match_accuracy'])}; "
        f"review precision {_fmt_ratio(metrics['review_precision'])}, "
        f"recall {_fmt_ratio(metrics['review_recall'])}; "
        f"extraction {_fmt_ratio(metrics['extraction_accuracy'])}; "
        f"median {metrics['median_latency_seconds']}s, p95 {metrics['p95_latency_seconds']}s"
    )
    print(f"Results JSON: {out_path}")
    print(f"Markdown report: {report_path}")
    return 0 if payload["pairs_failed"] == 0 else 1
