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
import { HistoryPage } from "./components/HistoryPage";
import { RunView } from "./components/RunView";
import { LandingPage } from "./components/LandingPage";
import { UploadPanel } from "./components/UploadPanel";
import type { Health, ReviewRequest, RowOut, RunDetail, RunSummary, SamplePair } from "./types";

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

type AppView = "landing" | "checker" | "history";

type HashTarget =
  | { kind: "run"; id: string }
  | { kind: "checker" }
  | { kind: "history" }
  | { kind: "landing" };

function hashTarget(): HashTarget {
  if (window.location.hash === "#checker") return { kind: "checker" };
  if (window.location.hash === "#history") return { kind: "history" };
  const match = /^#run-(.+)$/.exec(window.location.hash);
  if (!match) return { kind: "landing" };
  try {
    return { kind: "run", id: decodeURIComponent(match[1]) };
  } catch {
    return { kind: "landing" };
  }
}

function routeUrl(hash: "" | "#checker" | "#history" | `#run-${string}`): string {
  return `${window.location.pathname}${window.location.search}${hash}`;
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

  const [view, setView] = useState<AppView>(() => {
    const target = hashTarget();
    return target.kind === "checker" || target.kind === "history" ? target.kind : "landing";
  });
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewNotice, setReviewNotice] = useState<string | null>(null);

  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const [toast, setToast] = useState<string | null>(null);

  const refreshRuns = useCallback(async () => {
    setRunsLoading(true);
    try {
      setRuns(await listRuns(200));
    } catch {
      // Run history refresh is non-critical; keep the last known list.
    } finally {
      setRunsLoading(false);
    }
  }, []);

  const loadBootstrap = useCallback(async () => {
    setRunsLoading(true);
    const [healthResult, samplesResult, runsResult] = await Promise.allSettled([
      getHealth(),
      getSamples(),
      listRuns(200),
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
      window.history.pushState(null, "", routeUrl(`#run-${encodeURIComponent(runId)}`));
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
      const target = hashTarget();
      if (target.kind === "run") {
        void openRun(target.id, false);
        return;
      }
      setDetail(null);
      setDetailLoading(false);
      setLoadError(null);
      setSelectedRowId(null);
      setStartError(null);
      setView(target.kind === "checker" || target.kind === "history" ? target.kind : "landing");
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

  const selectedRow = useMemo<RowOut | null>(() => {
    if (!detail?.report || !selectedRowId) return null;
    return detail.report.rows.find((row) => row.id === selectedRowId) ?? null;
  }, [detail, selectedRowId]);

  const resetViewErrors = useCallback(() => {
    setDetailLoading(false);
    setLoadError(null);
    setSelectedRowId(null);
    setStartError(null);
    setReviewError(null);
    setReviewNotice(null);
    setExportError(null);
  }, []);

  const goHome = useCallback(() => {
    window.history.pushState(null, "", routeUrl(""));
    setDetail(null);
    setView("landing");
    resetViewErrors();
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [resetViewErrors]);

  const openChecker = useCallback(() => {
    window.history.pushState(null, "", routeUrl("#checker"));
    setDetail(null);
    setView("checker");
    resetViewErrors();
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [resetViewErrors]);

  const openHistory = useCallback(() => {
    window.history.pushState(null, "", routeUrl("#history"));
    setDetail(null);
    setView("history");
    resetViewErrors();
    window.scrollTo({ top: 0, behavior: "auto" });
    void refreshRuns();
  }, [refreshRuns, resetViewErrors]);

  async function startCreated(created: RunDetail) {
    setSelectedRowId(null);
    setDetail(created);
    resetViewErrors();
    window.history.replaceState(null, "", routeUrl(`#run-${encodeURIComponent(created.id)}`));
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

  async function handleReview(rowId: string, payload: ReviewRequest): Promise<boolean> {
    if (!detail) return false;
    setReviewBusy(true);
    setReviewError(null);
    setReviewNotice(null);
    try {
      const updated = await reviewRow(detail.id, rowId, payload);
      setDetail(updated);
      void refreshRuns();
      setToast(
        payload.action === "confirm"
          ? "Confirmed — row and summary recalculated deterministically."
          : payload.action === "reject"
            ? "Rejected — the row stays Needs review with no numeric shortage."
            : updated.report?.rows.find((row) => row.id === rowId)?.status === "Needs review"
              ? "Edit saved; this row still needs review."
              : "Edit saved — row and summary recalculated.",
      );
      return true;
    } catch (error) {
      setReviewError(errorMessage(error));
      return false;
    } finally {
      setReviewBusy(false);
    }
  }

  function scrollToSection(id: string) {
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.getElementById(id)?.scrollIntoView({
      behavior: reduceMotion ? "auto" : "smooth",
      block: "start",
    });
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

  return (
    <div className="app">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>
      <header className="app-header">
        <div className="app-header__inner">
          <button type="button" className="brand" onClick={goHome} aria-label="GRN Checker — home">
            <span className="brand__mark" aria-hidden="true">
              <BrandIcon size={36} />
            </span>
            <span className="brand__text">
              <span className="brand__name">GRN Checker</span>
            </span>
          </button>
          <div className="app-header__right">
            {detail ? (
              <>
                <button type="button" className="nav-link" onClick={openChecker}>
                  New reconciliation
                </button>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm btn--history"
                  onClick={openHistory}
                >
                  <HistoryIcon size={15} />
                  History
                  <span className="count-badge">{runs.length}</span>
                </button>
              </>
            ) : view === "checker" ? (
              <>
                <button type="button" className="nav-link" onClick={goHome}>
                  Home
                </button>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm btn--history"
                  onClick={openHistory}
                >
                  <HistoryIcon size={15} />
                  History
                  <span className="count-badge">{runs.length}</span>
                </button>
              </>
            ) : view === "history" ? (
              <>
                <button type="button" className="nav-link" onClick={goHome}>
                  Home
                </button>
                <button type="button" className="btn btn--sun btn--sm" onClick={openChecker}>
                  Open checker
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="nav-link nav-link--landing"
                  onClick={() => scrollToSection("how")}
                >
                  How it works
                </button>
                <button
                  type="button"
                  className="nav-link nav-link--landing"
                  onClick={() => scrollToSection("faq")}
                >
                  FAQ
                </button>
                <button
                  type="button"
                  className="btn btn--secondary btn--sm btn--history"
                  onClick={openHistory}
                >
                  <HistoryIcon size={15} />
                  History
                  <span className="count-badge">{runs.length}</span>
                </button>
                <button type="button" className="btn btn--sun btn--sm" onClick={openChecker}>
                  Open checker
                </button>
              </>
            )}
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

      <main
        className={`app-main ${
          detail || detailLoading || loadError
            ? "app-main--run"
            : view === "checker"
              ? "app-main--checker"
              : view === "history"
                ? "app-main--history"
                : "app-main--landing"
        }`}
        id="main-content"
      >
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
                  const target = hashTarget();
                  if (target.kind === "run") void openRun(target.id, false);
                }}
              >
                <RefreshIcon size={15} />
                Retry
              </button>
              <button type="button" className="btn btn--secondary" onClick={openChecker}>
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
            onBack={openChecker}
            onExport={() => void handleExport()}
            exporting={exporting}
            exportError={exportError}
            reviewBusy={reviewBusy}
            reviewError={reviewError}
            reviewNotice={reviewNotice}
            onReview={handleReview}
            onClearReviewFeedback={clearReviewFeedback}
          />
        ) : view === "checker" ? (
          <div className="checker-page">
            <UploadPanel
              samples={samples}
              busy={starting}
              maxUploadMb={health?.max_upload_mb ?? 15}
              error={startError}
              onUpload={(invoice, grn) => void handleUpload(invoice, grn)}
              onRunSample={(sampleId) => void handleRunSample(sampleId)}
            />
          </div>
        ) : view === "history" ? (
          <HistoryPage
            runs={runs}
            samples={samples}
            loading={runsLoading}
            onRefresh={() => void refreshRuns()}
            onSelect={(runId) => void openRun(runId)}
            onNewRun={openChecker}
          />
        ) : (
          <LandingPage
            maxUploadMb={health?.max_upload_mb ?? 15}
            onOpenChecker={openChecker}
          />
        )}
      </main>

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
