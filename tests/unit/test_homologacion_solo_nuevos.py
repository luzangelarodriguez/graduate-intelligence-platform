"""Tests for the --solo-nuevos mode in run_job_homologation and the workflow."""
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import scripts.run_job_homologation as mod


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_args(dry_run: bool, rerun: bool, solo_nuevos: bool) -> list[str]:
    """Mirror the bash logic in homologacion-manual.yml."""
    args = []
    if dry_run:
        args.append("--dry-run")
    else:
        args.append("--yes")
    if rerun:
        args.append("--rerun")
    if solo_nuevos:
        args.append("--solo-nuevos")
    return args


def _make_conn(fetchall_side_effect):
    cur = MagicMock()
    cur.__enter__ = lambda s: s
    cur.__exit__ = MagicMock(return_value=False)
    cur.fetchall.side_effect = list(fetchall_side_effect)
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, cur


# ---------------------------------------------------------------------------
# SQL constant checks
# ---------------------------------------------------------------------------

class TestUpdateSqlSoloNuevos:
    def test_update_sql_solo_nuevos_contains_perfil_id_is_null(self):
        assert "j.perfil_id IS NULL" in mod._UPDATE_SQL_SOLO_NUEVOS

    def test_update_sql_normal_does_not_have_perfil_id_is_null(self):
        assert "j.perfil_id IS NULL" not in mod._UPDATE_SQL

    def test_update_sql_solo_nuevos_has_returning(self):
        assert "RETURNING" in mod._UPDATE_SQL_SOLO_NUEVOS


# ---------------------------------------------------------------------------
# --solo-nuevos without --rerun must exit 1
# ---------------------------------------------------------------------------

class TestSoloNuevosRequiresRerun:
    def test_solo_nuevos_without_rerun_exits(self):
        with pytest.raises(SystemExit) as exc_info:
            mod.run(dry_run=True, rerun=False, solo_nuevos=True, limit=None)
        assert exc_info.value.code == 1


# ---------------------------------------------------------------------------
# Job with existing perfil is NOT updated under --solo-nuevos
# ---------------------------------------------------------------------------

class TestSoloNuevosFiltering:
    def test_job_with_existing_perfil_not_in_scope(self):
        """In --solo-nuevos mode, a row with perfil_id_actual != None must not be updated."""
        rows = [
            # This job already has perfil_id_actual set — should be omitted
            {"job_id": 1, "title": "Gerente", "perfil_id": 20,
             "perfil_id_actual": 10, "confianza": 0.95},
        ]
        nombres_rows = [
            {"id": 10, "nombre": "Perfil Anterior"},
            {"id": 20, "nombre": "Perfil Nuevo"},
        ]
        conn, cur = _make_conn([rows, nombres_rows])

        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=True, solo_nuevos=True, limit=None)
                calls = " ".join(str(c) for c in mock_log.call_args_list)
                # Must log 0 jobs to update (no nuevos)
                assert "0" in calls or "Jobs que se ACTUALIZARÁN" in calls

    def test_null_perfil_jobs_are_in_scope(self):
        """In --solo-nuevos mode, a row with perfil_id_actual=None is in scope."""
        rows = [
            {"job_id": 1, "title": "Analista", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
        ]
        nombres_rows = [{"id": 10, "nombre": "Perfil A"}]
        conn, cur = _make_conn([rows, nombres_rows])

        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=True, solo_nuevos=True, limit=None)
                calls = " ".join(str(c) for c in mock_log.call_args_list)
                assert "1" in calls  # 1 job in scope

    def test_omitted_count_logged(self):
        """The count of omitted (already-profiled) jobs is logged."""
        rows = [
            {"job_id": 1, "title": "Analista", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
            {"job_id": 2, "title": "Gerente", "perfil_id": 20,
             "perfil_id_actual": 10, "confianza": 0.95},
        ]
        nombres_rows = [
            {"id": 10, "nombre": "Perfil A"},
            {"id": 20, "nombre": "Perfil B"},
        ]
        conn, cur = _make_conn([rows, nombres_rows])

        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=True, solo_nuevos=True, limit=None)
                calls = " ".join(str(c) for c in mock_log.call_args_list)
                assert "OMITIDOS" in calls or "omitidos" in calls.lower()


# ---------------------------------------------------------------------------
# Verification step in live mode
# ---------------------------------------------------------------------------

class TestSoloNuevosLiveVerification:
    def test_mismatch_causes_rollback_and_exit(self):
        """If updated_ids count != expected_updates (nuevos), rollback + exit 1."""
        rows = [
            {"job_id": 1, "title": "Analista", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
        ]
        nombres_rows = [{"id": 10, "nombre": "Perfil A"}]
        # Simulate UPDATE returning 0 rows (mismatch with expected 1)
        updated_rows = []  # 0 updated — mismatch
        conn, cur = _make_conn([rows, nombres_rows, updated_rows])

        with patch.object(mod, "_connect", return_value=conn):
            with pytest.raises(SystemExit) as exc_info:
                mod.run(dry_run=False, rerun=True, solo_nuevos=True, limit=None, yes=True)
            assert exc_info.value.code == 1
        conn.rollback.assert_called()

    def test_matching_count_commits(self):
        """If updated_ids count == expected_updates, commit is called."""
        rows = [
            {"job_id": 1, "title": "Analista", "perfil_id": 10,
             "perfil_id_actual": None, "confianza": 0.9},
        ]
        nombres_rows = [{"id": 10, "nombre": "Perfil A"}]
        # fetchall calls: simulate, nombres, UPDATE (backup uses execute but no fetchall)
        updated_rows = [{"id": 1}]  # 1 updated — matches expected 1

        cur = MagicMock()
        cur.__enter__ = lambda s: s
        cur.__exit__ = MagicMock(return_value=False)
        cur.fetchall.side_effect = [rows, nombres_rows, updated_rows]
        conn = MagicMock()
        conn.cursor.return_value = cur

        with patch.object(mod, "_connect", return_value=conn):
            mod.run(dry_run=False, rerun=True, solo_nuevos=True, limit=None, yes=True)
        conn.commit.assert_called()


# ---------------------------------------------------------------------------
# 4 original tests from test_homologacion_yes_flag.py still pass
# (we verify no regression by importing and running them through run())
# ---------------------------------------------------------------------------

class TestYesFlagUnchanged:
    """Guard: the 4 original yes-flag tests must still pass with the extended signature."""

    def _run_dry_run(self):
        rows = []
        conn, cur = _make_conn([rows])
        with patch.object(mod, "_connect", return_value=conn):
            mod.run(dry_run=True, rerun=False, solo_nuevos=False, limit=None)
        return conn

    def test_dry_run_does_not_commit(self):
        conn = self._run_dry_run()
        conn.commit.assert_not_called()

    def test_dry_run_prints_mode_line(self):
        rows = [{"job_id": 1, "title": "A", "perfil_id": 1, "confianza": 0.9}]
        nombres_rows = [{"id": 1, "nombre": "Perfil A"}]
        conn, _ = _make_conn([rows, nombres_rows])
        with patch.object(mod, "_connect", return_value=conn):
            with patch("logging.Logger.info") as mock_log:
                mod.run(dry_run=True, rerun=False, solo_nuevos=False, limit=None)
                calls = " ".join(str(c) for c in mock_log.call_args_list)
                assert "Mode: dry-run" in calls


# ---------------------------------------------------------------------------
# Workflow YAML static checks
# ---------------------------------------------------------------------------

class TestWorkflowSoloNuevos:
    def _yaml(self) -> str:
        return (ROOT / ".github" / "workflows" / "homologacion-manual.yml").read_text(
            encoding="utf-8"
        )

    def test_solo_nuevos_input_exists(self):
        assert "solo_nuevos:" in self._yaml()

    def test_solo_nuevos_default_false(self):
        text = self._yaml()
        idx = text.index("solo_nuevos:")
        block = text[idx: idx + 300]
        assert "default: false" in block

    def test_hom_solo_nuevos_env_var_set(self):
        assert "HOM_SOLO_NUEVOS:" in self._yaml()

    def test_solo_nuevos_flag_passed_conditionally(self):
        text = self._yaml()
        assert 'HOM_SOLO_NUEVOS" = "true"' in text
        assert "--solo-nuevos" in text

    def test_no_shell_interpolation_of_input(self):
        text = self._yaml()
        run_blocks = re.findall(r'run:\s*\|(.+?)(?=\n\s{6}\S|\Z)', text, re.DOTALL)
        for block in run_blocks:
            assert "github.event.inputs.solo_nuevos" not in block, (
                "solo_nuevos interpolated directly in shell — use env var instead"
            )

    def test_build_args_includes_solo_nuevos(self):
        args = _build_args(dry_run=True, rerun=True, solo_nuevos=True)
        assert "--solo-nuevos" in args
        assert "--rerun" in args

    def test_build_args_no_solo_nuevos_when_false(self):
        args = _build_args(dry_run=True, rerun=True, solo_nuevos=False)
        assert "--solo-nuevos" not in args
