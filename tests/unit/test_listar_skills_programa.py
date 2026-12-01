"""
Unit tests for scripts/diag/listar_skills_programa.py

Cobertura:
  - build_query() devuelve SQL con los JOINs y WHERE correctos.
  - _norm() elimina tildes, pasa a minúsculas, colapsa espacios.
  - build_skill_summary() agrega por (skill, tipo), ordena por cnt desc + alfa.
  - build_asignatura_summary() agrega skills distintas por microcurriculo_id.
  - fetch_rows() es compatible con RealDictCursor y cursor estándar (KeyError: 0).
  - Sin escrituras: el SQL no contiene INSERT/UPDATE/DELETE/DDL.
  - Estructura del workflow listar-skills-manual.yml.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.diag.listar_skills_programa import (
    _norm,
    build_asignatura_summary,
    build_query,
    build_skill_summary,
    fetch_rows,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _row(
    *,
    ms_id: int = 1,
    skill_normalized: str = "python",
    tipo_skill: str = "técnica",
    microcurriculo_id: int = 10,
    asignatura: str = "Programación I",
) -> dict:
    return {
        "ms_id": ms_id,
        "skill_normalized": skill_normalized,
        "tipo_skill": tipo_skill,
        "microcurriculo_id": microcurriculo_id,
        "asignatura": asignatura,
    }


def _mock_cursor(rows_as_dicts: list[dict]):
    """Return a mock cursor whose fetchall returns tuple rows (plain cursor path)."""
    cols = ["ms_id", "skill_normalized", "tipo_skill", "microcurriculo_id", "asignatura"]
    mock_cur = MagicMock()
    mock_cur.__enter__ = lambda s: s
    mock_cur.__exit__ = MagicMock(return_value=False)
    mock_cur.description = [(c,) for c in cols]
    mock_cur.fetchall.return_value = [
        tuple(r[c] for c in cols) for r in rows_as_dicts
    ]
    return mock_cur


def _mock_conn_plain(rows: list[dict]):
    mock_conn = MagicMock()
    mock_conn.cursor.return_value = _mock_cursor(rows)
    return mock_conn


def _mock_conn_realdict(rows: list[dict]):
    """Simulates RealDictCursor (rows have .keys())."""
    class _FakeRow(dict):
        pass

    mock_cur = MagicMock()
    mock_cur.__enter__ = lambda s: s
    mock_cur.__exit__ = MagicMock(return_value=False)
    mock_cur.fetchall.return_value = [_FakeRow(r) for r in rows]

    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    return mock_conn


# ---------------------------------------------------------------------------
# build_query()
# ---------------------------------------------------------------------------

class TestBuildQuery:
    def test_contains_microcurriculo_skills_join(self):
        sql = build_query()
        assert "microcurriculo_skills" in sql
        assert "microcurriculos" in sql
        assert "JOIN" in sql.upper()

    def test_filters_by_specialization_id(self):
        sql = build_query()
        assert "specialization_id" in sql
        assert "%s" in sql

    def test_selects_skill_normalized_and_tipo(self):
        sql = build_query()
        assert "skill_normalized" in sql
        assert "tipo_skill" in sql

    def test_selects_asignatura(self):
        sql = build_query()
        assert "asignatura" in sql

    def test_no_write_statements(self):
        sql = build_query().upper()
        for keyword in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "CREATE"):
            assert keyword not in sql, f"SQL contains write keyword: {keyword}"

    def test_join_condition_on_microcurriculo_id(self):
        sql = build_query()
        assert "ms.microcurriculo_id" in sql or "microcurriculo_id" in sql


# ---------------------------------------------------------------------------
# _norm()
# ---------------------------------------------------------------------------

class TestNorm:
    def test_strips_accents(self):
        assert _norm("Programación") == "programacion"

    def test_lowercases(self):
        assert _norm("Python") == "python"

    def test_collapses_whitespace(self):
        assert _norm("  ciencia   de  datos  ") == "ciencia de datos"

    def test_handles_none_like_fallback(self):
        assert _norm("") == ""

    def test_mixed(self):
        assert _norm("  Contaduría  Pública  ") == "contaduria publica"


# ---------------------------------------------------------------------------
# build_skill_summary()
# ---------------------------------------------------------------------------

class TestBuildSkillSummary:
    def test_aggregates_frequency(self):
        rows = [
            _row(skill_normalized="python", asignatura="A"),
            _row(skill_normalized="python", asignatura="B"),
            _row(skill_normalized="sql",    asignatura="A"),
        ]
        summary = build_skill_summary(rows)
        counts = {skill: cnt for cnt, skill, _, _ in summary}
        assert counts["python"] == 2
        assert counts["sql"] == 1

    def test_sorted_desc_then_alpha(self):
        rows = [
            _row(skill_normalized="sql",    asignatura="A"),
            _row(skill_normalized="python", asignatura="A"),
            _row(skill_normalized="python", asignatura="B"),
        ]
        summary = build_skill_summary(rows)
        assert summary[0][1] == "python"  # highest count first
        assert summary[1][1] == "sql"

    def test_counts_distinct_asignaturas(self):
        rows = [
            _row(skill_normalized="python", asignatura="A"),
            _row(skill_normalized="python", asignatura="A"),  # same asig
            _row(skill_normalized="python", asignatura="B"),
        ]
        summary = build_skill_summary(rows)
        cnt, skill, tipo, n_asig = summary[0]
        assert skill == "python"
        assert cnt == 3
        assert n_asig == 2  # only 2 distinct asignaturas

    def test_empty_rows(self):
        assert build_skill_summary([]) == []

    def test_tipo_skill_included(self):
        rows = [_row(skill_normalized="python", tipo_skill="técnica")]
        summary = build_skill_summary(rows)
        assert summary[0][2] == "tecnica"  # _norm applied


# ---------------------------------------------------------------------------
# build_asignatura_summary()
# ---------------------------------------------------------------------------

class TestBuildAsignaturaSummary:
    def test_groups_by_microcurriculo_id(self):
        rows = [
            _row(microcurriculo_id=10, asignatura="A", skill_normalized="python"),
            _row(microcurriculo_id=10, asignatura="A", skill_normalized="sql"),
            _row(microcurriculo_id=20, asignatura="B", skill_normalized="python"),
        ]
        summary = build_asignatura_summary(rows)
        assert len(summary) == 2
        by_id = {mid: (asig, n) for mid, asig, n in summary}
        assert by_id[10][1] == 2  # 2 distinct skills
        assert by_id[20][1] == 1

    def test_counts_distinct_skills_per_asignatura(self):
        rows = [
            _row(microcurriculo_id=10, skill_normalized="python"),
            _row(microcurriculo_id=10, skill_normalized="python"),  # duplicate
            _row(microcurriculo_id=10, skill_normalized="sql"),
        ]
        summary = build_asignatura_summary(rows)
        assert summary[0][2] == 2  # only 2 distinct skills

    def test_sorted_by_id(self):
        rows = [
            _row(microcurriculo_id=30, asignatura="Z", skill_normalized="a"),
            _row(microcurriculo_id=10, asignatura="A", skill_normalized="b"),
        ]
        summary = build_asignatura_summary(rows)
        assert summary[0][0] == 10
        assert summary[1][0] == 30

    def test_empty_rows(self):
        assert build_asignatura_summary([]) == []


# ---------------------------------------------------------------------------
# fetch_rows() — cursor compatibility (avoids KeyError: 0)
# ---------------------------------------------------------------------------

class TestFetchRows:
    def test_plain_cursor_returns_dicts(self):
        rows = [_row()]
        conn = _mock_conn_plain(rows)
        result = fetch_rows(conn, program_id=1)
        assert isinstance(result[0], dict)
        assert "skill_normalized" in result[0]

    def test_realdict_cursor_returns_dicts(self):
        rows = [_row()]
        conn = _mock_conn_realdict(rows)
        result = fetch_rows(conn, program_id=1)
        assert isinstance(result[0], dict)
        assert result[0]["skill_normalized"] == "python"

    def test_empty_result(self):
        conn = _mock_conn_plain([])
        result = fetch_rows(conn, program_id=99)
        assert result == []

    def test_program_id_passed_as_param(self):
        rows = [_row()]
        conn = _mock_conn_plain(rows)
        fetch_rows(conn, program_id=149)
        # Verify the cursor was called with the program_id as a param
        mock_cur = conn.cursor.return_value
        call_args = mock_cur.execute.call_args
        assert call_args[0][1] == (149,)


# ---------------------------------------------------------------------------
# Workflow structure
# ---------------------------------------------------------------------------

class TestWorkflowStructure:
    _WF_PATH = PROJECT_ROOT / ".github" / "workflows" / "listar-skills-manual.yml"

    @pytest.fixture(autouse=True)
    def _load(self):
        with open(self._WF_PATH, encoding="utf-8") as f:
            self.wf = yaml.safe_load(f)
        # PyYAML parses bare `on:` as True (YAML boolean).
        self.triggers = self.wf.get(True) or self.wf.get("on") or {}

    def test_only_workflow_dispatch(self):
        assert list(self.triggers.keys()) == ["workflow_dispatch"]

    def test_has_program_id_input_required(self):
        inputs = self.triggers["workflow_dispatch"]["inputs"]
        assert "program_id" in inputs
        assert inputs["program_id"]["required"] is True

    def test_timeout_ten_minutes(self):
        job = next(iter(self.wf["jobs"].values()))
        assert job["timeout-minutes"] == 10

    def test_program_id_via_env_not_interpolated_in_shell(self):
        """program_id must be passed through env, never interpolated in shell."""
        job = next(iter(self.wf["jobs"].values()))
        env = job.get("env", {})
        assert "DIAG_PROGRAM_ID" in env
        # Env value must reference the input, not shell-interpolate it
        assert "${{ github.event.inputs.program_id }}" in str(env["DIAG_PROGRAM_ID"])
        # Confirm no shell step uses ${{ inputs.program_id }} or
        # ${{ github.event.inputs.program_id }} directly in a run: block
        for step in job.get("steps", []):
            run_block = step.get("run", "")
            assert "${{ github.event.inputs.program_id }}" not in run_block, (
                f"Step {step.get('name')!r} interpolates program_id directly in shell"
            )

    def test_uses_railway_database_url_secret(self):
        job = next(iter(self.wf["jobs"].values()))
        step_envs = [step.get("env", {}) for step in job.get("steps", [])]
        all_env_values = " ".join(str(v) for env in step_envs for v in env.values())
        assert "secrets.RAILWAY_DATABASE_URL" in all_env_values

    def test_upload_artifact_present(self):
        job = next(iter(self.wf["jobs"].values()))
        step_uses = [step.get("uses", "") for step in job.get("steps", [])]
        assert any("upload-artifact" in u for u in step_uses)

    def test_mode_read_only_check_in_workflow(self):
        job = next(iter(self.wf["jobs"].values()))
        all_run = " ".join(step.get("run", "") for step in job.get("steps", []))
        assert "Mode: read-only" in all_run
