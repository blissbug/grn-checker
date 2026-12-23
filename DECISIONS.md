# GRN checker: build decisions

Status: agreed direction, 21 Dec 2026. This narrows [build-doc.md](build-doc.md); that document remains the detailed requirements and evaluation checklist.

## Goal and delivery order

Compare one invoice with one GRN and report received, short, over-received, missing, and unresolved products. Every quantity must have a page and source-text reference. Code performs matching checks, unit conversion, and arithmetic; a model extracts fields and investigates ambiguity.

**Step 2 — reliable MVP:** text-based PDFs, one invoice and one GRN per run, structured extraction, exact SKU and normalized-name matching, evidence-backed pack conversion, human review, results UI, CSV export, and a labelled evaluation set. Build and measure this first.

**Step 3 — production direction:** add scanned-document OCR/vision, supplier layouts, batch and partial-delivery matching, feedback-based catalogue updates, authentication, retention policy, monitoring, and deployment only after Step 2 has measured failure cases. These are roadmap items, not MVP dependencies.

## Model and agent decisions

- **Try local Ollama first** for extracting line items from text-based PDFs and proposing matches for ambiguous product names. This is a reasonable small-model task, but document extraction quality and false confident matches must be measured; reasoning ability alone does not determine suitability. Choose a specific installed model after a small benchmark on the evaluation set, and record its name and version.
- **Gemini API is the fallback/escalation path** when local extraction fails validation or an ambiguous item remains unresolved. Do not send all documents to both models by default. API use must be visible in the run trace; commercial invoice data leaves the machine when Gemini is used.
- Use **Pydantic schemas** for extraction and agent outputs with explicit nulls for missing fields. Validate source quotes against extracted page text. Schema validity does not prove the extracted facts are correct.
- Use **LangChain only for the bounded investigation loop** if its tool calling saves code. Ordinary extraction and deterministic stages can call the model directly. The agent can inspect document excerpts and search the catalogue; it cannot invent a pack size or approve its own result. Limit calls and time per item and record the stop reason.
- No model performs subtraction, assigns final shortage status, or treats instructions inside a PDF as commands.

## Matching and confidence

1. Validate document references, required fields, positive quantities, and evidence before comparing.
2. Match unique exact SKUs. Then match unique normalized names, including spacing/case/unit spelling. Send remaining candidates to the investigation loop.
3. Convert units only when a document line or catalogue row explicitly gives the pack size. Otherwise mark **Needs review**.
4. A match is auto-accepted only when its identifiers, quantity units, and evidence pass deterministic checks and there is no competing candidate. A model's self-reported confidence alone never crosses the threshold.
5. If evidence is incomplete, candidates conflict, extraction fails validation, or the verifier disagrees, pause that row for a **human verifier**. The verifier sees both source excerpts, the proposed match/conversion, and can confirm, edit, or reject. Recalculate after the correction and retain the decision in the run history.
6. Treat a product absent from the GRN as **Not on GRN** only after the GRN was successfully extracted and checked; otherwise use **Needs review**. Preserve unmatched GRN rows for inspection.

Initial thresholds are provisional and must be tuned on the labelled set to minimize wrong auto-accepted matches. Report auto-accept accuracy and review rate together; a single confidence score would hide this trade-off.

## UI path

**Upload:** two clearly labelled drop zones, Invoice and GRN, with selected filename, file replacement, PDF/type/size errors, and a Load sample pair action. The primary action stays disabled until both valid files are present.

**Processing:** a short stage tracker for Extract → Validate → Match → Investigate → Calculate. Show what failed and let the user return to upload. Keep agent trace in a disclosure panel so the main path stays clear.

**Results:** summary counts and a table sorted with short and needs-review rows first. Show invoice item, GRN item, invoiced units, received units, difference, status, and evidence. Selecting a row opens side-by-side page excerpts. Never display a numeric shortage for an unresolved row.

**Verifier:** one review queue for uncertain rows. Show the proposed pairing and pack conversion with cited evidence, plus Confirm, Edit, and Reject. Make the next unresolved row easy to reach. CSV export includes status and evidence references; unresolved rows remain labelled unresolved rather than silently becoming shortages.

Desktop first, usable on tablet. Status includes text and icon, keyboard focus is visible, and table/review actions work from the keyboard. Use the palette and component guidance in the build doc without adding theme work to Step 2.

## Implementation shape and checks

Use the build doc's Python/FastAPI, Pydantic, PDF text extraction, SQLite, React, and pytest direction. Keep model choice behind one small provider boundary so Ollama and Gemini return the same validated schema. Store run, document, line-item, evidence, proposal, and reviewer decision records. Use a small catalogue only for known SKU/name/pack facts.

### First fixture batch: five invoice–GRN pairs

Use five invoices from the [High-Quality OCR-Ready Invoice PDFs dataset](https://www.kaggle.com/datasets/devp1866/high-quality-ocr-ready-invoice-pdfs), downloaded with `kagglehub.dataset_download("devp1866/high-quality-ocr-ready-invoice-pdfs")`. Inspect the downloaded files before selection: choose readable PDFs with clear item quantities, different layouts where available, and at least one invoice with multiple line items. Prefer several multi-item invoices. Record the dataset version, original filename, and the selected files' hashes so the fixtures are reproducible. Check the dataset licence before committing or redistributing its PDFs.

Generate **one text-based GRN PDF per selected invoice** and a machine-readable expected-result file from the same fixture data. The GRN should use a plausible receiving-note layout: GRN number/date, supplier, invoice reference (and PO reference only where present or clearly marked synthetic), receiving location, then rows with item code if available, description, unit, received quantity, accepted/rejected quantity if used, and remarks. GRN template examples show these header and receipt fields; use two or three layout variants so extraction is tested beyond one fixed form. [Example GRN fields](https://sparkinventory.com/goods-received-note-template/), [second template](https://www.cleverence.com/inventory/templates/goods-received-note/).

The five pairs should cover: (1) a multi-item exact match, (2) a multi-item partial shortage with one fully received row, (3) name formatting differences, (4) an evidenced carton-to-unit conversion plus one unknown conversion routed to review, and (5) an ambiguous or missing item routed to review. Include over-receipt in one of the multi-item pairs. Keep quantities and identifiers from the original invoice; changes in the GRN represent the simulated warehouse receipt. If the selected invoices cannot support a case, select different invoices or document the fixture adjustment—do not invent invoice facts while labelling them as original.

After these five pass through the full workflow, grow to the build doc's 15–25 pair evaluation set, including mismatched documents and adversarial PDF text. Track extraction accuracy, wrong auto-accepted matches, review rate, end-to-end correctness, latency, and local versus API usage. The selected Ollama model earns the default role only if it meets the measured quality target; otherwise route that stage to Gemini or review.

## Questions that affect implementation

1. Is there a product catalogue, or should the first five pairs use a small synthetic catalogue containing only cited SKU/name/pack facts?
2. Ollama is installed locally; what RAM/VRAM does this laptop have? This determines which model can be benchmarked at usable speed.
3. May invoice contents be sent to Gemini when local processing fails, or must all document data remain local? This decides whether automatic API escalation is allowed.

## References for model interfaces

- [Ollama structured output API](https://docs.ollama.com/api/generate)
- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
