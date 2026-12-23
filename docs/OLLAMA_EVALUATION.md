# Evaluation report

Generated: 2026-12-21T18:45:01.268393+00:00

- Suite: `fixtures` · provider requested: `ollama` · recorded provider(s): n/a · model(s): n/a
- Pairs: 0/1 end-to-end correct · rows: 0/0 final rows exact · cloud fallback used on 0 pair(s)

> `replay` is a deterministic fixture provider: it verifies fixtures, schemas, matching, calculation, review flow and the evaluation harness. It is not a live model benchmark. Use `--provider ollama` or `--provider gemini` for live benchmarks; live numbers are recorded separately from deterministic tests.

## Metrics

| Metric | Value |
| --- | --- |
| End-to-end pair accuracy | 0.0% (0/1) |
| Extraction accuracy (SKU, quantity, unit) | n/a (0/0) |
| Auto-match accuracy | n/a (0/0) |
| Wrong auto-confident rate | n/a (0/0 rows) |
| Review precision | n/a (TP 0 / flagged 0) |
| Review recall | n/a (TP 0 / should flag 0) |
| Row initial exact accuracy | n/a (0/0) |
| Row final exact accuracy | n/a (0/0) |
| Pair-check accuracy | n/a (0/1) |
| Unmatched GRN accuracy | n/a (0/1) |
| Latency (median / p95 / max) | 239.5787 s / 239.5787 s / 239.5787 s |

Review confusion counts: TP 0, FP 0, FN 0, should-flag 0, flagged 0. Review plans matched: 0/0.

## Per-pair results

| Pair | Cases | Rows exact (initial/final) | Initial summary | Final summary | Auto correct | Review TP/FP/FN | Extraction | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pair_01_exact` | — | — | — | — | — | — | — | ERROR: Extract: GRN extraction failed with ollama: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"} |

Initial/final summary letters: M Matched, S Short, O Over-received, R Needs review, N Not on GRN.

## Failure breakdown

### `pair_01_exact` (fixtures)

- pipeline error in Extract: GRN extraction failed with ollama: Ollama returned HTTP 500: {"error":"prediction aborted, token repeat limit reached"}


## Notes

- Deterministic tests live in `tests/` and never call a live model; live model benchmarks use this runner with `--provider ollama` or `--provider gemini`.
- The fixture suite also covers zero receipts, accepted/rejected precedence, blank quantities, split/duplicate GRN rows, unknown pack conversions, document-stated pack facts, mismatched invoice references and suppliers, multi-page layouts, multiple absences, challenged absences, and adversarial PDF text.
- Expected results and hashes are recorded in `fixtures/manifest.json`, `fixtures/expected/` and `fixtures/catalogue/catalogue.json`.

