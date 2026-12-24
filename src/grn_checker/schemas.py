from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

DocRole = Literal["invoice", "grn"]
Status = Literal["Matched", "Short", "Over-received", "Needs review", "Not on GRN"]
ReviewAction = Literal["confirm", "edit", "reject"]
DecisionState = Literal["auto", "pending", "confirmed", "edited", "rejected"]


# ---------------------------------------------------------------------------
# Structured model outputs (the only shapes the LLM is allowed to return)
# ---------------------------------------------------------------------------
class ExtractedLine(BaseModel):
    product_name: str | None = Field(default=None, description="Product description exactly as printed on the line")
    sku: str | None = Field(default=None, description="Supplier SKU/product code printed on this line, never a row number")
    quantity: float | None = Field(
        default=None,
        description="Invoice: invoiced quantity. GRN: received quantity. Null when blank, dash, or unreadable.",
    )
    unit: str | None = Field(default=None, description="Unit of measure printed with the quantity, e.g. pcs, bottles, cartons")
    accepted_quantity: float | None = Field(
        default=None, description="GRN accepted quantity if printed; otherwise null. Always null for invoices."
    )
    rejected_quantity: float | None = Field(
        default=None, description="GRN rejected quantity if printed; otherwise null. Always null for invoices."
    )
    pack_size: float | None = Field(
        default=None,
        description="Only if this line explicitly states a pack conversion, e.g. 1 carton = 6 pcs -> 6. Otherwise null.",
    )
    pack_base_unit: str | None = Field(
        default=None,
        description="Base unit of the explicit pack conversion, e.g. 1 carton = 6 pcs -> pcs. Otherwise null.",
    )
    source_page: int | None = Field(default=None, description="1-based PDF page where this line appears")
    source_quote: str | None = Field(
        default=None,
        description="Exact contiguous text copied from that PDF page containing this line's description and quantities",
    )

    @field_validator("sku", mode="after")
    @classmethod
    def _normalize_blank_sku(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value


class DocumentExtraction(BaseModel):
    document_role: Literal["invoice", "grn", "unknown"]
    document_number: str | None = Field(default=None, description="Invoice number on an invoice, GRN number on a GRN")
    supplier_name: str | None = Field(default=None, description="Seller/supplier name on an invoice, supplier name on a GRN")
    referenced_invoice_number: str | None = Field(
        default=None, description="On a GRN, the invoice reference printed on it; otherwise null"
    )
    po_reference: str | None = Field(default=None, description="PO reference if printed; otherwise null")
    document_date: str | None = Field(default=None, description="Document date as printed; otherwise null")
    items: list[ExtractedLine] = Field(default_factory=list)


class AgentDecision(BaseModel):
    action: Literal["search_catalogue", "get_document_excerpt", "propose_match", "needs_review"]
    query: str | None = Field(default=None, description="For search_catalogue: product name, SKU, or keywords")
    document_role: Literal["invoice", "grn"] | None = Field(default=None, description="For get_document_excerpt")
    page: int | None = Field(default=None, description="For get_document_excerpt: 1-based page number")
    grn_line_id: str | None = Field(default=None, description="For propose_match: one allowed candidate GRN line id")
    pack_fact_id: str | None = Field(
        default=None, description="For propose_match: catalogue pack fact id, only if returned by search_catalogue"
    )
    confidence: float | None = Field(default=None, description="Optional self-reported confidence 0..1; never auto-accepts")
    rationale: str | None = Field(default=None, description="Short reason for the decision")


# ---------------------------------------------------------------------------
# Internal / API models
# ---------------------------------------------------------------------------
class Issue(BaseModel):
    code: str
    message: str
    field: str | None = None


class Evidence(BaseModel):
    id: str
    source_type: Literal["document", "catalogue"]
    role: Literal["invoice", "grn", "catalogue"]
    label: str
    page: int | None = None
    quote: str
    start: int | None = None
    end: int | None = None
    context_before: str | None = None
    context_after: str | None = None
    valid: bool = True
    note: str | None = None
    catalogue_fact_id: str | None = None


class EvidenceOut(BaseModel):
    id: str
    source_type: Literal["document", "catalogue"]
    role: Literal["invoice", "grn", "catalogue"]
    label: str
    page: int | None = None
    quote: str
    context_before: str | None = None
    context_after: str | None = None
    valid: bool = True
    note: str | None = None
    catalogue_fact_id: str | None = None


class QuoteCorrection(BaseModel):
    field: Literal["quantity", "accepted_quantity", "rejected_quantity"]
    model_value: float | None = None
    quote_value: float | None = None


class LineItemOut(BaseModel):
    id: str
    role: DocRole
    index: int
    product_name: str | None
    sku: str | None
    quantity: float | None
    effective_quantity: float | None
    accepted_quantity: float | None = None
    rejected_quantity: float | None = None
    unit: str | None
    accepted_unit: str | None = None
    pack_size: float | None = None
    pack_base_unit: str | None = None
    source_page: int | None = None
    source_quote: str | None = None
    evidence_id: str | None = None
    quantity_source: Literal["model", "source_quote"] | None = None
    quote_corrections: list[QuoteCorrection] = Field(default_factory=list)
    valid: bool
    issues: list[Issue] = Field(default_factory=list)
    excluded_from_grn: bool = False


class ConversionOut(BaseModel):
    kind: Literal["same_unit", "converted", "unresolved"]
    invoice_factor_to_base: float | None = None
    grn_factor_to_base: float | None = None
    base_label: str | None = None
    pack_fact_id: str | None = None
    pack_evidence_ids: list[str] = Field(default_factory=list)
    description: str | None = None
    issues: list[Issue] = Field(default_factory=list)


class ProposalOut(BaseModel):
    id: str
    invoice_line_id: str
    grn_line_id: str | None
    source: Literal["exact_sku", "exact_name", "agent", "reviewer", "none"]
    conversion: ConversionOut | None = None
    rationale: str | None = None
    confidence: float | None = None
    valid: bool = False
    requires_confirmation: bool = False
    issues: list[Issue] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class AgentStepOut(BaseModel):
    turn: int
    action: str
    input: dict = Field(default_factory=dict)
    observation: str | None = None
    provider: str | None = None
    model: str | None = None
    cloud: bool = False


class StatusPhrase(BaseModel):
    label: str
    detail: str | None = None


class ManualQuantity(BaseModel):
    quantity: float = Field(ge=0, allow_inf_nan=False)
    unit: str
    reason: str = Field(min_length=1, max_length=1000)


class ManualPackConversion(BaseModel):
    pack_size: float = Field(gt=0, allow_inf_nan=False)
    pack_base_unit: str
    reason: str = Field(min_length=1, max_length=1000)


class RowOut(BaseModel):
    id: str
    invoice_line_id: str
    grn_line_id: str | None = None
    grn_line: LineItemOut | None = None
    invoice_line: LineItemOut
    status: Status
    status_phrase: StatusPhrase
    difference: float | None = None
    invoiced_base: float | None = None
    received_base: float | None = None
    base_label: str | None = None
    decision_state: DecisionState
    pairing_state: Literal["accepted", "proposed", "none"] = "none"
    source: Literal["exact_sku", "exact_name", "agent", "reviewer", "none"] = "none"
    requires_confirmation: bool = False
    editable: bool = False
    can_confirm: bool = False
    rationale: str | None = None
    confidence: float | None = None
    conversion: ConversionOut | None = None
    pack_fact_id: str | None = None
    issues: list[Issue] = Field(default_factory=list)
    review_reasons: list[Issue] = Field(default_factory=list)
    evidence: list[EvidenceOut] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    candidate_grn_ids: list[str] = Field(default_factory=list)
    investigation_trace: list[AgentStepOut] = Field(default_factory=list)
    is_absence: bool = False
    manual_quantity: ManualQuantity | None = None


class UnmatchedGRNRow(BaseModel):
    grn_line: LineItemOut
    reason: str | None = None


class SummaryOut(BaseModel):
    total: int
    matched: int
    short: int
    over_received: int
    needs_review: int
    not_on_grn: int
    reviewable: int


class DocumentOut(BaseModel):
    id: str
    role: DocRole
    filename: str
    sha256: str
    page_count: int
    pages: list[str]
    provider: str | None = None
    model: str | None = None
    extraction: DocumentExtraction | None = None
    evidence: list[EvidenceOut] = Field(default_factory=list)


class PairCheckOut(BaseModel):
    valid: bool
    supplier_match: bool | None = None
    invoice_reference_match: bool | None = None
    po_reference_match: bool | None = None
    issues: list[Issue] = Field(default_factory=list)


class CatalogueFactOut(BaseModel):
    id: str
    product_id: str
    product_name: str
    sku: str | None = None
    pack_unit: str
    base_unit: str
    pack_size: float
    note: str | None = None
    synthetic: bool = True
    catalogue_version: str = ""
    evidence_id: str


class ReportOut(BaseModel):
    pair_check: PairCheckOut
    rows: list[RowOut]
    unmatched_grn: list[UnmatchedGRNRow]
    summary: SummaryOut
    catalogue_version: str | None = None
    catalogue_pack_facts: list[CatalogueFactOut] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    cloud_used: bool = False
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    # Master list of every GRN line so unmatched rows remain inspectable after edits.
    grn_lines: list[LineItemOut] = Field(default_factory=list)


class RunEventOut(BaseModel):
    seq: int
    stage: str
    kind: str
    message: str
    data: dict = Field(default_factory=dict)
    created_at: str


class ReviewEventOut(BaseModel):
    id: int
    row_id: str
    action: ReviewAction
    payload: dict = Field(default_factory=dict)
    created_at: str


class RunDetailOut(BaseModel):
    id: str
    created_at: str
    updated_at: str
    status: Literal["queued", "processing", "completed", "failed"]
    stage: str | None = None
    error: str | None = None
    sample_id: str | None = None
    provider: str | None = None
    model: str | None = None
    invoice_filename: str | None = None
    grn_filename: str | None = None
    documents: list[DocumentOut] = Field(default_factory=list)
    report: ReportOut | None = None
    events: list[RunEventOut] = Field(default_factory=list)
    review_events: list[ReviewEventOut] = Field(default_factory=list)


class RunSummaryOut(BaseModel):
    id: str
    created_at: str
    status: Literal["queued", "processing", "completed", "failed"]
    stage: str | None = None
    error: str | None = None
    sample_id: str | None = None
    invoice_filename: str | None = None
    grn_filename: str | None = None
    provider: str | None = None
    model: str | None = None
    summary: SummaryOut | None = None


class SamplePairOut(BaseModel):
    id: str
    name: str
    description: str
    cases: list[str]
    invoice_filename: str
    grn_filename: str
    expected_note: str | None = None


class ReviewRequest(BaseModel):
    action: ReviewAction
    grn_line_id: str | None = None
    pack_fact_id: str | None = None
    manual_quantity: ManualQuantity | None = None
    manual_pack_conversion: ManualPackConversion | None = None
