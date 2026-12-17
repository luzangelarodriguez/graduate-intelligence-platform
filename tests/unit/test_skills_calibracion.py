"""
Tests para los cambios de calibración de skills:
  - Umbral max(5, ceil(0.05 × n)), sin relleno por SOFT_MIN
  - Equivalencias en SKILL_ALIASES (ia, sql, api rest, presupuesto, bd…)
  - Nuevas palabras genéricas en TRANSVERSALES (lenguaje, aplicaciones)
  - Asignaturas en el cruce pero NO en skills_programa ni exclusivas
  - Nuevas skills de taxonomía (testing/QA, Visio, Bizagi, MicroStrategy, Scrum, Kanban)
"""
from __future__ import annotations

import math
import pytest

from api.skills_analysis_logic import (
    HARD_CAP,
    MIN_FREQ_FLOOR,
    TRANSVERSALES,
    canonical_key,
    cross_analyze,
    frequency_threshold,
    is_transversal,
    norm,
    process_job_skill_rows,
)
from api.skill_aliases import SKILL_ALIASES


# ── 1. Umbral 5 %, piso 5 ───────────────────────────────────────────────────────

class TestFrequencyThreshold:
    def test_5_percent(self):
        # 100 matches → max(5, ceil(0.05 * 100)) = 5
        assert frequency_threshold(100) == 5

    def test_floor_5_small_corpus(self):
        # small corpus: ceil(0.05 * 10) = 1 → clamp to MIN_FREQ_FLOOR=5
        assert frequency_threshold(10) == MIN_FREQ_FLOOR
        assert frequency_threshold(10) == 5

    def test_floor_5_medium_corpus(self):
        # ceil(0.05 * 60) = 3 → still below floor → 5
        assert frequency_threshold(60) == 5

    def test_scales_above_floor(self):
        # 200 matches: ceil(0.05*200) = 10 > 5 → 10
        assert frequency_threshold(200) == 10

    def test_old_15_percent_would_be_higher(self):
        old = max(5, math.ceil(0.15 * 100))
        new = frequency_threshold(100)
        assert new < old

    def test_skill_with_4_vacancies_excluded(self):
        # With 20 jobs, threshold = max(5, ceil(1)) = 5; skill with freq=4 is out.
        # Build 20 jobs: common_skill in all 20, rare_skill in only 4.
        rows = []
        for job_id in range(20):
            rows.append({"match_id": job_id, "skill": "common_skill"})
        for job_id in range(4):
            rows.append({"match_id": job_id, "skill": "rare_skill"})
        result, n = process_job_skill_rows(rows)
        assert n == 20
        assert frequency_threshold(n) == 5
        skill_names = [r["skill"].lower() for r in result]
        assert "rare_skill" not in skill_names

    def test_skill_with_4_vacancies_excluded_even_if_few_skills(self):
        # Confirm no SOFT_MIN fill-up: even if only 1 skill passes, no padding.
        rows = []
        for job_id in range(100):
            rows.append({"match_id": job_id, "skill": "common_skill"})
        for job_id in range(4):
            rows.append({"match_id": 1000 + job_id, "skill": f"rare_skill_{job_id}"})
        result, _ = process_job_skill_rows(rows)
        # Only common_skill passes (freq=100 >= 5); 4 rare skills each have freq=1 < 5
        skill_names = [r["skill"].lower() for r in result]
        for rare_id in range(4):
            assert f"rare_skill_{rare_id}" not in skill_names


# ── 2. HARD_CAP ─────────────────────────────────────────────────────────────────

class TestHardCap:
    def _make_rows(self, n_jobs: int, skills_per_job: int) -> list[dict]:
        rows = []
        for job_id in range(n_jobs):
            for skill_idx in range(skills_per_job):
                rows.append({"match_id": job_id, "skill": f"skill_{skill_idx}"})
        return rows

    def test_hard_cap_respected(self):
        # 500 jobs with 100 skills each → 100 unique skills all above threshold
        # hard cap = 60 → returns at most 60
        rows = self._make_rows(500, 100)
        result, _ = process_job_skill_rows(rows)
        assert len(result) <= HARD_CAP


# ── 3. Equivalencias SKILL_ALIASES ─────────────────────────────────────────────

class TestEquivalencias:
    def test_ia_maps_to_inteligencia_artificial(self):
        assert SKILL_ALIASES.get("ia") == "inteligencia artificial"
        assert canonical_key("IA") == canonical_key("Inteligencia Artificial")

    def test_sql_maps_to_bases_de_datos(self):
        assert SKILL_ALIASES.get("sql") == "bases de datos"
        assert canonical_key("SQL") == canonical_key("bases de datos")

    def test_nosql_mysql_postgresql_same_key(self):
        assert canonical_key("NoSQL") == canonical_key("MySQL")
        assert canonical_key("PostgreSQL") == canonical_key("bases de datos")

    def test_api_rest_maps_to_api(self):
        assert canonical_key("API REST") == canonical_key("api")
        assert canonical_key("APIs REST") == canonical_key("api")

    def test_presupuesto_singular_plural(self):
        assert canonical_key("presupuesto") == canonical_key("presupuestos")

    def test_cadena_abastecimiento_suministro(self):
        assert canonical_key("cadena de abastecimiento") == canonical_key("cadena de suministro")

    def test_kpi_indicadores_equivalentes(self):
        assert canonical_key("kpi") == canonical_key("indicadores kpi")
        assert canonical_key("indicadores") == canonical_key("indicadores kpi")

    def test_supply_chain_maps_to_cadena_suministro(self):
        assert canonical_key("supply chain") == canonical_key("cadena de suministro")

    def test_base_de_datos_singular(self):
        # "base de datos" (singular) → norm_match depluralize → "base de dato"
        # then SKILL_ALIASES maps to "bases de datos"
        assert canonical_key("base de datos") == "bases de datos"
        assert canonical_key("base de datos") == canonical_key("sql")

    def test_bd_maps_to_bases_de_datos(self):
        assert canonical_key("BD") == "bases de datos"
        assert canonical_key("bd") == canonical_key("sql")


# ── 4. Equivalencias en cross_analyze ──────────────────────────────────────────

class TestEquivalenciasEnCruce:
    def _prog(self, skill: str) -> list[dict]:
        return [{"skill": skill, "asignaturas": [], "cobertura": 1}]

    def test_market_sql_covered_by_prog_bases_de_datos(self):
        market = [{"skill": "SQL", "frecuencia": 10}]
        prog = self._prog("Bases de Datos")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1
        assert len(result["brechas"]) == 0

    def test_market_bases_de_datos_covered_by_prog_sql(self):
        market = [{"skill": "Bases de Datos", "frecuencia": 8}]
        prog = self._prog("SQL")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_market_ia_covered_by_prog_inteligencia_artificial(self):
        market = [{"skill": "IA", "frecuencia": 5}]
        prog = self._prog("Inteligencia Artificial")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_market_api_rest_covered_by_prog_api(self):
        market = [{"skill": "API REST", "frecuencia": 7}]
        prog = self._prog("API")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_market_presupuesto_covered_by_prog_presupuestos(self):
        market = [{"skill": "presupuesto", "frecuencia": 6}]
        prog = self._prog("Presupuestos")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_market_kpi_covered_by_prog_indicadores_kpi(self):
        market = [{"skill": "kpi", "frecuencia": 4}]
        prog = self._prog("Indicadores KPI")
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1


# ── 5. Cruce con nombres de asignaturas ────────────────────────────────────────

class TestAsignaturaEnCruce:
    def test_market_skill_covered_by_asignatura_name(self):
        # Market skill "Presupuesto Empresarial" should be covered if there's
        # an asignatura called "Presupuesto Empresarial" in skills_programa_for_matching.
        market = [{"skill": "Presupuesto Empresarial", "frecuencia": 5}]
        prog = [{"skill": "Presupuesto Empresarial", "asignaturas": ["Presupuesto Empresarial"], "cobertura": 1}]
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_asignatura_does_not_duplicate_existing_skill(self):
        from api.skills_analysis_logic import canonical_key as ck
        existing_key = ck("Planeacion Estrategica")
        new_key = ck("Planeación Estratégica")
        assert existing_key == new_key  # deduplication relies on this

    def _simulate_market_analysis(self, prog_skills_rows, asig_names):
        """
        Simulate the _market_analysis_for_program logic for the asignatura part:
        returns (skills_programa, skills_programa_for_matching).
        """
        from api.skills_analysis_logic import canonical_key as ck
        skills_programa = list(prog_skills_rows)
        existing_keys = {ck(s["skill"]) for s in skills_programa}
        skills_programa_for_matching = list(skills_programa)
        for asig in asig_names:
            if asig and ck(asig) not in existing_keys:
                skills_programa_for_matching.append({"skill": asig, "asignaturas": [asig], "cobertura": 1})
                existing_keys.add(ck(asig))
        return skills_programa, skills_programa_for_matching

    def test_asignatura_not_in_skills_programa(self):
        """Asignatura names added only to matching list, NOT to skills_programa."""
        base_skills = [{"skill": "Python", "asignaturas": ["Programación I"], "cobertura": 1}]
        asig_names = ["Presupuesto Empresarial", "Gestión Financiera"]
        skills_programa, skills_for_matching = self._simulate_market_analysis(base_skills, asig_names)
        # skills_programa must NOT include the asignatura-only entries
        sp_names = {s["skill"] for s in skills_programa}
        assert "Presupuesto Empresarial" not in sp_names
        assert "Gestión Financiera" not in sp_names
        # but they ARE in the matching list
        sm_names = {s["skill"] for s in skills_for_matching}
        assert "Presupuesto Empresarial" in sm_names
        assert "Gestión Financiera" in sm_names

    def test_asignatura_not_in_exclusivas(self):
        """exclusivas_programa derives from skills_programa, so asignaturas stay out."""
        base_skills = [{"skill": "Python", "asignaturas": ["Programación I"], "cobertura": 1}]
        asig_names = ["Matemáticas Financieras"]
        skills_programa, _ = self._simulate_market_analysis(base_skills, asig_names)
        # cross_analyze exclusivas come from skills_programa, not the matching list
        market = [{"skill": "Python", "frecuencia": 10}]
        result = cross_analyze(market, skills_programa)
        exclusivas = {s["skill"] for s in result.get("exclusivas_programa", [])}
        assert "Matemáticas Financieras" not in exclusivas


# ── 6. TRANSVERSALES ampliadas ─────────────────────────────────────────────────

class TestTransversalesAmpliadas:
    def test_lenguaje_es_transversal(self):
        assert is_transversal("lenguaje")
        assert is_transversal("Lenguaje")

    def test_aplicaciones_es_transversal(self):
        assert is_transversal("aplicaciones")
        assert is_transversal("Aplicaciones")

    def test_administracion_ya_era_transversal(self):
        assert is_transversal("administración")
        assert is_transversal("administracion")

    def test_evaluacion_ya_era_transversal(self):
        assert is_transversal("evaluación")

    def test_gestion_ya_era_transversal(self):
        assert is_transversal("gestión")

    def test_specific_skill_no_es_transversal(self):
        assert not is_transversal("Python")
        assert not is_transversal("SQL")
        assert not is_transversal("Presupuestos")


# ── 7. Nuevas skills de taxonomía ──────────────────────────────────────────────

class TestNuevasTaxonomia:
    def _extract(self, text: str) -> set[str]:
        from scrapers.taxonomy.domain_taxonomy import SKILL_DEFINITIONS, normalize_text
        found = set()
        norm_text = normalize_text(text)
        for skill in SKILL_DEFINITIONS:
            names_to_check = [skill.canonical_name] + list(skill.aliases)
            for name in names_to_check:
                if normalize_text(name) in norm_text:
                    found.add(skill.canonical_name)
                    break
        return found

    def test_qa_testing_extracted(self):
        skills = self._extract("Se requiere experiencia en QA, testing y pruebas de software")
        assert "testing" in skills

    def test_qa_alone_extracted(self):
        skills = self._extract("Analista QA con experiencia en quality assurance")
        assert "testing" in skills

    def test_visio_extracted(self):
        skills = self._extract("Manejo de Microsoft Visio para diagramas de procesos")
        assert "visio" in skills

    def test_bizagi_extracted(self):
        skills = self._extract("Modelamiento de procesos en Bizagi Modeler")
        assert "bizagi" in skills

    def test_microstrategy_extracted(self):
        skills = self._extract("Uso de MicroStrategy para reportes de inteligencia de negocios")
        assert "microstrategy" in skills

    def test_scrum_extracted(self):
        skills = self._extract("Certificación Scrum Master, metodología Scrum")
        assert "scrum" in skills

    def test_kanban_extracted(self):
        skills = self._extract("Gestión de tablero Kanban y metodologías ágiles")
        assert "kanban" in skills

    def test_existing_skills_unaffected(self):
        # Spot-check that existing skills still resolve
        skills = self._extract("Python, SQL, Power BI, Excel avanzado")
        assert "excel avanzado" in skills

    def test_no_regression_in_taxonomy_keys(self):
        from scrapers.taxonomy.domain_taxonomy import SKILL_BY_CANONICAL
        for name in ("testing", "visio", "bizagi", "microstrategy", "scrum", "kanban"):
            assert name in SKILL_BY_CANONICAL, f"'{name}' missing from taxonomy"
