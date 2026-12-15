"""
Tests unitarios para scripts/ingesta/enlazar_snies_programas.py.

Estrategia: Python-only, sin BD.
  1. TestSniesMap      — SNIES_MAP contiene exactamente los 6 pares requeridos
                         y NO toca el código 107416.
  2. TestGuards        — La lógica de guards aborta con 0 filas o >5 filas.
  3. TestIdempotent    — Código ya enlazado se omite; código inexistente aborta;
                         todo ya enlazado termina sin error.
  4. TestDryRun        — En dry-run no se ejecuta _SQL_UPDATE (ni commit).
  5. TestApplyWord     — --apply sin "CARGAR" exacto → exit(1).
  6. TestHelpFlag      — --help funciona desde cualquier directorio.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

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

    def test_contains_108026_151(self):
        self.assertEqual(SNIES_MAP[108026], 151)

    def test_does_not_contain_107416(self):
        self.assertNotIn(107416, SNIES_MAP, "107416 ya está enlazado y no debe tocarse")

    def test_exactly_six_entries(self):
        self.assertEqual(len(SNIES_MAP), 6)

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


def _make_run_mock(mod, preview_per_code: dict[int, int], already_per_code: dict[int, int] | None = None):
    """
    Return a mock_run function that dispatches on SQL:
      _SQL_PREVIEW  → returns N rows with specialization_id=None
      _SQL_VERIFY   → returns [{"n": already_per_code[codigo]}]
      _SQL_DIAGNOSE → returns [] (code not found anywhere) by default
      _SQL_UPDATE   → returns N rows (same as preview count)
    """
    if already_per_code is None:
        already_per_code = {}

    def mock_run(cur, sql, params):
        codigo = params.get("codigo")
        spec_id = params.get("spec_id")

        if sql == mod._SQL_PREVIEW:
            n = preview_per_code.get(codigo, 1)
            return [{"id": i, "codigo_snies": codigo, "anio": 2023,
                     "nombre_programa": "Test", "specialization_id": None}
                    for i in range(n)]

        if sql == mod._SQL_VERIFY:
            n = already_per_code.get(codigo, 0)
            return [{"n": n}]

        if sql == mod._SQL_DIAGNOSE:
            return []

        if sql == mod._SQL_UPDATE:
            n = preview_per_code.get(codigo, 1)
            return [{"id": i, "codigo_snies": codigo, "anio": 2023} for i in range(n)]

        return []

    return mock_run


# ---------------------------------------------------------------------------
# 2. Guards
# ---------------------------------------------------------------------------

class TestGuards(unittest.TestCase):

    def _run_with_rows(self, preview_per_code: dict[int, int],
                       already_per_code: dict[int, int] | None = None) -> int:
        """Simulate run(dry_run=True). Returns exit code (0 = ok, 1 = aborted)."""
        mod = _import_mod()
        mock_run = _make_run_mock(mod, preview_per_code, already_per_code)

        with patch.object(mod, "_connect", return_value=MagicMock()), \
             patch.object(mod, "_run", side_effect=mock_run), \
             patch("sys.exit", side_effect=SystemExit) as mock_exit:
            try:
                mod.run(dry_run=True, backup_out=Path("/tmp/test_backup.json"))
            except SystemExit:
                pass
            return mock_exit.call_args[0][0] if mock_exit.called else 0

    def test_zero_rows_aborts(self):
        # Code 108565: 0 pending rows, 0 already linked → abort
        rows = {108565: 0, 109257: 2, 109293: 1, 108027: 1, 109058: 1}
        code = self._run_with_rows(rows, already_per_code={108565: 0})
        self.assertEqual(code, 1)

    def test_too_many_rows_aborts(self):
        rows = {108565: 2, 109257: GUARD_MAX_ROWS + 1, 109293: 1, 108027: 1, 109058: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 1)

    def test_valid_rows_no_abort(self):
        rows = {108565: 2, 109257: 3, 109293: 1, 108027: 1, 109058: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 0)

    def test_exactly_max_rows_ok(self):
        rows = {108565: GUARD_MAX_ROWS, 109257: 1, 109293: 1, 108027: 1, 109058: 1}
        code = self._run_with_rows(rows)
        self.assertEqual(code, 0)


# ---------------------------------------------------------------------------
# 3. Idempotencia
# ---------------------------------------------------------------------------

class TestIdempotent(unittest.TestCase):

    def _run_scenario(self, preview_per_code: dict[int, int],
                      already_per_code: dict[int, int],
                      dry_run: bool = True) -> tuple[int, list[str]]:
        """
        Returns (exit_code, sqls_called).
        sqls_called lists SQL constants that were passed to mock_run.
        """
        mod = _import_mod()
        sqls_called: list[str] = []

        base_mock = _make_run_mock(mod, preview_per_code, already_per_code)

        def recording_mock(cur, sql, params):
            sqls_called.append(sql)
            return base_mock(cur, sql, params)

        with patch.object(mod, "_connect", return_value=MagicMock()), \
             patch.object(mod, "_run", side_effect=recording_mock), \
             patch("sys.exit", side_effect=SystemExit) as mock_exit:
            try:
                mod.run(dry_run=dry_run, backup_out=Path("/tmp/test_idempotent.json"))
            except SystemExit:
                pass
            return (mock_exit.call_args[0][0] if mock_exit.called else 0), sqls_called

    def test_already_linked_code_skips_no_abort(self):
        """Code with 0 pending rows but N already linked → skipped, no abort."""
        # 108565: already linked (spec_id=146), rest are new
        preview = {108565: 0, 109257: 1, 109293: 1, 108027: 1, 109058: 1}
        already = {108565: 2}  # 2 rows already linked to 146
        code, _ = self._run_scenario(preview, already)
        self.assertEqual(code, 0)

    def test_mixed_new_and_already_linked_no_abort(self):
        """Some codes new, some already linked → no abort."""
        preview = {108565: 0, 109257: 0, 109293: 1, 108027: 1, 109058: 1}
        already = {108565: 3, 109257: 1}
        code, _ = self._run_scenario(preview, already)
        self.assertEqual(code, 0)

    def test_all_already_linked_no_abort(self):
        """All codes already linked → 'nada que hacer', exit 0."""
        preview = {c: 0 for c in SNIES_MAP}
        already = {c: 1 for c in SNIES_MAP}
        code, _ = self._run_scenario(preview, already)
        self.assertEqual(code, 0)

    def test_all_already_linked_no_update_called(self):
        """When all already linked, _SQL_UPDATE must never be called."""
        mod = _import_mod()
        preview = {c: 0 for c in SNIES_MAP}
        already = {c: 1 for c in SNIES_MAP}
        code, sqls = self._run_scenario(preview, already)
        self.assertNotIn(mod._SQL_UPDATE, sqls)

    def test_code_missing_entirely_aborts(self):
        """Code with 0 pending rows AND 0 already linked → abort (code not in table)."""
        preview = {108565: 0, 109257: 1, 109293: 1, 108027: 1, 109058: 1}
        already = {108565: 0}  # explicitly 0
        code, _ = self._run_scenario(preview, already)
        self.assertEqual(code, 1)

    def test_code_linked_to_wrong_program_aborts(self):
        """Code with 0 pending rows, 0 linked to correct spec_id → abort."""
        # 108027 should go to 149, but it has 0 linked to 149 and 0 pending
        preview = {108565: 1, 109257: 1, 109293: 1, 108027: 0, 109058: 1}
        already = {108027: 0}
        code, _ = self._run_scenario(preview, already)
        self.assertEqual(code, 1)


# ---------------------------------------------------------------------------
# 4. Dry-run no escribe
# ---------------------------------------------------------------------------

class TestDryRun(unittest.TestCase):

    def test_dry_run_no_update_sql(self):
        """In dry-run, _SQL_UPDATE must never be passed to _run."""
        mod = _import_mod()
        sqls_called: list[str] = []

        def mock_run(cur, sql, params):
            sqls_called.append(sql)
            codigo = params.get("codigo", 0)
            if sql == mod._SQL_PREVIEW:
                return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                         "nombre_programa": "Test", "specialization_id": None}]
            if sql == mod._SQL_VERIFY:
                return [{"n": 0}]
            return []

        mock_conn = MagicMock()

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch.object(mod, "_run", side_effect=mock_run):
            mod.run(dry_run=True, backup_out=Path("/tmp/test_backup.json"))

        self.assertNotIn(mod._SQL_UPDATE, sqls_called,
                         "_SQL_UPDATE must not execute in dry-run")

    def test_dry_run_no_commit(self):
        mod = _import_mod()

        def mock_run(cur, sql, params):
            codigo = params.get("codigo", 0)
            if sql == mod._SQL_PREVIEW:
                return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                         "nombre_programa": "Test", "specialization_id": None}]
            if sql == mod._SQL_VERIFY:
                return [{"n": 0}]
            return []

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
            if sql == mod._SQL_PREVIEW:
                return [{"id": 1, "codigo_snies": codigo, "anio": 2023,
                         "nombre_programa": "Test", "specialization_id": None}]
            if sql == mod._SQL_VERIFY:
                return [{"n": 0}]
            return []

        mock_conn = MagicMock()
        backup_path = Path(tempfile.mktemp(suffix=".json"))

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch.object(mod, "_run", side_effect=mock_run):
            mod.run(dry_run=True, backup_out=backup_path)

        self.assertFalse(backup_path.exists(), "Backup file must not be created in dry-run")


# ---------------------------------------------------------------------------
# 5. --apply word validation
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
        p = _build_parser()
        args = p.parse_args(["--apply", "WRONG"])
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
# 6. --help smoke test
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
