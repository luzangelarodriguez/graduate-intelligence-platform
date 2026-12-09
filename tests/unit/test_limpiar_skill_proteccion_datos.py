"""
Unit tests for scripts/ingesta/limpiar_skill_proteccion_datos.py — pure functions.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parents[3]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.ingesta.limpiar_skill_proteccion_datos import (
    _count_remaining,
    breakdown_by_program,
    breakdown_by_source,
    classify_rows,
    should_delete,
)


class TestShouldDelete:
    def test_politica_de_privacidad_should_delete(self) -> None:
        text = "condiciones legales incluidas en el aviso legal y la politica de privacidad"
        assert should_delete(text) is True

    def test_habeas_data_should_keep(self) -> None:
        text = "cumplimiento habeas data en la empresa"
        assert should_delete(text) is False

    def test_proteccion_de_datos_literal_should_keep(self) -> None:
        text = "manejo de proteccion de datos personales"
        assert should_delete(text) is False

    def test_unrelated_text_should_delete(self) -> None:
        text = "analisis de datos con python y sql"
        assert should_delete(text) is True

    def test_empty_text_should_delete(self) -> None:
        assert should_delete("") is True


class TestClassifyRows:
    def test_splits_into_delete_and_keep(self) -> None:
        candidates = [
            {"id": 1, "job_id": "10"},
            {"id": 2, "job_id": "20"},
            {"id": 3, "job_id": "30"},
        ]
        job_texts = {
            "10": "politica de privacidad de datos",
            "20": "cumplimiento habeas data",
            "30": "descripcion sin mencion relevante",
        }
        to_delete, to_keep = classify_rows(candidates, job_texts)
        assert len(to_delete) == 2
        assert len(to_keep) == 1
        assert to_keep[0]["id"] == 2

    def test_missing_job_text_treated_as_delete(self) -> None:
        candidates = [{"id": 1, "job_id": "99"}]
        to_delete, to_keep = classify_rows(candidates, {})
        assert len(to_delete) == 1
        assert len(to_keep) == 0

    def test_all_keep(self) -> None:
        candidates = [
            {"id": 1, "job_id": "10"},
            {"id": 2, "job_id": "20"},
        ]
        job_texts = {
            "10": "proteccion de datos personales requerida",
            "20": "habeas data compliance",
        }
        to_delete, to_keep = classify_rows(candidates, job_texts)
        assert len(to_delete) == 0
        assert len(to_keep) == 2

    def test_all_delete(self) -> None:
        candidates = [{"id": 1, "job_id": "10"}]
        job_texts = {"10": "politica de privacidad en el portal"}
        to_delete, to_keep = classify_rows(candidates, job_texts)
        assert len(to_delete) == 1
        assert len(to_keep) == 0


class TestBreakdownBySource:
    def test_counts_by_source(self) -> None:
        rows = [
            {"job_id": "1"},
            {"job_id": "2"},
            {"job_id": "3"},
        ]
        job_sources = {"1": "computrabajo", "2": "computrabajo", "3": "elempleo"}
        result = breakdown_by_source(rows, job_sources)
        assert result["computrabajo"] == 2
        assert result["elempleo"] == 1

    def test_missing_source_defaults_to_desconocido(self) -> None:
        rows = [{"job_id": "99"}]
        result = breakdown_by_source(rows, {})
        assert result.get("desconocido", 0) == 1

    def test_empty_rows(self) -> None:
        assert breakdown_by_source([], {}) == {}


class TestBreakdownByProgram:
    def test_counts_by_program(self) -> None:
        rows = [{"job_id": "1"}, {"job_id": "2"}, {"job_id": "3"}]
        job_programs = {"1": [150], "2": [149, 150], "3": [149]}
        result = breakdown_by_program(rows, job_programs)
        assert result[150] == 2
        assert result[149] == 2

    def test_no_program_match(self) -> None:
        rows = [{"job_id": "99"}]
        result = breakdown_by_program(rows, {})
        assert result == {}

    def test_empty_rows(self) -> None:
        assert breakdown_by_program([], {}) == {}


class TestTransactionSafety:
    def test_count_remaining_returns_correct_count(self) -> None:
        """_count_remaining returns the int from the cursor query."""
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [{"n": 3}]
        assert _count_remaining(mock_cur, [1, 2, 3]) == 3

    def test_count_remaining_zero_means_all_deleted(self) -> None:
        """_count_remaining == 0 means DELETE was complete."""
        mock_cur = MagicMock()
        mock_cur.fetchall.return_value = [{"n": 0}]
        assert _count_remaining(mock_cur, [1, 2]) == 0


class TestApplyCleanPath:
    def test_check_empleo_skills_no_longer_exists(self) -> None:
        """_check_empleo_skills must not exist in the module after the fix."""
        import scripts.ingesta.limpiar_skill_proteccion_datos as mod
        assert not hasattr(mod, "_check_empleo_skills"), (
            "_check_empleo_skills was not removed from the module"
        )

    def test_apply_does_not_execute_empleo_or_program_queries(self) -> None:
        """In apply mode, only essential queries run; no empleo_skills or ml_program_job_matches."""
        import scripts.ingesta.limpiar_skill_proteccion_datos as mod

        candidates = [{"id": 1, "job_id": "10"}]
        job_rows = [{"job_id": "10", "concat_text": "politica de privacidad", "source": "computrabajo"}]
        # fetchall returns: candidates, then job_rows, then verify (count=0)
        mock_cur = MagicMock()
        mock_cur.fetchall.side_effect = [candidates, job_rows, [{"n": 0}]]
        mock_cur.fetchone.return_value = {"ok": 1}
        mock_cur.rowcount = 1
        mock_cur.__enter__ = lambda s: s
        mock_cur.__exit__ = MagicMock(return_value=False)

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        import io
        from contextlib import redirect_stdout
        import tempfile

        with patch("scripts.ingesta.limpiar_skill_proteccion_datos._connect", return_value=mock_conn):
            out = io.StringIO()
            with redirect_stdout(out):
                mod.run(
                    dry_run=False,
                    backup_out=Path(tempfile.mkdtemp()),
                    guard_max_rows=260,
                )

        output = out.getvalue()
        assert "empleo_skills check" not in output
        assert "ml_program_job_matches" not in output
        # Verify DELETE was called (apply mode)
        executed_sqls = [str(call.args[0]) for call in mock_cur.execute.call_args_list]
        assert any("DELETE" in s for s in executed_sqls)


class TestConnect:
    _MOCK_CFG = {
        "host": "host", "port": 5432, "database": "db",
        "user": "user", "password": "pass",
        "sslmode": "require", "connect_timeout": 10,
    }

    def test_uses_get_connection_parameters_not_dsn(self, monkeypatch) -> None:
        """_connect must call psycopg2.connect with keyword args, not a raw DSN string."""
        monkeypatch.setenv("RAILWAY_DATABASE_URL", "postgres://user:pass@host:5432/db")
        mock_conn = MagicMock()
        with patch(
            "scripts.ingesta.limpiar_skill_proteccion_datos.get_connection_parameters",
            return_value=self._MOCK_CFG,
        ), patch(
            "scripts.ingesta.limpiar_skill_proteccion_datos.psycopg2.connect",
            return_value=mock_conn,
        ) as mock_connect:
            from scripts.ingesta import limpiar_skill_proteccion_datos as mod
            mod._connect(readonly=True)
            call_args = mock_connect.call_args
            assert call_args is not None
            assert len(call_args.args) == 0, "psycopg2.connect must not be called with positional DSN string"

    def test_dry_run_uses_readonly_true(self, monkeypatch) -> None:
        """In dry-run mode, connection must be readonly=True."""
        monkeypatch.setenv("RAILWAY_DATABASE_URL", "postgres://user:pass@host:5432/db")
        mock_conn = MagicMock()
        with patch(
            "scripts.ingesta.limpiar_skill_proteccion_datos.get_connection_parameters",
            return_value=self._MOCK_CFG,
        ), patch(
            "scripts.ingesta.limpiar_skill_proteccion_datos.psycopg2.connect",
            return_value=mock_conn,
        ):
            from scripts.ingesta import limpiar_skill_proteccion_datos as mod
            mod._connect(readonly=True)
            mock_conn.set_session.assert_called_once_with(readonly=True)
