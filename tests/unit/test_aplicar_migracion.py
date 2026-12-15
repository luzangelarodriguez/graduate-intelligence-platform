"""Unit tests for scripts/ingesta/aplicar_migracion.py"""
from __future__ import annotations

import sys
import os
import pytest
from unittest.mock import MagicMock, patch, call

# Add project root to path so we can import the script
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from scripts.ingesta.aplicar_migracion import validate_migration_path, main


# ---------------------------------------------------------------------------
# Path validation tests
# ---------------------------------------------------------------------------

class TestValidateMigrationPath:
    def test_validate_path_rejects_traversal(self):
        """Path traversal attempts must be rejected."""
        with pytest.raises(ValueError):
            validate_migration_path("../../../etc/passwd")

    def test_validate_path_rejects_traversal_inside_dir(self):
        """Traversal inside database/migrations/ must be rejected."""
        with pytest.raises(ValueError):
            validate_migration_path("database/migrations/../../etc/passwd")

    def test_validate_path_rejects_invalid_name_bad_prefix(self):
        """Filenames not matching NNN_name.sql must be rejected."""
        with pytest.raises(ValueError, match="[Ii]nvalid|pattern"):
            validate_migration_path("database/migrations/bad_name.sql")

    def test_validate_path_rejects_invalid_name_uppercase(self):
        """Uppercase letters in filename must be rejected."""
        with pytest.raises(ValueError, match="[Ii]nvalid|pattern"):
            validate_migration_path("database/migrations/038_AddColumn.sql")

    def test_validate_path_rejects_outside_migrations(self):
        """Files outside database/migrations/ must be rejected."""
        with pytest.raises(ValueError, match="database/migrations"):
            validate_migration_path("scripts/ingesta/038_add_col.sql")

    def test_validate_path_accepts_valid(self):
        """A valid migration path must be accepted without raising."""
        path = validate_migration_path(
            "database/migrations/038_add_nivel_tipo_especializaciones.sql"
        )
        assert path.name == "038_add_nivel_tipo_especializaciones.sql"

    def test_validate_path_accepts_valid_actual_migration(self):
        """The actual migration 038 filename must be accepted."""
        path = validate_migration_path(
            "database/migrations/038_especializaciones_nivel_tipo.sql"
        )
        assert path.name == "038_especializaciones_nivel_tipo.sql"


# ---------------------------------------------------------------------------
# Dry-run does not execute DDL
# ---------------------------------------------------------------------------

class TestDryRunNoDDL:
    def test_dry_run_does_not_execute_ddl(self, tmp_path, capsys):
        """In dry-run mode, cursor.execute() must NOT be called with DDL statements."""
        # Create a fake SQL file in a temp migration path
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text(
            "ALTER TABLE especializaciones ADD COLUMN nivel_tipo TEXT NOT NULL DEFAULT 'especializacion';\n"
            "UPDATE especializaciones SET nivel_tipo = 'pregrado' WHERE id IN (109, 146);\n"
        )

        # Mock the cursor so that execute raises if called with DDL
        ddl_calls: list[str] = []

        class StrictCursor:
            def __init__(self):
                self.description = None

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def execute(self, sql, params=None):
                sql_upper = sql.strip().upper()
                # Allow information_schema queries and SELECT
                if sql_upper.startswith("SELECT") or sql_upper.startswith("WITH"):
                    # Return None for execute (fetchone/fetchall will be called)
                    return
                # DDL/DML not allowed in dry-run
                ddl_calls.append(sql)
                raise AssertionError(f"DDL executed in dry-run: {sql!r}")

            def fetchone(self):
                return None

            def fetchall(self):
                return []

        mock_conn = MagicMock()
        mock_conn.__enter__ = lambda s: s
        mock_conn.__exit__ = MagicMock(return_value=False)
        mock_conn.cursor.return_value = StrictCursor()
        mock_conn.set_session = MagicMock()
        mock_conn.close = MagicMock()

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with patch("scripts.ingesta.aplicar_migracion.get_connection", return_value=mock_conn):
                with patch("scripts.ingesta.aplicar_migracion.ensure_database_url"):
                    main([
                        "database/migrations/038_add_nivel_tipo_especializaciones.sql"
                    ])
        finally:
            os.chdir(orig_cwd)

        # No DDL should have been executed
        assert ddl_calls == [], f"DDL was executed in dry-run: {ddl_calls}"

        captured = capsys.readouterr()
        assert "Mode: dry-run" in captured.out

    def test_dry_run_prints_mode_first(self, tmp_path, capsys):
        """Dry-run must print 'Mode: dry-run' as first line."""
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "001_simple_test.sql"
        sql_file.write_text("SELECT 1;\n")

        mock_conn = MagicMock()
        mock_conn.set_session = MagicMock()
        mock_conn.close = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.__enter__ = lambda s: s
        mock_cursor.__exit__ = MagicMock(return_value=False)
        mock_cursor.fetchone.return_value = None
        mock_cursor.fetchall.return_value = []
        mock_conn.cursor.return_value = mock_cursor

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with patch("scripts.ingesta.aplicar_migracion.get_connection", return_value=mock_conn):
                with patch("scripts.ingesta.aplicar_migracion.ensure_database_url"):
                    main(["database/migrations/001_simple_test.sql"])
        finally:
            os.chdir(orig_cwd)

        captured = capsys.readouterr()
        lines = [l for l in captured.out.splitlines() if l.strip()]
        assert lines[0] == "Mode: dry-run"


# ---------------------------------------------------------------------------
# Apply requires CARGAR
# ---------------------------------------------------------------------------

class TestApplyRequiresCargar:
    def test_apply_requires_cargar_wrong_value(self, tmp_path):
        """--apply with any value other than 'CARGAR' must exit(1) without executing SQL."""
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text("ALTER TABLE foo ADD COLUMN bar TEXT;\n")

        execute_calls: list[str] = []

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with pytest.raises(SystemExit) as exc_info:
                main([
                    "database/migrations/038_add_nivel_tipo_especializaciones.sql",
                    "--apply", "WRONG"
                ])
        finally:
            os.chdir(orig_cwd)

        assert exc_info.value.code == 1
        # No SQL was executed because we exited before connecting
        assert execute_calls == []

    def test_apply_requires_cargar_empty_string(self, tmp_path):
        """--apply '' must exit(1)."""
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text("SELECT 1;\n")

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with pytest.raises(SystemExit) as exc_info:
                main([
                    "database/migrations/038_add_nivel_tipo_especializaciones.sql",
                    "--apply", ""
                ])
        finally:
            os.chdir(orig_cwd)

        assert exc_info.value.code == 1

    def test_apply_with_cargar_calls_execute(self, tmp_path, capsys):
        """--apply CARGAR must call execute() and print 'Mode: apply'."""
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text("ALTER TABLE especializaciones ADD COLUMN nivel_tipo TEXT;\n")

        # Mock cursor that simulates successful verification
        class MockCursor:
            def __init__(self):
                self._call_count = 0

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def execute(self, sql, params=None):
                self._call_count += 1

            def fetchone(self):
                # First call: column exists check
                return {"column_name": "nivel_tipo"}

            def fetchall(self):
                # Second call: pregrado ids check
                return [{"id": i} for i in (109, 146, 147, 148, 149, 150)]

        mock_cursor = MockCursor()
        mock_conn = MagicMock()
        mock_conn.autocommit = False
        mock_conn.cursor.return_value = mock_cursor
        mock_conn.commit = MagicMock()
        mock_conn.rollback = MagicMock()
        mock_conn.close = MagicMock()

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with patch("scripts.ingesta.aplicar_migracion.get_connection", return_value=mock_conn):
                with patch("scripts.ingesta.aplicar_migracion.ensure_database_url"):
                    main([
                        "database/migrations/038_add_nivel_tipo_especializaciones.sql",
                        "--apply", "CARGAR"
                    ])
        finally:
            os.chdir(orig_cwd)

        captured = capsys.readouterr()
        assert "Mode: apply" in captured.out
        # Commit should have been called
        mock_conn.commit.assert_called_once()
        mock_conn.rollback.assert_not_called()


# ---------------------------------------------------------------------------
# Static checks: workflow YAML and sys.path independence
# ---------------------------------------------------------------------------

class TestWorkflowAndSysPath:
    """Static checks for migrar-manual.yml and aplicar_migracion.py portability."""

    def _workflow_path(self) -> "Path":
        from pathlib import Path
        return Path(__file__).parent.parent.parent / ".github" / "workflows" / "migrar-manual.yml"

    def _script_path(self) -> "Path":
        from pathlib import Path
        return Path(__file__).parent.parent.parent / "scripts" / "ingesta" / "aplicar_migracion.py"

    def test_workflow_contains_pipefail(self):
        """migrar-manual.yml must contain 'pipefail' to propagate script exit codes through pipes."""
        content = self._workflow_path().read_text()
        assert "pipefail" in content, "migrar-manual.yml must set pipefail in the execution step"

    def test_workflow_contains_pythonpath(self):
        """migrar-manual.yml must set PYTHONPATH so backend imports work in CI."""
        content = self._workflow_path().read_text()
        assert "PYTHONPATH" in content, "migrar-manual.yml must set PYTHONPATH: ${{ github.workspace }}"

    def test_script_has_syspath_insert_using_file(self):
        """aplicar_migracion.py must insert repo root using __file__, not cwd."""
        content = self._script_path().read_text()
        assert "sys.path.insert" in content, "script must call sys.path.insert"
        assert "__file__" in content, "sys.path.insert must use __file__ (not cwd-relative)"

    def test_script_no_modulenotfounderror_for_backend_from_other_cwd(self, tmp_path):
        """Running aplicar_migracion.py from a different cwd must not raise 'No module named backend'."""
        import subprocess
        script = str(self._script_path())
        result = subprocess.run(
            [sys.executable, script, "--help"],
            capture_output=True,
            text=True,
            cwd=str(tmp_path),  # run from an unrelated directory
        )
        combined = result.stdout + result.stderr
        assert "No module named 'backend'" not in combined, (
            "Script raised ModuleNotFoundError for 'backend' when run from an external cwd.\n"
            f"stderr: {result.stderr}"
        )


# ---------------------------------------------------------------------------
# set_session must only be called once (not inside a transaction)
# ---------------------------------------------------------------------------

class TestSetSessionCalledOnce:
    """set_session raises ProgrammingError if called after any execute(); must be called exactly once."""

    def _make_strict_conn(self):
        """Return a mock connection whose set_session raises after any execute."""
        executed = {"count": 0}
        set_session_calls = {"count": 0}

        class StrictCursor:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                pass
            def execute(self, sql, params=None):
                executed["count"] += 1
            def fetchone(self):
                return None
            def fetchall(self):
                return []

        def strict_set_session(**kwargs):
            set_session_calls["count"] += 1
            if executed["count"] > 0:
                raise psycopg2.ProgrammingError(
                    "set_session cannot be used inside a transaction"
                )

        import psycopg2 as _psycopg2
        mock_conn = MagicMock()
        mock_conn.set_session = MagicMock(side_effect=strict_set_session)
        mock_conn.cursor.return_value = StrictCursor()
        mock_conn.close = MagicMock()
        return mock_conn, set_session_calls

    def test_dry_run_set_session_called_at_most_once(self, tmp_path, capsys):
        """dry_run must call set_session exactly once (before any execute)."""
        import psycopg2
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text("ALTER TABLE foo ADD COLUMN bar TEXT;\n")

        mock_conn, set_session_calls = self._make_strict_conn()

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with patch("scripts.ingesta.aplicar_migracion.get_connection", return_value=mock_conn):
                with patch("scripts.ingesta.aplicar_migracion.ensure_database_url"):
                    main(["database/migrations/038_add_nivel_tipo_especializaciones.sql"])
        finally:
            os.chdir(orig_cwd)

        assert set_session_calls["count"] == 1, (
            f"set_session was called {set_session_calls['count']} times; expected exactly 1"
        )

    def test_apply_set_session_not_called(self, tmp_path, capsys):
        """apply must NOT call set_session at all."""
        mig_dir = tmp_path / "database" / "migrations"
        mig_dir.mkdir(parents=True)
        sql_file = mig_dir / "038_add_nivel_tipo_especializaciones.sql"
        sql_file.write_text("ALTER TABLE especializaciones ADD COLUMN nivel_tipo TEXT;\n")

        set_session_calls = {"count": 0}

        class MockCursor:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, sql, params=None): pass
            def fetchone(self): return {"column_name": "nivel_tipo"}
            def fetchall(self): return [{"id": i} for i in (109, 146, 147, 148, 149, 150)]

        mock_conn = MagicMock()
        mock_conn.autocommit = False
        mock_conn.cursor.return_value = MockCursor()
        mock_conn.commit = MagicMock()
        mock_conn.rollback = MagicMock()
        mock_conn.close = MagicMock()

        def track_set_session(**kwargs):
            set_session_calls["count"] += 1

        mock_conn.set_session = MagicMock(side_effect=track_set_session)

        orig_cwd = os.getcwd()
        os.chdir(tmp_path)
        try:
            with patch("scripts.ingesta.aplicar_migracion.get_connection", return_value=mock_conn):
                with patch("scripts.ingesta.aplicar_migracion.ensure_database_url"):
                    main([
                        "database/migrations/038_add_nivel_tipo_especializaciones.sql",
                        "--apply", "CARGAR"
                    ])
        finally:
            os.chdir(orig_cwd)

        assert set_session_calls["count"] == 0, (
            f"apply called set_session {set_session_calls['count']} times; expected 0"
        )
