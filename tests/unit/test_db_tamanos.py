"""
Unit tests for feat/diag-db-tamanos:
  1. YAML structure of db-tamanos-manual.yml
  2. No write statements in db_tamanos.py
  3. read-only mode enforcement
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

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
        """Only workflow_dispatch — no schedule, push or pull_request."""
        assert set(self.trigger.keys()) == {"workflow_dispatch"}

    def test_no_inputs_required(self):
        """No required inputs — this workflow needs no parameters."""
        dispatch = self.trigger["workflow_dispatch"]
        # Either no inputs key, or empty/None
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
    """db_tamanos.py must not contain any SQL write operations."""

    _FORBIDDEN = re.compile(
        r"\b(INSERT\s+INTO|UPDATE\s+\w|DELETE\s+FROM|VACUUM|ALTER\s+TABLE"
        r"|DROP\s+|CREATE\s+|TRUNCATE\s+|GRANT\s+|REVOKE\s+)",
        re.IGNORECASE,
    )

    _SQL_START = re.compile(
        r"^\s*(SELECT|INSERT|UPDATE|DELETE|SET|SHOW|ALTER|DROP|CREATE|TRUNCATE|VACUUM|GRANT|REVOKE)\b",
        re.IGNORECASE,
    )

    def _get_sql_strings(self) -> list[str]:
        """Extract string literals that look like SQL from the script via AST."""
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source)
        strings = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                # Only check strings that start with a SQL keyword (not docstrings/comments)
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
        """The script must set default_transaction_read_only = on."""
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "default_transaction_read_only" in source
        assert "on" in source.lower()

    def test_verify_readonly_present(self):
        """The script must verify that the read-only setting took effect."""
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        assert "_SQL_VERIFY_READONLY" in source or "SHOW default_transaction_read_only" in source


# ---------------------------------------------------------------------------
# Read-only mode — script sets and verifies the flag
# ---------------------------------------------------------------------------

class TestReadOnlyMode:
    """main() must print 'Mode: read-only' and enforce read-only connection."""

    def _make_mock_conn(self, readonly_value: str = "on") -> MagicMock:
        """Return a mock connection whose cursor responds by SQL type."""
        mock_conn = MagicMock()
        last_sql: list[str] = []

        class _Cursor:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def execute(self, sql, params=None):
                last_sql.clear()
                last_sql.append(sql)
            def fetchall(self):
                sql = last_sql[0] if last_sql else ""
                if "default_transaction_read_only" in sql.upper():
                    return [{"default_transaction_read_only": readonly_value}]
                # db_size query
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB", "db_size_bytes": 100}]
                # Return empty for all other catalog/data queries
                return []

        mock_conn.cursor.return_value = _Cursor()
        return mock_conn

    def test_mode_line_printed_first(self, capsys):
        """'Mode: read-only' must appear in stdout."""
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.diag.db_tamanos import main
        from unittest.mock import mock_open as _mock_open

        mock_conn = self._make_mock_conn("on")

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            main()

        captured = capsys.readouterr()
        assert "Mode: read-only" in captured.out

    def test_mode_line_before_connect(self, capsys):
        """'Mode: read-only' must be printed even if connect() raises."""
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.diag.db_tamanos import main

        with pytest.raises(RuntimeError, match="no db"):
            with patch("scripts.diag.db_tamanos.connect",
                       side_effect=RuntimeError("no db")):
                main()

        captured = capsys.readouterr()
        assert "Mode: read-only" in captured.out

    def test_set_readonly_called_on_connection(self, capsys):
        """The script must execute SET default_transaction_read_only = on."""
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.diag.db_tamanos import main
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
                if "default_transaction_read_only" in sql.upper():
                    return [{"default_transaction_read_only": "on"}]
                if "pg_database_size" in sql:
                    return [{"db_name": "test", "db_size_pretty": "100 MB", "db_size_bytes": 100}]
                return []

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = _TrackingCursor()

        with (
            patch("scripts.diag.db_tamanos.connect", return_value=mock_conn),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            main()

        set_calls = [s for s in executed_sqls if "default_transaction_read_only" in s.lower()]
        assert set_calls, f"SET default_transaction_read_only not found in: {executed_sqls}"
        assert any("on" in s.lower() for s in set_calls)

    def test_exits_nonzero_if_readonly_not_enforced(self, capsys):
        """main() must return 1 if the read-only setting is not confirmed."""
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.diag.db_tamanos import main

        mock_conn = self._make_mock_conn(readonly_value="off")

        with patch("scripts.diag.db_tamanos.connect", return_value=mock_conn):
            result = main()

        assert result == 1
