"""Tests for the --rerun input in homologacion-manual workflow and script."""
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Helpers to build the args list the way the workflow does
# ---------------------------------------------------------------------------

def _build_args(dry_run: bool, rerun: bool) -> list[str]:
    """Mirror the bash logic in homologacion-manual.yml."""
    args = []
    if dry_run:
        args.append("--dry-run")
    else:
        args.append("--yes")
    if rerun:
        args.append("--rerun")
    return args


class TestBuildArgs:
    def test_dry_run_no_rerun(self):
        args = _build_args(dry_run=True, rerun=False)
        assert "--dry-run" in args
        assert "--rerun" not in args
        assert "--yes" not in args

    def test_dry_run_with_rerun(self):
        args = _build_args(dry_run=True, rerun=True)
        assert "--dry-run" in args
        assert "--rerun" in args

    def test_live_no_rerun(self):
        args = _build_args(dry_run=False, rerun=False)
        assert "--yes" in args
        assert "--rerun" not in args
        assert "--dry-run" not in args

    def test_live_with_rerun(self):
        args = _build_args(dry_run=False, rerun=True)
        assert "--yes" in args
        assert "--rerun" in args


class TestWorkflowYAML:
    """Static checks on the workflow file."""

    def _yaml_text(self) -> str:
        path = ROOT / ".github" / "workflows" / "homologacion-manual.yml"
        return path.read_text(encoding="utf-8")

    def test_rerun_input_exists(self):
        assert "rerun:" in self._yaml_text()

    def test_rerun_default_false(self):
        text = self._yaml_text()
        # Find the rerun block and confirm default: false
        idx = text.index("rerun:")
        block = text[idx: idx + 300]
        assert "default: false" in block

    def test_hom_rerun_env_var_set(self):
        assert "HOM_RERUN:" in self._yaml_text()

    def test_rerun_flag_passed_conditionally(self):
        text = self._yaml_text()
        assert 'HOM_RERUN" = "true"' in text
        assert "--rerun" in text

    def test_no_shell_interpolation_of_input(self):
        """Input must be passed via env var, never ${{ }} inside shell commands."""
        text = self._yaml_text()
        # Allow ${{ }} only in env: blocks and if: conditions, not inside run: blocks
        run_blocks = re.findall(r'run:\s*\|(.+?)(?=\n\s{6}\S|\Z)', text, re.DOTALL)
        for block in run_blocks:
            assert "github.event.inputs.rerun" not in block, (
                "rerun input interpolated directly in shell — use env var instead"
            )


class TestScriptRerunLogging:
    """Unit-tests for the rerun logging added to run_job_homologation.run()."""

    def _make_mock_conn(self, rows):
        """Return a mock psycopg2 connection whose cursor fetches `rows`."""
        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.return_value = rows
        cur.fetchone.return_value = {"count": len(rows)}
        conn = MagicMock()
        conn.cursor.return_value = cur
        return conn, cur

    def test_rerun_true_logs_message(self, capsys):
        import logging
        import scripts.run_job_homologation as mod

        rows = [
            {"job_id": 1, "title": "Analista SST", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
        ]
        conn, _ = self._make_mock_conn(rows)

        with patch.object(mod, "_connect", return_value=conn):
            with patch.object(conn.cursor.return_value, "fetchall",
                              side_effect=[rows, [{"id": 10, "nombre": "Especialista SST"}]]):
                with patch.object(conn, "cursor") as mock_cur_ctx:
                    cur = MagicMock()
                    cur.__enter__ = lambda s: s
                    cur.__exit__ = MagicMock(return_value=False)
                    cur.fetchall.side_effect = [
                        rows,
                        [{"id": 10, "nombre": "Especialista SST"}],
                    ]
                    mock_cur_ctx.return_value = cur

                    with patch("logging.Logger.info") as mock_log:
                        mod.run(dry_run=True, rerun=True, limit=None)
                        calls = [str(c) for c in mock_log.call_args_list]
                        assert any("Rerun: true" in c for c in calls)

    def test_rerun_false_logs_message(self):
        import scripts.run_job_homologation as mod

        rows = []
        conn, cur = self._make_mock_conn(rows)

        with patch.object(mod, "_connect", return_value=conn):
            with patch.object(conn, "cursor") as mock_cur_ctx:
                c = MagicMock()
                c.__enter__ = lambda s: s
                c.__exit__ = MagicMock(return_value=False)
                c.fetchall.return_value = rows
                mock_cur_ctx.return_value = c

                with patch("logging.Logger.info") as mock_log:
                    mod.run(dry_run=True, rerun=False, limit=None)
                    calls = [str(c) for c in mock_log.call_args_list]
                    assert any("Rerun: false" in c for c in calls)

    def test_cambios_de_perfil_logged_separately(self):
        """When rerun=True, jobs with perfil_id_actual != perfil_id are listed apart."""
        import scripts.run_job_homologation as mod

        rows = [
            {"job_id": 1, "title": "Gerente Comercial", "perfil_id": 20,
             "perfil_id_actual": 10, "confianza": 0.95},
        ]
        nombres_rows = [
            {"id": 10, "nombre": "Perfil Anterior"},
            {"id": 20, "nombre": "Perfil Nuevo"},
        ]
        conn = MagicMock()
        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.side_effect = [rows, nombres_rows]
        conn.cursor.return_value = cur

        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=True, limit=None)
                calls = [str(c) for c in mock_log.call_args_list]
                # Must log the conflict detail line
                assert any("Perfil Anterior" in c or "cambio de perfil" in c.lower()
                           for c in calls), f"No conflict log found in: {calls}"

    def test_rows_without_perfil_id_actual_key_treated_as_null(self):
        """Rows missing perfil_id_actual (old SQL schema) must not raise KeyError."""
        import scripts.run_job_homologation as mod

        # Rows WITHOUT perfil_id_actual key — simulates old cursor output
        rows = [
            {"job_id": 1, "title": "Analista", "perfil_id": 10, "confianza": 0.9},
        ]
        nombres_rows = [{"id": 10, "nombre": "Perfil A"}]
        conn = MagicMock()
        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.side_effect = [rows, nombres_rows]
        conn.cursor.return_value = cur

        with patch.object(mod, "_connect", return_value=conn):
            # Must not raise KeyError
            mod.run(dry_run=True, rerun=False, limit=None)

    def test_null_to_perfil_counted_separately(self):
        """NULL→perfil and perfil→perfil counts are logged distinctly."""
        import scripts.run_job_homologation as mod

        rows = [
            {"job_id": 1, "title": "Analista A", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
            {"job_id": 2, "title": "Analista B", "perfil_id": 20,
             "perfil_id_actual": 10, "confianza": 0.85},
        ]
        nombres_rows = [
            {"id": 10, "nombre": "Perfil A"},
            {"id": 20, "nombre": "Perfil B"},
        ]
        conn = MagicMock()
        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.side_effect = [rows, nombres_rows]
        conn.cursor.return_value = cur

        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=True, limit=None)
                calls = " ".join(str(c) for c in mock_log.call_args_list)
                assert "Nuevos" in calls or "NULL" in calls
                assert "conflicto" in calls.lower() or "Cambio de perfil" in calls
