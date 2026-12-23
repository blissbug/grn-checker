from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import get_settings
from .export import report_to_csv
from .pipeline.runner import PipelineError, run_pipeline
from .schemas import RunDetailOut
from .storage import utc_now


def _console_emit(stage: str, kind: str, message: str, _data: dict) -> None:
    if kind in ("stage_started", "stage_failed", "run_failed", "model_error", "validation_summary", "report_ready"):
        print(f"[{stage}] {message}")


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("grn_checker.api:app", host=args.host, port=args.port, log_level="info")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.provider:
        settings = settings.model_copy(update={"model_provider": args.provider})
    invoice_path = Path(args.invoice)
    grn_path = Path(args.grn)
    if not invoice_path.exists():
        print(f"Invoice not found: {invoice_path}", file=sys.stderr)
        return 2
    if not grn_path.exists():
        print(f"GRN not found: {grn_path}", file=sys.stderr)
        return 2
    try:
        result = run_pipeline(
            invoice_source=invoice_path,
            grn_source=grn_path,
            invoice_filename=invoice_path.name,
            grn_filename=grn_path.name,
            settings=settings,
            emit=_console_emit,
        )
    except PipelineError as exc:
        print(f"Run failed in {exc.stage}: {exc.message}", file=sys.stderr)
        return 1
    report = result.report
    print("\nInvoice vs GRN reconciliation")
    print(f"Provider: {report.provider} · {report.model}")
    print(f"Pair check: {'passed' if report.pair_check.valid else 'FLAGGED'}")
    for row in report.rows:
        detail = row.status_phrase.detail or ""
        print(
            f"  {row.invoice_line.index:>2}. {row.status:<14} {row.invoice_line.product_name} "
            f"| invoiced {row.invoice_line.quantity:g} {row.invoice_line.unit} | {detail}"
        )
    s = report.summary
    print(
        f"\nTotal {s.total}: Matched {s.matched}, Short {s.short}, Over-received {s.over_received}, "
        f"Needs review {s.needs_review}, Not on GRN {s.not_on_grn}"
    )
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        print(f"Report JSON written to {out_path}")
    if args.csv:
        now = utc_now()
        detail = RunDetailOut(
            id="cli",
            created_at=now,
            updated_at=now,
            status="completed",
            stage="Done",
            provider=report.provider,
            model=report.model,
            invoice_filename=invoice_path.name,
            grn_filename=grn_path.name,
            documents=[result.invoice_document, result.grn_document],
            report=report,
        )
        csv_path = Path(args.csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text(report_to_csv(detail), encoding="utf-8")
        print(f"Report CSV written to {csv_path}")
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    from .evaluation import run_evaluation

    return run_evaluation(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="grn-checker", description="Evidence-backed invoice vs GRN reconciliation")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Run the FastAPI server and built frontend")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=cmd_serve)

    run = sub.add_parser("run", help="Reconcile one invoice PDF with one GRN PDF")
    run.add_argument("--invoice", required=True, help="Path to text-based invoice PDF")
    run.add_argument("--grn", required=True, help="Path to text-based GRN PDF")
    run.add_argument("--provider", choices=["ollama", "gemini", "replay"], default=None)
    run.add_argument("--out", help="Write report JSON to this path")
    run.add_argument("--csv", help="Write report CSV to this path")
    run.set_defaults(func=cmd_run)

    evaluate = sub.add_parser("evaluate", help="Run the labelled evaluation set and report metrics")
    evaluate.add_argument("--suite", choices=["fixtures", "eval", "all"], default="all")
    evaluate.add_argument("--pairs", nargs="*", default=None, help="Specific pair ids to run")
    evaluate.add_argument("--provider", choices=["ollama", "gemini", "replay"], default="replay")
    evaluate.add_argument("--out", default="data/evaluation-results.json")
    evaluate.add_argument("--report", default="docs/EVALUATION.md")
    evaluate.set_defaults(func=cmd_evaluate)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
