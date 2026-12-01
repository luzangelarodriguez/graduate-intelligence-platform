"""
Tests unitarios para scripts/diag/snies_buscar_programas.py.

Estrategia: Python-only, sin BD.
  - Verifica build_search_sql bajo distintas combinaciones de columnas.
  - Verifica que no se producen comas colgantes antes de FROM.
  - Verifica que los parámetros se pasan por bind variables (no interpolados).
  - Verifica _accent_to_wildcard.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.diag.snies_buscar_programas import (
    _accent_to_wildcard,
    build_search_sql,
)

_TRAILING_COMMA_RE = re.compile(r",\s*\bFROM\b", re.IGNORECASE)

_FULL_COLS = [
    "codigo_snies", "nombre_programa", "nombre_ies",
    "nivel_academico", "nivel_formacion",
    "anio", "matriculados", "graduados", "specialization_id",
]

_MIN_COLS = ["codigo_snies", "nombre_programa", "nombre_ies", "anio", "matriculados", "graduados"]


class TestAccentToWildcard(unittest.TestCase):

    def test_plain_ascii_unchanged(self):
        self.assertEqual(_accent_to_wildcard("contadur"), "contadur")

    def test_acute_replaced(self):
        result = _accent_to_wildcard("contaduría")
        self.assertNotIn("í", result)
        self.assertIn("_", result)
        self.assertTrue(result.startswith("contadur"))

    def test_multiple_accents(self):
        result = _accent_to_wildcard("psicología")
        # plain 'o' stays; only 'ó' (accented) is replaced
        self.assertIn("o", result)
        self.assertNotIn("ó", result)
        self.assertIn("_", result)

    def test_no_accent_all_plain(self):
        self.assertEqual(_accent_to_wildcard("seguridad"), "seguridad")

    def test_uppercase_accents(self):
        result = _accent_to_wildcard("EDUCACIÓN")
        self.assertNotIn("Ó", result)
        self.assertIn("_", result)


class TestBuildSearchSqlMissingColumns(unittest.TestCase):

    def test_returns_none_without_nombre_programa(self):
        result = build_search_sql(["nombre_ies"], ["contadur"], True)
        self.assertIsNone(result)

    def test_returns_none_without_nombre_ies(self):
        result = build_search_sql(["nombre_programa"], ["contadur"], True)
        self.assertIsNone(result)

    def test_returns_none_empty_cols(self):
        result = build_search_sql([], ["contadur"], True)
        self.assertIsNone(result)

    def test_returns_none_empty_patrones(self):
        result = build_search_sql(_MIN_COLS, [], True)
        self.assertIsNone(result)


class TestBuildSearchSqlStructure(unittest.TestCase):

    def _assert_no_trailing_comma(self, sql: str) -> None:
        self.assertIsNone(
            _TRAILING_COMMA_RE.search(sql),
            msg=f"Coma colgante antes de FROM detectada en:\n{sql}",
        )

    def test_no_trailing_comma_minimal(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        self.assertIsNotNone(result)
        sql, _ = result
        self._assert_no_trailing_comma(sql)

    def test_no_trailing_comma_full_cols(self):
        result = build_search_sql(_FULL_COLS, ["contadur", "seguridad"], False)
        self.assertIsNotNone(result)
        sql, _ = result
        self._assert_no_trailing_comma(sql)

    def test_no_trailing_comma_no_nivel(self):
        cols = ["codigo_snies", "nombre_programa", "nombre_ies", "anio",
                "matriculados", "graduados", "specialization_id"]
        result = build_search_sql(cols, ["salud"], False)
        self.assertIsNotNone(result)
        sql, _ = result
        self._assert_no_trailing_comma(sql)

    def test_contains_from_clause(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("FROM public.snies_estadisticas_programa", sql)

    def test_contains_unir_filter(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("unir", sql.lower())
        self.assertIn("rioja", sql.lower())

    def test_core_columns_always_selected(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, _ = result
        for col in ("codigo_snies", "nombre_programa", "anio", "matriculados", "graduados"):
            self.assertIn(col, sql)

    def test_spec_null_when_absent(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("NULL AS specialization_id", sql)

    def test_spec_real_when_present(self):
        result = build_search_sql(_FULL_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("specialization_id", sql)
        self.assertNotIn("NULL AS specialization_id", sql)

    def test_nivel_academico_included_when_present(self):
        result = build_search_sql(_FULL_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("nivel_academico", sql)

    def test_nivel_formacion_included_when_present(self):
        result = build_search_sql(_FULL_COLS, ["contadur"], False)
        sql, _ = result
        self.assertIn("nivel_formacion", sql)


class TestBuildSearchSqlParams(unittest.TestCase):
    """Verify that user patterns are passed as bind params, not interpolated."""

    def test_single_pattern_produces_single_param(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        _, params = result
        self.assertEqual(len(params), 1)
        self.assertIn("%contadur%", params["pat0"])

    def test_multiple_patterns_produce_multiple_params(self):
        result = build_search_sql(_MIN_COLS, ["contadur", "seguridad", "salud"], False)
        _, params = result
        self.assertEqual(len(params), 3)
        self.assertIn("%contadur%", params["pat0"])
        self.assertIn("%seguridad%", params["pat1"])
        self.assertIn("%salud%", params["pat2"])

    def test_pattern_values_not_in_sql_body(self):
        """SQL body must contain %(pat0)s placeholders, not literal pattern values."""
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, params = result
        self.assertNotIn("contadur", sql)
        self.assertIn("%(pat0)s", sql)

    def test_unaccent_wraps_column_and_param(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], True)
        sql, params = result
        self.assertIn("unaccent(nombre_programa)", sql)
        self.assertIn("unaccent(%(pat0)s)", sql)

    def test_no_double_percent_placeholders(self):
        """SQL must use %(patN)s (single %) — %%(patN)s causes a psycopg2 syntax error."""
        for use_unaccent in (True, False):
            result = build_search_sql(_MIN_COLS, ["contadur", "seguridad"], use_unaccent)
            self.assertIsNotNone(result)
            sql, _ = result
            # No %%(  anywhere that would indicate a double-escaped placeholder
            self.assertNotIn("%%(", sql, msg=f"Double-%% placeholder found (use_unaccent={use_unaccent})")
            # Each placeholder appears as %(patN)s
            for i in range(2):
                self.assertIn(f"%(pat{i})s", sql,
                              msg=f"%(pat{i})s not found (use_unaccent={use_unaccent})")

    def test_no_unaccent_uses_plain_ilike(self):
        result = build_search_sql(_MIN_COLS, ["contadur"], False)
        sql, _ = result
        self.assertNotIn("unaccent", sql)
        self.assertIn("ILIKE", sql)

    def test_accent_normalized_in_param_when_no_unaccent(self):
        """With use_unaccent=False, accented chars in pattern become '_' in param."""
        result = build_search_sql(_MIN_COLS, ["contaduría"], False)
        _, params = result
        self.assertNotIn("í", params["pat0"])
        self.assertIn("_", params["pat0"])

    def test_accent_preserved_in_param_when_unaccent(self):
        """With use_unaccent=True, pattern is passed as-is (unaccent handles it in SQL)."""
        result = build_search_sql(_MIN_COLS, ["contaduría"], True)
        _, params = result
        self.assertIn("contaduría", params["pat0"])


if __name__ == "__main__":
    unittest.main()
