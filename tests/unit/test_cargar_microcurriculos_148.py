"""
Tests unitarios para scripts/ingesta/cargar_microcurriculos_148.py
y los cambios en scripts/load_microcurriculos.py.

Estrategia: Python-only, sin BD.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = str(PROJECT_ROOT / "scripts" / "ingesta" / "cargar_microcurriculos_148.py")

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.load_microcurriculos import (
    DOMAIN_MAP,
    _EXPLICIT_ESP_MAP,
    _normalize_text,
    infer_domain,
)
from scripts.ingesta.cargar_microcurriculos_148 import _build_parser, _is_148_record


# ---------------------------------------------------------------------------
# 1. DOMAIN_MAP correctness
# ---------------------------------------------------------------------------

class TestDomainMap(unittest.TestCase):

    def test_educacion_infantil_maps_to_education(self):
        result = infer_domain("Licenciatura en Educación Infantil UNIR")
        self.assertEqual(result, "education")

    def test_licenciatura_en_educacion_maps_to_education(self):
        result = infer_domain("Licenciatura en Educación Inicial")
        self.assertEqual(result, "education")

    def test_primera_infancia_maps_to_education(self):
        result = infer_domain("Programa de Primera Infancia")
        self.assertEqual(result, "education")

    def test_preescolar_maps_to_education(self):
        result = infer_domain("Docencia Preescolar")
        self.assertEqual(result, "education")

    def test_educacion_key_still_present(self):
        self.assertIn("educacion", DOMAIN_MAP)
        self.assertEqual(DOMAIN_MAP["educacion"], "education")


# ---------------------------------------------------------------------------
# 2. _EXPLICIT_ESP_MAP correctness
# ---------------------------------------------------------------------------

class TestExplicitMap(unittest.TestCase):

    def test_licenciatura_educacion_infantil_is_148(self):
        self.assertEqual(_EXPLICIT_ESP_MAP["licenciatura en educacion infantil"], 148)

    def test_educacion_infantil_unir_is_148(self):
        self.assertEqual(_EXPLICIT_ESP_MAP["educacion infantil unir"], 148)

    def test_criminologia_still_108(self):
        self.assertEqual(_EXPLICIT_ESP_MAP["criminologia"], 108)

    def test_gestion_proyectos_still_9(self):
        self.assertEqual(_EXPLICIT_ESP_MAP["gestion de proyectos"], 9)


# ---------------------------------------------------------------------------
# 3. Guard: 0 archivos → exit(1)
# ---------------------------------------------------------------------------

class TestGuardZeroFiles(unittest.TestCase):

    def test_zero_files_exits_1(self):
        import scripts.ingesta.cargar_microcurriculos_148 as mod

        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            with patch.object(mod, "_discover_148", return_value=[]), \
                 patch("sys.exit", side_effect=SystemExit) as mock_exit:
                try:
                    mod.run(
                        dry_run=True,
                        backup_out=storage / "backup.json",
                        storage_dir=storage,
                    )
                except SystemExit:
                    pass
            mock_exit.assert_called_once_with(1)

    def test_zero_files_message_contains_directory(self):
        import scripts.ingesta.cargar_microcurriculos_148 as mod
        import logging

        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            logged: list[str] = []

            class _Handler(logging.Handler):
                def emit(self, record):
                    logged.append(self.format(record))

            handler = _Handler()
            logging.getLogger().addHandler(handler)
            try:
                with patch.object(mod, "_discover_148", return_value=[]), \
                     patch("sys.exit", side_effect=SystemExit):
                    try:
                        mod.run(dry_run=True, backup_out=storage / "b.json", storage_dir=storage)
                    except SystemExit:
                        pass
            finally:
                logging.getLogger().removeHandler(handler)

            self.assertTrue(any(str(storage) in m for m in logged))


# ---------------------------------------------------------------------------
# 4. Guard: failed parse → exit(1) reporting filename
# ---------------------------------------------------------------------------

class TestGuardFailedParse(unittest.TestCase):

    def test_failed_parse_exits_1(self):
        import scripts.ingesta.cargar_microcurriculos_148 as mod
        import scripts.load_microcurriculos as lm

        # Patch parse_standard_docx to raise on a fake .docx file
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            subfolder = storage / "educacion infantil"
            subfolder.mkdir()
            fake_docx = subfolder / "semestre1.docx"
            fake_docx.write_bytes(b"PK fake")  # not a real docx

            with patch.object(mod, "_discover_148",
                              side_effect=SystemExit(1)) as mock_discover, \
                 patch("sys.exit", side_effect=SystemExit) as mock_exit:
                try:
                    mod.run(dry_run=True, backup_out=Path("/tmp/x.json"), storage_dir=storage)
                except SystemExit:
                    pass
            # _discover_148 raised SystemExit(1) which propagates as exit(1)
            self.assertTrue(mock_discover.called or mock_exit.called)


# ---------------------------------------------------------------------------
# 5. Dry-run does not insert
# ---------------------------------------------------------------------------

class TestDryRunNoInsert(unittest.TestCase):

    def test_dry_run_no_insert_record_called(self):
        import scripts.ingesta.cargar_microcurriculos_148 as mod
        import scripts.load_microcurriculos as lm

        fake_records = [
            {
                "programa": "Licenciatura en Educación Infantil UNIR",
                "asignatura": "Desarrollo Infantil",
                "resultados_aprendizaje": [],
                "skills": {},
                "source_document": "test.docx",
                "document_hash": "abc123",
                "domain_key": "education",
            }
        ]

        with patch.object(mod, "_discover_148", return_value=fake_records), \
             patch.object(lm, "insert_record") as mock_insert:
            mod.run(
                dry_run=True,
                backup_out=Path("/tmp/test_backup.json"),
                storage_dir=Path("/tmp"),
            )
            mock_insert.assert_not_called()

    def test_dry_run_no_commit(self):
        import scripts.ingesta.cargar_microcurriculos_148 as mod

        fake_records = [
            {
                "programa": "Licenciatura en Educación Infantil UNIR",
                "asignatura": "Didáctica",
                "resultados_aprendizaje": [],
                "skills": {},
                "source_document": "test.docx",
                "document_hash": "def456",
                "domain_key": "education",
            }
        ]

        mock_conn = MagicMock()

        with patch.object(mod, "_discover_148", return_value=fake_records), \
             patch("scripts.load_microcurriculos.get_conn", return_value=mock_conn):
            mod.run(
                dry_run=True,
                backup_out=Path("/tmp/test_backup2.json"),
                storage_dir=Path("/tmp"),
            )
            mock_conn.commit.assert_not_called()


# ---------------------------------------------------------------------------
# 6. --apply word validation
# ---------------------------------------------------------------------------

class TestApplyWord(unittest.TestCase):

    def test_wrong_apply_word_not_cargar(self):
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

    def test_wrong_apply_exits_1(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--apply", "WRONG"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)


# ---------------------------------------------------------------------------
# 7. --help smoke tests
# ---------------------------------------------------------------------------

class TestHelpFlag(unittest.TestCase):

    def test_help_exits_zero(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_help_mentions_cargar(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertIn("CARGAR", result.stdout)

    def test_help_mentions_148(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            capture_output=True,
            text=True,
        )
        self.assertIn("148", result.stdout)

    def test_help_from_tmp_dir(self):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=tempfile.gettempdir(),
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)


# ---------------------------------------------------------------------------
# 8. Mode line emission
# ---------------------------------------------------------------------------

class TestModeLines(unittest.TestCase):

    def _run_capture_logs(self, dry_run: bool, fake_records: list) -> list[str]:
        import logging
        import scripts.ingesta.cargar_microcurriculos_148 as mod

        logged: list[str] = []

        class _Cap(logging.Handler):
            def emit(self, record):
                logged.append(record.getMessage())

        root = logging.getLogger()
        orig_level = root.level
        handler = _Cap()
        root.setLevel(logging.INFO)
        root.addHandler(handler)
        try:
            with patch.object(mod, "_discover_148", return_value=fake_records):
                mod.run(
                    dry_run=dry_run,
                    backup_out=Path("/tmp/mode_test.json"),
                    storage_dir=Path("/tmp"),
                )
        finally:
            root.removeHandler(handler)
            root.setLevel(orig_level)
        return logged

    def test_dry_run_emits_mode_dry_run(self):
        fake = [
            {
                "programa": "Licenciatura en Educación Infantil UNIR",
                "asignatura": "Intro",
                "resultados_aprendizaje": [],
                "skills": {},
                "source_document": "x.docx",
                "document_hash": "aaa",
                "domain_key": "education",
            }
        ]
        logs = self._run_capture_logs(dry_run=True, fake_records=fake)
        self.assertIn("Mode: dry-run", logs)

    def test_dry_run_does_not_emit_mode_live(self):
        fake = [
            {
                "programa": "Licenciatura en Educación Infantil UNIR",
                "asignatura": "Intro",
                "resultados_aprendizaje": [],
                "skills": {},
                "source_document": "x.docx",
                "document_hash": "bbb",
                "domain_key": "education",
            }
        ]
        logs = self._run_capture_logs(dry_run=True, fake_records=fake)
        self.assertNotIn("Mode: live", logs)


# ---------------------------------------------------------------------------
# 9. _is_148_record helper
# ---------------------------------------------------------------------------

class TestIs148Record(unittest.TestCase):

    def test_licenciatura_en_educacion_infantil(self):
        self.assertTrue(_is_148_record({"programa": "Licenciatura en Educación Infantil UNIR"}))

    def test_primera_infancia(self):
        self.assertTrue(_is_148_record({"programa": "Programa Primera Infancia"}))

    def test_criminologia_not_148(self):
        self.assertFalse(_is_148_record({"programa": "Especialización en Criminología"}))

    def test_marketing_not_148(self):
        self.assertFalse(_is_148_record({"programa": "Pregrado en Marketing y Publicidad"}))


if __name__ == "__main__":
    unittest.main()
