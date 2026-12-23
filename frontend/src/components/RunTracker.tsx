import { useEffect, useMemo, useRef } from "react";
import type { RunDetail, RunEvent } from "../types";
import { AlertIcon, CheckIcon, ChevronDownIcon, SparkIcon } from "./Icons";

const STAGES = ["Ingest", "Extract", "Validate", "Match", "Investigate", "Calculate", "Done"] as const;
type StageName = (typeof STAGES)[number];

const STAGE_LABELS: Record<StageName, string> = {
  Ingest: "Ingest",
  Extract: "Extract",
  Validate: "Validate",
  Match: "Match",
  Investigate: "Investigate",
  Calculate: "Calculate",
  Done: "Report",
};

type StageState = "pending" | "active" | "done" | "error";

function deriveStageStates(detail: RunDetail): Record<StageName, StageState> {
  const started = new Set<string>();
  let failedStage: string | null = null;
  for (const event of detail.events) {
    if (event.kind === "stage_started" || event.kind === "stage_failed" || event.kind === "report_ready") {
      started.add(event.stage);
    }
    if (event.kind === "stage_failed") failedStage = event.stage;
    if (event.kind === "run_failed") {
      const dataStage = typeof event.data.stage === "string" ? event.data.stage : null;
      failedStage = dataStage || event.stage;
    }
  }
  if (detail.status === "failed") failedStage = failedStage || detail.stage || "Ingest";
  if (detail.status === "completed") started.add("Done");

  let currentIndex = 0;
  if (detail.status === "completed") {
    currentIndex = STAGES.length - 1;
  } else {
    if (detail.stage) {
      const idx = STAGES.indexOf(detail.stage as StageName);
      if (idx >= 0) currentIndex = Math.max(currentIndex, idx);
    }
    STAGES.forEach((stage, index) => {
      if (started.has(stage)) currentIndex = Math.max(currentIndex, index);
    });
  }
  const failedIndex = failedStage ? STAGES.indexOf(failedStage as StageName) : -1;

  const states = {} as Record<StageName, StageState>;
  STAGES.forEach((stage, index) => {
    if (failedIndex >= 0 && index === failedIndex) {
      states[stage] = "error";
    } else if (detail.status === "completed") {
      states[stage] = "done";
    } else if (failedIndex >= 0 && index > failedIndex) {
      states[stage] = "pending";
    } else if (index < currentIndex) {
      states[stage] = "done";
    } else if (index === currentIndex) {
      states[stage] = "active";
    } else {
      states[stage] = "pending";
    }
  });
  return states;
}

function eventChips(event: RunEvent): string[] {
  const chips: string[] = [];
  const data = event.data;
  if (data.cloud === true) chips.push("Cloud API");
  if (event.kind === "model_call") {
    const provider = typeof data.provider === "string" ? data.provider : null;
    const model = typeof data.model === "string" ? data.model : null;
    if (provider && model) chips.push(`${provider} · ${model}`);
    if (typeof data.purpose === "string") chips.push(String(data.purpose));
    if (typeof data.prompt_version === "string") chips.push(`prompt ${data.prompt_version}`);
    if (typeof data.attempt === "number" && data.attempt > 1) chips.push(`attempt ${data.attempt}`);
  }
  if (event.kind === "model_result") {
    if (typeof data.latency_ms === "number") chips.push(`${data.latency_ms} ms`);
    if (typeof data.prompt_tokens === "number" && typeof data.completion_tokens === "number") {
      chips.push(`${data.prompt_tokens}+${data.completion_tokens} tokens`);
    }
  }
  if (event.kind === "tool_call" && typeof data.action === "string") chips.push(data.action);
  if (event.kind === "agent_decision" && typeof data.decision === "string") chips.push(data.decision);
  return chips;
}

function isNotable(event: RunEvent): boolean {
  return [
    "stage_started",
    "stage_failed",
    "document_ingested",
    "document_extracted",
    "model_call",
    "model_result",
    "model_error",
    "validation_summary",
    "quote_recovered",
    "deterministic_matches",
    "tool_call",
    "agent_decision",
    "investigation_started",
    "investigation_finished",
    "absence_checked",
    "report_ready",
    "run_completed",
    "run_failed",
  ].includes(event.kind);
}

function EventDetails({ event }: { event: RunEvent }) {
  const data = event.data;
  if (!data || Object.keys(data).length === 0) return null;
  const payload = { ...data } as Record<string, unknown>;
  const observation = typeof payload.observation === "string" ? payload.observation : null;
  delete payload.observation;
  const rawText = typeof payload.raw_text === "string" ? payload.raw_text : null;
  delete payload.raw_text;
  const promptSystem = typeof payload.prompt_system === "string" ? payload.prompt_system : null;
  delete payload.prompt_system;
  const promptUser = typeof payload.prompt_user === "string" ? payload.prompt_user : null;
  delete payload.prompt_user;

  return (
    <details className="event-details" onClick={(e) => e.stopPropagation()}>
      <summary>
        <ChevronDownIcon size={13} />
        Details
      </summary>
      <div className="event-details__body">
        {observation && (
          <div className="event-details__block">
            <div className="event-details__label">Observation</div>
            <pre className="code-block">{observation}</pre>
          </div>
        )}
        {Object.keys(payload).length > 0 && (
          <div className="event-details__block">
            <div className="event-details__label">Data</div>
            <pre className="code-block">{JSON.stringify(payload, null, 2)}</pre>
          </div>
        )}
        {rawText && (
          <div className="event-details__block">
            <div className="event-details__label">Raw model output</div>
            <pre className="code-block">{rawText}</pre>
          </div>
        )}
        {promptSystem && (
          <div className="event-details__block">
            <div className="event-details__label">System prompt</div>
            <pre className="code-block">{promptSystem}</pre>
          </div>
        )}
        {promptUser && (
          <div className="event-details__block">
            <div className="event-details__label">User prompt</div>
            <pre className="code-block">{promptUser}</pre>
          </div>
        )}
      </div>
    </details>
  );
}

export function RunTracker({ detail }: { detail: RunDetail }) {
  const states = useMemo(() => deriveStageStates(detail), [detail]);
  const events = useMemo(
    () => detail.events.filter(isNotable).sort((a, b) => a.seq - b.seq),
    [detail.events],
  );
  const feedRef = useRef<HTMLDivElement>(null);
  const isTerminal = detail.status === "completed" || detail.status === "failed";

  useEffect(() => {
    if (!isTerminal && feedRef.current) {
      feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }
  }, [events.length, isTerminal]);

  const latestMessage =
    events.length > 0 ? events[events.length - 1].message : "Starting the reconciliation pipeline…";

  return (
    <section className="tracker card" aria-labelledby="tracker-heading">
      <div className="card__body">
        <div className="tracker__head">
          <div>
            <h2 id="tracker-heading" className="section-title">
              {detail.status === "failed" ? "Run failed" : detail.status === "completed" ? "Pipeline complete" : "Reconciling documents"}
            </h2>
            <p className="section-subtitle">
              {detail.status === "completed"
                ? "Every number below was computed by plain Python from cited evidence."
                : detail.status === "failed"
                  ? "The run stopped before a report could be produced."
                  : "Ingest → Extract → Validate → Match → Investigate → Calculate → Report"}
            </p>
          </div>
          <span className={`run-state run-state--${detail.status}`}>
            {detail.status === "failed" ? (
              <AlertIcon size={14} />
            ) : detail.status === "completed" ? (
              <CheckIcon size={14} />
            ) : (
              <SparkIcon size={14} />
            )}
            {detail.status === "completed" ? "Completed" : detail.status === "failed" ? "Failed" : "Processing"}
          </span>
        </div>

        <ol className="stepper" aria-label="Pipeline stages">
          {STAGES.map((stage, index) => {
            const state = states[stage];
            return (
              <li
                key={stage}
                className={`stepper__item stepper__item--${state}`}
                aria-current={state === "active" ? "step" : undefined}
              >
                <span className="stepper__marker" aria-hidden="true">
                  {state === "done" ? (
                    <CheckIcon size={14} />
                  ) : state === "error" ? (
                    <AlertIcon size={13} />
                  ) : (
                    <span className="stepper__number">{index + 1}</span>
                  )}
                </span>
                <span className="stepper__label">
                  {STAGE_LABELS[stage]}
                  <span className="sr-only">: {state}</span>
                </span>
              </li>
            );
          })}
        </ol>

        {detail.status === "failed" && (
          <div className="run-error" role="alert">
            <AlertIcon size={18} />
            <div>
              <strong>Run failed{detail.stage ? ` at ${detail.stage}` : ""}</strong>
              <p>{detail.error ?? "An unexpected error stopped the pipeline."}</p>
            </div>
          </div>
        )}

        <div className="tracker__live" aria-live="polite">
          {detail.status === "processing" && <span className="spinner" aria-hidden="true" />}
          <span>{latestMessage}</span>
        </div>

        {events.length > 0 && (
          <details className="event-log" open={!isTerminal}>
            <summary>
              <span className="event-log__title">
                {isTerminal ? "Pipeline trace" : "Live pipeline trace"}
                <span className="count-pill">{events.length}</span>
              </span>
              <ChevronDownIcon size={16} />
            </summary>
            <div className="event-feed" ref={feedRef}>
              {events.map((event) => {
                const chips = eventChips(event);
                const highlight = ["tool_call", "agent_decision", "model_error", "run_failed", "stage_failed"].includes(
                  event.kind,
                );
                return (
                  <div
                    key={event.seq}
                    className={`event-row ${highlight ? "event-row--highlight" : ""} event-row--${event.kind}`}
                  >
                    <div className="event-row__meta">
                      <span className="stage-pill">{event.stage}</span>
                      <span className="event-row__kind">{event.kind.replaceAll("_", " ")}</span>
                    </div>
                    <div className="event-row__main">
                      <div className="event-row__message">
                        <span>{event.message}</span>
                      </div>
                      {chips.length > 0 && (
                        <div className="chip-row">
                          {chips.map((chip) => (
                            <span
                              key={chip}
                              className={`meta-chip ${chip === "Cloud API" ? "meta-chip--cloud" : ""}`}
                            >
                              {chip}
                            </span>
                          ))}
                        </div>
                      )}
                      <EventDetails event={event} />
                    </div>
                  </div>
                );
              })}
            </div>
          </details>
        )}
      </div>
    </section>
  );
}
