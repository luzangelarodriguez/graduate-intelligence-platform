"""
Unit tests for scripts/ingesta/onboard_programa_completo.py
Pure-function tests only — no DB, no network, no filesystem writes.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingesta.onboard_programa_completo import (
    STORAGE_BASE,
    VALID_DOMAINS,
    validate_domain,
    validate_inputs,
    validate_micro_dir,
    validate_nivel,
    get_or_create_program,
)


# ---------------------------------------------------------------------------
# validate_micro_dir
# ---------------------------------------------------------------------------

class TestValidateMicroDir:
    def test_valid_path(self):
        rel = "Pregrado/Administración de Empresas"
        result = validate_micro_dir(rel)
        assert str(result).startswith(str(STORAGE_BASE.resolve()))

    def test_path_traversal_rejected(self):
        with pytest.raises(ValueError, match="traversal"):
            validate_micro_dir("../../etc/passwd")

    def test_dotdot_in_name_rejected(self):
        with pytest.raises(ValueError, match="traversal|no permitidos"):
            validate_micro_dir("../secrets")

    def test_empty_path_rejected(self):
        with pytest.raises(ValueError, match="vacío"):
            validate_micro_dir("")


# ---------------------------------------------------------------------------
# validate_domain
# ---------------------------------------------------------------------------

class TestValidateDomain:
    def test_valid_domain(self):
        assert validate_domain("gestion") == "gestion"

    def test_invalid_domain_raises(self):
        with pytest.raises(ValueError, match="inválido"):
            validate_domain("privacidad")

    def test_all_valid_domains_pass(self):
        for d in VALID_DOMAINS:
            assert validate_domain(d) == d


# ---------------------------------------------------------------------------
# validate_nivel
# ---------------------------------------------------------------------------

class TestValidateNivel:
    def test_pregrado(self):
        assert validate_nivel("pregrado") == "pregrado"

    def test_especializacion(self):
        assert validate_nivel("especializacion") == "especializacion"

    def test_invalid_raises(self):
        with pytest.raises(ValueError):
            validate_nivel("maestria")


# ---------------------------------------------------------------------------
# validate_inputs
# ---------------------------------------------------------------------------

class TestValidateInputs:
    def _base_env(self):
        return {
            "ONBOARD_PROGRAM_NAME": "Administración de Empresas",
            "ONBOARD_NIVEL": "pregrado",
            "ONBOARD_MICRO_DIR": "Pregrado/Administración de Empresas",
            "ONBOARD_DOMAIN": "gestion",
            "ONBOARD_DRY_RUN": "true",
            "LIMPIAR_GUARD_MAX_ROWS": "500",
        }

    def test_valid_env_parses(self):
        cfg = validate_inputs(self._base_env())
        assert cfg["program_name"] == "Administración de Empresas"
        assert cfg["nivel"] == "pregrado"
        assert cfg["domain"] == "gestion"
        assert cfg["dry_run"] is True
        assert cfg["guard"] == 500

    def test_missing_program_name_raises(self):
        env = self._base_env()
        env["ONBOARD_PROGRAM_NAME"] = ""
        with pytest.raises(ValueError, match="vacío"):
            validate_inputs(env)

    def test_invalid_domain_raises(self):
        env = self._base_env()
        env["ONBOARD_DOMAIN"] = "politica_privacidad"
        with pytest.raises(ValueError, match="inválido"):
            validate_inputs(env)

    def test_dry_run_false_when_set(self):
        env = self._base_env()
        env["ONBOARD_DRY_RUN"] = "false"
        cfg = validate_inputs(env)
        assert cfg["dry_run"] is False

    def test_path_traversal_in_micro_dir_raises(self):
        env = self._base_env()
        env["ONBOARD_MICRO_DIR"] = "../../etc"
        with pytest.raises(ValueError):
            validate_inputs(env)


# ---------------------------------------------------------------------------
# get_or_create_program (idempotencia y dry-run)
# ---------------------------------------------------------------------------

class TestGetOrCreateProgram:
    def _make_cursor(self, fetchone_result):
        cur = MagicMock()
        cur.__enter__ = MagicMock(return_value=cur)
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchone.return_value = fetchone_result
        return cur

    def test_dry_run_existing_program_returns_row(self):
        existing = {"id": 42, "nombre": "Test", "nivel": "pregrado"}
        conn = MagicMock()
        conn.cursor.return_value = self._make_cursor(existing)
        result = get_or_create_program(conn, "Test", "pregrado", dry_run=True)
        assert result["id"] == 42
        # No INSERT in dry-run
        cur = conn.cursor.return_value.__enter__.return_value
        for c in cur.execute.call_args_list:
            sql = c[0][0]
            assert "INSERT" not in sql.upper()

    def test_dry_run_new_program_returns_would_create(self):
        conn = MagicMock()
        conn.cursor.return_value = self._make_cursor(None)
        result = get_or_create_program(conn, "Nuevo Programa", "especializacion", dry_run=True)
        assert result["id"] is None
        assert result.get("_would_create") is True

    def test_apply_calls_insert(self):
        returned_row = {"id": 99, "nombre": "Nuevo", "nivel": "pregrado"}
        conn = MagicMock()
        cur = self._make_cursor(returned_row)
        conn.cursor.return_value = cur
        result = get_or_create_program(conn, "Nuevo", "pregrado", dry_run=False)
        assert result["id"] == 99
        # Verify INSERT was called
        inner_cur = cur.__enter__.return_value
        insert_calls = [
            c for c in inner_cur.execute.call_args_list
            if "INSERT" in str(c[0][0]).upper()
        ]
        assert len(insert_calls) == 1

    def test_apply_idempotent_on_conflict(self):
        # ON CONFLICT DO UPDATE means re-running returns same id
        returned_row = {"id": 42, "nombre": "Test", "nivel": "pregrado"}
        conn = MagicMock()
        cur = self._make_cursor(returned_row)
        conn.cursor.return_value = cur
        result1 = get_or_create_program(conn, "Test", "pregrado", dry_run=False)
        result2 = get_or_create_program(conn, "Test", "pregrado", dry_run=False)
        assert result1["id"] == result2["id"] == 42
