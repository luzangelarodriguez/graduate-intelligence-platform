"""
Tests unitarios para scripts/diag/snies_programas.py.

Estrategia: Python-only, sin BD.
  - Verifica que _build_rows_sql y _build_unir_sql no producen ', FROM'
    (coma colgante antes de FROM) bajo ninguna combinación de columnas.
  - Verifica que las columnas requeridas y opcionales aparecen correctamente.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.diag.snies_programas import _build_rows_sql, _build_unir_sql

# Patrón que detecta coma colgante justo antes de FROM (con espacios/newlines intermedios)
_TRAILING_COMMA_RE = re.compile(r",\s*\bFROM\b", re.IGNORECASE)


class TestBuildRowsSql(unittest.TestCase):

    def _assert_no_trailing_comma(self, sql: str) -> None:
        self.assertIsNone(
            _TRAILING_COMMA_RE.search(sql),
            msg=f"Coma colgante antes de FROM detectada en:\n{sql}",
        )

    def test_no_optional_columns(self):
        sql = _build_rows_sql([])
        self._assert_no_trailing_comma(sql)
        self.assertIn("NULL AS specialization_id", sql)
        self.assertNotIn("nombre_programa", sql)
        self.assertNotIn("nombre_ies", sql)

    def test_with_specialization_id_only(self):
        sql = _build_rows_sql(["specialization_id"])
        self._assert_no_trailing_comma(sql)
        self.assertIn("specialization_id", sql)
        self.assertNotIn("NULL AS", sql)

    def test_with_nombre_programa_only(self):
        sql = _build_rows_sql(["nombre_programa"])
        self._assert_no_trailing_comma(sql)
        self.assertIn("nombre_programa", sql)
        self.assertIn("NULL AS specialization_id", sql)

    def test_with_nombre_ies_only(self):
        sql = _build_rows_sql(["nombre_ies"])
        self._assert_no_trailing_comma(sql)
        self.assertIn("nombre_ies", sql)

    def test_all_optional_columns(self):
        sql = _build_rows_sql(["specialization_id", "nombre_programa", "nombre_ies"])
        self._assert_no_trailing_comma(sql)
        self.assertIn("specialization_id", sql)
        self.assertIn("nombre_programa", sql)
        self.assertIn("nombre_ies", sql)
        self.assertNotIn("NULL AS", sql)

    def test_full_realistic_schema(self):
        cols = [
            "codigo_snies", "anio", "matriculados", "graduados",
            "specialization_id", "nombre_programa", "nombre_ies",
            "nivel_academico", "nivel_formacion",
        ]
        sql = _build_rows_sql(cols)
        self._assert_no_trailing_comma(sql)

    def test_always_contains_core_columns(self):
        for col_names in [[], ["specialization_id"], ["nombre_programa", "nombre_ies"]]:
            sql = _build_rows_sql(col_names)
            for core in ("codigo_snies", "anio", "matriculados", "graduados"):
                self.assertIn(core, sql, msg=f"'{core}' missing for col_names={col_names}")

    def test_contains_from_clause(self):
        sql = _build_rows_sql([])
        self.assertIn("FROM public.snies_estadisticas_programa", sql)

    def test_contains_where_clause(self):
        sql = _build_rows_sql([])
        self.assertIn("WHERE codigo_snies = ANY(%(codes)s)", sql)


class TestBuildUnirSql(unittest.TestCase):

    def _assert_no_trailing_comma(self, sql: str) -> None:
        self.assertIsNone(
            _TRAILING_COMMA_RE.search(sql),
            msg=f"Coma colgante antes de FROM detectada en:\n{sql}",
        )

    def test_returns_none_without_nombre_ies(self):
        result = _build_unir_sql([])
        self.assertIsNone(result)

    def test_returns_none_without_nombre_ies_explicit(self):
        result = _build_unir_sql(["codigo_snies", "nombre_programa", "specialization_id"])
        self.assertIsNone(result)

    def test_returns_sql_with_nombre_ies(self):
        sql = _build_unir_sql(["nombre_ies"])
        self.assertIsNotNone(sql)
        self._assert_no_trailing_comma(sql)

    def test_contains_unir_filter(self):
        sql = _build_unir_sql(["nombre_ies"])
        self.assertIn("unir", sql.lower())
        self.assertIn("rioja", sql.lower())

    def test_no_trailing_comma_all_columns(self):
        cols = [
            "codigo_snies", "nombre_programa", "anio", "matriculados", "graduados",
            "nombre_ies", "specialization_id", "nivel_academico", "nivel_formacion",
        ]
        sql = _build_unir_sql(cols)
        self.assertIsNotNone(sql)
        self._assert_no_trailing_comma(sql)

    def test_no_trailing_comma_minimal(self):
        sql = _build_unir_sql(["nombre_ies"])
        self.assertIsNotNone(sql)
        self._assert_no_trailing_comma(sql)

    def test_includes_nivel_academico_when_present(self):
        sql = _build_unir_sql(["nombre_ies", "nivel_academico"])
        self.assertIn("nivel_academico", sql)
        self._assert_no_trailing_comma(sql)

    def test_includes_nivel_formacion_when_present(self):
        sql = _build_unir_sql(["nombre_ies", "nivel_formacion"])
        self.assertIn("nivel_formacion", sql)
        self._assert_no_trailing_comma(sql)

    def test_contains_from_clause(self):
        sql = _build_unir_sql(["nombre_ies"])
        self.assertIn("FROM public.snies_estadisticas_programa", sql)

    def test_spec_col_null_when_absent(self):
        sql = _build_unir_sql(["nombre_ies"])
        self.assertIn("NULL AS specialization_id", sql)

    def test_spec_col_real_when_present(self):
        sql = _build_unir_sql(["nombre_ies", "specialization_id"])
        self.assertIn("specialization_id", sql)
        self.assertNotIn("NULL AS", sql)


if __name__ == "__main__":
    unittest.main()
