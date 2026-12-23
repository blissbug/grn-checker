import type {
  Health,
  ReviewRequest,
  RunDetail,
  RunSummary,
  SamplePair,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function detailToMessage(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          const loc = "loc" in item && Array.isArray(item.loc) ? item.loc.join(".") : "";
          const msg = typeof item.msg === "string" ? item.msg : "Invalid value";
          return loc ? `${loc}: ${msg}` : msg;
        }
        return typeof item === "string" ? item : JSON.stringify(item);
      })
      .join("; ");
  }
  if (detail == null) return "";
  return typeof detail === "string" ? detail : JSON.stringify(detail);
}

async function parseError(response: Response): Promise<ApiError> {
  let message = `${response.status} ${response.statusText}`.trim();
  try {
    const text = await response.text();
    if (text) {
      try {
        const body = JSON.parse(text) as { detail?: unknown };
        const detailMessage = detailToMessage(body.detail);
        if (detailMessage) message = detailMessage;
      } catch {
        message = text.slice(0, 300);
      }
    }
  } catch {
    // Keep the status line fallback.
  }
  return new ApiError(message, response.status);
}

async function request<T>(input: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(input, init);
  } catch {
    throw new ApiError(
      "Could not reach the GRN Checker API. Is the server running?",
      0,
    );
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  return (await response.json()) as T;
}

export function getHealth(): Promise<Health> {
  return request<Health>("/api/health");
}

export function getSamples(): Promise<SamplePair[]> {
  return request<SamplePair[]>("/api/samples");
}

export function listRuns(limit = 50): Promise<RunSummary[]> {
  return request<RunSummary[]>(`/api/runs?limit=${encodeURIComponent(String(limit))}`);
}

export function getRun(runId: string): Promise<RunDetail> {
  return request<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`);
}

export function runSample(sampleId: string): Promise<RunDetail> {
  return request<RunDetail>(`/api/samples/${encodeURIComponent(sampleId)}/run`, {
    method: "POST",
  });
}

export function createRun(invoice: File, grn: File): Promise<RunDetail> {
  const form = new FormData();
  form.append("invoice", invoice, invoice.name);
  form.append("grn", grn, grn.name);
  return request<RunDetail>("/api/runs", { method: "POST", body: form });
}

export function reviewRow(
  runId: string,
  rowId: string,
  payload: ReviewRequest,
): Promise<RunDetail> {
  return request<RunDetail>(
    `/api/runs/${encodeURIComponent(runId)}/rows/${encodeURIComponent(rowId)}/review`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function downloadCsv(runId: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(`/api/runs/${encodeURIComponent(runId)}/export.csv`);
  } catch {
    throw new ApiError(
      "Could not reach the GRN Checker API. Is the server running?",
      0,
    );
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  const filename = match?.[1] ?? `grn-check-${runId}.csv`;
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}
