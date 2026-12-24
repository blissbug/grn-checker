export type DocRole = "invoice" | "grn";
export type Status = "Matched" | "Short" | "Over-received" | "Needs review" | "Not on GRN";
export type ReviewAction = "confirm" | "edit" | "reject";
export type DecisionState = "auto" | "pending" | "confirmed" | "edited" | "rejected";
export type RunStatus = "queued" | "processing" | "completed" | "failed";

export interface Issue {
  code: string;
  message: string;
  field?: string | null;
}

export interface Evidence {
  id: string;
  source_type: "document" | "catalogue";
  role: "invoice" | "grn" | "catalogue";
  label: string;
  page: number | null;
  quote: string;
  context_before?: string | null;
  context_after?: string | null;
  valid: boolean;
  note?: string | null;
  catalogue_fact_id?: string | null;
}

export interface QuoteCorrection {
  field: "quantity" | "accepted_quantity" | "rejected_quantity";
  model_value: number | null;
  quote_value: number | null;
}

export interface LineItem {
  id: string;
  role: DocRole;
  index: number;
  product_name: string | null;
  sku: string | null;
  quantity: number | null;
  effective_quantity: number | null;
  accepted_quantity?: number | null;
  rejected_quantity?: number | null;
  unit: string | null;
  accepted_unit?: string | null;
  pack_size?: number | null;
  pack_base_unit?: string | null;
  source_page?: number | null;
  source_quote?: string | null;
  evidence_id?: string | null;
  quantity_source?: "model" | "source_quote" | null;
  quote_corrections?: QuoteCorrection[];
  valid: boolean;
  issues: Issue[];
  excluded_from_grn?: boolean;
}

export interface Conversion {
  kind: "same_unit" | "converted" | "unresolved";
  invoice_factor_to_base: number | null;
  grn_factor_to_base: number | null;
  base_label: string | null;
  pack_fact_id: string | null;
  pack_evidence_ids: string[];
  description: string | null;
  issues: Issue[];
}

export interface AgentStep {
  turn: number;
  action: string;
  input: Record<string, unknown>;
  observation: string | null;
  provider: string | null;
  model: string | null;
  cloud: boolean;
}

export interface StatusPhrase {
  label: string;
  detail?: string | null;
}

export interface ManualQuantity {
  quantity: number;
  unit: string;
  reason: string;
}

export interface ManualPackConversion {
  pack_size: number;
  pack_base_unit: string;
  reason: string;
}

export interface RowOut {
  id: string;
  invoice_line_id: string;
  grn_line_id: string | null;
  grn_line: LineItem | null;
  invoice_line: LineItem;
  status: Status;
  status_phrase: StatusPhrase;
  difference: number | null;
  invoiced_base: number | null;
  received_base: number | null;
  base_label: string | null;
  decision_state: DecisionState;
  pairing_state: "accepted" | "proposed" | "none";
  source: "exact_sku" | "exact_name" | "agent" | "reviewer" | "none";
  requires_confirmation: boolean;
  editable: boolean;
  can_confirm: boolean;
  rationale: string | null;
  confidence: number | null;
  conversion: Conversion | null;
  pack_fact_id: string | null;
  issues: Issue[];
  review_reasons: Issue[];
  evidence: Evidence[];
  evidence_ids: string[];
  candidate_grn_ids: string[];
  investigation_trace: AgentStep[];
  is_absence: boolean;
  manual_quantity?: ManualQuantity | null;
}

export interface UnmatchedGRNRow {
  grn_line: LineItem;
  reason: string | null;
}

export interface Summary {
  total: number;
  matched: number;
  short: number;
  over_received: number;
  needs_review: number;
  not_on_grn: number;
  reviewable: number;
}

export interface PairCheck {
  valid: boolean;
  supplier_match: boolean | null;
  invoice_reference_match: boolean | null;
  po_reference_match: boolean | null;
  issues: Issue[];
}

export interface CatalogueFact {
  id: string;
  product_id: string;
  product_name: string;
  sku: string | null;
  pack_unit: string;
  base_unit: string;
  pack_size: number;
  note: string | null;
  synthetic: boolean;
  catalogue_version: string;
  evidence_id: string;
}

export interface Report {
  pair_check: PairCheck;
  rows: RowOut[];
  unmatched_grn: UnmatchedGRNRow[];
  summary: Summary;
  catalogue_version: string | null;
  catalogue_pack_facts: CatalogueFact[];
  provider: string | null;
  model: string | null;
  cloud_used: boolean;
  prompt_versions: Record<string, string>;
  grn_lines: LineItem[];
}

export interface DocumentOut {
  id: string;
  role: DocRole;
  filename: string;
  sha256: string;
  page_count: number;
  pages: string[];
  provider: string | null;
  model: string | null;
}

export interface RunEvent {
  seq: number;
  stage: string;
  kind: string;
  message: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface ReviewEvent {
  id: number;
  row_id: string;
  action: ReviewAction;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface RunDetail {
  id: string;
  created_at: string;
  updated_at: string;
  status: RunStatus;
  stage: string | null;
  error: string | null;
  sample_id: string | null;
  provider: string | null;
  model: string | null;
  invoice_filename: string | null;
  grn_filename: string | null;
  documents: DocumentOut[];
  report: Report | null;
  events: RunEvent[];
  review_events: ReviewEvent[];
}

export interface RunSummary {
  id: string;
  created_at: string;
  status: RunStatus;
  stage: string | null;
  error: string | null;
  sample_id: string | null;
  invoice_filename: string | null;
  grn_filename: string | null;
  provider: string | null;
  model: string | null;
  summary: Summary | null;
}

export interface SamplePair {
  id: string;
  name: string;
  description: string;
  cases: string[];
  invoice_filename: string;
  grn_filename: string;
  expected_note: string | null;
}

export interface Health {
  status: string;
  provider: string;
  model: string;
  cloud_fallback_enabled: boolean;
  max_upload_mb: number;
}

export interface ReviewRequest {
  action: ReviewAction;
  grn_line_id?: string | null;
  pack_fact_id?: string | null;
  manual_quantity?: ManualQuantity | null;
  manual_pack_conversion?: ManualPackConversion | null;
}
