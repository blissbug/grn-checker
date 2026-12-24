import { useEffect, useRef, useState, type DragEvent } from "react";
import type { SamplePair } from "../types";
import { SparkIcon, CloseIcon, ChevronDownIcon, PixelDocIcon } from "./Icons";

interface Props {
  samples: SamplePair[];
  busy: boolean;
  maxUploadMb: number;
  error: string | null;
  onUpload: (invoice: File, grn: File) => void;
  onRunSample: (sampleId: string) => void;
}

type Slot = "invoice" | "grn";

const SUGGESTED_SAMPLE_ID = "pair_04_pack_conversion";

function fileSizeLabel(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function validatePdf(file: File, maxUploadMb: number): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    return `${file.name} is not a PDF. Please choose a .pdf file.`;
  }
  if (file.size === 0) return `${file.name} is empty.`;
  if (file.size > maxUploadMb * 1024 * 1024) {
    return `${file.name} is ${fileSizeLabel(file.size)}; the limit is ${maxUploadMb} MB.`;
  }
  return null;
}

export function UploadPanel({ samples, busy, maxUploadMb, error, onUpload, onRunSample }: Props) {
  const [invoice, setInvoice] = useState<File | null>(null);
  const [grn, setGrn] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState<Slot | null>(null);
  const [sampleOpen, setSampleOpen] = useState(false);
  const [sampleId, setSampleId] = useState<string>("");
  const invoiceInput = useRef<HTMLInputElement>(null);
  const grnInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (samples.length === 0) return;
    setSampleId((current) => {
      if (current) return current;
      const preferred = samples.find((sample) => sample.id === SUGGESTED_SAMPLE_ID);
      return (preferred ?? samples[0]).id;
    });
  }, [samples]);

  const suggestedSample =
    samples.find((sample) => sample.id === SUGGESTED_SAMPLE_ID) ?? samples[0] ?? null;
  const selectedSample = samples.find((sample) => sample.id === sampleId) ?? null;

  function acceptFile(slot: Slot, file: File | undefined) {
    if (!file) return;
    const problem = validatePdf(file, maxUploadMb);
    if (problem) {
      setFileError(problem);
      return;
    }
    setFileError(null);
    if (slot === "invoice") setInvoice(file);
    else setGrn(file);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>, slot: Slot) {
    event.preventDefault();
    setDragOver(null);
    if (busy) return;
    const file = event.dataTransfer.files?.[0];
    acceptFile(slot, file);
  }

  function submitUpload() {
    if (!invoice || !grn) {
      setFileError("Choose both the invoice PDF and the GRN PDF before reconciling.");
      return;
    }
    const problem = validatePdf(invoice, maxUploadMb) ?? validatePdf(grn, maxUploadMb);
    if (problem) {
      setFileError(problem);
      return;
    }
    setFileError(null);
    onUpload(invoice, grn);
  }

  function dropzone(
    slot: Slot,
    label: string,
    file: File | null,
    setFile: (f: File | null) => void,
    inputRef: typeof invoiceInput,
  ) {
    const isOver = dragOver === slot;
    const inputId = `upload-${slot}`;
    return (
      <div
        className={`dropzone dropzone--${slot} ${isOver ? "dropzone--over" : ""} ${
          file ? "dropzone--filled" : ""
        }`}
        role="button"
        tabIndex={busy ? -1 : 0}
        aria-label={`${label} PDF drop zone`}
        aria-describedby={`${inputId}-hint`}
        onClick={() => {
          if (!busy) inputRef.current?.click();
        }}
        onKeyDown={(event) => {
          if (busy) return;
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(event) => {
          event.preventDefault();
          if (!busy) setDragOver(slot);
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
            setDragOver((current) => (current === slot ? null : current));
          }
        }}
        onDrop={(event) => handleDrop(event, slot)}
      >
        <input
          ref={inputRef}
          id={inputId}
          className="sr-only"
          type="file"
          accept=".pdf,application/pdf"
          tabIndex={-1}
          disabled={busy}
          onChange={(event) => {
            acceptFile(slot, event.target.files?.[0]);
            event.target.value = "";
          }}
        />
        <div className="dropzone__icon" aria-hidden="true">
          <PixelDocIcon size={44} />
        </div>
        <div className="dropzone__body">
          <div className="dropzone__label">{label}</div>
          {file ? (
            <>
              <div className="dropzone__filename">{file.name}</div>
              <div className="dropzone__hint" id={`${inputId}-hint`}>
                {fileSizeLabel(file.size)} · click or drop to replace
              </div>
            </>
          ) : (
            <>
              <div className="dropzone__cta">Drop a PDF here or click to browse</div>
              <div className="dropzone__hint" id={`${inputId}-hint`}>
                Text-based PDF, up to {maxUploadMb} MB
              </div>
            </>
          )}
        </div>
        {file && (
          <button
            type="button"
            className="icon-btn"
            aria-label={`Remove ${label} file`}
            disabled={busy}
            onClick={(event) => {
              event.stopPropagation();
              setFile(null);
              setFileError(null);
            }}
          >
            <CloseIcon size={16} />
          </button>
        )}
      </div>
    );
  }

  const shownError = fileError ?? error;

  return (
    <section className="upload-panel" aria-labelledby="upload-heading">
      <div className="upload-panel__body">
        <div className="upload-panel__head">
          <div>
            <h2 id="upload-heading" className="section-title">
              Reconcile an invoice against its GRN
            </h2>
            <p className="section-subtitle">
              Upload one text-based invoice and one GRN PDF; scanned documents are not supported.
            </p>
          </div>
        </div>

        <form
          className="upload-form"
          onSubmit={(event) => {
            event.preventDefault();
            submitUpload();
          }}
        >
          <div className="upload-grid">
            {dropzone("invoice", "Sales Invoice", invoice, setInvoice, invoiceInput)}
            {dropzone("grn", "Goods Received Note (GRN)", grn, setGrn, grnInput)}
          </div>

          <p className="upload-limits">
            One text-based invoice and one GRN PDF per run · up to {maxUploadMb} MB each · no
            scanned documents or OCR.
          </p>

          {shownError && (
            <div className="inline-error" role="alert">
              {shownError}
            </div>
          )}

          <div className="upload-actions">
            <button type="submit" className="btn btn--primary" disabled={busy || !invoice || !grn}>
              {busy ? "Starting…" : "Run reconciliation"}
            </button>
            <button
              type="button"
              className="sample-toggle"
              aria-expanded={sampleOpen}
              aria-controls="sample-picker"
              onClick={() => setSampleOpen((value) => !value)}
            >
              Try a sample
            </button>
          </div>
        </form>

        {sampleOpen && (
          <div className="sample-picker" id="sample-picker">
            <div className="sample-picker__controls">
              <label className="field-label" htmlFor="sample-select">
                Sample pair
              </label>
              <div className="select-wrap">
                <select
                  id="sample-select"
                  className="select"
                  value={sampleId}
                  disabled={busy || samples.length === 0}
                  onChange={(event) => setSampleId(event.target.value)}
                >
                  {samples.length === 0 && <option value="">No samples available</option>}
                  {samples.map((sample) => (
                    <option key={sample.id} value={sample.id}>
                      {sample.name}
                    </option>
                  ))}
                </select>
                <ChevronDownIcon size={16} className="select-wrap__icon" />
              </div>
              <button
                type="button"
                className="btn btn--secondary btn--sm"
                disabled={busy || !sampleId}
                onClick={() => onRunSample(sampleId)}
              >
                <SparkIcon size={15} />
                {busy ? "Starting…" : "Load sample pair"}
              </button>
            </div>
            {selectedSample?.description && (
              <p className="sample-picker__description">{selectedSample.description}</p>
            )}
            {suggestedSample && (
              <div className="sample-suggested">
                <div className="sample-suggested__copy">
                  <span className="sample-suggested__eyebrow">New here? Suggested first try</span>
                  <span className="sample-suggested__name">{suggestedSample.name}</span>
                </div>
                <button
                  type="button"
                  className="btn btn--sun btn--sm"
                  disabled={busy}
                  onClick={() => onRunSample(suggestedSample.id)}
                >
                  <SparkIcon size={15} />
                  {busy ? "Starting…" : "Try suggested sample"}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
