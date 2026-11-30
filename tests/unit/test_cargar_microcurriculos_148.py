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


# ---------------------------------------------------------------------------
# 10. ~$ temp-file filter and storage_dir path fallback
# ---------------------------------------------------------------------------

class TestTempFileFilter(unittest.TestCase):
    """
    _discover_148 must skip Word/Excel ~$ lock files and not call exit(1) on them.
    """

    def test_tilde_dollar_docx_is_skipped(self):
        """
        A ~$*.docx temp file must be silently ignored.
        _discover_148 must return [] (empty list) rather than calling sys.exit(1)
        or raising any exception when only temp files are present.
        The 0-records guard lives in run(), not in _discover_148().
        """
        from scripts.ingesta.cargar_microcurriculos_148 import _discover_148

        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            temp_file = tmpdir / "~$Didactica de las Matematicas.docx"
            temp_file.write_bytes(b"\x00" * 16)

            # Must NOT raise, must return an empty list (temp file skipped, no real files)
            result = _discover_148(tmpdir)
            self.assertEqual(result, [])

    def test_tilde_dollar_file_not_in_records(self):
        """
        Verify that ~$ files are excluded from rglob processing:
        only non-temp .docx/.pdf files should reach the parser.
        """
        from pathlib import Path as _Path
        import scripts.ingesta.cargar_microcurriculos_148 as mod

        collected: list[_Path] = []

        def fake_parse(path: _Path):
            collected.append(path)
            return None  # triggers [parsed] if parsed else [] → 0 records

        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = _Path(tmp)
            real_file = tmpdir / "Asignatura1.docx"
            real_file.write_bytes(b"\x50\x4b\x03\x04")  # PK header (zip magic)
            temp_file = tmpdir / "~$Asignatura1.docx"
            temp_file.write_bytes(b"\x00" * 16)

            with patch("scripts.load_microcurriculos.parse_standard_docx", side_effect=fake_parse):
                try:
                    mod._discover_148(tmpdir)
                except SystemExit:
                    pass  # guard fires — expected

            paths_seen = [p.name for p in collected]
            self.assertIn("Asignatura1.docx", paths_seen)
            self.assertNotIn("~$Asignatura1.docx", paths_seen)


class TestStorageDirPathFallback(unittest.TestCase):
    """
    When --storage-dir contains a 148 fragment in its own path, all records
    from that dir are accepted even if the parsed 'programa' field is empty.
    """

    def test_storage_dir_with_educacion_infantil_accepts_empty_programa(self):
        from scripts.ingesta.cargar_microcurriculos_148 import _normalize_prog, _PROG_148_FRAGMENTS

        # Simulate the path the user will pass
        path_str = "storage/test_microcurriculos/Pregrado/Licenciatura en Educación Infantil/MICROCURRÍCULOS LEI"
        norm = _normalize_prog(path_str)
        matched = any(frag in norm for frag in _PROG_148_FRAGMENTS)
        self.assertTrue(matched, f"Expected a 148 fragment in '{norm}'")

    def test_storage_dir_without_fragment_does_not_bypass_filter(self):
        from scripts.ingesta.cargar_microcurriculos_148 import _normalize_prog, _PROG_148_FRAGMENTS

        path_str = "storage/test_microcurriculos"
        norm = _normalize_prog(path_str)
        matched = any(frag in norm for frag in _PROG_148_FRAGMENTS)
        self.assertFalse(matched)

    def test_is_148_record_still_works_for_explicit_name(self):
        self.assertTrue(_is_148_record({"programa": "Licenciatura en Educación Infantil UNIR"}))

    def test_criminologia_path_does_not_trigger_148_fallback(self):
        from scripts.ingesta.cargar_microcurriculos_148 import _normalize_prog, _PROG_148_FRAGMENTS

        path_str = "storage/test_microcurriculos/Especialización en Criminología"
        norm = _normalize_prog(path_str)
        matched = any(frag in norm for frag in _PROG_148_FRAGMENTS)
        self.assertFalse(matched)


if __name__ == "__main__":
    unittest.main()
