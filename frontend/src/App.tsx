import { useCallback, useEffect, useMemo, useState } from "react";
import {
  createRun,
  downloadCsv,
  getHealth,
  getRun,
  getSamples,
  listRuns,
  reviewRow,
  runSample,
} from "./api";
import {
  AlertIcon,
  BrandIcon,
  CheckIcon,
  CloseIcon,
  HistoryIcon,
  RefreshIcon,
} from "./components/Icons";
import { RunHistory } from "./components/RunHistory";
import { RunView } from "./components/RunView";
import { UploadPanel } from "./components/UploadPanel";
import type { Health, ReviewRequest, RowOut, RunDetail, RunSummary, SamplePair } from "./types";

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

function runIdFromHash(): string | null {
  const match = /^#run-(.+)$/.exec(window.location.hash);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]);
  } catch {
    return null;
  }
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [samples, setSamples] = useState<SamplePair[]>([]);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [apiError, setApiError] = useState<string | null>(null);

  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedRowId, setSelectedRowId] = useState<string | null>(null);

  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewNotice, setReviewNotice] = useState<string | null>(null);

  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await listRuns());
    } catch {
      // Run history refresh is non-critical; keep the last known list.
    }
  }, []);

  const loadBootstrap = useCallback(async () => {
    setRunsLoading(true);
    const [healthResult, samplesResult, runsResult] = await Promise.allSettled([
      getHealth(),
      getSamples(),
      listRuns(),
    ]);
    if (healthResult.status === "fulfilled") {
      setHealth(healthResult.value);
      setApiError(null);
    } else {
      setApiError(
        "Could not reach the GRN Checker API. Start the server with `uv run grn-checker serve` (or `uv run uvicorn grn_checker.api:app`) and try again.",
      );
    }
    if (samplesResult.status === "fulfilled") setSamples(samplesResult.value);
    if (runsResult.status === "fulfilled") setRuns(runsResult.value);
    setRunsLoading(false);
  }, []);

  const openRun = useCallback(async (runId: string, updateHash = true) => {
    setDetailLoading(true);
    setLoadError(null);
    setReviewError(null);
    setReviewNotice(null);
    setExportError(null);
    setStartError(null);
    if (updateHash) {
      window.history.replaceState(null, "", `#run-${encodeURIComponent(runId)}`);
    }
    try {
      const fresh = await getRun(runId);
      setDetail(fresh);
      setSelectedRowId(null);
    } catch (error) {
      setLoadError(errorMessage(error));
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadBootstrap();
    const applyHash = () => {
      const runId = runIdFromHash();
      if (runId) {
        void openRun(runId, false);
      } else {
        setDetail(null);
        setDetailLoading(false);
        setLoadError(null);
        setSelectedRowId(null);
      }
    };
    applyHash();
    window.addEventListener("hashchange", applyHash);
    return () => window.removeEventListener("hashchange", applyHash);
  }, [loadBootstrap, openRun]);

  // Poll an in-flight run until it completes or fails.
  useEffect(() => {
    if (!detail || (detail.status !== "queued" && detail.status !== "processing")) return;
    const runId = detail.id;
    let cancelled = false;
    const tick = async () => {
      try {
        const fresh = await getRun(runId);
        if (cancelled) return;
        setDetail(fresh);
        if (fresh.status === "completed" || fresh.status === "failed") {
          void refreshRuns();
        }
      } catch {
        // Transient polling error: keep the last known state and retry on the next tick.
      }
    };
    const timer = window.setInterval(() => {
      void tick();
    }, 600);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [detail?.id, detail?.status, refreshRuns]);

  // Pick a sensible default row when a report first appears; keep the user's selection afterwards.
  useEffect(() => {
    const report = detail?.report;
    if (!report) return;
    setSelectedRowId((previous) => {
      if (previous && report.rows.some((row) => row.id === previous)) return previous;
      const needsReview = report.rows
        .filter((row) => row.status === "Needs review")
        .sort((a, b) => a.invoice_line.index - b.invoice_line.index);
      const preferred =
        needsReview.find((row) => row.can_confirm) ??
        needsReview[0] ??
        [...report.rows].sort((a, b) => a.invoice_line.index - b.invoice_line.index)[0];
      return preferred?.id ?? null;
    });
  }, [detail?.id, detail?.status, detail?.report]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 4200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  useEffect(() => {
    if (!historyOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setHistoryOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [historyOpen]);

  const selectedRow = useMemo<RowOut | null>(() => {
    if (!detail?.report || !selectedRowId) return null;
    return detail.report.rows.find((row) => row.id === selectedRowId) ?? null;
  }, [detail, selectedRowId]);

  const goNewRun = useCallback(() => {
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    setDetail(null);
    setDetailLoading(false);
    setLoadError(null);
    setSelectedRowId(null);
    setStartError(null);
    setReviewError(null);
    setReviewNotice(null);
    setExportError(null);
  }, []);

  async function startCreated(created: RunDetail) {
    setSelectedRowId(null);
    setDetail(created);
    setLoadError(null);
    setReviewError(null);
    setReviewNotice(null);
    setExportError(null);
    setStartError(null);
    window.history.replaceState(null, "", `#run-${encodeURIComponent(created.id)}`);
    void refreshRuns();
  }

  async function handleUpload(invoice: File, grn: File) {
    setStarting(true);
    setStartError(null);
    try {
      await startCreated(await createRun(invoice, grn));
    } catch (error) {
      setStartError(errorMessage(error));
    } finally {
      setStarting(false);
    }
  }

  async function handleRunSample(sampleId: string) {
    setStarting(true);
    setStartError(null);
    try {
      await startCreated(await runSample(sampleId));
    } catch (error) {
      setStartError(errorMessage(error));
    } finally {
      setStarting(false);
    }
  }

  async function handleReview(rowId: string, payload: ReviewRequest) {
    if (!detail) return;
    setReviewBusy(true);
    setReviewError(null);
    setReviewNotice(null);
    try {
      const updated = await reviewRow(detail.id, rowId, payload);
      setDetail(updated);
      void refreshRuns();
      setReviewNotice(
        payload.action === "confirm"
          ? "Confirmed — row and summary recalculated deterministically."
          : payload.action === "reject"
            ? "Rejected — the row stays Needs review with no numeric shortage."
            : "Pairing updated — row and summary recalculated deterministically.",
      );
    } catch (error) {
      setReviewError(errorMessage(error));
    } finally {
      setReviewBusy(false);
    }
  }

  async function handleExport() {
    if (!detail) return;
    setExporting(true);
    setExportError(null);
    try {
      const filename = await downloadCsv(detail.id);
      setToast(`CSV downloaded: ${filename}`);
    } catch (error) {
      setExportError(errorMessage(error));
    } finally {
      setExporting(false);
    }
  }

  function selectRow(row: RowOut) {
    setSelectedRowId(row.id);
    setReviewError(null);
    setReviewNotice(null);
  }

  function clearReviewFeedback() {
    setReviewError(null);
    setReviewNotice(null);
  }

  const selectedSampleHint = samples.length > 0 ? `${samples.length} labelled pairs.` : null;

  return (
    <div className="app">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>
      <header className="app-header">
        <div className="app-header__inner">
          <button type="button" className="brand" onClick={goNewRun} aria-label="GRN Checker — new run">
            <span className="brand__mark" aria-hidden="true">
              <BrandIcon size={20} />
            </span>
            <span className="brand__text">
              <span className="brand__name">GRN Checker</span>
              <span className="brand__tagline">Invoice vs GRN reconciliation</span>
            </span>
          </button>
          <div className="app-header__right">
            {health && (
              <span
                className="provider-pill"
                title={`Active provider: ${health.provider} · model: ${health.model}. Cloud fallback ${
                  health.cloud_fallback_enabled ? "enabled" : "disabled"
                }.`}
              >
                <span className="provider-pill__dot" aria-hidden="true" />
                <span className="provider-pill__label">{health.provider}</span>
                <span className="provider-pill__model">{health.model}</span>
              </span>
            )}
            {detail && (
              <button type="button" className="btn btn--ghost btn--sm" onClick={goNewRun}>
                New run
              </button>
            )}
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              onClick={() => setHistoryOpen(true)}
              aria-haspopup="dialog"
            >
              <HistoryIcon size={15} />
              <span className="hide-sm">History</span>
              <span className="count-pill">{runs.length}</span>
            </button>
          </div>
        </div>
      </header>

      {apiError && (
        <div className="global-banner" role="alert">
          <div className="global-banner__inner">
            <AlertIcon size={17} />
            <span>{apiError}</span>
            <button
              type="button"
              className="btn btn--secondary btn--sm"
              onClick={() => void loadBootstrap()}
            >
              <RefreshIcon size={14} />
              Retry
            </button>
          </div>
        </div>
      )}

      <main className="app-main" id="main-content">
        {detailLoading && !detail ? (
          <div className="loading-card card" role="status" aria-live="polite">
            <span className="spinner spinner--lg" aria-hidden="true" />
            <div>
              <strong>Loading run…</strong>
              <p className="muted">Fetching report, documents and review history.</p>
            </div>
          </div>
        ) : loadError && !detail ? (
          <div className="load-error card" role="alert">
            <div className="evidence-empty__icon">
              <AlertIcon size={24} />
            </div>
            <h1 className="section-title">Could not open this run</h1>
            <p className="section-subtitle">{loadError}</p>
            <div className="load-error__actions">
              <button
                type="button"
                className="btn btn--primary"
                onClick={() => {
                  const runId = runIdFromHash();
                  if (runId) void openRun(runId, false);
                }}
              >
                <RefreshIcon size={15} />
                Retry
              </button>
              <button type="button" className="btn btn--secondary" onClick={goNewRun}>
                Start a new run
              </button>
            </div>
          </div>
        ) : detail ? (
          <RunView
            detail={detail}
            health={health}
            selectedRow={selectedRow}
            onSelectRow={selectRow}
            onBack={goNewRun}
            onExport={() => void handleExport()}
            exporting={exporting}
            exportError={exportError}
            reviewBusy={reviewBusy}
            reviewError={reviewError}
            reviewNotice={reviewNotice}
            onReview={(rowId, payload) => void handleReview(rowId, payload)}
            onClearReviewFeedback={clearReviewFeedback}
          />
        ) : (
          <div className="landing">
            <section className="hero">
              <div className="hero__eyebrow">Invoice vs Goods Received Note</div>
              <h1 className="hero__title">
                Know exactly what arrived — and what is short.
              </h1>
              <p className="hero__lead">
                Upload one invoice and one GRN. The model extracts line items with page-level
                evidence, plain Python does every match, unit conversion and quantity check, and
                anything uncertain comes to you instead of turning into a guessed shortage.
              </p>
              <div className="hero__points">
                <span className="hero__point">
                  <CheckIcon size={15} /> Page and source-text evidence for every quantity
                </span>
                <span className="hero__point">
                  <CheckIcon size={15} /> Deterministic matching, conversion and arithmetic
                </span>
                <span className="hero__point">
                  <CheckIcon size={15} /> Confirm, Edit or Reject unresolved rows
                </span>
              </div>
            </section>

            <UploadPanel
              samples={samples}
              busy={starting}
              maxUploadMb={health?.max_upload_mb ?? 10}
              error={startError}
              onUpload={(invoice, grn) => void handleUpload(invoice, grn)}
              onRunSample={(sampleId) => void handleRunSample(sampleId)}
            />

            <div className="landing__grid">
              <RunHistory
                runs={runs}
                activeRunId={null}
                loading={runsLoading}
                onSelect={(runId) => void openRun(runId)}
              />
              <section className="how card" aria-labelledby="how-heading">
                <div className="card__body">
                  <h2 id="how-heading" className="section-title">
                    How a run works
                  </h2>
                  <ol className="how-steps">
                    <li>
                      <span className="how-steps__num">1</span>
                      <div>
                        <strong>Extract with evidence</strong>
                        <p>
                          Each line must cite a page and exact source text that validates against the
                          extracted PDF. Blank or unreadable quantities stay unresolved.
                        </p>
                      </div>
                    </li>
                    <li>
                      <span className="how-steps__num">2</span>
                      <div>
                        <strong>Match &amp; calculate in Python</strong>
                        <p>
                          Identifiers and normalized names drive matches. Units convert only from a
                          document statement or explicit catalogue pack fact; shortages are plain
                          arithmetic.
                        </p>
                      </div>
                    </li>
                    <li>
                      <span className="how-steps__num">3</span>
                      <div>
                        <strong>Review what is uncertain</strong>
                        <p>
                          Unresolved rows never show a numeric shortage. Confirm a proposed pairing,
                          edit it, or reject it — the report recalculates instantly.
                        </p>
                      </div>
                    </li>
                  </ol>
                  <p className="how-note">
                    Text-based PDFs only in this MVP (no OCR). {selectedSampleHint ??
                      "Sample pairs are available when fixtures are installed."}
                    {" "}CSV export always includes unresolved rows with a blank difference.
                  </p>
                </div>
              </section>
            </div>
          </div>
        )}
      </main>

      <footer className="app-footer">
        <span>
          GRN Checker · MVP · Local-first extraction with a single provider boundary
        </span>
        <span className="mono">{health ? `${health.max_upload_mb} MB upload limit` : ""}</span>
      </footer>

      {historyOpen && (
        <div
          className="drawer-layer"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setHistoryOpen(false);
          }}
        >
          <aside className="drawer" role="dialog" aria-modal="true" aria-label="Run history">
            <div className="drawer__head">
              <h2 className="section-title">Run history</h2>
              <button
                type="button"
                className="icon-btn"
                aria-label="Close run history"
                onClick={() => setHistoryOpen(false)}
              >
                <CloseIcon size={18} />
              </button>
            </div>
            <div className="drawer__body">
              <RunHistory
                runs={runs}
                activeRunId={detail?.id ?? null}
                loading={runsLoading}
                onSelect={(runId) => {
                  setHistoryOpen(false);
                  void openRun(runId);
                }}
              />
            </div>
          </aside>
        </div>
      )}

      {toast && (
        <div className="toast" role="status" aria-live="polite">
          <CheckIcon size={16} />
          <span>{toast}</span>
          <button type="button" className="icon-btn icon-btn--sm" aria-label="Dismiss" onClick={() => setToast(null)}>
            <CloseIcon size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
