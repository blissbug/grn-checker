from __future__ import annotations

import csv
import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from grn_checker.api import create_app
from grn_checker.config import Settings
from tests.helpers import expected_for


def _settings(tmp_path: Path, fixtures_dir: Path, **overrides) -> Settings:
    base = Settings(
        model_provider="replay",
        data_dir=tmp_path / "data",
        fixtures_dir=fixtures_dir,
        frontend_dist=tmp_path / "missing-dist",
        cloud_fallback_enabled=False,
    )
    return base.model_copy(update=overrides)


@pytest.fixture()
def client(tmp_path: Path, fixtures_dir: Path):
    app = create_app(_settings(tmp_path, fixtures_dir))
    with TestClient(app) as test_client:
        yield test_client


def _wait_run(client: TestClient, run_id: str, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        last = response.json()
        if last["status"] in ("completed", "failed"):
            return last
        time.sleep(0.03)
    raise AssertionError(f"Run {run_id} did not finish; last={last and last['status']}")


def _pdf(name: str, fixtures_dir: Path) -> tuple[str, bytes, str]:
    if "invoice" in name:
        data = (fixtures_dir / "invoices" / "invoice_51109303.pdf").read_bytes()
    else:
        data = (fixtures_dir / "grns" / "pair_01_exact_grn.pdf").read_bytes()
    return (name, data, "application/pdf")


# ------------------------------------------------------------------ basics
def test_health_reports_provider_policy(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "provider": "replay",
        "model": "fixture-replay",
        "cloud_fallback_enabled": False,
        "max_upload_mb": 15.0,
    }


def test_health_reflects_ollama_defaults(tmp_path: Path, fixtures_dir: Path) -> None:
    app = create_app(
        _settings(
            tmp_path,
            fixtures_dir,
            model_provider="ollama",
            ollama_model="qwen2.5:3b",
            cloud_fallback_enabled=True,
        )
    )
    with TestClient(app) as client:
        data = client.get("/api/health").json()
    assert data["provider"] == "ollama"
    assert data["model"] == "qwen2.5:3b"
    assert data["cloud_fallback_enabled"] is True


def test_cors_allows_configured_dev_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"

    disallowed = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in disallowed.headers


def test_list_samples_endpoint(client: TestClient) -> None:
    response = client.get("/api/samples")
    assert response.status_code == 200
    samples = response.json()
    assert len(samples) == 24
    first = next(item for item in samples if item["id"] == "pair_01_exact")
    assert first["name"] == "Exact multi-item receipt"
    assert first["invoice_filename"] == "invoice_51109303.pdf"
    assert first["grn_filename"] == "pair_01_exact_grn.pdf"
    assert first["cases"] == ["exact match", "multi-item", "accepted quantities visible"]
    assert first["expected_note"]


# ------------------------------------------------------------------ sample runs
def test_run_sample_endpoint_accepts_then_completes_and_lists(client: TestClient) -> None:
    response = client.post("/api/samples/pair_04_pack_conversion/run")
    assert response.status_code == 202
    created = response.json()
    assert created["status"] in ("queued", "processing", "completed")
    assert created["sample_id"] == "pair_04_pack_conversion"
    run_id = created["id"]

    detail = _wait_run(client, run_id)
    assert detail["status"] == "completed"
    assert detail["stage"] == "Done"
    assert detail["report"] is not None
    assert detail["report"]["summary"] == {
        "total": 6,
        "matched": 2,
        "short": 1,
        "over_received": 1,
        "needs_review": 2,
        "not_on_grn": 0,
        "reviewable": 2,
    }
    assert len(detail["report"]["rows"]) == 6
    assert [doc["role"] for doc in detail["documents"]] == ["invoice", "grn"]
    assert any(event["kind"] == "model_call" for event in detail["events"])

    listed = client.get("/api/runs")
    assert listed.status_code == 200
    summaries = listed.json()
    assert summaries[0]["id"] == run_id
    assert summaries[0]["status"] == "completed"
    assert summaries[0]["summary"]["total"] == 6
    assert summaries[0]["provider"] == "replay"
    assert summaries[0]["model"] == "deterministic-fixture-replay"

    assert client.get("/api/runs", params={"limit": 1}).json()[0]["id"] == run_id


def test_run_unknown_sample_returns_404(client: TestClient) -> None:
    response = client.post("/api/samples/nope/run")
    assert response.status_code == 404
    assert "does not exist" in response.json()["detail"]


def test_get_unknown_run_returns_404(client: TestClient) -> None:
    response = client.get("/api/runs/run-nope")
    assert response.status_code == 404
    assert response.json() == {"detail": "Run not found."}


# ------------------------------------------------------------------ uploads
def test_upload_valid_pdfs_accepted_then_fails_cleanly_with_replay(client: TestClient, fixtures_dir: Path) -> None:
    response = client.post(
        "/api/runs",
        files={"invoice": _pdf("invoice.PDF", fixtures_dir), "grn": _pdf("grn.pdf", fixtures_dir)},
    )
    assert response.status_code == 202
    body = response.json()
    assert body["status"] in ("queued", "processing")
    assert body["invoice_filename"] == "invoice.PDF"
    assert body["grn_filename"] == "grn.pdf"
    assert body["sample_id"] is None

    detail = _wait_run(client, body["id"])
    assert detail["status"] == "failed"
    # Replay only serves fixture sample runs; uploads are refused by the provider, not the API.
    assert "fixture pairs" in detail["error"]
    assert detail["report"] is None
    assert detail["events"][-1]["kind"] == "run_failed"


@pytest.mark.parametrize(
    ("files", "needle"),
    [
        ({"invoice": ("invoice.txt", b"%PDF-1.4 x", "text/plain"), "grn": ("grn.pdf", b"%PDF-1.4 y", "application/pdf")}, "Invoice: please choose a PDF file."),
        ({"grn": ("grn.pdf", b"%PDF-1.4 y", "application/pdf")}, "Field required"),
        ({"invoice": ("invoice.pdf", b"", "application/pdf"), "grn": ("grn.pdf", b"%PDF-1.4 y", "application/pdf")}, "Invoice: the file is empty."),
        ({"invoice": ("invoice.pdf", b"%PDF-1.4 x", "application/pdf"), "grn": ("grn.docx", b"%PDF-1.4 y", "application/octet-stream")}, "GRN: please choose a PDF file."),
        ({"invoice": ("invoice.pdf", b"%PDF-1.4 x", "application/pdf"), "grn": ("grn.pdf", b"hello", "application/pdf")}, "GRN: this is not a valid PDF (missing %PDF header)."),
    ],
)
def test_upload_validation_errors(client: TestClient, files: dict, needle: str) -> None:
    response = client.post("/api/runs", files=files)
    assert response.status_code in (400, 422)
    assert needle in response.text


def test_upload_size_limit(tmp_path: Path, fixtures_dir: Path) -> None:
    app = create_app(_settings(tmp_path, fixtures_dir, max_upload_mb=0.001))
    with TestClient(app) as client:
        invoice_bytes = (fixtures_dir / "invoices" / "invoice_51109303.pdf").read_bytes()
        assert len(invoice_bytes) > 1048  # tiny limit in MB is smaller than the fixture
        response = client.post(
            "/api/runs",
            files={
                "invoice": ("invoice.pdf", invoice_bytes, "application/pdf"),
                "grn": _pdf("grn.pdf", fixtures_dir),
            },
        )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail.startswith("Invoice: file is ")
    assert "the limit is 0.001 MB." in detail


def test_upload_validation_rejects_before_creating_a_run(client: TestClient) -> None:
    bad = client.post(
        "/api/runs",
        files={"invoice": ("invoice.txt", b"%PDF-1.4 x", "text/plain"), "grn": ("grn.pdf", b"%PDF-1.4 y", "application/pdf")},
    )
    assert bad.status_code == 400
    assert client.get("/api/runs").json() == []


# ------------------------------------------------------------------ review
def test_review_endpoint_confirm_edit_reject_and_conflicts(client: TestClient) -> None:
    created = client.post("/api/samples/pair_04_pack_conversion/run").json()
    _wait_run(client, created["id"])
    run_id = created["id"]

    # Confirm the pending Sony agent proposal.
    response = client.post(f"/api/runs/{run_id}/rows/row-inv-2/review", json={"action": "confirm"})
    assert response.status_code == 200
    body = response.json()
    row = next(item for item in body["report"]["rows"] if item["id"] == "row-inv-2")
    assert row["status"] == "Matched" and row["difference"] == 0
    assert row["decision_state"] == "confirmed"
    assert row["pairing_state"] == "accepted"
    assert row["can_confirm"] is False
    assert body["review_events"][-1]["action"] == "confirm"
    assert body["review_events"][-1]["payload"]["after"]["status"] == "Matched"

    # Re-confirming is a 409 conflict with a clear message.
    conflict = client.post(f"/api/runs/{run_id}/rows/row-inv-2/review", json={"action": "confirm"})
    assert conflict.status_code == 409
    assert "no pending, valid proposal" in conflict.json()["detail"]

    # Edit the WD row with an invalid pack fact for its product -> deterministic Needs review.
    edited = client.post(
        f"/api/runs/{run_id}/rows/row-inv-4/review",
        json={"action": "edit", "grn_line_id": "grn-4", "pack_fact_id": "pack-sony-zve10-carton"},
    )
    assert edited.status_code == 200
    wd = next(item for item in edited.json()["report"]["rows"] if item["id"] == "row-inv-4")
    assert wd["status"] == "Needs review" and wd["difference"] is None
    assert wd["decision_state"] == "edited"
    assert [item["code"] for item in wd["issues"]] == ["pack_fact_product_mismatch"]

    # Reject the already edited row.
    rejected = client.post(f"/api/runs/{run_id}/rows/row-inv-4/review", json={"action": "reject"})
    assert rejected.status_code == 200
    wd_rejected = next(item for item in rejected.json()["report"]["rows"] if item["id"] == "row-inv-4")
    assert wd_rejected["status"] == "Needs review" and wd_rejected["difference"] is None
    assert wd_rejected["decision_state"] == "rejected"
    assert wd_rejected["pairing_state"] == "none"
    assert [event["action"] for event in rejected.json()["review_events"]] == ["confirm", "edit", "reject"]

    # Reload through the API to confirm persistence.
    fetched = client.get(f"/api/runs/{run_id}").json()
    assert [event["action"] for event in fetched["review_events"]] == ["confirm", "edit", "reject"]
    assert next(item for item in fetched["report"]["rows"] if item["id"] == "row-inv-2")["status"] == "Matched"


def test_review_endpoint_error_mapping(client: TestClient) -> None:
    created = client.post("/api/samples/pair_05_exceptions/run").json()
    _wait_run(client, created["id"])
    run_id = created["id"]

    unknown_run = client.post("/api/runs/run-nope/rows/row-inv-1/review", json={"action": "confirm"})
    assert unknown_run.status_code == 404 and unknown_run.json() == {"detail": "Run not found."}

    unknown_row = client.post(f"/api/runs/{run_id}/rows/row-missing/review", json={"action": "reject"})
    assert unknown_row.status_code == 404 and "Row not found" in unknown_row.json()["detail"]

    invalid_body = client.post(f"/api/runs/{run_id}/rows/row-inv-3/review", json={"action": "dance"})
    assert invalid_body.status_code == 422

    missing_target = client.post(f"/api/runs/{run_id}/rows/row-inv-3/review", json={"action": "edit"})
    assert missing_target.status_code == 422
    assert "Edit requires a GRN line" in missing_target.json()["detail"]

    blocked = client.post(
        f"/api/runs/{run_id}/rows/row-inv-3/review", json={"action": "edit", "grn_line_id": "grn-5"}
    )
    assert blocked.status_code == 409
    assert "already paired" in blocked.json()["detail"]

    unknown_fact = client.post(
        f"/api/runs/{run_id}/rows/row-inv-3/review",
        json={"action": "edit", "grn_line_id": "grn-3", "pack_fact_id": "pack-nope"},
    )
    assert unknown_fact.status_code == 422
    assert "not in catalogue" in unknown_fact.json()["detail"]

    # The Tab row can be paired with free GRN line 3 and recomputed to Matched.
    fixed = client.post(
        f"/api/runs/{run_id}/rows/row-inv-3/review", json={"action": "edit", "grn_line_id": "grn-3"}
    )
    assert fixed.status_code == 200
    tab = next(item for item in fixed.json()["report"]["rows"] if item["id"] == "row-inv-3")
    assert tab["status"] == "Matched" and tab["difference"] == 0
    assert tab["pairing_state"] == "accepted"


def test_review_endpoint_disabled_for_failed_pair_check(client: TestClient) -> None:
    created = client.post("/api/samples/pair_08_mismatched_reference/run").json()
    detail = _wait_run(client, created["id"])
    assert detail["status"] == "completed"
    assert detail["report"]["pair_check"]["valid"] is False
    row_id = detail["report"]["rows"][0]["id"]
    response = client.post(f"/api/runs/{created['id']}/rows/{row_id}/review", json={"action": "confirm"})
    assert response.status_code == 409
    assert "failed reference validation" in response.json()["detail"]


# ------------------------------------------------------------------ export
def test_export_csv_for_completed_run(client: TestClient, fixtures_dir: Path) -> None:
    created = client.post("/api/samples/pair_04_pack_conversion/run").json()
    _wait_run(client, created["id"])
    response = client.get(f"/api/runs/{created['id']}/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        'attachment; filename="grn-check-pair_04_pack_conversion.csv"'
    )
    body = response.content.decode("utf-8")
    assert body.startswith("\ufeff")
    reader = csv.DictReader(io.StringIO(body.lstrip("\ufeff")))
    records = list(reader)
    assert reader.fieldnames is not None and "difference" in reader.fieldnames
    assert len(records) == 6
    expected = expected_for(fixtures_dir, "pair_04_pack_conversion")
    assert set(int(record["invoice_line"]) for record in records) == {
        row["invoice_index"] for row in expected["rows"]
    }
    by_invoice = {int(record["invoice_line"]): record for record in records}
    assert by_invoice[1]["status"] == "Short" and by_invoice[1]["difference"] == "-2"
    assert by_invoice[2]["status"] == "Needs review" and by_invoice[2]["difference"] == ""
    assert by_invoice[4]["status"] == "Needs review" and by_invoice[4]["difference"] == ""
    assert by_invoice[3]["status"] == "Over-received" and by_invoice[3]["difference"] == "2"
    assert by_invoice[5]["status"] == "Matched" and by_invoice[5]["difference"] == "0"
    # CSV order follows the report sort: Short / Needs review first.
    assert [record["status"] for record in records][0] == "Short"
    assert [record["status"] for record in records][-1] == "Matched"


def test_export_csv_unknown_and_incomplete_runs(client: TestClient, fixtures_dir: Path) -> None:
    unknown = client.get("/api/runs/run-nope/export.csv")
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Run not found."}

    created = client.post(
        "/api/runs",
        files={"invoice": _pdf("invoice.pdf", fixtures_dir), "grn": _pdf("grn.pdf", fixtures_dir)},
    ).json()
    _wait_run(client, created["id"])
    incomplete = client.get(f"/api/runs/{created['id']}/export.csv")
    assert incomplete.status_code == 409
    assert "has not completed" in incomplete.json()["detail"]


# ------------------------------------------------------------------ frontend fallback
def test_frontend_fallback_when_dist_missing(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert "frontend has not been built yet" in data["message"]
    assert "npm run build" in data["hint"]
    assert data["docs"] == "/docs"

    deep = client.get("/runs/abc")
    assert deep.status_code == 200 and "frontend has not been built yet" in deep.json()["message"]

    unknown_api = client.get("/api/not-a-route")
    assert unknown_api.status_code == 404
    assert unknown_api.json() == {"detail": "API route not found."}


def test_frontend_serves_built_static_assets_and_spa_fallback(tmp_path: Path, fixtures_dir: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id='root'>GRN Checker</div>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('app');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do not serve", encoding="utf-8")

    app = create_app(_settings(tmp_path, fixtures_dir, frontend_dist=dist))
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "GRN Checker" in root.text
        assert root.headers["content-type"].startswith("text/html")

        asset = client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log('app');" in asset.text
        assert "javascript" in asset.headers["content-type"]

        spa = client.get("/runs/some-run-id")
        assert spa.status_code == 200
        assert "GRN Checker" in spa.text

        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 200  # SPA fallback, not a 404
        assert "GRN Checker" in missing_asset.text

        # Traversal attempts never escape the dist directory.
        for path in ("/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt"):
            traversal = client.get(path)
            assert "do not serve" not in traversal.text
            assert traversal.status_code in (200, 404)
            if traversal.status_code == 200:
                assert "GRN Checker" in traversal.text

        api_missing = client.get("/api/unknown")
        assert api_missing.status_code == 404
