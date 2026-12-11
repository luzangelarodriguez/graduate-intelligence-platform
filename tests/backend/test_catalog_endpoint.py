"""Unit tests for GET /api/programs/catalog.

Uses pytest.importorskip so the file is skipped (not errored) in environments
without fastapi installed (e.g. the CI Python test runner).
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
    """If DB raises, endpoint returns [] instead of 500."""
    with patch("api.database.fetch_all", side_effect=RuntimeError("db down")):
        response = client.get("/api/programs/catalog")
    assert response.status_code == 200
    assert response.json() == []
