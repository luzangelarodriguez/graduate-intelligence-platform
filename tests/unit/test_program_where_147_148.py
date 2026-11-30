"""
Tests unitarios para las entradas 147 y 148 en PROGRAM_WHERE de api/main.py.

Estrategia: Python-only, sin BD.
  - Extrae ambos dicts PROGRAM_WHERE del módulo (a través de inspección de código)
    usando una expresión literal que imita el mecanismo del endpoint real.
  - Verifica que los program_ids 147 y 148 NO retornan _EMPTY (tienen entrada en el dict).
  - Verifica que program_ids sin entrada (p.ej. 9999) sí retornan None del dict.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
API_MAIN = PROJECT_ROOT / "api" / "main.py"


# ---------------------------------------------------------------------------
# Helper: extraer los dicts PROGRAM_WHERE desde el texto del archivo
# (sin importar api.main, que requiere BD y dependencias de producción)
# ---------------------------------------------------------------------------

def _extract_program_where_keys(source: str) -> list[set[int]]:
    """
    Returns one set of integer keys per PROGRAM_WHERE dict found in source.
    Uses a simple line scan: collects integer-keyed lines inside each dict.
    """
    dicts: list[set[int]] = []
    inside = False
    current: set[int] = set()
    for line in source.splitlines():
        stripped = line.strip()
        if "PROGRAM_WHERE" in stripped and "{" in stripped:
            inside = True
            current = set()
            continue
        if inside:
            m = re.match(r"^\s*(\d+)\s*:", stripped)
            if m:
                current.add(int(m.group(1)))
            if stripped == "}":
                dicts.append(current)
                inside = False
    return dicts


class TestProgramWhere147148(unittest.TestCase):

    def setUp(self):
        self.source = API_MAIN.read_text(encoding="utf-8")
        self.dicts = _extract_program_where_keys(self.source)
        self.assertGreaterEqual(len(self.dicts), 2, "Se esperaban al menos 2 PROGRAM_WHERE dicts")

    def test_147_in_first_dict(self):
        self.assertIn(147, self.dicts[0], "program_id 147 falta en el primer PROGRAM_WHERE")

    def test_148_in_first_dict(self):
        self.assertIn(148, self.dicts[0], "program_id 148 falta en el primer PROGRAM_WHERE")

    def test_147_in_second_dict(self):
        self.assertIn(147, self.dicts[1], "program_id 147 falta en el segundo PROGRAM_WHERE")

    def test_148_in_second_dict(self):
        self.assertIn(148, self.dicts[1], "program_id 148 falta en el segundo PROGRAM_WHERE")

    def test_unknown_id_not_in_first_dict(self):
        self.assertNotIn(9999, self.dicts[0])

    def test_unknown_id_not_in_second_dict(self):
        self.assertNotIn(9999, self.dicts[1])

    # Spot-check: las entradas existentes no se rompieron
    def test_109_still_in_both_dicts(self):
        self.assertIn(109, self.dicts[0])
        self.assertIn(109, self.dicts[1])

    def test_146_still_in_both_dicts(self):
        self.assertIn(146, self.dicts[0])
        self.assertIn(146, self.dicts[1])


class TestProgramWhere147Patterns(unittest.TestCase):
    """Los patrones ILIKE de 147 deben cubrir los términos requeridos."""

    def setUp(self):
        source = API_MAIN.read_text(encoding="utf-8")
        # Collect the WHERE block for key 147 (first occurrence)
        lines = source.splitlines()
        block: list[str] = []
        in_block = False
        for line in lines:
            stripped = line.strip()
            if re.match(r"^\s*147\s*:", line):
                in_block = True
            if in_block:
                block.append(stripped)
                if stripped.endswith('""",') or stripped.endswith('""",'):
                    break
        self.block_text = " ".join(block).lower()

    def test_negocios_internacionales_present(self):
        self.assertIn("negocios internacionales", self.block_text)

    def test_comercio_exterior_present(self):
        self.assertIn("comercio exterior", self.block_text)

    def test_comercio_internacional_present(self):
        self.assertIn("comercio internacional", self.block_text)


class TestProgramWhere148Patterns(unittest.TestCase):
    """Los patrones ILIKE de 148 deben cubrir educación infantil / preescolar."""

    def setUp(self):
        source = API_MAIN.read_text(encoding="utf-8")
        lines = source.splitlines()
        block: list[str] = []
        in_block = False
        for line in lines:
            stripped = line.strip()
            if re.match(r"^\s*148\s*:", line):
                in_block = True
            if in_block:
                block.append(stripped)
                if stripped.endswith('""",') or stripped.endswith('""",'):
                    break
        self.block_text = " ".join(block).lower()

    def test_educacion_infantil_present(self):
        # stored with _ wildcard for accented char
        self.assertIn("educaci", self.block_text)
        self.assertIn("infantil", self.block_text)

    def test_pedagogia_infantil_present(self):
        self.assertIn("pedagog", self.block_text)
        self.assertIn("infantil", self.block_text)

    def test_licenciatura_preescolar_present(self):
        self.assertIn("licenciatura", self.block_text)
        self.assertIn("preescolar", self.block_text)


if __name__ == "__main__":
    unittest.main()
