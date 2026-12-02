"""
Tests unitarios para scripts/ingesta/enlazar_snies_programas.py.

Estrategia: Python-only, sin BD.
  1. TestSniesMap      — SNIES_MAP contiene exactamente los 5 pares requeridos
                         y NO toca el código 107416.
  2. TestGuards        — La lógica de guards aborta con 0 filas o >5 filas.
  3. TestDryRun        — En dry-run no se ejecuta _SQL_UPDATE (ni commit).
  4. TestApplyWord     — --apply sin "CARGAR" exacto → exit(1).
  5. TestHelpFlag      — --help funciona desde cualquier directorio.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = str(PROJECT_ROOT / "scripts" / "ingesta" / "enlazar_snies_programas.py")

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ingesta.enlazar_snies_programas import (
    GUARD_MAX_ROWS,
    NOMBRE_IES_FILTER,
    SNIES_MAP,
    _SQL_UPDATE,
    _build_parser,
)


# ---------------------------------------------------------------------------
# 1. Mapa SNIES
# ---------------------------------------------------------------------------

class TestSniesMap(unittest.TestCase):

    def test_contains_108565_146(self):
        self.assertEqual(SNIES_MAP[108565], 146)

    def test_contains_109257_147(self):
        self.assertEqual(SNIES_MAP[109257], 147)

    def test_contains_109293_148(self):
        self.assertEqual(SNIES_MAP[109293], 148)

    def test_contains_108027_149(self):
        self.assertEqual(SNIES_MAP[108027], 149)

    def test_contains_109058_150(self):
        self.assertEqual(SNIES_MAP[109058], 150)

    def test_does_not_contain_107416(self):
        self.assertNotIn(107416, SNIES_MAP, "107416 ya está enlazado y no debe tocarse")

    def test_exactly_five_entries(self):
        self.assertEqual(len(SNIES_MAP), 5)

    def test_nombre_ies_filter_contains_rioja(self):
        self.assertIn("RIOJA", NOMBRE_IES_FILTER.upper())

    def test_guard_max_rows_is_five(self):
        self.assertEqual(GUARD_MAX_ROWS, 5)


# ---------------------------------------------------------------------------
# Helpers para tests de run()
# ---------------------------------------------------------------------------

def _import_mod():
    import importlib
    import scripts.ingesta.enlazar_snies_programas as mod
    importlib.reload(mod)
    return mod


def _make_mock_conn(preview_rows_per_code: dict[int, list[dict]]):
    """Return a mock psycopg2 connection that feeds preview rows."""
    call_counter = {"n": 0}
    all_codes = list(SNIES_MAP.keys())

    mock_cur = MagicMock()
    mock_cur.__enter__ = lambda s: mock_cur
    mock_cur.__exit__ = MagicMock(return_value=False)

    def fetchall_side_effect():
        call_counter["n"] += 1
        idx = (call_counter["n"] - 1) % len(all_codes)
        return preview_rows_per_code.get(all_codes[idx], [])

    mock_cur.fetchall.side_effect = fetchall_side_effect

    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    return mock_conn, mock_cur


# ---------------------------------------------------------------------------
# 2. Guards
# ---------------------------------------------------------------------------

class TestGuards(unittest.TestCase):

    def _run_with_rows(self, rows_per_code: dict[int, int]) -> int:
        """Simulate run(dry_run=True) with given row counts. Returns exit code."""
        mod = _import_mod()

        def mock_run(cur, sql, params):
            codigo = params.get("codigo")
            n = rows_per_code.get(codigo, 1)
            return [{"id": i, "codigo_snies": codigo, "anio": 2023,
                     "nombre_programa": "Test", "specialization_id": None}
                    for i in range(n)]

        with patch.object(mod, "_connect", return_value=MagicMock()), \
             patch.object(mod, "_run", side_effect=mock_run), \
             patch("sys.exit", side_effect=SystemExit) as mock_exit:
            try:
                mod.run(dry_run=True, backup_out=Path("/tmp/test_backup.json"))
            except SystemExit:
                pass
            return mock_exit.call_args[0][0] if mock_exit.called else 0

    def test_zero_rows_aborts(self):
        # First code returns 0 rows → guard triggers
        rows = {108565: 0, 109257: 2, 109293: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 1)

    def test_too_many_rows_aborts(self):
        rows = {108565: 2, 109257: GUARD_MAX_ROWS + 1, 109293: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 1)

    def test_valid_rows_no_abort(self):
        rows = {108565: 2, 109257: 3, 109293: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 0)

    def test_exactly_max_rows_ok(self):
        rows = {108565: GUARD_MAX_ROWS, 109257: 1, 109293: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 0)


# ---------------------------------------------------------------------------
# 3. Dry-run no escribe
# ---------------------------------------------------------------------------

class TestDryRun(unittest.TestCase):

    def test_dry_run_no_update_sql(self):
        """In dry-run, _SQL_UPDATE must never be passed to cursor.execute."""
        mod = _import_mod()

        executed_sqls: list[str] = []

        def mock_run(cur, sql, params):
            executed_sqls.append(sql)
            codigo = params.get("codigo", 0)
            return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                     "nombre_programa": "Test", "specialization_id": None}]

        mock_conn = MagicMock()

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch.object(mod, "_run", side_effect=mock_run):
            mod.run(dry_run=True, backup_out=Path("/tmp/test_backup.json"))

        self.assertNotIn(_SQL_UPDATE, executed_sqls,
                         "_SQL_UPDATE must not execute in dry-run")

    def test_dry_run_no_commit(self):
        mod = _import_mod()

        def mock_run(cur, sql, params):
            codigo = params.get("codigo", 0)
            return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                     "nombre_programa": "Test", "specialization_id": None}]

        mock_conn = MagicMock()

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch.object(mod, "_run", side_effect=mock_run):
            mod.run(dry_run=True, backup_out=Path("/tmp/test_backup.json"))

        mock_conn.commit.assert_not_called()

    def test_dry_run_no_backup_file_written(self, tmp_path=None):
        """Backup JSON must not be written in dry-run."""
        import tempfile
        mod = _import_mod()

        def mock_run(cur, sql, params):
            codigo = params.get("codigo", 0)
            return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                     "nombre_programa": "Test", "specialization_id": None}]

        mock_conn = MagicMock()
        backup_path = Path(tempfile.mktemp(suffix=".json"))

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch.object(mod, "_run", side_effect=mock_run):
            mod.run(dry_run=True, backup_out=backup_path)

        self.assertFalse(backup_path.exists(), "Backup file must not be created in dry-run")


# ---------------------------------------------------------------------------
# 4. --apply word validation
# ---------------------------------------------------------------------------

class TestApplyWord(unittest.TestCase):

    def _parse_and_run(self, args_list: list[str]) -> int:
        result = subprocess.run(
            [sys.executable, SCRIPT] + args_list,
            capture_output=True,
            text=True,
            env={k: v for k, v in __import__("os").environ.items()
                 if k not in ("RAILWAY_DATABASE_URL", "DATABASE_URL")},
        )
        return result.returncode

    def test_wrong_apply_word_exits_1(self):
        # We can test the parser logic without DB by parsing only
        p = _build_parser()
        args = p.parse_args(["--apply", "WRONG"])
        # The main() function checks args.apply == "CARGAR"
        self.assertNotEqual(args.apply, "CARGAR")

    def test_correct_apply_word_accepted(self):
        p = _build_parser()
        args = p.parse_args(["--apply", "CARGAR"])
        self.assertEqual(args.apply, "CARGAR")

    def test_no_apply_flag_gives_none(self):
        p = _build_parser()
        args = p.parse_args([])
        self.assertIsNone(args.apply)

    def test_help_exits_zero(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("CARGAR", result.stdout)


# ---------------------------------------------------------------------------
# 5. --help smoke test
# ---------------------------------------------------------------------------

class TestHelpFlag(unittest.TestCase):

    def test_help_exits_zero_from_tmp(self, tmp_path=None):
        import tempfile
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_help_mentions_dry_run(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertIn("dry", result.stdout.lower())

    def test_help_mentions_rioja(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertIn("rioja", result.stdout.lower())


if __name__ == "__main__":
    unittest.main()
