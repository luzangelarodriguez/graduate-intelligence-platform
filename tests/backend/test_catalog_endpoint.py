"""Unit tests for GET /api/programs/catalog.

Uses pytest.importorskip so the file is skipped (not errored) in environments
without fastapi installed (e.g. the CI Python test runner).

Covers:
- Normal path: nivel_tipo column present → correct nivel values returned.
- Degradation path: first fetch_all call raises (simulating column missing, migration
  038 not yet applied) → endpoint falls back to 'especializacion' for all rows.
- DB fully down → returns [] without 500.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

fastapi = pytest.importorskip("fastapi", reason="fastapi not installed")

from fastapi.testclient import TestClient  # noqa: E402
from api.main import app  # noqa: E402

client = TestClient(app)

_MOCK_ROWS = [
    {
        "id": 150,
        "label": "Pregrado en Administración de la Seguridad y Salud en el Trabajo",
        "nombre": "Pregrado en Administración de la Seguridad y Salud en el Trabajo",
        "nivel": "pregrado",
        "creditos": None,
        "duracion": None,
        "periodicidad": None,
    },
    {
        "id": 13,
        "label": "Especialización en Visual Analytics y Big Data",
        "nombre": "Especialización en Visual Analytics y Big Data",
        "nivel": "especializacion",
        "creditos": None,
        "duracion": None,
        "periodicidad": None,
    },
]

# Rows returned by the fallback query (no nivel_tipo column).
_MOCK_ROWS_FALLBACK = [
    {
        "id": 13,
        "label": "Especialización en Visual Analytics y Big Data",
        "nombre": "Especialización en Visual Analytics y Big Data",
        "nivel": "especializacion",
        "creditos": None,
        "duracion": None,
        "periodicidad": None,
    },
]


def test_catalog_returns_200_and_list() -> None:
    with patch("api.database.fetch_all", return_value=_MOCK_ROWS):
        response = client.get("/api/programs/catalog")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_catalog_response_shape() -> None:
    """Each item must have id, label, nombre, nivel, creditos, duracion, periodicidad."""
    with patch("api.database.fetch_all", return_value=_MOCK_ROWS):
        response = client.get("/api/programs/catalog")
    assert response.status_code == 200
    for item in response.json():
        assert {"id", "label", "nombre", "nivel", "creditos", "duracion", "periodicidad"}.issubset(
            item.keys()
        ), f"Missing keys in {item}"


def test_catalog_nivel_values() -> None:
    """nivel must be 'pregrado' or 'especializacion' for all items."""
    with patch("api.database.fetch_all", return_value=_MOCK_ROWS):
        response = client.get("/api/programs/catalog")
    assert response.status_code == 200
    for item in response.json():
        assert item["nivel"] in ("pregrado", "especializacion"), (
            f"Unexpected nivel value: {item['nivel']}"
        )


def test_catalog_returns_empty_list_on_db_error() -> None:
    """If DB raises on BOTH queries, endpoint returns [] instead of 500."""
    with patch("api.database.fetch_all", side_effect=RuntimeError("db down")):
        response = client.get("/api/programs/catalog")
    assert response.status_code == 200
    assert response.json() == []


def test_catalog_degrades_silently_when_nivel_tipo_column_missing() -> None:
    """Migration 038 not applied: first fetch_all raises (column missing), second
    succeeds with 'especializacion' default.  Endpoint must return 200 without 500."""
    call_count = 0

    def mock_fetch_all(sql: str, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # Simulate PostgreSQL error: column does not exist
            raise RuntimeError("column e.nivel_tipo does not exist")
        return _MOCK_ROWS_FALLBACK

    with patch("api.database.fetch_all", side_effect=mock_fetch_all):
        response = client.get("/api/programs/catalog")

    assert response.status_code == 200
    items = response.json()
    assert isinstance(items, list)
    assert len(items) > 0, "Expected at least one item in fallback response"
    for item in items:
        assert item["nivel"] == "especializacion", (
            f"Fallback must use 'especializacion', got {item['nivel']}"
        )
    assert call_count == 2, "Expected exactly two fetch_all calls (primary + fallback)"


def test_catalog_fallback_response_shape() -> None:
    """Even in degraded mode (no nivel_tipo), response shape is correct."""
    call_count = 0

    def mock_fetch_all(sql: str, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise RuntimeError("column e.nivel_tipo does not exist")
        return _MOCK_ROWS_FALLBACK

    with patch("api.database.fetch_all", side_effect=mock_fetch_all):
        response = client.get("/api/programs/catalog")

    assert response.status_code == 200
    for item in response.json():
        assert {"id", "label", "nombre", "nivel", "creditos", "duracion", "periodicidad"}.issubset(
            item.keys()
        ), f"Missing keys in degraded response: {item}"


# ---------------------------------------------------------------------------
# Static DDL check: columns used in the catalog query must exist in migrations
# ---------------------------------------------------------------------------

def test_catalog_sql_uses_correct_microcurriculos_column() -> None:
    """The catalog query must use microcurriculos.specialization_id (not especializacion_id).

    microcurriculos.specialization_id is defined in migration 009.
    ml_program_job_matches.especializacion_id is defined in migration 005/031.
    This test reads both sources to prevent the bug from regressing silently.
    """
    import re
    from pathlib import Path

    repo_root = Path(__file__).parent.parent.parent

    # 1. Verify microcurriculos has 'specialization_id' in the DDL
    mig_009 = repo_root / "database" / "migrations" / "009_microcurriculum_program_context.sql"
    assert mig_009.exists(), f"Migration 009 not found at {mig_009}"
    ddl_009 = mig_009.read_text()
    assert "specialization_id" in ddl_009, (
        "microcurriculos should have 'specialization_id' per migration 009"
    )
    assert "ADD COLUMN IF NOT EXISTS specialization_id" in ddl_009 or "specialization_id" in ddl_009

    # 2. Verify ml_program_job_matches has 'especializacion_id' (not specialization_id)
    mig_031 = repo_root / "database" / "migrations" / "031_stable_match_dedup_key.sql"
    assert mig_031.exists(), f"Migration 031 not found at {mig_031}"
    ddl_031 = mig_031.read_text()
    assert "especializacion_id" in ddl_031, (
        "ml_program_job_matches should use 'especializacion_id' per migration 031"
    )

    # 3. The catalog endpoint source must NOT reference mc.especializacion_id
    api_main = repo_root / "api" / "main.py"
    source = api_main.read_text()
    # Find the get_programs_catalog function body
    fn_start = source.find("def get_programs_catalog()")
    fn_end = source.find("\n@app.", fn_start + 1)
    catalog_body = source[fn_start:fn_end]

    assert "mc.especializacion_id" not in catalog_body, (
        "get_programs_catalog uses mc.especializacion_id but the column is 'specialization_id'.\n"
        "This causes a ProgrammingError in production."
    )
    assert "mc.specialization_id" in catalog_body, (
        "get_programs_catalog must reference mc.specialization_id (the real column name)"
    )

    # 4. get_programs_catalog must NOT reference ml_program_job_matches:
    # the catalog shows only programs with microcurrículos loaded, not programs
    # that merely have match rows (which could include noise programs).
    assert "ml_program_job_matches" not in catalog_body, (
        "get_programs_catalog must not reference ml_program_job_matches; "
        "the catalog filter is based solely on microcurriculos presence"
    )
