import { useMemo } from "react";
import { formatTimestamp } from "../format";
import type { RunSummary, SamplePair } from "../types";
import {
  AlertIcon,
  CheckIcon,
  ChevronRightIcon,
  HistoryIcon,
  RefreshIcon,
  SparkIcon,
} from "./Icons";

function RunStatusIcon({ status }: { status: RunSummary["status"] }) {
  if (status === "completed") return <CheckIcon size={13} />;
  if (status === "failed") return <AlertIcon size={13} />;
  return <SparkIcon size={13} />;
}

function runTitle(run: RunSummary, sample: SamplePair | null): string {
  if (sample) return sample.name;
  if (run.invoice_filename) return run.invoice_filename;
  if (run.grn_filename) return run.grn_filename;
  return run.id;
}

function runMeta(run: RunSummary, sample: SamplePair | null): string {
  const parts = [
    sample && run.invoice_filename && run.grn_filename
      ? `${run.invoice_filename} ↔ ${run.grn_filename}`
      : !sample && run.grn_filename && run.invoice_filename
        ? run.grn_filename
        : null,
    formatTimestamp(run.created_at),
    run.id,
  ].filter(Boolean);
  return parts.join(" · ");
}

export function HistoryPage({
  runs,
  samples,
  loading,
  onRefresh,
  onSelect,
  onNewRun,
}: {
  runs: RunSummary[];
  samples: SamplePair[];
  loading: boolean;
  onRefresh: () => void;
  onSelect: (runId: string) => void;
  onNewRun: () => void;
}) {
  const samplesById = useMemo(
    () => new Map(samples.map((sample) => [sample.id, sample])),
    [samples],
  );
  const atLimit = runs.length >= 200;

  return (
    <div className="history-page">
      <div className="history-page__head">
        <div>
          <h1 className="history-page__title">Previous runs</h1>
          <p className="history-page__subtitle">
            Saved comparisons on this server, newest first. Select a run to reopen its results,
            evidence and reviewer decisions.
          </p>
        </div>
        <div className="history-page__actions">
          <button
            type="button"
            className="btn btn--secondary"
            disabled={loading}
            onClick={onRefresh}
          >
            <RefreshIcon size={15} />
            {loading ? "Refreshing…" : "Refresh"}
          </button>
          <button type="button" className="btn btn--primary" onClick={onNewRun}>
            Start a new comparison
          </button>
        </div>
      </div>

      <section className="history-panel" aria-label="Previous runs">
        {!loading && runs.length > 0 && (
          <div className="history-panel__bar">
            <span>
              {runs.length} saved {runs.length === 1 ? "run" : "runs"}
            </span>
            <span>{atLimit ? "Showing the 200 most recent" : "Newest first"}</span>
          </div>
        )}

        {loading && runs.length === 0 ? (
          <div className="history-page__empty" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            <p>Loading previous runs…</p>
          </div>
        ) : runs.length === 0 ? (
          <div className="history-page__empty">
            <div className="history-page__empty-icon" aria-hidden="true">
              <HistoryIcon size={26} />
            </div>
            <h2 className="section-title">No saved runs yet</h2>
            <p>
              Run a sample pair or upload an invoice and GRN. Completed comparisons stay here so
              you can reopen them later.
            </p>
            <button type="button" className="btn btn--primary" onClick={onNewRun}>
              Start your first comparison
            </button>
          </div>
        ) : (
          <ul className="history-list">
            {runs.map((run) => {
              const sample = run.sample_id ? (samplesById.get(run.sample_id) ?? null) : null;
              const summary = run.summary;
              return (
                <li key={run.id} className="history-list__item">
                  <button
                    type="button"
                    className={`history-row history-row--${run.status}`}
                    onClick={() => onSelect(run.id)}
                  >
                    <div className="history-row__main">
                      <div className="history-row__head">
                        <span className="history-row__title">{runTitle(run, sample)}</span>
                        <span className={`run-badge run-badge--${run.status}`}>
                          <RunStatusIcon status={run.status} />
                          {run.status}
                        </span>
                      </div>
                      <div className="history-row__meta">{runMeta(run, sample)}</div>
                      {summary && (
                        <div className="history-row__stats" aria-label="Status counts">
                          <span
                            className={`history-stat ${summary.matched === 0 ? "history-stat--zero" : "history-stat--matched"}`}
                          >
                            Matched {summary.matched}
                          </span>
                          <span
                            className={`history-stat ${summary.short === 0 ? "history-stat--zero" : "history-stat--short"}`}
                          >
                            Short {summary.short}
                          </span>
                          <span
                            className={`history-stat ${summary.over_received === 0 ? "history-stat--zero" : "history-stat--over"}`}
                          >
                            Over-received {summary.over_received}
                          </span>
                          <span
                            className={`history-stat ${summary.needs_review === 0 ? "history-stat--zero" : "history-stat--review"}`}
                          >
                            Needs review {summary.needs_review}
                          </span>
                          <span
                            className={`history-stat ${summary.not_on_grn === 0 ? "history-stat--zero" : "history-stat--absent"}`}
                          >
                            Not on GRN {summary.not_on_grn}
                          </span>
                        </div>
                      )}
                      {!summary && run.error && (
                        <p className="history-row__error">{run.error}</p>
                      )}
                    </div>
                    <span className="history-row__open" aria-hidden="true">
                      View results
                      <ChevronRightIcon size={14} />
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
