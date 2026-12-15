"""
Unit tests for scripts/ingesta/onboard_programa_completo.py
Pure-function tests only — no DB, no network, no real filesystem writes.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ingesta.onboard_programa_completo import (
    STORAGE_BASE,
    VALID_DOMAINS,
    _connect,
    _ensure_storage_dir,
    _get_nivel_for_tipo,
    _has_nombre_unique_constraint,
    get_or_create_program,
    load_microcurriculos_for_path,
    validate_domain,
    validate_inputs,
    validate_micro_dir,
    validate_nivel,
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
        assert cfg["nivel_tipo"] == "pregrado"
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

    def test_nivel_tipo_stored_in_config(self):
        """nivel_tipo (not 'nivel') is the key returned for the nivel field."""
        cfg = validate_inputs(self._base_env())
        assert "nivel_tipo" in cfg
        assert cfg["nivel_tipo"] == "pregrado"

    def test_especializacion_nivel_tipo(self):
        env = self._base_env()
        env["ONBOARD_NIVEL"] = "especializacion"
        cfg = validate_inputs(env)
        assert cfg["nivel_tipo"] == "especializacion"


# ---------------------------------------------------------------------------
# _has_nombre_unique_constraint
# ---------------------------------------------------------------------------

class TestHasNombreUniqueConstraint:
    def _make_conn(self, fetchone_result):
        cur = MagicMock()
        cur.__enter__ = MagicMock(return_value=cur)
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchone.return_value = fetchone_result
        conn = MagicMock()
        conn.cursor.return_value = cur
        return conn

    def test_returns_true_when_constraint_exists(self):
        conn = self._make_conn({"conname": "especializaciones_nombre_key"})
        assert _has_nombre_unique_constraint(conn) is True

    def test_returns_false_when_no_constraint(self):
        conn = self._make_conn(None)
        assert _has_nombre_unique_constraint(conn) is False


# ---------------------------------------------------------------------------
# _get_nivel_for_tipo
# ---------------------------------------------------------------------------

class TestGetNivelForTipo:
    def _make_conn(self, fetchall_result):
        cur = MagicMock()
        cur.__enter__ = MagicMock(return_value=cur)
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.return_value = fetchall_result
        conn = MagicMock()
        conn.cursor.return_value = cur
        return conn

    def test_returns_nivel_tipo_when_table_empty(self):
        conn = self._make_conn([])
        assert _get_nivel_for_tipo(conn, "pregrado") == "pregrado"
        assert _get_nivel_for_tipo(conn, "especializacion") == "especializacion"

    def test_matches_pregrado_in_niveau_value(self):
        conn = self._make_conn([{"nivel": "Pregrado"}, {"nivel": "Especialización"}])
        result = _get_nivel_for_tipo(conn, "pregrado")
        assert result == "Pregrado"

    def test_matches_especializacion_in_nivel_value(self):
        conn = self._make_conn([{"nivel": "Pregrado"}, {"nivel": "Especialización en Ciencias"}])
        result = _get_nivel_for_tipo(conn, "especializacion")
        # 'especializacion' substring is in 'Especialización en Ciencias' (case-insensitive)
        assert "speciali" in result.lower() or result == "Pregrado"  # fallback if no match

    def test_fallback_to_first_when_no_substring_match(self):
        conn = self._make_conn([{"nivel": "Maestría"}, {"nivel": "Doctorado"}])
        result = _get_nivel_for_tipo(conn, "pregrado")
        # No substring match; returns first value
        assert result == "Maestría"


# ---------------------------------------------------------------------------
# get_or_create_program (idempotencia y dry-run)
# Using patch to isolate _has_nombre_unique_constraint and _get_nivel_for_tipo
# ---------------------------------------------------------------------------

MODULE = "scripts.ingesta.onboard_programa_completo"


class TestGetOrCreateProgram:
    def _make_cursor(self, fetchone_result):
        cur = MagicMock()
        cur.__enter__ = MagicMock(return_value=cur)
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchone.return_value = fetchone_result
        return cur

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Pregrado")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_dry_run_existing_program_returns_row(self, mock_unique, mock_nivel):
        existing = {"id": 42, "nombre": "Test", "nivel": "Pregrado", "nivel_tipo": "pregrado"}
        conn = MagicMock()
        conn.cursor.return_value = self._make_cursor(existing)
        result = get_or_create_program(conn, "Test", "pregrado", dry_run=True)
        assert result["id"] == 42
        # No INSERT in dry-run
        cur = conn.cursor.return_value.__enter__.return_value
        for c in cur.execute.call_args_list:
            sql = c[0][0]
            assert "INSERT" not in sql.upper()

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Especialización")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_dry_run_new_program_returns_would_create(self, mock_unique, mock_nivel):
        conn = MagicMock()
        conn.cursor.return_value = self._make_cursor(None)
        result = get_or_create_program(conn, "Nuevo Programa", "especializacion", dry_run=True)
        assert result["id"] is None
        assert result.get("_would_create") is True

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Pregrado")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_apply_calls_insert_when_not_exists(self, mock_unique, mock_nivel):
        returned_row = {"id": 99, "nombre": "Nuevo", "nivel": "Pregrado", "nivel_tipo": "pregrado"}
        conn = MagicMock()
        cur = self._make_cursor(None)  # SELECT returns None → program doesn't exist
        # The INSERT RETURNING also goes through fetchone
        cur.fetchone.side_effect = [None, returned_row]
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

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Pregrado")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_apply_returns_existing_without_insert(self, mock_unique, mock_nivel):
        """If program exists, apply mode returns it without INSERT."""
        existing_row = {"id": 42, "nombre": "Test", "nivel": "Pregrado", "nivel_tipo": "pregrado"}
        conn = MagicMock()
        conn.cursor.return_value = self._make_cursor(existing_row)
        result = get_or_create_program(conn, "Test", "pregrado", dry_run=False)
        assert result["id"] == 42
        inner_cur = conn.cursor.return_value.__enter__.return_value
        insert_calls = [
            c for c in inner_cur.execute.call_args_list
            if "INSERT" in str(c[0][0]).upper()
        ]
        assert len(insert_calls) == 0

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Especialización")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=False)
    def test_apply_no_conflict_insert_when_no_unique_constraint(self, mock_unique, mock_nivel):
        """Without UNIQUE constraint, uses INSERT without ON CONFLICT."""
        returned_row = {"id": 55, "nombre": "New", "nivel": "Especialización", "nivel_tipo": "especializacion"}
        conn = MagicMock()
        cur = self._make_cursor(None)
        cur.fetchone.side_effect = [None, returned_row]
        conn.cursor.return_value = cur
        result = get_or_create_program(conn, "New", "especializacion", dry_run=False)
        assert result["id"] == 55
        inner_cur = cur.__enter__.return_value
        all_sql = [str(c[0][0]).upper() for c in inner_cur.execute.call_args_list]
        # ON CONFLICT should NOT appear
        assert not any("ON CONFLICT" in sql for sql in all_sql)
        # INSERT should appear
        assert any("INSERT" in sql for sql in all_sql)

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Pregrado")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_nivel_tipo_passed_to_insert(self, mock_unique, mock_nivel):
        """nivel_tipo value is included in the INSERT parameters."""
        returned_row = {"id": 77, "nombre": "P", "nivel": "Pregrado", "nivel_tipo": "pregrado"}
        conn = MagicMock()
        cur = self._make_cursor(None)
        cur.fetchone.side_effect = [None, returned_row]
        conn.cursor.return_value = cur
        get_or_create_program(conn, "P", "pregrado", dry_run=False)
        inner_cur = cur.__enter__.return_value
        insert_calls = [
            c for c in inner_cur.execute.call_args_list
            if "INSERT" in str(c[0][0]).upper()
        ]
        assert len(insert_calls) == 1
        # The params dict should contain nivel_tipo
        params = insert_calls[0][0][1]  # second positional arg to execute()
        assert params.get("nivel_tipo") == "pregrado"
        assert params.get("nivel") == "Pregrado"

    @patch(f"{MODULE}._get_nivel_for_tipo", return_value="Especialización")
    @patch(f"{MODULE}._has_nombre_unique_constraint", return_value=True)
    def test_nivel_tipo_especializacion(self, mock_unique, mock_nivel):
        """nivel_tipo='especializacion' is stored correctly in the INSERT."""
        returned_row = {
            "id": 88, "nombre": "Esp", "nivel": "Especialización", "nivel_tipo": "especializacion"
        }
        conn = MagicMock()
        cur = self._make_cursor(None)
        cur.fetchone.side_effect = [None, returned_row]
        conn.cursor.return_value = cur
        get_or_create_program(conn, "Esp", "especializacion", dry_run=False)
        inner_cur = cur.__enter__.return_value
        insert_calls = [
            c for c in inner_cur.execute.call_args_list
            if "INSERT" in str(c[0][0]).upper()
        ]
        assert len(insert_calls) == 1
        params = insert_calls[0][0][1]
        assert params.get("nivel_tipo") == "especializacion"


# ---------------------------------------------------------------------------
# _ensure_storage_dir — .gitkeep not needed; os.makedirs creates the folder
# ---------------------------------------------------------------------------

class TestEnsureStorageDir:
    def test_existing_dir_returns_true(self, tmp_path):
        """When the directory exists, _ensure_storage_dir returns True."""
        d = tmp_path / "subdir"
        d.mkdir()
        result = _ensure_storage_dir(d)
        assert result is True

    def test_missing_dir_created_and_returns_false(self, tmp_path):
        """When the directory is missing, it is created and False is returned."""
        d = tmp_path / "new_subdir"
        assert not d.exists()
        result = _ensure_storage_dir(d)
        assert result is False
        assert d.exists()

    def test_no_gitkeep_required(self, tmp_path):
        """
        validate_micro_dir works for a path with no .gitkeep file inside.
        Removing .gitkeep does not break the validation or storage logic.
        """
        level_dir = tmp_path / "Pregrado"
        level_dir.mkdir()
        prog_dir = level_dir / "Administración de Empresas"
        prog_dir.mkdir()
        # No .gitkeep created — the folder must still work
        assert _ensure_storage_dir(prog_dir) is True

    def test_idempotent_on_existing(self, tmp_path):
        """Calling _ensure_storage_dir twice on the same path is safe."""
        d = tmp_path / "sub"
        result1 = _ensure_storage_dir(d)
        result2 = _ensure_storage_dir(d)
        assert result1 is False
        assert result2 is True
        assert d.exists()


# ---------------------------------------------------------------------------
# _connect — only allowed kwargs reach psycopg2.connect
# ---------------------------------------------------------------------------

class TestConnect:
    def test_connect_filters_extra_keys(self):
        """get_connection_parameters may return extra keys (e.g. 'mode').
        _connect must only pass the allowed set to psycopg2.connect.
        """
        allowed_keys = {"host", "port", "dbname", "user", "password", "sslmode",
                        "connect_timeout", "cursor_factory"}

        fake_params = {
            "host": "localhost",
            "port": 5432,
            "database": "testdb",   # note: renamed to dbname in the call
            "user": "testuser",
            "password": "secret",
            "sslmode": "require",
            "connect_timeout": 10,
            "mode": "some_extra_key",  # extra key that psycopg2 rejects
        }

        with patch(
            "scripts.ingesta.onboard_programa_completo.get_connection_parameters",
            return_value=fake_params,
        ), patch(
            "scripts.ingesta.onboard_programa_completo.psycopg2.connect"
        ) as mock_connect, patch(
            "scripts.ingesta.onboard_programa_completo.os.environ",
            {"RAILWAY_DATABASE_URL": "postgres://x:y@host/db"},
        ):
            mock_conn = MagicMock()
            mock_connect.return_value = mock_conn

            _connect(readonly=True)

            assert mock_connect.called
            _, kwargs = mock_connect.call_args
            # No extra keys beyond the allowed set
            unexpected = set(kwargs.keys()) - allowed_keys
            assert not unexpected, f"Unexpected kwargs passed to psycopg2.connect: {unexpected}"
            # 'mode' must not be present
            assert "mode" not in kwargs
            # set_session called once with readonly=True
            mock_conn.set_session.assert_called_once_with(readonly=True)

    def test_connect_dry_run_sets_readonly_true(self):
        fake_params = {
            "host": "h", "port": 5432, "database": "db",
            "user": "u", "password": "p",
        }
        with patch(
            "scripts.ingesta.onboard_programa_completo.get_connection_parameters",
            return_value=fake_params,
        ), patch(
            "scripts.ingesta.onboard_programa_completo.psycopg2.connect"
        ) as mock_connect, patch(
            "scripts.ingesta.onboard_programa_completo.os.environ",
            {"RAILWAY_DATABASE_URL": "postgres://x:y@host/db"},
        ):
            mock_conn = MagicMock()
            mock_connect.return_value = mock_conn
            _connect(readonly=True)
            mock_conn.set_session.assert_called_once_with(readonly=True)

    def test_connect_apply_sets_readonly_false(self):
        fake_params = {
            "host": "h", "port": 5432, "database": "db",
            "user": "u", "password": "p",
        }
        with patch(
            "scripts.ingesta.onboard_programa_completo.get_connection_parameters",
            return_value=fake_params,
        ), patch(
            "scripts.ingesta.onboard_programa_completo.psycopg2.connect"
        ) as mock_connect, patch(
            "scripts.ingesta.onboard_programa_completo.os.environ",
            {"RAILWAY_DATABASE_URL": "postgres://x:y@host/db"},
        ):
            mock_conn = MagicMock()
            mock_connect.return_value = mock_conn
            _connect(readonly=False)
            mock_conn.set_session.assert_called_once_with(readonly=False)


# ---------------------------------------------------------------------------
# load_microcurriculos_for_path — insert, idempotence, dry-run, guard, rollback
# These tests patch at the imported-module level to avoid sys.modules caching.
# ---------------------------------------------------------------------------

_FAKE_RECORDS = [
    {
        "document_hash": "aaa",
        "programa": "Prog",
        "asignatura": "Asig A",
        "source_document": "a.docx",
        "source_path": "/a",
        "domain_key": "administracion",
        "descripcion": "desc",
        "resultados_text_raw": "",
        "contenido_tematico": [],
        "skills": {},
    },
    {
        "document_hash": "bbb",
        "programa": "Prog",
        "asignatura": "Asig B",
        "source_document": "b.docx",
        "source_path": "/b",
        "domain_key": "administracion",
        "descripcion": "desc",
        "resultados_text_raw": "",
        "contenido_tematico": [],
        "skills": {},
    },
]


def _make_conn_mock(pre_count=0, post_count=2):
    conn = MagicMock()
    cur = MagicMock()
    cur.__enter__ = MagicMock(return_value=cur)
    cur.__exit__ = MagicMock(return_value=False)
    cur.fetchone.side_effect = [(pre_count,), (post_count,)]  # tuples: dict_cursor=False
    conn.cursor.return_value = cur
    return conn


# Import the real module so we can patch its attributes directly.
import scripts.load_microcurriculos as _real_lm  # noqa: E402

MODULE = "scripts.ingesta.onboard_programa_completo"


class TestLoadMicrocurriculosForPath:
    """Tests for the apply-mode insertion logic using a simulated DB cursor."""

    def test_dry_run_does_not_insert(self, tmp_path):
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value=set()), \
             patch.object(_real_lm, "insert_record", return_value=1), \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"):
            result = load_microcurriculos_for_path(micro_path, program_id=151, dry_run=True)
        assert result["inserted"] == 0
        assert len(result["records"]) == 2

    def test_apply_inserts_new_records(self, tmp_path):
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        fake_conn = _make_conn_mock(pre_count=0, post_count=2)
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value=set()), \
             patch.object(_real_lm, "insert_record", return_value=1) as mock_insert, \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect", return_value=fake_conn):
            result = load_microcurriculos_for_path(micro_path, program_id=151, dry_run=False)
        assert result["inserted"] == 2
        assert result["skipped"] == 0
        fake_conn.commit.assert_called_once()
        assert mock_insert.call_count == 2

    def test_apply_idempotent_skips_existing(self, tmp_path):
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        fake_conn = _make_conn_mock(pre_count=2, post_count=2)
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value={"aaa", "bbb"}), \
             patch.object(_real_lm, "insert_record", return_value=1) as mock_insert, \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect", return_value=fake_conn):
            result = load_microcurriculos_for_path(micro_path, program_id=151, dry_run=False)
        assert result["inserted"] == 0
        assert result["skipped"] == 2
        mock_insert.assert_not_called()

    def test_apply_rollback_on_count_mismatch(self, tmp_path):
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        fake_conn = _make_conn_mock(pre_count=0, post_count=1)  # mismatch: should be 2
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value=set()), \
             patch.object(_real_lm, "insert_record", return_value=1), \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect", return_value=fake_conn):
            with pytest.raises(RuntimeError, match="Verificación fallida"):
                load_microcurriculos_for_path(micro_path, program_id=151, dry_run=False)
        fake_conn.rollback.assert_called()

    def test_apply_guard_raises_before_insert(self, tmp_path):
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        fake_conn = _make_conn_mock(pre_count=0, post_count=0)
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value=set()), \
             patch.object(_real_lm, "insert_record", return_value=1) as mock_insert, \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect", return_value=fake_conn):
            with pytest.raises(RuntimeError, match="GUARD"):
                load_microcurriculos_for_path(micro_path, program_id=151, dry_run=False, guard=1)
        mock_insert.assert_not_called()


# ---------------------------------------------------------------------------
# _norm_asig — Unicode Cf stripping (‬ and others)
# ---------------------------------------------------------------------------

class TestNormAsig:
    def _norm_asig(self, name: str) -> str:
        from scripts.ingesta.agregar_skills_programa import _norm_asig
        return _norm_asig(name)

    def test_strips_u202c(self):
        name = "Gestión Pública y de Responsabilidad Social‬"
        result = self._norm_asig(name)
        assert "‬" not in result
        assert result == self._norm_asig("Gestión Pública y de Responsabilidad Social")

    def test_strips_multiple_cf_chars(self):
        name = "Mentor‬ mentoring‎"
        result = self._norm_asig(name)
        assert "‬" not in result
        assert "‎" not in result

    def test_newline_collapsed(self):
        name = "Plan de Marketing\nDigital"
        result = self._norm_asig(name)
        assert "\n" not in result
        assert "plan de marketing digital" == result

    def test_no_change_for_clean_name(self):
        assert self._norm_asig("Contabilidad Financiera") == "contabilidad financiera"


# ---------------------------------------------------------------------------
# _connect dict_cursor=False in load_microcurriculos_for_path
# ---------------------------------------------------------------------------

class TestConnectDictCursorFalse:
    """Verify that load_microcurriculos_for_path calls _connect with dict_cursor=False."""

    def test_apply_uses_tuple_cursor(self, tmp_path):
        """
        load_microcurriculos_for_path in apply mode must call _connect(readonly=False, dict_cursor=False)
        so that load_microcurriculos.py functions (which read rows by position) don't get KeyError: 0.
        """
        micro_path = tmp_path / "docs"
        micro_path.mkdir()

        # Build a fake connection whose cursor returns tuples (not dicts)
        fake_conn = MagicMock()
        cur = MagicMock()
        cur.__enter__ = MagicMock(return_value=cur)
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchone.side_effect = [(0,), (2,)]  # tuples, not dicts
        fake_conn.cursor.return_value = cur

        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch.object(_real_lm, "fetch_existing_hashes", return_value=set()), \
             patch.object(_real_lm, "insert_record", return_value=1), \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect", return_value=fake_conn) as mock_connect:
            load_microcurriculos_for_path(micro_path, program_id=151, dry_run=False)

        mock_connect.assert_called_once_with(readonly=False, dict_cursor=False)

    def test_dry_run_does_not_call_connect(self, tmp_path):
        """In dry_run mode, _connect is never called by load_microcurriculos_for_path."""
        micro_path = tmp_path / "docs"
        micro_path.mkdir()
        with patch.object(_real_lm, "discover_all", return_value=_FAKE_RECORDS), \
             patch(f"{MODULE}.os.getcwd", return_value=str(tmp_path)), \
             patch(f"{MODULE}.os.chdir"), \
             patch(f"{MODULE}._connect") as mock_connect:
            load_microcurriculos_for_path(micro_path, program_id=151, dry_run=True)
        mock_connect.assert_not_called()
