# Evaluation report

> **Status: blocked — no live accuracy measured.** This run attempted all 24 fixture pairs with Gemini `gemini-3.5-flash-lite`. Every pair failed before extraction with HTTP 429 (`RESOURCE_EXHAUSTED`: the Google API project exceeded its monthly spending cap). The per-pair error table below is retained as evidence of the blocked attempt, not as a model quality result. A prior single-pair live smoke test passed 4/4 matched.

Generated: 2026-12-23T08:36:51.019618+00:00

- Suite: `fixtures` · provider requested: `gemini` · recorded provider(s): n/a · model(s): n/a
- Pairs: 0/24 end-to-end correct · rows: 0/0 final rows exact · cloud fallback used on 0 pair(s)

> `replay` is a deterministic fixture provider: it verifies fixtures, schemas, matching, calculation, review flow and the evaluation harness. It is not a live model benchmark. Use `--provider ollama` or `--provider gemini` for live benchmarks; live numbers are recorded separately from deterministic tests.

## Metrics

| Metric | Value |
| --- | --- |
| End-to-end pair accuracy | 0.0% (0/24) |
| Extraction accuracy (SKU, quantity, unit) | n/a (0/0) |
| Auto-match accuracy | n/a (0/0) |
| Wrong auto-confident rate | n/a (0/0 rows) |
| Review precision | n/a (TP 0 / flagged 0) |
| Review recall | n/a (TP 0 / should flag 0) |
| Row initial exact accuracy | n/a (0/0) |
| Row final exact accuracy | n/a (0/0) |
| Pair-check accuracy | n/a (0/24) |
| Unmatched GRN accuracy | n/a (0/24) |
| Latency (median / p95 / max) | 0.6386 s / 1.072 s / 1.2109 s |

Review confusion counts: TP 0, FP 0, FN 0, should-flag 0, flagged 0. Review plans matched: 0/0.

## Per-pair results

| Pair | Cases | Rows exact (initial/final) | Initial summary | Final summary | Auto correct | Review TP/FP/FN | Extraction | Result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `pair_01_exact` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_02_shortage` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_03_name_variation` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_04_pack_conversion` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_05_exceptions` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_06_zero_receipt` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_07_split_rows` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_08_mismatched_reference` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_09_supplier_mismatch` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_10_unit_unresolved` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_11_accepted_precedence` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_12_duplicate_grn_rows` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_13_adversarial_note` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_14_blank_and_zero` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_15_compact_two_page` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_16_multiple_absences` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_17_name_variants_two_page` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_18_shortage_over_mix` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_19_document_pack_fact` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_20_mixed_review` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_21_compact_absent_blank` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_22_two_page_dispatch_mix` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_23_classic_review_mix` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |
| `pair_24_absence_challenged` | — | — | — | — | — | — | — | ERROR: Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
} |

Initial/final summary letters: M Matched, S Short, O Over-received, R Needs review, N Not on GRN.

## Failure breakdown

### `pair_01_exact` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_02_shortage` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_03_name_variation` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_04_pack_conversion` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_05_exceptions` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_06_zero_receipt` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_07_split_rows` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_08_mismatched_reference` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_09_supplier_mismatch` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_10_unit_unresolved` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_11_accepted_precedence` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_12_duplicate_grn_rows` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_13_adversarial_note` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_14_blank_and_zero` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_15_compact_two_page` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_16_multiple_absences` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_17_name_variants_two_page` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_18_shortage_over_mix` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_19_document_pack_fact` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_20_mixed_review` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_21_compact_absent_blank` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_22_two_page_dispatch_mix` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_23_classic_review_mix` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}

### `pair_24_absence_challenged` (fixtures)

- pipeline error in Extract: INVOICE extraction failed with gemini: Gemini returned HTTP 429: {
  "error": {
    "code": 429,
    "message": "Your project has exceeded its monthly spending cap. Please go to AI Studio at https://aistudio.google.com/spend to manage your project spend cap. Learn more at https://aistudio.google.com/docs/billing#project-spend-caps. ",
    "status": "RESOURCE_EXHAUSTED"
  }
}


## Notes

- Deterministic tests live in `tests/` and never call a live model; live model benchmarks use this runner with `--provider ollama` or `--provider gemini`.
- The fixture suite also covers zero receipts, accepted/rejected precedence, blank quantities, split/duplicate GRN rows, unknown pack conversions, document-stated pack facts, mismatched invoice references and suppliers, multi-page layouts, multiple absences, challenged absences, and adversarial PDF text.
- Expected results and hashes are recorded in `fixtures/manifest.json`, `fixtures/expected/` and `fixtures/catalogue/catalogue.json`.

