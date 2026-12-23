from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

import pdfplumber


class PdfIngestError(Exception):
    """User-readable PDF ingestion failure."""


@dataclass
class PdfText:
    pages: list[str]
    page_count: int
    sha256: str


def extract_pdf(source: Path | bytes, *, max_pages: int = 12) -> PdfText:
    try:
        data = source.read_bytes() if isinstance(source, Path) else source
    except OSError as exc:
        raise PdfIngestError(f"Could not read the PDF file: {exc}") from exc
    if not data.lstrip()[:5].startswith(b"%PDF-"):
        raise PdfIngestError("The file is not a valid PDF (missing %PDF header).")
    digest = hashlib.sha256(data).hexdigest()
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) == 0:
                raise PdfIngestError("The PDF has no pages.")
            if len(pdf.pages) > max_pages:
                raise PdfIngestError(f"The PDF has {len(pdf.pages)} pages; the MVP supports at most {max_pages}.")
            pages: list[str] = []
            for index, page in enumerate(pdf.pages, start=1):
                try:
                    raw = page.extract_text() or ""
                except Exception as exc:  # pragma: no cover - defensive around pdfminer quirks
                    raise PdfIngestError(f"Could not read text from page {index}: {exc}") from exc
                text = raw.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
                if len(re.sub(r"\s", "", text)) < 10:
                    raise PdfIngestError(
                        f"Page {index} has no usable text. Scanned or image-only PDFs need OCR and are not supported yet."
                    )
                pages.append(text)
    except PdfIngestError:
        raise
    except Exception as exc:
        raise PdfIngestError(f"Could not open the PDF: {exc}") from exc
    return PdfText(pages=pages, page_count=len(pages), sha256=digest)
