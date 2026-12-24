# GRN Checker

GRN Checker compares an invoice with a goods received note (GRN) and identifies
matched, short, over-received, missing and uncertain items. It is built for
warehouse, procurement and finance teams that need an auditable answer instead
of trusting an opaque model summary.

**Live demo:** <https://grn-checker.onrender.com/>

> The demo runs on Render Free and may be asleep after a period of inactivity.
> If it does not open immediately, wait a little for the service to wake up and
> refresh the page.
>
> The hosted demo currently supports the included sample pairs only. No Gemini
> API key has been added to the public deployment, and authentication/access
> protection has not been implemented yet. To try your own PDFs, run the app
> locally and provide `GEMINI_API_KEY` (or use the local Ollama provider).

**Demo video:** [Watch the recorded walkthrough](docs/demo/grn-checker-walkthrough.webm)

The walkthrough is a repo-local recording of the hosted sample workflow. If you
upload it to YouTube, Loom or another video host, replace the link above with
the public URL.

## The problem

The difficult case is not simply extracting two numbers. For example, an
invoice may say `10 pcs` while the GRN says `2 cartons`, with no documented
carton-to-piece conversion. A model can guess incorrectly, and a deterministic
comparison cannot safely subtract incompatible units. Treating that row as a
shortage would create a false operational or financial result.

The system therefore separates **extraction and investigation** from
**validation, conversion, arithmetic and final status assignment**. Unresolved
rows stay in `Needs review` with no fabricated numeric shortage. A reviewer can
confirm a cited conversion, select a different GRN line, enter an explicitly
labelled manual quantity, or add a reasoned conversion for that row.

## What I tried

- **Gemini** for structured PDF extraction and bounded investigation of
  ambiguous product matches.
- **Ollama (`qwen2.5:3b`)** as a local alternative and benchmark candidate.
- **Deterministic replay** to test the reconciliation engine, validation rules,
  reviewer workflow and exports independently of model variability.
- **Catalogue/document evidence checks** for pack conversions instead of
  allowing model confidence to invent pack sizes.

The model boundary returns structured fields and proposals only. Python owns
matching checks, unit conversion, arithmetic and the final status.

## Results

| Evaluation | Result | What it measures |
| --- | ---: | --- |
| Deterministic replay | **24/24 pairs**; **127/127 rows exact** | End-to-end harness and reconciliation correctness |
| Gemini `gemini-3.5-flash-lite` | **23/24 pairs**; **126/127 rows** | Live extraction and investigation on the fixture suite |
| Ollama `qwen2.5:3b` | Not promoted to default | Local trials hit timeout/token-repeat failures |

The live benchmark is not a claim of production accuracy: the fixtures are
text-based and partly synthetic, and the MVP does not support OCR, multi-GRN
matching, tax/value reconciliation, authentication or durable hosted storage.
See [`docs/EVALUATION.md`](docs/EVALUATION.md) and
[`docs/GEMINI_EVALUATION.md`](docs/GEMINI_EVALUATION.md) for the recorded
evaluation details.

## How it works

```text
Invoice + GRN -> PDF text -> model extraction -> evidence and pair validation
                                                        |
                           deterministic matching <-----+
                                  |
                   ambiguous? bounded model investigation
                                  |
              Python conversion + calculation + status
                                  |
             React review UI <-> FastAPI <-> SQLite / PDF files
                      |
                CSV with evidence
```

`src/grn_checker/pipeline/runner.py` orchestrates the pipeline. The provider
boundary supports Ollama, Gemini and deterministic fixture replay.
`reconcile.py` and `conversion.py` implement the checks and arithmetic; the
model does not assign final statuses or calculate differences. Run events,
source evidence, reviewer actions and uploaded PDFs are stored locally in
SQLite-backed run storage.

Key features:

- Evidence-backed extraction with page and source-text references.
- Deterministic SKU/name matching, unit validation, pack conversion and
  quantity reconciliation.
- Bounded investigation for ambiguous rows; model confidence never
  auto-accepts a result.
- Reviewer actions: confirm, edit, reject, manual quantities and explicit
  per-row pack conversions, all persisted in an audit trail.
- A results table, evidence inspector, CSV export and **Previous runs** page
  for reopening stored comparisons.
- 24 labelled fixture pairs, including shortages, over-receipts, zero
  receipts, duplicate/split rows, missing items and adversarial document text.

Only explicit document, catalogue or reviewer-entered pack facts justify
conversions. Reviewer-entered conversions are scoped to the row/run and audited;
they are not silently added to the catalogue. When accepted quantity is printed
it takes precedence over received quantity; both remain visible.
An unresolved row has no numeric difference. An absent item is `Not on GRN` only
after a successful full extraction and explicit absence check. A failed document
pair check prevents row-level review; completed reports can still be exported.

Reviewer-entered quantities and conversions are labelled, reasoned and audited;
they do not overwrite the original extracted values.

## Setup and documentation

- [Product and engineering decisions](DECISIONS.md)
- [Replay evaluation](docs/EVALUATION.md)
- [Gemini evaluation](docs/GEMINI_EVALUATION.md)
- [Sample fixtures](samples/README.md)
- [API docs](http://127.0.0.1:8000/docs) when running locally

### Local setup

Requirements: Python 3.11–3.14, [uv](https://docs.astral.sh/uv/), Node.js
and npm. The default extraction provider is Gemini with
`gemini-3.5-flash-lite`; obtain an API key and add it to `.env`. For local-only
extraction, install and run [Ollama](https://ollama.com/) instead.

```powershell
uv sync --dev
cd frontend
npm ci
npm run build
cd ..
```

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (never commit `.env`).
Then start the app:

```powershell
uv run grn-checker serve
```

Open <http://127.0.0.1:8000>. Select a sample or upload one text-based invoice
and one text-based GRN. Curated upload-ready copies are in `samples/` (see
`samples/README.md`); all 24 fixture pairs are also available through the
**Try a sample** picker, including a one-click suggested first try. The default is Gemini `gemini-3.5-flash-lite`; cloud use
sends document content to Google and is visible in the run trace. To use the
separate local Ollama provider instead:

```powershell
ollama pull qwen2.5:3b
$env:MODEL_PROVIDER="ollama"
uv run grn-checker serve
```

The API docs are at `/docs`.

For frontend development, run `npm run dev` in `frontend/` alongside the API;
Vite serves port 5173 and proxies `/api` to port 8000. Copy `.env.example` to
`.env` to override settings. The server reads `.env` from its working directory.
The default limits are 15 MB per PDF, 12 pages per document, a 120-second
Gemini request timeout (`GEMINI_TIMEOUT_SECONDS=120`), and a 15-minute Ollama
request timeout (`OLLAMA_TIMEOUT_SECONDS=900`) for slow local models.

### Offline sample demonstration

Replay uses stored fixture responses, **not** model inference. It is useful for
reviewing the UI and testing the deterministic pipeline, but it does not extract
arbitrary uploaded documents.

```powershell
$env:MODEL_PROVIDER="replay"
uv run grn-checker serve
```

Load a sample from the UI; `pair_04_pack_conversion` demonstrates a proposed
conversion, confirmation, an unknown pack size, and an over-receipt. Remove the
environment variable or set it to `gemini` to use the default cloud model
again, or set it to `ollama` to use the local model.

### Gemini and local Ollama providers

Gemini `gemini-3.5-flash-lite` is the default provider when `GEMINI_API_KEY` is
configured. Cloud use sends document content to Google and is visible in the
run trace. For a local-only setup, set `MODEL_PROVIDER=ollama` and pull a model;
the local provider remains available for separate trials and benchmarks
(`OLLAMA_TIMEOUT_SECONDS` defaults to 900 seconds). To use Ollama first with
optional Gemini escalation, set `MODEL_PROVIDER=ollama` and
`CLOUD_FALLBACK_ENABLED=true`; fallback is off by default. Never commit `.env`
or API keys. See `.env.example` for model names and limits.

## Docker: local development

With Docker and Compose running:

```powershell
docker compose up --build
```

Open <http://127.0.0.1:8000>. The port is bound to the host's loopback interface,
and the `grn-data` volume persists runs and uploaded PDFs. The image includes the
built UI and fixture files; it does not include an Ollama server. Compose
defaults to Gemini `gemini-3.5-flash-lite`, so provide `GEMINI_API_KEY` from the
shell or a root `.env`. To use host Ollama instead, set
`MODEL_PROVIDER=ollama`; Compose defaults to
`http://host.docker.internal:11434` for host Ollama. The host service must
listen on an interface reachable from the container; exposing it beyond loopback
has security implications. Configure host firewall rules and avoid exposing
Ollama to untrusted networks. Override `OLLAMA_BASE_URL` as appropriate.

To try only the included samples without a model provider:

```powershell
$env:MODEL_PROVIDER="replay"
docker compose up --build
```

Compose reads interpolation values from the shell or a root `.env`; see
`compose.yaml` for the settings forwarded into the container. Stop it with
`docker compose down`; this does **not** remove the data volume.
The frontend build uses `package-lock.json`; the container currently resolves
Python dependencies from the version ranges in `pyproject.toml`, not `uv.lock`,
so a future rebuild can install different compatible Python versions.
This setup has no authentication or production hardening and must not be publicly exposed.

## Deploy to Render (free)

The repo includes `render.yaml`, a Render Blueprint for a Free Docker web
service. In the [Render Dashboard](https://dashboard.render.com), choose
**New > Blueprint**, connect this GitHub repository, and apply the Blueprint.
No credit card is required for the Free compute plan.

- The Blueprint deploys with `MODEL_PROVIDER=replay`, so the public demo serves
  the UI, fixtures, deterministic reconciliation, review actions and exports
  without exposing a Gemini key.
- For live Gemini extraction, add `GEMINI_API_KEY` as an environment secret in
  the Render service and change `MODEL_PROVIDER` to `gemini`. The service URL is
  public and the app has no authentication, so anyone with the URL could use
  the key; add access control first. The Gemini project must also have quota.
- Render Free gives 0.1 CPU / 512 MB RAM, spins the service down after 15
  minutes without traffic, and takes about a minute to wake on the next request.
- The Free filesystem is ephemeral: SQLite, uploaded PDFs and the **Previous
  runs** history page are lost on spin-down, restart or redeploy. Fixtures and
  the built UI are in the image, so included samples and the Try a sample picker
  still work after a restart. Persistent disks require a paid instance and are
  not configured in `render.yaml`.
- The **Previous runs** page works on Render while the instance keeps its data:
  it lists the latest 200 stored runs newest first and opens any run for review,
  evidence and CSV export. For durable history on Render, attach a paid
  persistent disk and point `DATA_DIR` at its mount path on a single instance;
  add access control before storing real uploaded documents on a public URL.
- The container listens on Render's `$PORT` and exposes `/api/health` for
  Render's health check.

## Command line and tests

```powershell
# Run one pair with the configured provider.
uv run grn-checker run --invoice path/to/invoice.pdf --grn path/to/grn.pdf --out data/report.json --csv data/report.csv

# Deterministic checks and replay evaluation; no live model calls.
uv run pytest
uv run ruff check src scripts tests
uv run grn-checker evaluate --provider replay --suite fixtures --out data/evaluation-results.json --report docs/EVALUATION.md

# Benchmark a live model separately; use distinct paths so replay results remain intact.
uv run grn-checker evaluate --provider gemini --suite fixtures --pairs pair_01_exact pair_02_shortage pair_03_name_variation pair_04_pack_conversion pair_05_exceptions --out data/gemini-benchmark.json --report docs/GEMINI_EVALUATION.md
uv run grn-checker evaluate --provider ollama --suite fixtures --pairs pair_01_exact pair_02_shortage pair_03_name_variation pair_04_pack_conversion pair_05_exceptions --out data/ollama-benchmark.json --report docs/OLLAMA_EVALUATION.md
```

For frontend validation, run `npm run build` in `frontend/`. Live evaluation may
be slow and can fail due to extraction errors or timeouts. Gemini benchmarks make
billable network calls and send fixture contents to Google.

## Fixtures and evaluation

The fixture suite contains 24 labelled pairs, including zero receipts, conflicting
documents, duplicate/split rows, ambiguous units, explicit pack facts and adversarial
document text. `fixtures/manifest.json` records the dataset version, source filenames,
hashes and licence. The invoices come from the synthetic
[devp1866 invoice dataset](https://www.kaggle.com/datasets/devp1866/high-quality-ocr-ready-invoice-pdfs)
(recorded as Apache-2.0); GRNs and the catalogue are synthetic.
Review the source licence and provenance again before publication or redistribution.

The recorded replay result in `docs/EVALUATION.md` is **24/24 pairs**, with 127/127
final rows exact. Replay feeds known responses to the pipeline: it tests the harness,
validation, deterministic logic and review flow, not live-model extraction quality.
See `docs/EVALUATION.md` for details. Live model benchmarks are recorded separately.

Gemini `gemini-3.5-flash-lite` is the current default extraction provider. A
single-pair live smoke test passed (4/4 matched, 4/4 invoice and GRN lines
valid, prompt versions `extract-v3` / `investigate-v1`). The full 24-pair Gemini
benchmark on 2026-12-23 passed 23/24 pairs and 126/127 rows; the remaining
row was kept in review with a different proposed pairing. See
`docs/GEMINI_EVALUATION.md`. The separate Ollama provider remains available for
local trials. See `docs/OLLAMA_EVALUATION.md` if present for the separately
measured local model. Neither result proves correctness on real warehouse
documents.
An initial five-pair Ollama attempt on `qwen2.5:3b` was stopped after the
10-minute execution limit before producing a report; no live accuracy can be
inferred from that attempt. A subsequent single-pair run failed during GRN
extraction after 239.6 seconds: Ollama returned HTTP 500, reporting that the
prediction was aborted because its token repeat limit was reached. No row-level
accuracy was measurable. See `docs/OLLAMA_EVALUATION.md`; this small failed
sample is not a representative benchmark. The local model has not earned the
default role on measured quality.

Existing fixtures are ready to use; no seed command is required. To regenerate them,
download the dataset, then run
`uv run python scripts/generate_fixtures.py <path-to-invoice-directory>`. This
rewrites generated fixture files; use it only when intentionally updating the suite.

## Design trade-offs and limitations

- An agent investigates only ambiguous rows: this bounds cost and makes decisions
  inspectable. Model confidence alone never auto-accepts a pairing.
- Python owns matching checks, conversion and arithmetic so outcomes are repeatable.
  Missing evidence or conflicting candidates go to `Needs review`.
- PDF text is untrusted. Prompts and tool boundaries constrain model behavior, but
  a passing adversarial fixture is not proof against prompt injection.
- PDFs, extracted text and full model prompts may be stored in local run data.
  Protect that directory and remove sensitive data according to your own policy.
- There is no OCR, multi-GRN reconciliation, tax/value checking, authentication,
  tenant isolation, retention policy or production deployment.
- Processing uses in-process background threads, not a durable job queue; a process
  restart can interrupt runs. Review locks are process-local.

Future work requires explicit scope decisions: real-document benchmarks and error
analysis first, then potentially OCR, multi-delivery matching, durable jobs,
access controls, retention, monitoring, and calibrated model routing.
