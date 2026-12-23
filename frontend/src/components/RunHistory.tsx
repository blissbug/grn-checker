import { formatTimestamp } from "../format";
import type { RunSummary } from "../types";
import { AlertIcon, CheckIcon, ChevronRightIcon, HistoryIcon, SparkIcon } from "./Icons";

function RunStatusIcon({ status }: { status: RunSummary["status"] }) {
  if (status === "completed") return <CheckIcon size={13} />;
  if (status === "failed") return <AlertIcon size={13} />;
  return <SparkIcon size={13} />;
}

function runTitle(run: RunSummary): string {
  if (run.sample_id) return run.sample_id.replaceAll("_", " ");
  if (run.invoice_filename) return run.invoice_filename;
  return run.id;
}

function runSubtitle(run: RunSummary): string {
  if (run.sample_id) return run.id;
  const parts = [run.invoice_filename, run.grn_filename].filter(Boolean);
  return parts.length > 0 ? parts.join(" ↔ ") : run.id;
}

export function RunHistory({
  runs,
  activeRunId,
  loading,
  onSelect,
}: {
  runs: RunSummary[];
  activeRunId: string | null;
  loading: boolean;
  onSelect: (runId: string) => void;
}) {
  return (
    <section className="history card" aria-labelledby="history-heading">
      <div className="history__head">
        <h2 id="history-heading" className="history__title">
          <HistoryIcon size={16} />
          Run history
        </h2>
        <span className="count-pill">{runs.length}</span>
      </div>
      <div className="history__body">
        {loading && runs.length === 0 && (
          <div className="history__empty">Loading previous runs…</div>
        )}
        {!loading && runs.length === 0 && (
          <div className="history__empty">
            <p>No runs yet.</p>
            <p className="muted">Load a sample pair or upload two PDFs to start.</p>
          </div>
        )}
        {runs.map((run) => {
          const active = run.id === activeRunId;
          return (
            <button
              key={run.id}
              type="button"
              className={`history-item ${active ? "history-item--active" : ""}`}
              aria-current={active ? "true" : undefined}
              onClick={() => onSelect(run.id)}
            >
              <div className="history-item__top">
                <span className="history-item__name">{runTitle(run)}</span>
                <span className={`run-badge run-badge--${run.status}`}>
                  <RunStatusIcon status={run.status} />
                  {run.status}
                </span>
              </div>
              <div className="history-item__meta">{runSubtitle(run)}</div>
              {run.summary && (
                <div className="history-item__stats">
                  <span className="mini-stat mini-stat--short">{run.summary.short} short</span>
                  <span className="mini-stat mini-stat--review">{run.summary.needs_review} review</span>
                  <span className="mini-stat mini-stat--matched">{run.summary.matched} matched</span>
                </div>
              )}
              <div className="history-item__foot">
                <span>{formatTimestamp(run.created_at)}</span>
                <span className="history-item__open">
                  {active ? "Open" : "View"} <ChevronRightIcon size={13} />
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
