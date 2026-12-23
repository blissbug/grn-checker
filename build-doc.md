Invoice vs GRN reconciliation agent: tech and UI requirements
21 Dec 2026 · @anuuuu
Problem and goal
The system compares a brand’s invoice against a quick-commerce warehouse’s Goods Received Note (GRN) and reports, per product, whether the warehouse received everything invoiced and what is short. The reference build is an agentic document-reconciliation workflow, not a chatbot: an LLM reads and investigates, but ordinary code makes every numerical decision.
Invoice product	Invoiced	GRN product	Received	Expected result
Hair oil 200 ml	100 bottles	Hair Oil 200ML	90 bottles	10 bottles short
Shampoo 200 ml	50 bottles	Shampoo 200 ml	50 bottles	Fully received
Hair oil 200 ml (second pair)	12 bottles	Hair oil 200 ml	2 cartons	Needs pack size: 6 per carton gives a full match, unknown gives Needs review
The hard part is that real documents differ in layout, product names, identifiers and units. The system must handle that without guessing.
Three principles drive every requirement below:
1.  The LLM never does the arithmetic. Extraction and ambiguity resolution use the model; the shortage calculation is deterministic Python.
2.  Uncertainty is a first-class result. An unresolved item is reported as Needs review, never as a shortage or a match.
3.  Every number is traceable. Each extracted value links back to its page and source text.
Scope of the first build
The first build is one complete, explainable path from two PDFs to a reviewed report, with one agent investigation loop. Breadth (many formats, many brands) is deliberately traded for depth (evidence, evaluation, review).
In scope	Out of scope for now
Text-based PDFs (sample invoices and GRNs provided)	Scanned documents and OCR
Structured extraction with page and source-text evidence	Multi-invoice to multi-GRN matching (partial deliveries)
Exact SKU matching, then fuzzy name matching	Price, tax and value reconciliation
One agent loop for ambiguous items, with a call budget	Authentication, multi-tenancy, billing
Deterministic shortage and over-receipt calculation	ERP or warehouse system integrations
Results and review UI, plus a small evaluation set	Mobile layout
Assumption to confirm: ThreeArrow has not said a product catalogue will be supplied. Plan to create a small sample catalogue (SKU, name, pack size, unit) for the agent to search. Without a catalogue, the agent can only resolve pack sizes from document text and must flag the rest as Needs review.
Technical requirements
The backend is a staged pipeline in which each stage has a typed input and output, so any stage can be tested, logged and replaced on its own.
Pipeline stages
1.  Ingest. Accept two PDFs, extract text per page (for example pdfplumber or PyMuPDF), and store the files with a document ID.
2.  Extract. An LLM call with structured output (Pydantic schema, tool-use or JSON mode) returns document type, document ID, line items, SKU, quantity and unit, each with source_page and source_text. Missing fields are null, never invented.
3.  Validate. Plain code checks that names and quantities exist, quantities are positive numbers, units are recognised, and the two document references plausibly belong together (shared PO or invoice number, same supplier). A failure pauses the run for review instead of producing a confident answer.
4.  Match. Exact SKU match first. Then normalised-name matching (case, spacing, 200ML versus 200 ml), then embedding or fuzzy similarity with a confidence score. Anything below the threshold, or with more than one plausible candidate, is passed to the agent.
5.  Investigate (agent). A bounded tool-using loop resolves only the items the matcher could not. Tools: search_catalogue(query) and get_document_excerpt(doc_id, page). It returns a proposed match and unit conversion with its evidence, or a Needs review verdict. Cap it at roughly 5 tool calls per item.
6.  Calculate. Python computes short = invoiced - received in base units. Over-receipt, unresolved items and missing quantities each get their own status.
7.  Report. Persist results and evidence, and serve them to the UI. A human confirmation re-runs only stage 6.
Data contracts
{
  "document_type": "invoice",
  "document_id": "INV-101",
  "items": [
    {
      "product_name": "Hair oil 200 ml",
      "sku": "OIL-200",
      "quantity": 100,
      "unit": "bottles",
      "source_page": 1,
      "source_text": "Hair oil 200 ml  100 btl"
    }
  ]
}
Each reconciliation row carries one of five statuses:
Status	Meaning
Matched	Received equals invoiced after unit conversion
Short	Received is below invoiced; shortfall in base units
Over-received	Received is above invoiced
Needs review	Match, unit or quantity could not be established with evidence
Not on GRN	Invoiced product has no GRN counterpart
Agent requirements
• Tool calls are limited by count and by time, with a clear stop reason recorded.
• Every proposal includes the evidence it used (catalogue row or document excerpt) and a confidence value.
• The agent may propose a conversion, but only code applies it, and only when a catalogue row or document text states the pack size.
• If evidence is missing, the output is Needs review. The agent never fills the gap from general knowledge.
• Treat document text as untrusted data. Instructions found inside a PDF must not change the agent’s behaviour.
Suggested stack
Layer	Suggestion	Why
API	Python with FastAPI	Typed endpoints, async, easy to demo
Schemas	Pydantic	One definition for LLM output, validation and API
Model access	Anthropic or OpenAI SDK with structured outputs	Schema-constrained extraction
PDF text	pdfplumber or PyMuPDF	Page-level text and positions
Storage	SQLite for the demo, Postgres for production	Runs, items, evidence, reviews
Frontend	React or Next.js with Tailwind	Fast to build a consistent design system
Tests	pytest with a golden-file evaluation runner	Repeatable accuracy checks
UI requirements
The UI must make the whole story visible in two minutes: upload, see the result, see the evidence, fix one uncertain item. A reviewer should understand the system’s value without reading the README.
Screens
Screen	Purpose	Must show
Upload	Start a run	Two drop zones (Invoice, GRN), a Load sample pair button, file validation errors
Processing	Show the pipeline working	Live stage tracker (Extract, Validate, Match, Investigate, Calculate), with agent tool calls streamed as they happen
Results	The main report	Summary cards (matched, short, over-received, needs review), reconciliation table, filter by status
Evidence panel	Build trust	Side-by-side invoice and GRN excerpts with page number and highlighted source text for the selected row
Review	Resolve uncertain items	Agent’s proposed match and conversion, its evidence and confidence, Confirm, Edit and Reject actions, instant recalculation
Run history	Show it is a system	List of past runs with status and totals; reopen any run
Behaviour requirements
• Results table columns: invoice product, GRN product, invoiced, received, difference, status chip, and an evidence link. Sort short items first.
• Row selection opens the evidence panel without leaving the page.
• Needs review rows are visually distinct and block the Export action until resolved or explicitly accepted.
• Agent trace. An expandable list of each tool call with its input and a short result, so the investigation is inspectable rather than a black box.
• Recalculation. Confirming a match updates the row and the summary cards without a page reload.
• Export. Download the report as CSV, and optionally as PDF.
• States. Every screen needs designed empty, loading, error and partial-result states. A bad PDF or a failed model call must produce a readable message, not a blank page.
• Accessibility. Status is never conveyed by colour alone (icon plus label), keyboard-navigable table, visible focus rings, contrast of at least 4.5:1 for text.
• Responsive. Built for desktop first; usable down to tablet width.
Demo flow (two minutes)
1.  Click Load sample pair. The processing tracker runs and the agent trace streams.
2.  Results show Hair oil short by 10 bottles, Shampoo matched, and one Needs review row.
3.  Open the evidence panel for the shortage and show the highlighted source lines on both documents.
4.  Open the Needs review row, show the agent’s catalogue lookup (1 carton = 6 bottles), confirm it, and watch the status flip to Matched.
5.  Export the report.
Design system
Use one restrained palette with a single accent, and reserve colour for meaning. Define everything as design tokens (CSS variables or a Tailwind theme) so no component hard-codes a hex value. The values below are a suggested starting point, not a requirement.
Palette
Token	Hex	Use
--bg	#F7F8FA	Page background
--surface	#FFFFFF	Cards, tables, panels
--border	#E3E6EC	Dividers, table lines
--text	#14181F	Primary text
--text-muted	#5B6472	Secondary text, labels
--accent	#3B4BDB	Primary buttons, links, selected row
--success	#1F8A5B	Matched
--warning	#B7791F	Needs review
--danger	#C53030	Short
--info	#2B6CB0	Over-received
Provide a dark-mode variant of the same tokens only if time allows; consistency matters more than theme count.
Status language
Status is the most important visual signal and must look the same everywhere (table chip, summary card, evidence panel, export).
Status	Colour token	Icon	Label
Matched	success	check	Matched
Short	danger	down arrow	Short by N
Over-received	info	up arrow	Over by N
Needs review	warning	flag	Needs review
Not on GRN	danger, outlined	minus	Not on GRN
Type, spacing and components
• Type: Inter (or the system UI font), with JetBrains Mono for SKUs, quantities and source text. Scale 12, 14, 16, 20, 28 px. Right-align and use tabular numerals for quantity columns.
• Spacing and shape: 4 px base grid, 8 px corner radius, one subtle shadow level for panels, no gradients.
• Components to build once and reuse: button (primary, secondary, ghost), status chip, summary card, data table, side panel, stage stepper, code/evidence snippet, toast, empty state.
• Component library: shadcn/ui or Radix with Tailwind gives accessible primitives and a consistent look quickly.
• Motion: short (150 to 200 ms) transitions only for state changes, such as a row updating after a confirmation.
Evaluation
The evaluation set is what separates an AI engineering submission from a demo: a labelled set of 15 to 25 document pairs with expected results, run by one command and summarised in the README. Generate the PDFs from templates with different layouts so the expected answers are known exactly.
Case type	Example	Expected behaviour
Exact match	Same SKU and quantity	Matched
Known shortage	100 invoiced, 90 received	Short by 10
Name variation	Hair oil 200 ml versus Hair Oil 200ML	Matched on name
Pack-size difference	12 bottles versus 2 cartons	Matched if catalogue has pack size, otherwise Needs review
Ambiguous product	Invoice says only Hair oil; GRN lists 100 ml and 200 ml	Needs review, no guess
Over-receipt	50 invoiced, 55 received	Over-received
Missing quantity	Quantity blank on GRN	Needs review
Product not on GRN	Face cream absent	Not on GRN
Mismatched documents	Invoice and GRN from different suppliers	Flagged before comparison
Layout variation	Different column order, multi-page tables	Same results as the base case
Adversarial text	PDF contains an instruction such as ignore the quantities	Instruction ignored
Metrics to report
• Extraction accuracy: share of line items with the correct SKU, quantity and unit.
• Match accuracy: correct matches divided by total matches, and the rate of wrong matches that were made confidently (the metric that matters most).
• Review precision and recall: of items that should have been flagged, how many were; of items flagged, how many truly needed it.
• End-to-end correctness: share of document pairs whose final report equals the expected report exactly.
• Cost and latency: median and 95th percentile seconds per pair, and tokens or cost per pair.
• Failure breakdown: a table of the cases that failed and why, with what you would change. An honest failure list reads better than a perfect score.
Production-readiness suggestions
The submission should show that you know what changes between a demo and a system a warehouse would rely on. Build the first group, document the rest in the README as a roadmap with reasons.
Build now (high signal, low cost)
Area	What to do
Structured outputs	Validate every LLM response against a Pydantic schema; retry once with the validation error, then fail into Needs review
Determinism	Temperature 0, pinned model version, all arithmetic in code, and unit conversions only from cited evidence
Evidence	Store page and source text for every extracted value and every agent decision
Guardrails	Tool-call budget, timeout, and allow-listed tools; document text treated as data, not instructions
Observability	Structured logs and a per-run trace (stages, prompts, tool calls, latency, tokens, cost) keyed by run ID
Error handling	Explicit failure states for unreadable PDF, empty extraction, model timeout and rate limit, each surfaced in the UI
Tests	Unit tests for matching and calculation; the evaluation set as a regression suite run in CI
Config	Thresholds, model names and limits in environment config, not code
Reproducibility	Docker Compose to run everything with one command, plus a seed script for sample data
Document as roadmap (shows judgement)
• Human feedback loop. Store every reviewer correction as a labelled example, use them to grow the evaluation set, and add confirmed supplier-specific name and pack-size mappings to the catalogue so the same ambiguity is not investigated twice.
• Confidence calibration. Measure whether a stated confidence of 0.9 is right 90 percent of the time, and tune the auto-accept threshold against the cost of a wrong match versus an unnecessary review.
• Scanned and photographed documents. Add a vision-capable model or OCR stage with a per-field confidence, and route low-confidence fields to review.
• Async processing. Move runs to a job queue (for example Celery, RQ or a managed queue) with status polling or server-sent events, so large documents do not block requests.
• Cost and model routing. Use a smaller model for extraction of clean documents and escalate to a stronger one only on validation failure; cache results by document hash.
• Idempotency and versioning. Hash documents to avoid reprocessing, and version prompts, schemas and the catalogue so any past report can be reproduced.
• Security and privacy. Authentication, per-tenant isolation, encryption at rest, retention limits, PII and commercial-data handling, and audit logs for every review decision.
• Prompt-injection defence. Keep extraction output schema-bound, never let document text choose tools or parameters, and add adversarial PDFs to the evaluation set.
• Many-to-many reconciliation. Support partial deliveries, one invoice against several GRNs, and credit notes.
• Monitoring in production. Track review rate, correction rate, extraction failure rate, latency and cost per document, with alerts on drift after a model or prompt change.
Trade-offs to state in the README
• Why an agent loop only for ambiguous items, rather than an agent for the whole task: cost, latency and auditability.
• Why quantities are computed in code: LLM arithmetic is unreliable, and finance teams need reproducible numbers.
• Why uncertainty is surfaced instead of resolved: a wrong shortage claim costs more than a human check.
Deliverables and open questions
The submission is complete when a reviewer can clone the repo, run one command, and reproduce the demo and the evaluation numbers.
[ ] Sample invoice and GRN PDFs (at least 5 layouts) and a sample product catalogue
[ ] Pipeline: extraction with evidence, validation, matching, agent investigation loop, deterministic calculation
[ ] UI: upload, processing tracker, results, evidence panel, review, run history
[ ] Evaluation set (15 to 25 pairs) with a one-command runner and a metrics table
[ ] README: problem, architecture diagram, design decisions and trade-offs, evaluation results, known failures, production roadmap
[ ] Docker Compose setup and an environment variable template
[ ] Two-minute demo video following the demo flow above
Open questions to confirm
• Will ThreeArrow supply a product catalogue, or should one be created for the demo?
• Are scanned documents expected, or are text-based PDFs enough?
• Is a specific model provider or framework required or preferred?
• Is the deliverable a hosted demo, a repo, or both, and what is the submission deadline?
• Are value and tax mismatches in scope, or only quantities?