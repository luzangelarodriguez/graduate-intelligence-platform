"""
Tests para los cambios de calibración de skills:
  - Umbral 5 % con mínimo de 30 skills (SOFT_MIN)
  - Equivalencias en SKILL_ALIASES (ia, sql, api rest, presupuesto…)
  - Nuevas palabras genéricas en TRANSVERSALES (lenguaje, aplicaciones)
  - Inclusión de asignaturas en el cruce
  - Nuevas skills de taxonomía (testing/QA, Visio, Bizagi, MicroStrategy, Scrum, Kanban)
"""
from __future__ import annotations

import math
import pytest

from api.skills_analysis_logic import (
    HARD_CAP,
    SOFT_MIN,
    TRANSVERSALES,
    canonical_key,
    cross_analyze,
    frequency_threshold,
    is_transversal,
    norm,
    process_job_skill_rows,
)
from api.skill_aliases import SKILL_ALIASES


# ── 1. Umbral 5 % ───────────────────────────────────────────────────────────────

class TestFrequencyThreshold:
    def test_5_percent(self):
        # 100 matches → ceil(0.05 * 100) = 5
        assert frequency_threshold(100) == 5

    def test_minimum_2(self):
        # very small corpus: ceil(0.05 * 10) = 1 → clamp to 2
        assert frequency_threshold(10) == 2

    def test_old_15_percent_would_be_higher(self):
        # 100 matches: old threshold was ceil(0.15*100)=15, new is 5
        old = max(2, math.ceil(0.15 * 100))
        new = frequency_threshold(100)
        assert new < old


# ── 2. SOFT_MIN y HARD_CAP ─────────────────────────────────────────────────────

class TestSoftMin:
    def _make_rows(self, n_jobs: int, skills_per_job: int) -> list[dict]:
        """n_jobs jobs each with `skills_per_job` distinct skills."""
        rows = []
        for job_id in range(n_jobs):
            for skill_idx in range(skills_per_job):
                rows.append({"match_id": job_id, "skill": f"skill_{skill_idx}"})
        return rows

    def test_returns_at_least_soft_min_when_enough_skills(self):
        # 50 jobs, each with 40 unique skills → 40 skills total, each with freq=50
        # 5% threshold: ceil(0.05*50)=3, all 40 survive → 40 >= SOFT_MIN(30)
        rows = self._make_rows(50, 40)
        result, n = process_job_skill_rows(rows)
        assert len(result) >= SOFT_MIN

    def test_soft_min_fallback_when_threshold_too_strict(self):
        # 200 jobs with 5 skills; 1 skill appears in all 200, others in only 1
        # 5% threshold = ceil(0.05*200)=10 → only 1 skill passes (freq=200)
        # 4 more have freq=1 → need fallback to reach SOFT_MIN=30
        rows = []
        for job_id in range(200):
            rows.append({"match_id": job_id, "skill": "skill_common"})
        # Add 50 rare skills, each appearing in 1 unique job
        for rare_id in range(50):
            rows.append({"match_id": 1000 + rare_id, "skill": f"rare_skill_{rare_id}"})
        result, _ = process_job_skill_rows(rows)
        # Should reach SOFT_MIN (30) or all available (51 total unique skills)
        assert len(result) >= min(SOFT_MIN, 51)

    def test_hard_cap_respected(self):
        # 500 jobs with 100 skills each, all equally frequent → 100 skills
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
        # an asignatura called "Presupuesto Empresarial" in prog_skills.
        market = [{"skill": "Presupuesto Empresarial", "frecuencia": 5}]
        prog = [{"skill": "Presupuesto Empresarial", "asignaturas": ["Presupuesto Empresarial"], "cobertura": 1}]
        result = cross_analyze(market, prog)
        assert len(result["fortalezas"]) == 1

    def test_asignatura_does_not_duplicate_existing_skill(self):
        # If asignatura name equals an existing skill, it shouldn't appear twice
        # This tests the logic in _market_analysis_for_program's deduplication.
        from api.skills_analysis_logic import canonical_key as ck
        existing_key = ck("Planeacion Estrategica")
        new_key = ck("Planeación Estratégica")
        assert existing_key == new_key  # deduplication relies on this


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
