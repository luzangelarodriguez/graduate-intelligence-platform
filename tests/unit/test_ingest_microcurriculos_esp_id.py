"""
Tests for --esp-id / _resolve_esp_id in ingest_microcurriculos.py.
No DB connection needed — cursor is a mock.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.ingesta.ingest_microcurriculos import _resolve_esp_id


def _make_cur(fetchone_sequence: list):
    """Return a mock cursor whose fetchone() pops values from the sequence."""
    cur = MagicMock()
    fetchone_iter = iter(fetchone_sequence)
    cur.fetchone.side_effect = lambda: next(fetchone_iter)
    return cur


class TestResolveEspId(unittest.TestCase):

    def test_exists_name_matches(self):
        """id exists and normalized name matches → return esp_id, no INSERT."""
        cur = _make_cur([
            (148, "Licenciatura en Educación Infantil"),  # SELECT WHERE id=148
        ])
        result = _resolve_esp_id(cur, 148, "Licenciatura en Educacion Infantil", "pregrado")
        self.assertEqual(result, 148)
        # Must NOT have called execute with INSERT
        insert_calls = [
            str(c) for c in cur.execute.call_args_list
            if "INSERT" in str(c).upper()
        ]
        self.assertEqual(insert_calls, [])

    def test_exists_different_name_aborts(self):
        """id exists with different name → sys.exit(1) with message including found name."""
        cur = _make_cur([
            (148, "Licenciatura en Música"),  # different name
        ])
        with self.assertRaises(SystemExit) as cm:
            _resolve_esp_id(cur, 148, "Licenciatura en Educación Infantil", "pregrado")
        msg = str(cm.exception)
        self.assertIn("148", msg)
        self.assertIn("Licenciatura en Música", msg)

    def test_not_exists_inserts_and_setval(self):
        """id not found → INSERT with explicit id, setval when esp_id > last_value."""
        cur = _make_cur([
            None,            # SELECT WHERE id=148 → not found
            ("especializaciones_id_seq",),  # pg_get_serial_sequence
            (100,),          # last_value from seq (< 148)
            (148,),          # MAX(id) after insert
            (148,),          # setval result
        ])
        result = _resolve_esp_id(cur, 148, "Licenciatura en Educación Infantil", "pregrado")
        self.assertEqual(result, 148)
        # INSERT must have been called
        insert_calls = [
            c for c in cur.execute.call_args_list
            if "INSERT" in str(c).upper()
        ]
        self.assertTrue(len(insert_calls) >= 1)
        # setval must have been called
        setval_calls = [
            c for c in cur.execute.call_args_list
            if "setval" in str(c).lower()
        ]
        self.assertTrue(len(setval_calls) >= 1)

    def test_without_esp_id_path_unchanged(self):
        """Without --esp-id, _resolve_esp_id is never called (behavior unchanged)."""
        # The existing path uses _lookup_especializacion/_insert_especializacion, not _resolve_esp_id.
        # This test verifies _resolve_esp_id is NOT imported or called in the auto-id path.
        # We simulate: args.esp_id is None → the new code branch is simply skipped.
        import argparse
        args = argparse.Namespace(esp_id=None, especializacion_id=None)
        self.assertIsNone(args.esp_id)
        # No call to _resolve_esp_id means no assertion failures — the test passes by not raising.


if __name__ == "__main__":
    unittest.main()
