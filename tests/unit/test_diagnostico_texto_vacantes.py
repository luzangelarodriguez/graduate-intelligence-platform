"""
Tests unitarios para scripts/diag/diagnostico_texto_vacantes.py.

Estrategia: solo funciones puras; sin BD.
  1. TestMaskPii            — enmascarado de emails, teléfonos, URLs, números largos
  2. TestDetectBoilerplate  — detección de líneas repetidas por fuente
  3. TestNgrams             — extracción de n-gramas no cubiertos
  4. TestNormalizeLine      — normalización de líneas
  5. TestSqlPlaceholders    — verificación estática: ningún placeholder sin params,
                              ningún %% en SQLs que se pasan a _query con dict de params
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import re as _re

import scripts.diag.diagnostico_texto_vacantes as _diag_mod
from scripts.diag.diagnostico_texto_vacantes import (
    classify_privacy_presence,
    classify_skill_origin,
    detect_boilerplate,
    mask_pii,
    normalize_line,
    privacy_substrings_in_text,
    skill_in_stored_list,
    top_ngrams_uncovered,
)


# ---------------------------------------------------------------------------
# 1. PII masking
# ---------------------------------------------------------------------------

class TestMaskPii(unittest.TestCase):

    def test_masks_email(self):
        result = mask_pii("Contacto: recursos@empresa.com para más info.")
        self.assertNotIn("recursos@empresa.com", result)
        self.assertIn("[EMAIL]", result)

    def test_masks_email_subdomain(self):
        result = mask_pii("escribir a juan.perez@rrhh.empresa.co")
        self.assertNotIn("@rrhh.empresa.co", result)

    def test_masks_url_with_params(self):
        result = mask_pii("Ver oferta en https://empleo.com/jobs?id=123&ref=abc")
        self.assertNotIn("?id=123", result)
        self.assertIn("[URL]", result)

    def test_preserves_url_without_params(self):
        result = mask_pii("Visita https://empresa.com para aplicar.")
        self.assertIn("https://empresa.com", result)

    def test_masks_long_numbers(self):
        # 10-digit number may match as phone or as long number — both are correct
        result = mask_pii("Cédula: 1234567890 y NIT 900123456-1")
        self.assertNotIn("1234567890", result)
        self.assertTrue("[NUM]" in result or "[TEL]" in result)

    def test_preserves_short_numbers(self):
        result = mask_pii("Requerimos 2 años de experiencia y salario de $3500000.")
        self.assertIn("2", result)

    def test_no_mutation_on_clean_text(self):
        clean = "Empresa líder busca profesional con experiencia en logística."
        result = mask_pii(clean)
        self.assertEqual(result, clean)

    def test_masks_multiple_emails(self):
        result = mask_pii("cc: a@b.com y c@d.org para aplicar")
        self.assertEqual(result.count("[EMAIL]"), 2)


# ---------------------------------------------------------------------------
# 2. Boilerplate detection
# ---------------------------------------------------------------------------

class TestDetectBoilerplate(unittest.TestCase):

    def _make_jobs(self, lines_per_job: list[list[str]]) -> list[list[str]]:
        return lines_per_job

    def test_line_in_all_jobs_is_boilerplate(self):
        jobs = [
            ["empresa líder busca talentos", "envíe hoja de vida al correo"],
            ["empresa líder busca talentos", "se ofrece excelente remuneración"],
            ["empresa líder busca talentos", "horario de trabajo flexible"],
            ["empresa líder busca talentos", "prestaciones de ley completas"],
        ]
        result = detect_boilerplate(jobs, min_pct=0.25)
        lines = [r[0] for r in result]
        self.assertTrue(
            any("empresa lider busca talentos" in ln or "empresa líder busca talentos" in ln for ln in lines),
            f"Expected boilerplate line not found in {lines}",
        )

    def test_unique_line_not_boilerplate(self):
        jobs = [
            ["empresa xyz busca ingeniero de sistemas"],
            ["empresa abc requiere contador público"],
            ["empresa 123 necesita médico ocupacional"],
            ["empresa qrs contrata diseñador gráfico"],
        ]
        result = detect_boilerplate(jobs, min_pct=0.5)
        self.assertEqual(result, [])

    def test_exactly_at_threshold(self):
        # 2 out of 4 = 50%; threshold 50%
        common = "contrato a término indefinido y prestaciones"
        jobs = [
            [common, "busca contador público"],
            [common, "requiere abogado corporativo"],
            ["empresa xyz contrata diseñador"],
            ["se solicita médico especialista"],
        ]
        result = detect_boilerplate(jobs, min_pct=0.5)
        lines = [r[0] for r in result]
        self.assertTrue(any(common in ln for ln in lines))

    def test_empty_input_returns_empty(self):
        self.assertEqual(detect_boilerplate([]), [])

    def test_short_lines_excluded(self):
        # Lines shorter than 15 chars should not be reported
        jobs = [["ok", "ok", "ok"], ["ok", "ok"], ["ok"]]
        result = detect_boilerplate(jobs, min_pct=0.25)
        self.assertEqual(result, [])

    def test_sorted_by_count_desc(self):
        common1 = "política de protección de datos personales vigente"
        common2 = "ofrecemos estabilidad laboral y buen ambiente de trabajo"
        jobs = [
            [common1, common2],
            [common1, common2],
            [common1],
            [common2],
        ]
        result = detect_boilerplate(jobs, min_pct=0.25)
        counts = [r[1] for r in result]
        self.assertEqual(counts, sorted(counts, reverse=True))


# ---------------------------------------------------------------------------
# 3. N-gram extraction
# ---------------------------------------------------------------------------

class TestNgrams(unittest.TestCase):

    def _run(self, descs, covered_terms=None, prog=None):
        covered = frozenset(covered_terms or [])
        prog_skills = frozenset(prog or [])
        results, _ = top_ngrams_uncovered(descs, covered, prog_skills, min_count=1)
        return results

    def test_unigram_found(self):
        descs = ["analisis financiero", "analisis contable", "analisis tributario"]
        results = self._run(descs)
        grams = [r[0] for r in results]
        self.assertIn("analisis", grams)

    def test_bigram_found(self):
        descs = ["seguridad industrial", "seguridad industrial avanzada", "seguridad industrial certificada"]
        results = self._run(descs)
        grams = [r[0] for r in results]
        self.assertIn("seguridad industrial", grams)

    def test_covered_ngram_excluded(self):
        descs = ["python avanzado", "python intermedio", "python basico"]
        covered = frozenset(["python"])
        results = self._run(descs, covered_terms=["python"])
        grams = [r[0] for r in results]
        self.assertNotIn("python", grams)

    def test_in_programa_marked(self):
        descs = ["nomina electronica", "nomina electronica avanzada", "manejo nomina electronica"]
        prog = frozenset(["nomina electronica"])
        results = self._run(descs, prog=["nomina electronica"])
        marked = [(g, m) for g, _, m in results if g == "nomina electronica"]
        self.assertTrue(marked and marked[0][1])

    def test_not_in_programa_not_marked(self):
        descs = ["outsourcing contable", "outsourcing contable avanzado", "servicios outsourcing"]
        results = self._run(descs)
        for gram, count, in_prog in results:
            if gram == "outsourcing":
                self.assertFalse(in_prog)

    def test_stopwords_filtered(self):
        # "de", "la", "en" are stopwords and should not appear as unigrams
        descs = ["trabajo de campo en la empresa"] * 3
        results = self._run(descs)
        grams = [r[0] for r in results]
        for sw in ("de", "la", "en"):
            self.assertNotIn(sw, grams)

    def test_min_count_respected(self):
        # With min_count=2 (via top_ngrams_uncovered directly), only grams in 2+ docs should appear
        from scripts.diag.diagnostico_texto_vacantes import top_ngrams_uncovered
        descs = ["auditoria interna", "auditoria externa", "revision contable"]
        results, _ = top_ngrams_uncovered(descs, frozenset(), frozenset(), min_count=2)
        grams = [r[0] for r in results]
        self.assertIn("auditoria", grams)
        self.assertNotIn("revision", grams)

    def test_empty_descriptions(self):
        results = self._run([])
        self.assertEqual(results, [])

    def test_max_doc_freq_excludes_boilerplate(self):
        """N-gramas en >40% de docs deben ser excluidos con max_doc_freq=0.40."""
        # 5 docs, "aplicaste" aparece en 4 (80%) y "analisis" en 2 (40%)
        descs = [
            "aplicaste a esta oferta analisis financiero",
            "aplicaste a esta oferta",
            "aplicaste a esta oferta analisis tributario",
            "aplicaste a esta oferta",
            "contabilidad avanzada",
        ]
        results, n_excl = top_ngrams_uncovered(
            descs, frozenset(), frozenset(), min_count=1, max_doc_freq=0.40
        )
        grams = [r[0] for r in results]
        self.assertNotIn("aplicaste", grams, "aplicaste en 80% de docs debio ser excluido")
        self.assertGreater(n_excl, 0, "Se esperaba al menos un n-grama excluido")

    def test_max_doc_freq_returns_exclusion_count(self):
        """top_ngrams_uncovered debe retornar (list, int)."""
        descs = ["texto uno", "texto dos", "texto tres"]
        result = top_ngrams_uncovered(descs, frozenset(), frozenset(), min_count=1)
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)
        self.assertIsInstance(result[0], list)
        self.assertIsInstance(result[1], int)


# ---------------------------------------------------------------------------
# 4. normalize_line
# ---------------------------------------------------------------------------

class TestNormalizeLine(unittest.TestCase):

    def test_strips_accents(self):
        result = normalize_line("Protección de datos personales")
        self.assertIn("proteccion", result)
        self.assertNotIn("ó", result)

    def test_lowercases(self):
        result = normalize_line("EMPRESA LÍDER EN COLOMBIA")
        self.assertEqual(result, result.lower())

    def test_collapses_whitespace(self):
        result = normalize_line("hola   mundo   test")
        self.assertNotIn("  ", result)

    def test_strips_leading_trailing(self):
        result = normalize_line("  texto con espacios  ")
        self.assertEqual(result, result.strip())


# ---------------------------------------------------------------------------
# 5. SQL placeholder validation
# ---------------------------------------------------------------------------

class TestSqlPlaceholders(unittest.TestCase):
    """
    Verifica estáticamente que cada _SQL_* del script:
    - No contiene %%(  cuando se pasa como SQL directo a psycopg2 con un dict de params.
    - Tiene el mismo número de %(key)s referencias que llaves en el dict de params
      con el que se llama desde el script.
    """

    # Mapping: (sql_constant_name, params_dict_used_in_script)
    _CASES = [
        ("_SQL_MATCHES",         {"program_id": 150}),
        ("_SQL_JOB_EMPLEOS",     {"ids": ["1", "2"]}),
        ("_SQL_JOB_JOBS",        {"ids": ["1", "2"]}),
        ("_SQL_PROGRAM_SKILLS",   {"program_id": 150}),
        ("_SQL_I_MARKET_SAMPLE",    {"program_id": 150}),
        ("_SQL_I7_JOB_TEXT",        {"job_ids": ["1", "2"]}),
        ("_SQL_I7_JOB_SKILLS_PRIV", {"job_ids": ["1", "2"]}),
        # _SQL_TABLE_EXISTS uses %s positional, not %(key)s — tested separately
    ]

    def test_no_double_percent_placeholder_in_named_sqls(self):
        """Ninguna constante SQL con params nombrados debe contener %%(."""
        for name, _ in self._CASES:
            sql = getattr(_diag_mod, name)
            self.assertNotIn(
                "%%(", sql,
                f"{name} contiene '%%(' que no será interpolado por psycopg2",
            )

    def test_named_placeholders_match_params_keys(self):
        """Los %(key)s en el SQL deben ser un subconjunto de las llaves del dict."""
        for name, params in self._CASES:
            sql = getattr(_diag_mod, name)
            keys_in_sql = set(_re.findall(r"%\((\w+)\)s", sql))
            self.assertTrue(
                keys_in_sql.issubset(set(params.keys())),
                f"{name}: placeholder keys {keys_in_sql - set(params.keys())} "
                f"no están en el dict de params {set(params.keys())}",
            )

    def test_table_exists_uses_positional_placeholder(self):
        """_SQL_TABLE_EXISTS debe usar %s posicional, no %(key)s."""
        sql = _diag_mod._SQL_TABLE_EXISTS
        self.assertIn("%s", sql)
        self.assertNotIn("%(", sql)

    def test_fetch_matches_passes_params_to_query(self):
        """
        fetch_matches NO debe formatear el SQL con % antes de pasar a _query;
        comprueba que _SQL_MATCHES sigue siendo un template válido (tiene %(program_id)s).
        """
        sql = _diag_mod._SQL_MATCHES
        self.assertIn("%(program_id)s", sql,
                      "_SQL_MATCHES debe contener %(program_id)s sin doble %%")
        self.assertNotIn("%%(program_id)s", sql,
                         "_SQL_MATCHES no debe contener %%(program_id)s")

    def test_no_unresolved_placeholder_after_format(self):
        """
        Si alguien aplicara % {"program_id": X} al SQL como antes del fix,
        el resultado NO debe contener %(  (el placeholder habría sido consumido).
        Esta prueba documenta que el fix elimina ese anti-patrón verificando que
        el SQL actual ya no admite esa operación (porque tiene un único %).
        """
        sql = _diag_mod._SQL_MATCHES
        # After proper formatting with params, no %(  should remain
        formatted = sql % {"program_id": 150}
        self.assertNotIn("%(", formatted,
                         "Tras aplicar % al SQL quedan placeholders sin resolver")


# ---------------------------------------------------------------------------
# 6. No %% outside _SQL_* constants
# ---------------------------------------------------------------------------

class TestNoBadPercent(unittest.TestCase):
    """
    Falla si queda %% en f-strings, prints o cualquier otro contexto
    fuera de las constantes _SQL_* del script.
    """

    def test_no_double_percent_outside_sql_constants(self):
        script_path = PROJECT_ROOT / "scripts" / "diag" / "diagnostico_texto_vacantes.py"
        source = script_path.read_text(encoding="utf-8")

        # Remove SQL constant triple-quoted string bodies
        source_no_sql = _re.sub(
            r'_SQL_\w+\s*=\s*"""[\s\S]*?"""',
            "",
            source,
        )

        violations = [
            f"linea ~{lineno}: {line.strip()}"
            for lineno, line in enumerate(source_no_sql.splitlines(), 1)
            if "%%" in line
        ]
        self.assertEqual(
            violations,
            [],
            "Se encontro %% fuera de constantes _SQL_*:\n" + "\n".join(violations),
        )


# ---------------------------------------------------------------------------
# 7. Sección I — funciones puras
# ---------------------------------------------------------------------------

class TestSectionIPure(unittest.TestCase):

    def test_skill_in_stored_list_found_exact(self):
        self.assertTrue(skill_in_stored_list(["proteccion de datos", "Python"], "proteccion de datos"))

    def test_skill_in_stored_list_found_accents(self):
        # "Protección de Datos" normalizes to "proteccion de datos"
        self.assertTrue(skill_in_stored_list(["Protección de Datos"], "proteccion de datos"))

    def test_skill_in_stored_list_not_found(self):
        self.assertFalse(skill_in_stored_list(["Python", "SQL"], "proteccion de datos"))

    def test_skill_in_stored_list_empty(self):
        self.assertFalse(skill_in_stored_list([], "proteccion de datos"))

    def test_classify_both(self):
        result = classify_privacy_presence(
            frozenset(["proteccion de datos"]),
            frozenset(["proteccion de datos"]),
            "proteccion de datos",
        )
        self.assertEqual(result, "both")

    def test_classify_only_stored(self):
        result = classify_privacy_presence(
            frozenset(["proteccion de datos"]),
            frozenset(),
            "proteccion de datos",
        )
        self.assertEqual(result, "only_stored")

    def test_classify_only_reext(self):
        result = classify_privacy_presence(
            frozenset(),
            frozenset(["proteccion de datos"]),
            "proteccion de datos",
        )
        self.assertEqual(result, "only_reext")

    def test_classify_neither(self):
        result = classify_privacy_presence(
            frozenset(["python"]),
            frozenset(["sql"]),
            "proteccion de datos",
        )
        self.assertEqual(result, "neither")

    def test_classify_target_not_privacy(self):
        # Works for any target_norm, not just privacy
        result = classify_privacy_presence(
            frozenset(["excel", "python"]),
            frozenset(["excel"]),
            "excel",
        )
        self.assertEqual(result, "both")


# ---------------------------------------------------------------------------
# 7. Section I7 pure functions
# ---------------------------------------------------------------------------

class TestSectionI7Pure(unittest.TestCase):

    def test_privacy_substrings_found(self):
        result = privacy_substrings_in_text(
            "politica de privacidad de datos",
            frozenset({"privacidad", "habeas data"}),
        )
        self.assertIn("privacidad", result)
        self.assertNotIn("habeas data", result)

    def test_privacy_substrings_none(self):
        result = privacy_substrings_in_text(
            "analista de sistemas senior",
            frozenset({"privacidad", "habeas data", "privacy"}),
        )
        self.assertEqual(result, frozenset())

    def test_privacy_substrings_multiple(self):
        result = privacy_substrings_in_text(
            "habeas data y privacidad",
            frozenset({"privacidad", "habeas data"}),
        )
        self.assertEqual(result, frozenset({"privacidad", "habeas data"}))

    def test_privacy_substrings_empty_text(self):
        self.assertEqual(
            privacy_substrings_in_text("", frozenset({"privacidad"})),
            frozenset(),
        )

    def test_classify_job_skills(self):
        self.assertEqual(classify_skill_origin(True, False), "job_skills")

    def test_classify_text_extract(self):
        self.assertEqual(classify_skill_origin(False, True), "text_extract")

    def test_classify_both(self):
        self.assertEqual(classify_skill_origin(True, True), "both")

    def test_classify_unknown(self):
        self.assertEqual(classify_skill_origin(False, False), "unknown")


if __name__ == "__main__":
    unittest.main()
