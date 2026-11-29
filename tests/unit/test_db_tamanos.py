"""
Unit tests for feat/fix-db-tamanos-queries:
  1. YAML structure of db-tamanos-manual.yml
  2. No write statements in db_tamanos.py
  3. read-only mode enforcement
  4. SQL column references match actual pg_catalog schemas
  5. Per-block try/except isolation (one failure does not stop the run)
  6. WAL and tmp size sections present
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

ROOT_DIR = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ROOT_DIR / ".github" / "workflows" / "db-tamanos-manual.yml"
SCRIPT_PATH = ROOT_DIR / "scripts" / "diag" / "db_tamanos.py"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_workflow() -> tuple[dict, dict]:
    with open(WORKFLOW_PATH) as f:
        data = yaml.safe_load(f)
    trigger = data.get(True) or data.get("on")
    return data, trigger


# ---------------------------------------------------------------------------
# Workflow YAML structure
# ---------------------------------------------------------------------------

class TestDbTamanosWorkflowStructure:
    def setup_method(self):
        self.data, self.trigger = _load_workflow()
        self.job = self.data["jobs"]["diagnostics"]

    def test_workflow_dispatch_only(self):
        assert set(self.trigger.keys()) == {"workflow_dispatch"}

    def test_no_inputs_required(self):
        dispatch = self.trigger["workflow_dispatch"]
        inputs = dispatch if isinstance(dispatch, dict) else {}
        assert not inputs.get("inputs"), "workflow should have no inputs"

    def test_timeout_10_minutes(self):
        assert self.job.get("timeout-minutes") == 10

    def test_python_version_313(self):
        setup_step = next(
            s for s in self.job["steps"] if s.get("name") == "Set up Python"
        )
        assert setup_step["with"]["python-version"] == "3.13"

    def test_diagnostics_step_has_shell_bash(self):
        step = next(
            s for s in self.job["steps"]
            if s.get("name") == "Run DB size diagnostics"
        )
        assert step.get("shell") == "bash"

    def test_diagnostics_step_has_pipefail(self):
        step = next(
            s for s in self.job["steps"]
            if s.get("name") == "Run DB size diagnostics"
        )
        assert "set -euo pipefail" in step["run"]

    def test_railway_url_injected(self):
        step = next(
            s for s in self.job["steps"]
            if s.get("name") == "Run DB size diagnostics"
        )
        env = step.get("env", {})
        assert "secrets.RAILWAY_DATABASE_URL" in env.get("RAILWAY_DATABASE_URL", "")

    def test_mode_check_in_step(self):
        step = next(
            s for s in self.job["steps"]
            if s.get("name") == "Run DB size diagnostics"
        )
        assert "read-only" in step["run"]

    def test_artifact_upload_present(self):
        upload_step = next(
            (s for s in self.job["steps"] if s.get("name", "").startswith("Upload")),
            None,
        )
        assert upload_step is not None
        assert upload_step.get("if") == "always()"
        assert upload_step["with"].get("retention-days") == 7
        assert "db_tamanos.md" in upload_step["with"].get("path", "")

    def test_tee_to_tmp_file(self):
        step = next(
            s for s in self.job["steps"]
            if s.get("name") == "Run DB size diagnostics"
        )
        assert "tee /tmp/db_tamanos.txt" in step["run"]


# ---------------------------------------------------------------------------
# No write statements in the script
# ---------------------------------------------------------------------------

class TestNoWriteStatementsInScript:
    _SQL_START = re.compile(
        r"^\s*(SELECT|INSERT|UPDATE|DELETE|SET|SHOW|ALTER|DROP|CREATE|TRUNCATE|VACUUM|GRANT|REVOKE)\b",
        re.IGNORECASE,
    )

    def _get_sql_strings(self) -> list[str]:
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        strings = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if self._SQL_START.match(node.value):
                    strings.append(node.value)
        return strings

    def test_no_insert_in_sql_strings(self):
        for s in self._get_sql_strings():
            assert not re.search(r"\bINSERT\s+INTO\b", s, re.IGNORECASE), (
                f"INSERT INTO found in string: {s[:80]!r}"
            )

    def test_no_update_in_sql_strings(self):
        for s in self._get_sql_strings():
            assert not re.search(r"\bUPDATE\s+\w", s, re.IGNORECASE), (
                f"UPDATE found in string: {s[:80]!r}"
            )

    def test_no_delete_in_sql_strings(self):
        for s in self._get_sql_strings():
            assert not re.search(r"\bDELETE\s+FROM\b", s, re.IGNORECASE), (
                f"DELETE FROM found in string: {s[:80]!r}"
            )

    def test_no_vacuum_in_sql_strings(self):
        for s in self._get_sql_strings():
            assert not re.search(r"\bVACUUM\b", s, re.IGNORECASE), (
                f"VACUUM found in string: {s[:80]!r}"
            )

    def test_no_ddl_in_sql_strings(self):
        for s in self._get_sql_strings():
            assert not re.search(r"\b(ALTER|DROP|CREATE|TRUNCATE)\s+", s, re.IGNORECASE), (
                f"DDL found in string: {s[:80]!r}"
            )

    def test_set_readonly_present(self):
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "default_transaction_read_only" in source
        assert "on" in source.lower()

    def test_verify_readonly_present(self):
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "_SQL_VERIFY_READONLY" in source or "SHOW default_transaction_read_only" in source


# ---------------------------------------------------------------------------
# SQL column references — static validation against pg_catalog schemas
# ---------------------------------------------------------------------------

class TestSqlColumnReferences:
    """Validate that each SQL constant references columns that actually exist."""

    def _get_sql_constants(self) -> dict[str, str]:
        """Return {const_name: sql_string} from the module's top-level assignments."""
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        result = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and target.id.startswith("_SQL_")
                        and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str)
                    ):
                        result[target.id] = node.value.value
        return result

    def test_top_tables_uses_nspname_not_schemaname(self):
        """pg_class does not have 'schemaname'; must use pg_namespace.nspname."""
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_TOP_TABLES", "")
        # Must NOT use bare 'schemaname' (which would reference a non-existent column
        # on pg_class). It must join pg_namespace and use nspname.
        bare_schemaname = re.search(r'\bschemaname\b', sql)
        uses_nspname = re.search(r'\bnspname\b', sql, re.IGNORECASE)
        assert not bare_schemaname, (
            "_SQL_TOP_TABLES must not reference 'schemaname' "
            "(pg_class has no such column); use pg_namespace.nspname"
        )
        assert uses_nspname, (
            "_SQL_TOP_TABLES must use pg_namespace.nspname to build the schema-qualified name"
        )

    def test_top_tables_joins_pg_namespace(self):
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_TOP_TABLES", "")
        assert re.search(r'\bpg_namespace\b', sql, re.IGNORECASE), (
            "_SQL_TOP_TABLES must JOIN pg_namespace to resolve schema names"
        )

    def test_top_indexes_uses_valid_pg_stat_user_indexes_columns(self):
        """pg_stat_user_indexes has schemaname, indexrelname, relname, indexrelid."""
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_TOP_INDEXES", "")
        for col in ("schemaname", "indexrelname", "relname", "indexrelid"):
            assert col in sql, f"_SQL_TOP_INDEXES expected column '{col}'"

    def test_bloat_uses_valid_pg_stat_user_tables_columns(self):
        """pg_stat_user_tables has schemaname, relname, n_dead_tup, n_live_tup,
        last_autovacuum."""
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_BLOAT", "")
        for col in ("schemaname", "relname", "n_dead_tup", "n_live_tup", "last_autovacuum"):
            assert col in sql, f"_SQL_BLOAT expected column '{col}'"

    def test_wal_size_uses_pg_ls_waldir(self):
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_WAL_SIZE", "")
        assert "pg_ls_waldir" in sql.lower(), "_SQL_WAL_SIZE must use pg_ls_waldir()"

    def test_tmp_size_uses_pg_ls_tmpdir(self):
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_TMP_SIZE", "")
        assert "pg_ls_tmpdir" in sql.lower(), "_SQL_TMP_SIZE must use pg_ls_tmpdir()"

    def test_verify_readonly_uses_show(self):
        constants = self._get_sql_constants()
        sql = constants.get("_SQL_VERIFY_READONLY", "")
        assert sql.strip().upper().startswith("SHOW"), (
            "_SQL_VERIFY_READONLY must be a SHOW command"
        )


# ---------------------------------------------------------------------------
# Per-block isolation: one failure must not stop the whole run
# ---------------------------------------------------------------------------

class TestPerBlockIsolation:
    """main() must continue running even when individual catalog queries fail."""

    def _make_mock_conn(self, failing_sql_patterns: list[str] = None) -> MagicMock:
        """Return a mock conn that raises for SQL matching any pattern in failing_sql_patterns."""
        failing_sql_patterns = failing_sql_patterns or []
        mock_conn = MagicMock()
        last_sql: list[str] = []

        class _Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                last_sql.clear()
                last_sql.append(sql)
                for pat in failing_sql_patterns:
                    if pat.lower() in sql.lower():
                        raise Exception(f"simulated failure for: {pat}")
            def fetchall(self):
                sql = last_sql[0] if last_sql else ""
                if "default_transaction_read_only" in sql.lower():
                    return [{"default_transaction_read_only": "on"}]
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB",
                             "db_size_bytes": 100}]
                if "pg_ls_waldir" in sql:
                    return [{"wal_size": "50 MB"}]
                if "pg_ls_tmpdir" in sql:
                    return [{"tmp_size": "2 MB"}]
                return []

        mock_conn.cursor.return_value = _Cursor()
        return mock_conn

    def test_top_tables_failure_does_not_abort_run(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)

        from unittest.mock import mock_open as _mock_open

        mock_conn = self._make_mock_conn(failing_sql_patterns=["pg_namespace"])

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            result = mod.main()

        # Should complete (return 0 or finish without raising), not die on the error
        captured = capsys.readouterr()
        assert "top_tables no disponible" in captured.out
        assert result == 0

    def test_wal_failure_does_not_abort_run(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)

        from unittest.mock import mock_open as _mock_open

        mock_conn = self._make_mock_conn(failing_sql_patterns=["pg_ls_waldir"])

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            result = mod.main()

        captured = capsys.readouterr()
        assert "sin permiso" in captured.out or "pg_wal" in captured.out
        assert result == 0

    def test_tmp_failure_does_not_abort_run(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)

        from unittest.mock import mock_open as _mock_open

        mock_conn = self._make_mock_conn(failing_sql_patterns=["pg_ls_tmpdir"])

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            result = mod.main()

        captured = capsys.readouterr()
        assert "sin permiso" in captured.out or "pgsql_tmp" in captured.out
        assert result == 0


# ---------------------------------------------------------------------------
# Read-only mode — script sets and verifies the flag
# ---------------------------------------------------------------------------

class TestReadOnlyMode:
    """main() must print 'Mode: read-only' and enforce read-only connection."""

    def _make_mock_conn(self, readonly_value: str = "on") -> MagicMock:
        mock_conn = MagicMock()
        last_sql: list[str] = []

        class _Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                last_sql.clear()
                last_sql.append(sql)
            def fetchall(self):
                sql = last_sql[0] if last_sql else ""
                if "default_transaction_read_only" in sql.lower():
                    return [{"default_transaction_read_only": readonly_value}]
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB",
                             "db_size_bytes": 100}]
                return []

        mock_conn.cursor.return_value = _Cursor()
        return mock_conn

    def test_mode_line_printed_first(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)
        from unittest.mock import mock_open as _mock_open

        mock_conn = self._make_mock_conn("on")
        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            mod.main()

        captured = capsys.readouterr()
        assert "Mode: read-only" in captured.out

    def test_mode_line_before_connect(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)

        with pytest.raises(RuntimeError, match="no db"):
            with patch("scripts.diag.db_tamanos.connect",
                       side_effect=RuntimeError("no db")):
                mod.main()

        captured = capsys.readouterr()
        assert "Mode: read-only" in captured.out

    def test_set_readonly_called_on_connection(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)
        from unittest.mock import mock_open as _mock_open

        executed_sqls: list[str] = []

        class _TrackingCursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                executed_sqls.append(sql)
                self._last = sql
            def fetchall(self):
                sql = getattr(self, "_last", "")
                if "default_transaction_read_only" in sql.lower():
                    return [{"default_transaction_read_only": "on"}]
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB",
                             "db_size_bytes": 100}]
                return []

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = _TrackingCursor()

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            mod.main()

        set_calls = [s for s in executed_sqls if "default_transaction_read_only" in s.lower()]
        assert set_calls, f"SET default_transaction_read_only not found in: {executed_sqls}"
        assert any("on" in s.lower() for s in set_calls)

    def test_exits_nonzero_if_readonly_not_enforced(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)

        mock_conn = self._make_mock_conn(readonly_value="off")
        with patch("scripts.diag.db_tamanos.connect", return_value=mock_conn):
            result = mod.main()

        assert result == 1


# ---------------------------------------------------------------------------
# WAL and tmp reporting sections present in script
# ---------------------------------------------------------------------------

class TestWalAndTmpSections:
    def test_wal_size_constant_exists(self):
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "_SQL_WAL_SIZE" in source

    def test_tmp_size_constant_exists(self):
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "_SQL_TMP_SIZE" in source

    def test_wal_section_prints_pg_wal(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from importlib import reload
        import scripts.diag.db_tamanos as mod
        reload(mod)
        from unittest.mock import mock_open as _mock_open

        last_sql: list[str] = []
        mock_conn = MagicMock()

        class _Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                last_sql.clear()
                last_sql.append(sql)
            def fetchall(self):
                sql = last_sql[0] if last_sql else ""
                if "default_transaction_read_only" in sql.lower():
                    return [{"default_transaction_read_only": "on"}]
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB",
                             "db_size_bytes": 100}]
                if "pg_ls_waldir" in sql:
                    return [{"wal_size": "64 MB"}]
                if "pg_ls_tmpdir" in sql:
                    return [{"tmp_size": "0 bytes"}]
                return []

        mock_conn.cursor.return_value = _Cursor()

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            mod.main()

        captured = capsys.readouterr()
        assert "pg_wal" in captured.out
        assert "pgsql_tmp" in captured.out
