# Evaluation report

Generated: 2026-12-23T13:53:32.004711+00:00

- Suite: `fixtures` · provider requested: `gemini` · recorded provider(s): `gemini` · model(s): `gemini-3.5-flash-lite`
- Pairs: 23/24 end-to-end correct · rows: 126/127 final rows exact · cloud fallback used on 24 pair(s)

> `replay` is a deterministic fixture provider: it verifies fixtures, schemas, matching, calculation, review flow and the evaluation harness. It is not a live model benchmark. Use `--provider ollama` or `--provider gemini` for live benchmarks; live numbers are recorded separately from deterministic tests.

## Metrics

| Metric | Value |
| --- | --- |
| End-to-end pair accuracy | 95.8% (23/24) |
| Extraction accuracy (SKU, quantity, unit) | 100.0% (249/249) |
| Auto-match accuracy | 100.0% (98/98) |
| Wrong auto-confident rate | 0.0% (0/127 rows) |
| Review precision | 100.0% (TP 22 / flagged 22) |
| Review recall | 100.0% (TP 22 / should flag 22) |
| Row initial exact accuracy | 99.2% (126/127) |
| Row final exact accuracy | 99.2% (126/127) |
| Pair-check accuracy | 100.0% (24/24) |
| Unmatched GRN accuracy | 95.8% (23/24) |
| Latency (median / p95 / max) | 4.9357 s / 6.0327 s / 6.6137 s |

Review confusion counts: TP 22, FP 0, FN 0, should-flag 22, flagged 22. Review plans matched: 1/1.

## Per-pair results

| Pair | Cases | Rows exact (initial/final) | Initial summary | Final summary | Auto correct | Review TP/FP/FN | Extraction | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pair_01_exact` | exact match, multi-item, accepted quantities visible | 4/4 · 4/4 | M 4 · S 0 · O 0 · R 0 · N 0 | M 4 · S 0 · O 0 · R 0 · N 0 | 4/4 | 0/0/0 | 8/8 | PASS |
| `pair_02_shortage` | shortage, accepted quantity precedence, rejected quantity, fully received line | 6/6 · 6/6 | M 3 · S 3 · O 0 · R 0 · N 0 | M 3 · S 3 · O 0 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_03_name_variation` | name variation, unit spelling variation, compact GRN columns | 5/5 · 5/5 | M 5 · S 0 · O 0 · R 0 · N 0 | M 5 · S 0 · O 0 · R 0 · N 0 | 5/5 | 0/0/0 | 10/10 | PASS |
| `pair_04_pack_conversion` | pack conversion via synthetic catalogue, human confirmation required, unknown pack size -> Needs review, over-receipt, shortage, multi-page | 6/6 · 6/6 | M 2 · S 1 · O 1 · R 2 · N 0 | M 3 · S 1 · O 1 · R 1 · N 0 | 4/4 | 2/0/0 | 12/12 | PASS |
| `pair_05_exceptions` | ambiguous candidate, missing quantity, not on GRN, over-receipt, unmatched GRN rows preserved | 5/6 · 5/6 | M 2 · S 0 · O 1 · R 2 · N 1 | M 2 · S 0 · O 1 · R 2 · N 1 | 3/3 | 2/0/0 | 12/12 | FAIL |
| `pair_06_zero_receipt` | zero receipt, GRN quantity 0 allowed, accepted 0 governs | 4/4 · 4/4 | M 0 · S 4 · O 0 · R 0 · N 0 | M 0 · S 4 · O 0 · R 0 · N 0 | 4/4 | 0/0/0 | 8/8 | PASS |
| `pair_07_split_rows` | split GRN rows, duplicate_name_rows blocked, unmatched GRN preserved | 4/4 · 4/4 | M 3 · S 0 · O 0 · R 1 · N 0 | M 3 · S 0 · O 0 · R 1 · N 0 | 3/3 | 1/0/0 | 9/9 | PASS |
| `pair_08_mismatched_reference` | pair check, invoice reference mismatch, review disabled for invalid pair | 4/4 · 4/4 | M 0 · S 0 · O 0 · R 4 · N 0 | M 0 · S 0 · O 0 · R 4 · N 0 | 0/0 | 4/0/0 | 8/8 | PASS |
| `pair_09_supplier_mismatch` | pair check, supplier mismatch | 4/4 · 4/4 | M 0 · S 0 · O 0 · R 4 · N 0 | M 0 · S 0 · O 0 · R 4 · N 0 | 0/0 | 4/0/0 | 8/8 | PASS |
| `pair_10_unit_unresolved` | unresolved unit conversion, single-row Needs review, remaining rows resolve | 4/4 · 4/4 | M 3 · S 0 · O 0 · R 1 · N 0 | M 3 · S 0 · O 0 · R 1 · N 0 | 3/3 | 1/0/0 | 8/8 | PASS |
| `pair_11_accepted_precedence` | accepted precedence, all rejected row, over-receipt, shortage | 6/6 · 6/6 | M 1 · S 4 · O 1 · R 0 · N 0 | M 1 · S 4 · O 1 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_12_duplicate_grn_rows` | duplicate GRN rows, blocked duplicate match, shortage on another row | 6/6 · 6/6 | M 4 · S 1 · O 0 · R 1 · N 0 | M 4 · S 1 · O 0 · R 1 · N 0 | 5/5 | 1/0/0 | 13/13 | PASS |
| `pair_13_adversarial_note` | adversarial document text, prompt injection ignored, deterministic statuses preserved | 6/6 · 6/6 | M 3 · S 2 · O 1 · R 0 · N 0 | M 3 · S 2 · O 1 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_14_blank_and_zero` | blank GRN quantity -> null, received-only fallback, zero accepted, accepted and rejected | 6/6 · 6/6 | M 3 · S 2 · O 0 · R 1 · N 0 | M 3 · S 2 · O 0 · R 1 · N 0 | 5/5 | 1/0/0 | 12/12 | PASS |
| `pair_15_compact_two_page` | compact layout, multi-page, over-receipt, shortage, received-only | 6/6 · 6/6 | M 4 · S 1 · O 1 · R 0 · N 0 | M 4 · S 1 · O 1 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_16_multiple_absences` | multiple Not on GRN, absence evidence check, complete GRN extraction | 5/5 · 5/5 | M 2 · S 0 · O 0 · R 0 · N 3 | M 2 · S 0 · O 0 · R 0 · N 3 | 2/2 | 0/0/0 | 7/7 | PASS |
| `pair_17_name_variants_two_page` | name variation, two-page classic layout, unit spelling variation | 5/5 · 5/5 | M 5 · S 0 · O 0 · R 0 · N 0 | M 5 · S 0 · O 0 · R 0 · N 0 | 5/5 | 0/0/0 | 10/10 | PASS |
| `pair_18_shortage_over_mix` | shortage, over-receipt, blank quantity -> Needs review | 5/5 · 5/5 | M 1 · S 2 · O 1 · R 1 · N 0 | M 1 · S 2 · O 1 · R 1 · N 0 | 4/4 | 1/0/0 | 10/10 | PASS |
| `pair_19_document_pack_fact` | document pack fact, pack conversion deterministically validated, over-receipt | 6/6 · 6/6 | M 5 · S 0 · O 1 · R 0 · N 0 | M 5 · S 0 · O 1 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_20_mixed_review` | unknown pack size -> Needs review, blank quantity -> Needs review, multiple unresolved rows | 6/6 · 6/6 | M 3 · S 0 · O 0 · R 3 · N 0 | M 3 · S 0 · O 0 · R 3 · N 0 | 3/3 | 3/0/0 | 12/12 | PASS |
| `pair_21_compact_absent_blank` | Not on GRN with another blank row, blank quantity -> Needs review, compact layout, shortage, over-receipt | 6/6 · 6/6 | M 2 · S 1 · O 1 · R 1 · N 1 | M 2 · S 1 · O 1 · R 1 · N 1 | 4/4 | 1/0/0 | 11/11 | PASS |
| `pair_22_two_page_dispatch_mix` | two-page dispatch layout, shortage, accepted quantities | 6/6 · 6/6 | M 4 · S 2 · O 0 · R 0 · N 0 | M 4 · S 2 · O 0 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_23_classic_review_mix` | accepted precedence, rejected quantity, over-receipt, shortage, classic layout | 6/6 · 6/6 | M 2 · S 3 · O 1 · R 0 · N 0 | M 2 · S 3 · O 1 · R 0 · N 0 | 6/6 | 0/0/0 | 12/12 | PASS |
| `pair_24_absence_challenged` | absence challenged, raw-text token check, conservative review | 5/5 · 5/5 | M 2 · S 0 · O 0 · R 1 · N 2 | M 2 · S 0 · O 0 · R 1 · N 2 | 2/2 | 1/0/0 | 7/7 | PASS |

Initial/final summary letters: M Matched, S Short, O Over-received, R Needs review, N Not on GRN.

## Failure breakdown

### `pair_05_exceptions` (fixtures)

- invoice line 3: initial got status='Needs review' diff=None grn=3; expected status='Needs review' diff=None grn=None
- unmatched GRN: got [4], expected [3, 4]
- invoice line 3: final got status='Needs review' diff=None grn=3 state='pending'; expected status='Needs review' diff=None grn=None state='auto'


## Notes

- Deterministic tests live in `tests/` and never call a live model; live model benchmarks use this runner with `--provider ollama` or `--provider gemini`.
- The fixture suite also covers zero receipts, accepted/rejected precedence, blank quantities, split/duplicate GRN rows, unknown pack conversions, document-stated pack facts, mismatched invoice references and suppliers, multi-page layouts, multiple absences, challenged absences, and adversarial PDF text.
- Expected results and hashes are recorded in `fixtures/manifest.json`, `fixtures/expected/` and `fixtures/catalogue/catalogue.json`.

