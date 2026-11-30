"""
Unit tests for scripts/ingesta/depurar_skills_programa.py

Cobertura:
  - Parseo y normalización del keep-file
  - Clasificación de filas (keep vs delete)
  - Límites de seguridad (<20 skills a conservar, >90% borrado)
  - SQL solo toca microcurriculo_skills filtrado por specialization_id
  - fetch_rows compatible con RealDictCursor y cursor estándar
  - Respaldo escrito ANTES del DELETE
  - Verificación del conteo ANTES del commit (dentro de la transacción)
  - Rollback cuando el conteo no coincide
  - run() en modo ensayo no llama a connect()
  - Estructura del workflow depurar-skills-manual.yml
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ingesta.depurar_skills_programa import (
    _norm,
    check_safety,
    classify,
    fetch_rows,
    load_keep_set,
    write_backup,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _row(id_: int, skill_normalized: str, microcurriculo_id: int = 1, skill_original: str | None = None) -> dict:
    return {"id": id_, "skill_normalized": skill_normalized, "microcurriculo_id": microcurriculo_id, "skill_original": skill_original or skill_normalized}


def _make_mock_conn(rows: list[dict]):
    """Return a mock connection whose cursor returns `rows` on fetchall."""
    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_cur.__enter__ = lambda s: s
    mock_cur.__exit__ = MagicMock(return_value=False)
    mock_cur.description = [("id",), ("skill_normalized",), ("microcurriculo_id",)]
    mock_cur.fetchall.return_value = [
        (r["id"], r["skill_normalized"], r["microcurriculo_id"]) for r in rows
    ]
    mock_conn.cursor.return_value = mock_cur
    return mock_conn, mock_cur


# ---------------------------------------------------------------------------
# Normalización
# ---------------------------------------------------------------------------

class TestNorm:
    def test_lowercase(self):
        assert _norm("Logística") == "logistica"

    def test_strips_accents(self):
        assert _norm("gestión aduanera") == "gestion aduanera"

    def test_collapse_whitespace(self):
        # _norm colapsa espacios múltiples a uno solo
        assert _norm("  inco  terms  ") == "inco terms"

    def test_empty_string(self):
        assert _norm("") == ""

    def test_already_normalized(self):
        assert _norm("incoterms") == "incoterms"


# ---------------------------------------------------------------------------
# Carga del keep-file
# ---------------------------------------------------------------------------

class TestLoadKeepSet:
    def test_loads_71_skills(self):
        keep = PROJECT_ROOT / "scripts" / "ingesta" / "keep_skills_147.txt"
        result = load_keep_set(keep)
        assert len(result) == 71

    def test_all_entries_normalized(self, tmp_path):
        f = tmp_path / "keep.txt"
        f.write_text("Logística\nGestión Aduanera\n", encoding="utf-8")
        result = load_keep_set(f)
        assert "logistica" in result
        assert "gestion aduanera" in result

    def test_blank_lines_ignored(self, tmp_path):
        f = tmp_path / "keep.txt"
        f.write_text("\naduanas\n\nlogistica\n\n", encoding="utf-8")
        assert load_keep_set(f) == {"aduanas", "logistica"}

    def test_empty_file_raises(self, tmp_path):
        f = tmp_path / "empty.txt"
        f.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="vacío"):
            load_keep_set(f)

    def test_whitespace_only_raises(self, tmp_path):
        f = tmp_path / "ws.txt"
        f.write_text("   \n  \n", encoding="utf-8")
        with pytest.raises(ValueError, match="vacío"):
            load_keep_set(f)


# ---------------------------------------------------------------------------
# Clasificación
# ---------------------------------------------------------------------------

class TestClassify:
    def test_separates_keep_and_delete(self):
        rows = [_row(1, "aduanas"), _row(2, "unknown_skill")]
        keep_set = {"aduanas"}
        to_keep, to_delete = classify(rows, keep_set)
        assert len(to_keep) == 1 and to_keep[0]["id"] == 1
        assert len(to_delete) == 1 and to_delete[0]["id"] == 2

    def test_case_insensitive_match(self):
        rows = [_row(1, "LOGÍSTICA"), _row(2, "otro")]
        keep_set = {"logistica"}
        to_keep, to_delete = classify(rows, keep_set)
        assert len(to_keep) == 1

    def test_all_keep(self):
        rows = [_row(1, "aduanas"), _row(2, "logistica")]
        to_keep, to_delete = classify(rows, {"aduanas", "logistica"})
        assert len(to_keep) == 2 and len(to_delete) == 0

    def test_all_delete(self):
        rows = [_row(1, "foo"), _row(2, "bar")]
        to_keep, to_delete = classify(rows, {"aduanas"})
        assert len(to_keep) == 0 and len(to_delete) == 2

    def test_empty_rows(self):
        to_keep, to_delete = classify([], {"aduanas"})
        assert to_keep == [] and to_delete == []


# ---------------------------------------------------------------------------
# Límites de seguridad
# ---------------------------------------------------------------------------

class TestCheckSafety:
    def test_ok(self):
        assert check_safety(n_keep=50, n_delete=50, total=100) is None

    def test_ok_at_boundaries(self):
        assert check_safety(n_keep=20, n_delete=79, total=99) is None

    def test_less_than_20_keep_fails(self):
        err = check_safety(n_keep=19, n_delete=81, total=100)
        assert err is not None
        assert "19" in err

    def test_exactly_20_keep_ok(self):
        assert check_safety(n_keep=20, n_delete=80, total=100) is None

    def test_90_1_pct_delete_fails(self):
        # n_keep>=20 pasa el primer umbral; >90% borrado activa el segundo
        err = check_safety(n_keep=20, n_delete=181, total=201)
        assert err is not None
        assert "90" in err

    def test_exactly_90_pct_ok(self):
        # 900 de 1000 = 90% → no supera el límite (> 90%), debe pasar
        assert check_safety(n_keep=100, n_delete=900, total=1000) is None

    def test_very_high_pct_fails(self):
        # n_keep=1 < 20 ya falla por el primer umbral
        err = check_safety(n_keep=1, n_delete=999, total=1000)
        assert err is not None

    def test_zero_total_no_crash(self):
        assert check_safety(n_keep=0, n_delete=0, total=0) is not None  # 0 < 20


# ---------------------------------------------------------------------------
# SQL — solo toca microcurriculo_skills filtrado por specialization_id
# ---------------------------------------------------------------------------

class TestFetchRowsSQL:
    def test_query_joins_microcurriculos_and_filters_by_specialization_id(self):
        cur = MagicMock()
        cur.description = [("id",), ("skill_normalized",), ("microcurriculo_id",)]
        cur.fetchall.return_value = [(1, "aduanas", 10)]

        fetch_rows(cur, program_id=147)

        sql_called = cur.execute.call_args[0][0]
        params = cur.execute.call_args[0][1]

        assert "microcurriculo_skills" in sql_called
        assert "microcurriculos" in sql_called
        assert "specialization_id" in sql_called
        assert params == (147,)

    def test_does_not_touch_other_tables(self):
        cur = MagicMock()
        cur.description = [("id",), ("skill_normalized",)]
        cur.fetchall.return_value = []

        fetch_rows(cur, program_id=1)
        sql_called = cur.execute.call_args[0][0].lower()

        for forbidden in ("especializaciones", "asignaturas", "embeddings"):
            assert forbidden not in sql_called

    def test_returns_dicts_with_tuple_rows(self):
        """Plain cursor (tuples) → dicts using cur.description."""
        cur = MagicMock()
        cur.description = [("id",), ("skill_normalized",), ("microcurriculo_id",)]
        cur.fetchall.return_value = [(42, "logistica", 7)]

        rows = fetch_rows(cur, 147)
        assert rows == [{"id": 42, "skill_normalized": "logistica", "microcurriculo_id": 7}]

    def test_returns_dicts_with_realdict_rows(self):
        """RealDictCursor rows (have .keys()) → dict() directly."""
        cur = MagicMock()
        fake_row = MagicMock()
        fake_row.keys.return_value = ["id", "skill_normalized"]
        # dict(fake_row) would just call fake_row.keys() — simulate a real dict
        actual_dict = {"id": 99, "skill_normalized": "aduanas"}
        cur.fetchall.return_value = [actual_dict]  # real dict has .keys()

        rows = fetch_rows(cur, 147)
        assert rows == [{"id": 99, "skill_normalized": "aduanas"}]

    def test_empty_result(self):
        cur = MagicMock()
        cur.fetchall.return_value = []
        assert fetch_rows(cur, 147) == []


# ---------------------------------------------------------------------------
# Respaldo escrito ANTES del borrado
# ---------------------------------------------------------------------------

class TestWriteBackup:
    def test_creates_json_file(self, tmp_path):
        rows = [_row(1, "foo"), _row(2, "bar")]
        path = write_backup(rows, tmp_path, program_id=147)
        assert path.exists()
        data = json.loads(path.read_text())
        assert data["program_id"] == 147
        assert len(data["deleted_rows"]) == 2

    def test_backup_contains_all_row_data(self, tmp_path):
        row = {"id": 99, "skill_normalized": "aduanas", "microcurriculo_id": 5, "extra": "val"}
        path = write_backup([row], tmp_path, program_id=147)
        data = json.loads(path.read_text())
        saved = data["deleted_rows"][0]
        assert saved["id"] == 99
        assert saved["extra"] == "val"


# ---------------------------------------------------------------------------
# Integración: backup antes de DELETE, verificación antes del commit
# ---------------------------------------------------------------------------

class TestRunLiveMode:
    def _keep_file(self, tmp_path: Path, n: int = 25) -> Path:
        f = tmp_path / "keep.txt"
        f.write_text("\n".join(f"skill_{i}" for i in range(n)), encoding="utf-8")
        return f

    def _rows_keep(self, n: int = 25) -> list[dict]:
        return [_row(i, f"skill_{i}") for i in range(n)]

    def _rows_delete(self, n: int = 5) -> list[dict]:
        return [_row(100 + i, f"borrar_{i}") for i in range(n)]

    def test_backup_created_before_delete(self, tmp_path):
        """run() en modo live escribe el respaldo antes de llamar al DELETE."""
        keep_file = self._keep_file(tmp_path)
        rows_all = self._rows_keep() + self._rows_delete()
        rows_after = self._rows_keep()

        call_order: list[str] = []

        conn1, _ = _make_mock_conn(rows_all)
        # conn2 returns rows_after on fetchall (correct count → commit)
        conn2, cur2 = _make_mock_conn(rows_after)

        from scripts.ingesta import depurar_skills_programa as mod

        orig_write_backup = write_backup

        def fake_write_backup(rows, bdir, program_id):
            call_order.append("backup")
            return orig_write_backup(rows, bdir, program_id)

        def fake_execute(sql, params=()):
            if "DELETE" in sql:
                call_order.append("delete")

        cur2.execute.side_effect = fake_execute
        # fetchall still returns rows_after (set above); execute side_effect doesn't touch it

        with (
            patch.object(mod, "connect", side_effect=[conn1, conn2]),
            patch.object(mod, "write_backup", side_effect=fake_write_backup),
        ):
            result = mod.run(
                program_id=147,
                keep_file=keep_file,
                apply=True,
                backup_dir=tmp_path,
            )

        assert result == 0
        assert "backup" in call_order
        backup_idx = call_order.index("backup")
        delete_idx = next(
            (i for i, v in enumerate(call_order) if v == "delete"), len(call_order)
        )
        assert backup_idx < delete_idx, "El respaldo debe escribirse ANTES del DELETE"

    def test_verification_before_commit(self, tmp_path):
        """La verificación del conteo ocurre antes del commit."""
        keep_file = self._keep_file(tmp_path)
        rows_all = self._rows_keep() + self._rows_delete()
        rows_after = self._rows_keep()

        call_order: list[str] = []

        conn1, _ = _make_mock_conn(rows_all)
        conn2, cur2 = _make_mock_conn(rows_after)

        def track_execute(sql, params=()):
            if "DELETE" in sql:
                call_order.append("delete")
            elif "SELECT" in sql:
                call_order.append("select_after_delete")

        def track_commit():
            call_order.append("commit")

        cur2.execute.side_effect = track_execute
        conn2.commit.side_effect = track_commit

        from scripts.ingesta import depurar_skills_programa as mod

        with patch.object(mod, "connect", side_effect=[conn1, conn2]):
            result = mod.run(
                program_id=147,
                keep_file=keep_file,
                apply=True,
                backup_dir=tmp_path,
            )

        assert result == 0
        assert "select_after_delete" in call_order
        assert "commit" in call_order
        select_idx = call_order.index("select_after_delete")
        commit_idx = call_order.index("commit")
        assert select_idx < commit_idx, "La verificación debe ocurrir ANTES del commit"

    def test_rollback_when_count_mismatch(self, tmp_path):
        """run() hace rollback y retorna 1 si el conteo post-DELETE no coincide."""
        keep_file = self._keep_file(tmp_path)
        rows_all = self._rows_keep() + self._rows_delete()
        # Simulate wrong count: 1 extra row survives (ghost_skill)
        rows_wrong = self._rows_keep() + [_row(999, "ghost_skill")]

        conn1, _ = _make_mock_conn(rows_all)
        conn2, _ = _make_mock_conn(rows_wrong)

        from scripts.ingesta import depurar_skills_programa as mod

        with patch.object(mod, "connect", side_effect=[conn1, conn2]):
            result = mod.run(
                program_id=147,
                keep_file=keep_file,
                apply=True,
                backup_dir=tmp_path,
            )

        assert result == 1, "Debe retornar exit code 1 cuando el conteo no coincide"
        conn2.rollback.assert_called_once()
        conn2.commit.assert_not_called()

    def test_dry_run_does_not_call_connect_twice(self, tmp_path):
        """En modo ensayo solo se hace la lectura inicial (un connect()), sin backup ni DELETE."""
        keep_file = self._keep_file(tmp_path)
        rows_all = self._rows_keep() + self._rows_delete()

        conn1, _ = _make_mock_conn(rows_all)

        from scripts.ingesta import depurar_skills_programa as mod

        backup_calls: list = []

        with (
            patch.object(mod, "connect", side_effect=[conn1]) as mock_connect,
            patch.object(mod, "write_backup", side_effect=lambda *a, **kw: backup_calls.append(a)),
        ):
            result = mod.run(
                program_id=147,
                keep_file=keep_file,
                apply=False,
                backup_dir=tmp_path,
            )

        assert result == 0
        assert mock_connect.call_count == 1, "En dry-run solo se llama connect() una vez"
        assert backup_calls == [], "En dry-run no se escribe el respaldo"


# ---------------------------------------------------------------------------
# Estructura del workflow
# ---------------------------------------------------------------------------

WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "depurar-skills-manual.yml"


class TestDepurarWorkflow:
    def setup_method(self):
        with open(WORKFLOW_PATH) as f:
            data = yaml.safe_load(f)
        trigger = data.get(True) or data.get("on")
        self.data = data
        self.trigger = trigger
        self.job = data["jobs"]["depurar"]

    def test_workflow_dispatch_only(self):
        assert set(self.trigger.keys()) == {"workflow_dispatch"}

    def test_required_inputs_present(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert "program_id" in inputs
        assert "apply" in inputs

    def test_program_id_is_required(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["program_id"].get("required") is True

    def test_apply_default_false(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["apply"].get("default") is False

    def test_concurrency_cancel_in_progress_false(self):
        conc = self.data.get("concurrency", {})
        assert conc.get("cancel-in-progress") is False

    def test_timeout_30_minutes(self):
        assert self.job.get("timeout-minutes") == 30

    def test_python_version_313(self):
        setup_step = next(
            s for s in self.job["steps"] if s.get("name") == "Set up Python"
        )
        assert setup_step["with"]["python-version"] == "3.13"

    def test_step_has_pipefail(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run depurar-skills"
        )
        assert "set -euo pipefail" in step["run"]

    def test_railway_url_always_injected(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run depurar-skills"
        )
        env = step.get("env", {})
        assert "secrets.RAILWAY_DATABASE_URL" in env.get("RAILWAY_DATABASE_URL", "")

    def test_program_id_validation_numeric(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run depurar-skills"
        )
        assert "[0-9]" in step["run"]

    def test_keep_file_input_present(self):
        """Workflow must accept an optional keep_file input (generalised from 147-only)."""
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert "keep_file" in inputs
        assert inputs["keep_file"].get("required") is not True  # optional

    def test_artifact_upload_present(self):
        upload_step = next(
            (s for s in self.job["steps"] if s.get("name", "").startswith("Upload")),
            None,
        )
        assert upload_step is not None
        assert upload_step.get("if") == "always()"
        assert upload_step["with"].get("retention-days") == 30

    def test_mode_verification_in_step(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run depurar-skills"
        )
        assert "Mode" in step["run"]


# ---------------------------------------------------------------------------
# --keep-file arg: auto-detección y explícito
# ---------------------------------------------------------------------------

class TestKeepFileArg:
    """Tests for the --keep-file argument and auto-detection logic."""

    SCRIPT = str(PROJECT_ROOT / "scripts" / "ingesta" / "depurar_skills_programa.py")

    def test_keep_file_arg_accepted(self):
        """--help must list --keep-file."""
        import subprocess
        result = subprocess.run(
            [sys.executable, self.SCRIPT, "--help"],
            capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "--keep-file" in result.stdout

    def test_keep_file_missing_exits_1(self):
        """When keep_skills_<id>.txt does not exist and no --keep-file, exit 1."""
        from scripts.ingesta.depurar_skills_programa import _resolve_keep_file
        with pytest.raises(SystemExit) as cm:
            _resolve_keep_file(program_id=9999, explicit=None)
        assert cm.value.code == 1

    def test_keep_file_auto_detection(self):
        """Auto-detection resolves to keep_skills_147.txt for program_id=147."""
        from scripts.ingesta.depurar_skills_programa import _resolve_keep_file
        result = _resolve_keep_file(program_id=147, explicit=None)
        assert result.name == "keep_skills_147.txt"
        assert result.exists()

    def test_keep_file_explicit_path(self, tmp_path):
        """Explicit --keep-file path is accepted and loaded correctly in dry-run."""
        import tempfile
        keep_path = tmp_path / "custom_keep.txt"
        keep_path.write_text(
            "\n".join(f"skill_{i}" for i in range(25)), encoding="utf-8"
        )

        from scripts.ingesta import depurar_skills_programa as mod
        from tests.unit.test_depurar_skills_programa import _make_mock_conn

        rows_all = [{"id": i, "skill_normalized": f"skill_{i}", "microcurriculo_id": 1} for i in range(25)]
        conn1, _ = _make_mock_conn(rows_all)

        with patch.object(mod, "connect", side_effect=[conn1]):
            result = mod.run(
                program_id=148,
                keep_file=keep_path,
                apply=False,
                backup_dir=tmp_path,
            )
        assert result == 0


# ---------------------------------------------------------------------------
# Import smoke-test: subprocess desde directorio distinto
# ---------------------------------------------------------------------------

class TestImportFromAnyDirectory:
    """Verifica que el script importa correctamente sin PYTHONPATH manual."""

    SCRIPT = str(PROJECT_ROOT / "scripts" / "ingesta" / "depurar_skills_programa.py")

    def test_help_exits_zero_from_tmp(self, tmp_path):
        """--help no conecta a la DB y sale con código 0, desde cualquier directorio."""
        import subprocess
        result = subprocess.run(
            [sys.executable, self.SCRIPT, "--help"],
            cwd=str(tmp_path),  # directorio distinto a la raíz del proyecto
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, (
            f"--help falló con código {result.returncode}.\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
        assert "program-id" in result.stdout, "--help debe mostrar los argumentos CLI"
        assert "ModuleNotFoundError" not in result.stderr
        assert "ImportError" not in result.stderr

    def test_help_does_not_connect_to_db(self, tmp_path):
        """--help no intenta conectarse a la base de datos (sin RAILWAY_DATABASE_URL)."""
        import subprocess
        env_no_db = {k: v for k, v in __import__("os").environ.items()
                     if k not in ("RAILWAY_DATABASE_URL", "DATABASE_URL",
                                  "DB_HOST", "PGHOST", "LOCAL_DB_HOST")}
        result = subprocess.run(
            [sys.executable, self.SCRIPT, "--help"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            env=env_no_db,
        )
        assert result.returncode == 0, (
            f"--help sin credenciales falló con {result.returncode}.\n"
            f"stderr: {result.stderr}"
        )
        assert "Missing PostgreSQL" not in result.stderr
        assert "connect" not in result.stderr.lower() or "psycopg" not in result.stderr
