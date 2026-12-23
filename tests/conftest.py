from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest

from grn_checker.catalogue import Catalogue, load_catalogue
from grn_checker.config import Settings
from grn_checker.pipeline.runner import PipelineResult, run_pipeline
from grn_checker.storage import Storage


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def fixtures_dir(repo_root: Path) -> Path:
    return repo_root / "fixtures"


@pytest.fixture(scope="session")
def catalogue(fixtures_dir: Path) -> Catalogue:
    return load_catalogue(fixtures_dir)


@pytest.fixture(scope="session")
def replay_settings(tmp_path_factory: pytest.TempPathFactory, fixtures_dir: Path) -> Settings:
    return Settings(
        model_provider="replay",
        data_dir=tmp_path_factory.mktemp("replay-data"),
        fixtures_dir=fixtures_dir,
        cloud_fallback_enabled=False,
    )


def run_fixture(
    settings: Settings,
    pair_id: str,
    overrides: dict[str, Any] | None = None,
) -> PipelineResult:
    pairs = json.loads((settings.fixtures_dir / "pairs.json").read_text(encoding="utf-8"))
    entries = pairs["pairs"] if isinstance(pairs, dict) else pairs
    pair = next(entry for entry in entries if entry["id"] == pair_id)
    return run_pipeline(
        invoice_source=settings.fixtures_dir / "invoices" / pair["invoice_filename"],
        grn_source=settings.fixtures_dir / "grns" / pair["grn_filename"],
        invoice_filename=pair["invoice_filename"],
        grn_filename=pair["grn_filename"],
        settings=settings,
        pair_id=pair_id,
        **(overrides or {}),
    )


@pytest.fixture(scope="session")
def replay_results(replay_settings: Settings) -> dict[str, PipelineResult]:
    pairs = json.loads((replay_settings.fixtures_dir / "pairs.json").read_text(encoding="utf-8"))
    entries = pairs["pairs"] if isinstance(pairs, dict) else pairs
    return {entry["id"]: run_fixture(replay_settings, entry["id"]) for entry in entries}


class RunWaiter:
    def __init__(self, storage: Storage) -> None:
        self.storage = storage

    def wait(self, run_id: str, timeout: float = 15.0) -> Any:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            detail = self.storage.get_run(run_id)
            if detail is not None and detail.status in ("completed", "failed"):
                return detail
            time.sleep(0.03)
        raise AssertionError(f"Run {run_id} did not finish within {timeout}s")


@pytest.fixture()
def waiter() -> type[RunWaiter]:
    return RunWaiter
