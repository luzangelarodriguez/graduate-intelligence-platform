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
