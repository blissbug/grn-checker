from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from .config import Settings, get_settings
from .export import csv_filename, report_to_csv
from .schemas import (
    ReviewRequest,
    RunDetailOut,
    RunSummaryOut,
    SamplePairOut,
)
from .service import ReviewError, RunNotFound, RunService, list_samples
from .storage import Storage


def _validate_pdf_pair(
    invoice: tuple[str, bytes],
    grn: tuple[str, bytes],
    settings: Settings,
) -> None:
    max_bytes = int(settings.max_upload_mb * 1024 * 1024)
    for label, (filename, data) in (("Invoice", invoice), ("GRN", grn)):
        if not filename or not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"{label}: please choose a PDF file.")
        if not data:
            raise HTTPException(status_code=400, detail=f"{label}: the file is empty.")
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=400,
                detail=f"{label}: file is {len(data) / (1024 * 1024):.1f} MB; the limit is {settings.max_upload_mb:g} MB.",
            )
        if not data.lstrip()[:5].startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail=f"{label}: this is not a valid PDF (missing %PDF header).")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    storage = Storage(settings.data_path)
    service = RunService(settings, storage)
    app = FastAPI(
        title="GRN Checker",
        description="Evidence-backed invoice vs GRN quantity reconciliation.",
        version="0.1.0",
    )
    app.state.settings = settings
    app.state.storage = storage
    app.state.service = service

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ReviewError)
    async def review_error_handler(_request, exc: ReviewError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "ok",
            "provider": settings.model_provider,
            "model": settings.active_model,
            "cloud_fallback_enabled": settings.cloud_fallback_enabled,
            "max_upload_mb": settings.max_upload_mb,
        }

    @app.get("/api/samples", response_model=list[SamplePairOut])
    def samples() -> list[SamplePairOut]:
        return list_samples(settings)

    @app.post("/api/samples/{sample_id}/run", response_model=RunDetailOut, status_code=202)
    def run_sample(sample_id: str) -> RunDetailOut:
        return service.create_sample_run(sample_id)

    @app.post("/api/runs", response_model=RunDetailOut, status_code=202)
    async def create_run(
        invoice: Annotated[UploadFile, File(description="Text-based invoice PDF")],
        grn: Annotated[UploadFile, File(description="Text-based goods received note PDF")],
    ) -> RunDetailOut:
        invoice_bytes = await invoice.read()
        grn_bytes = await grn.read()
        invoice_name = invoice.filename or ""
        grn_name = grn.filename or ""
        _validate_pdf_pair((invoice_name, invoice_bytes), (grn_name, grn_bytes), settings)
        return service.create_run(
            invoice_bytes=invoice_bytes,
            invoice_filename=invoice_name,
            grn_bytes=grn_bytes,
            grn_filename=grn_name,
        )

    @app.get("/api/runs", response_model=list[RunSummaryOut])
    def list_runs(limit: int = 50) -> list[RunSummaryOut]:
        return storage.list_runs(limit=max(1, min(limit, 200)))

    @app.get("/api/runs/{run_id}", response_model=RunDetailOut)
    def get_run(run_id: str) -> RunDetailOut:
        detail = service.get_run(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Run not found.")
        return detail

    @app.post("/api/runs/{run_id}/rows/{row_id}/review", response_model=RunDetailOut)
    def review_row(run_id: str, row_id: str, request: ReviewRequest) -> RunDetailOut:
        return service.apply_review(run_id, row_id, request)

    @app.get("/api/runs/{run_id}/export.csv")
    def export_csv(run_id: str) -> Response:
        detail = service.get_run(run_id)
        if detail is None:
            raise RunNotFound()
        if detail.status != "completed" or detail.report is None:
            raise HTTPException(status_code=409, detail="The run has not completed; CSV export is available once a report exists.")
        try:
            body = report_to_csv(detail)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        headers = {"Content-Disposition": f'attachment; filename="{csv_filename(detail)}"'}
        return Response(content=body.encode("utf-8"), media_type="text/csv; charset=utf-8", headers=headers)

    @app.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found.")
        dist: Path = settings.frontend_dist
        if not dist.exists():
            return JSONResponse(
                status_code=200,
                content={
                    "message": "GRN Checker API is running. The frontend has not been built yet.",
                    "hint": "Run `cd frontend && npm install && npm run build`, or use the Vite dev server on port 5173.",
                    "docs": "/docs",
                },
            )
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist.resolve())
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found.") from None
        if full_path and candidate.is_file():
            media_type = mimetypes.guess_type(str(candidate))[0]
            return FileResponse(candidate, media_type=media_type)
        index = dist / "index.html"
        if index.exists():
            return FileResponse(index, media_type="text/html")
        raise HTTPException(status_code=404, detail="Frontend build not found.")

    return app


app = create_app()
