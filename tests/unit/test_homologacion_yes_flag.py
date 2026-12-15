"""
Tests para el flag --yes / -y de scripts/run_job_homologation.py.

Cobertura (sin BD):
  1. --help muestra --yes y -y.
  2. En modo live sin terminal y sin --yes → exit 1 con mensaje claro.
  3. En modo dry-run → imprime "Mode: dry-run", no pide confirmación, no imprime "actualiz".
  4. --yes aparece en argparse (parse_args no falla).
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = str(PROJECT_ROOT / "scripts" / "run_job_homologation.py")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        capture_output=True,
        text=True,
        env=env,
    )


def _env_no_db() -> dict:
    return {
        k: v for k, v in os.environ.items()
        if k not in ("RAILWAY_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "DB_URL")
    }


# ---------------------------------------------------------------------------
# 1. --help
# ---------------------------------------------------------------------------

class TestHelpFlag(unittest.TestCase):

    def test_help_exits_zero(self):
        result = _run("--help")
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_help_shows_yes_long(self):
        result = _run("--help")
        self.assertIn("--yes", result.stdout, msg="--yes missing from --help")

    def test_help_shows_yes_short(self):
        result = _run("--help")
        self.assertIn("-y", result.stdout, msg="-y missing from --help")

    def test_help_no_module_error(self):
        result = _run("--help", env=_env_no_db())
        self.assertNotIn("ModuleNotFoundError", result.stderr)
        self.assertEqual(result.returncode, 0)


# ---------------------------------------------------------------------------
# 2. Live mode without --yes and without terminal → exit 1
# ---------------------------------------------------------------------------

class TestLiveModeNoYesNoTty(unittest.TestCase):
    """
    Simulates CI: stdin is not a tty, --yes is not passed.
    The script must abort before touching the DB (exit 1, clear message).
    We mock _connect so it never dials out, and mock the simulate query
    to return one fake row so the confirmation branch is reached.
    """

    def _run_live_no_yes(self):
        """Import the module and call run() with mocked DB, no --yes, no tty."""
        # Import fresh each call to avoid state bleed.
        import importlib
        import sys as _sys

        # Ensure the project root is on sys.path.
        root = str(PROJECT_ROOT)
        if root not in _sys.path:
            _sys.path.insert(0, root)

        import scripts.run_job_homologation as mod
        importlib.reload(mod)

        fake_row = {"job_id": 1, "title": "Analista", "perfil_id": 1,
                    "perfil_id_actual": None, "confianza": 0.95}
        fake_perfil = {"id": 1, "nombre": "Analista de Datos"}

        mock_cur = MagicMock()
        mock_cur.__enter__ = lambda s: mock_cur
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.fetchall.side_effect = [[fake_row], [fake_perfil]]

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch("sys.stdin") as mock_stdin, \
             patch("sys.exit", side_effect=SystemExit) as mock_exit:
            mock_stdin.isatty.return_value = False
            try:
                mod.run(dry_run=False, rerun=False, limit=None, yes=False)
            except SystemExit:
                pass
            return mock_exit

    def test_exits_1_without_yes_no_tty(self):
        mock_exit = self._run_live_no_yes()
        mock_exit.assert_called_once_with(1)

    def test_no_db_write_without_yes_no_tty(self):
        """conn.commit must not be called when aborting."""
        import importlib, sys as _sys
        root = str(PROJECT_ROOT)
        if root not in _sys.path:
            _sys.path.insert(0, root)
        import scripts.run_job_homologation as mod
        importlib.reload(mod)

        fake_row = {"job_id": 1, "title": "Analista", "perfil_id": 1,
                    "perfil_id_actual": None, "confianza": 0.95}
        fake_perfil = {"id": 1, "nombre": "Analista de Datos"}

        mock_cur = MagicMock()
        mock_cur.__enter__ = lambda s: mock_cur
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.fetchall.side_effect = [[fake_row], [fake_perfil]]

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch("sys.stdin") as mock_stdin, \
             patch("sys.exit", side_effect=SystemExit):
            mock_stdin.isatty.return_value = False
            try:
                mod.run(dry_run=False, rerun=False, limit=None, yes=False)
            except SystemExit:
                pass
        mock_conn.commit.assert_not_called()


# ---------------------------------------------------------------------------
# 3. Dry-run: "Mode: dry-run" in output, no confirmation, no "actualiz"
# ---------------------------------------------------------------------------

class TestDryRunMode(unittest.TestCase):

    def _run_dry(self):
        import importlib, sys as _sys
        root = str(PROJECT_ROOT)
        if root not in _sys.path:
            _sys.path.insert(0, root)
        import scripts.run_job_homologation as mod
        importlib.reload(mod)

        fake_row = {"job_id": 1, "title": "Analista", "perfil_id": 1,
                    "perfil_id_actual": None, "confianza": 0.95}
        fake_perfil = {"id": 1, "nombre": "Analista de Datos"}

        mock_cur = MagicMock()
        mock_cur.__enter__ = lambda s: mock_cur
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.fetchall.side_effect = [[fake_row], [fake_perfil]]

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        log_messages: list[str] = []

        import logging

        class CapturingHandler(logging.Handler):
            def emit(self, record):
                log_messages.append(self.format(record))

        handler = CapturingHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        mod.logger.addHandler(handler)
        mod.logger.setLevel(logging.DEBUG)

        with patch.object(mod, "_connect", return_value=mock_conn):
            mod.run(dry_run=True, rerun=False, limit=None, yes=False)

        mod.logger.removeHandler(handler)
        return log_messages, mock_conn

    def test_dry_run_prints_mode_line(self):
        messages, _ = self._run_dry()
        combined = "\n".join(messages)
        self.assertIn("Mode: dry-run", combined)

    def test_dry_run_no_commit(self):
        _, mock_conn = self._run_dry()
        mock_conn.commit.assert_not_called()

    def test_dry_run_no_db_write_message(self):
        # The plan header says "Jobs a actualizar" (read-only), which is fine.
        # What must NOT appear is the commit-success message emitted only after UPDATE.
        messages, _ = self._run_dry()
        combined = "\n".join(messages)
        self.assertNotIn("actualizados a homologacion_estado", combined)
        self.assertNotIn("Backup creado", combined)

    def test_dry_run_does_not_call_input(self):
        import importlib, sys as _sys
        root = str(PROJECT_ROOT)
        if root not in _sys.path:
            _sys.path.insert(0, root)
        import scripts.run_job_homologation as mod
        importlib.reload(mod)

        fake_row = {"job_id": 1, "title": "Analista", "perfil_id": 1,
                    "perfil_id_actual": None, "confianza": 0.95}
        fake_perfil = {"id": 1, "nombre": "Analista de Datos"}

        mock_cur = MagicMock()
        mock_cur.__enter__ = lambda s: mock_cur
        mock_cur.__exit__ = MagicMock(return_value=False)
        mock_cur.fetchall.side_effect = [[fake_row], [fake_perfil]]

        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cur

        with patch.object(mod, "_connect", return_value=mock_conn), \
             patch("builtins.input") as mock_input:
            mod.run(dry_run=True, rerun=False, limit=None, yes=False)
        mock_input.assert_not_called()


# ---------------------------------------------------------------------------
# 4. argparse: --yes and -y accepted without error
# ---------------------------------------------------------------------------

class TestArgparse(unittest.TestCase):

    def _parser(self):
        import importlib, sys as _sys
        root = str(PROJECT_ROOT)
        if root not in _sys.path:
            _sys.path.insert(0, root)
        import scripts.run_job_homologation as mod
        importlib.reload(mod)
        return mod._build_parser()

    def test_yes_long_flag_accepted(self):
        args = self._parser().parse_args(["--yes"])
        self.assertTrue(args.yes)

    def test_yes_short_flag_accepted(self):
        args = self._parser().parse_args(["-y"])
        self.assertTrue(args.yes)

    def test_yes_default_false(self):
        args = self._parser().parse_args([])
        self.assertFalse(args.yes)

    def test_yes_with_dry_run(self):
        args = self._parser().parse_args(["--dry-run", "--yes"])
        self.assertTrue(args.dry_run)
        self.assertTrue(args.yes)


if __name__ == "__main__":
    unittest.main()
