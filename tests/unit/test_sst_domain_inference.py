"""
Tests de inferencia de dominio para el nuevo dominio "sst"
(Seguridad y Salud en el Trabajo, programa 150).

Estrategia: Python-only, sin BD.
  - Importa _infer_domain desde ml.academic_relevance_engine.
  - Verifica que títulos de vacantes SST → dominio "sst".
  - Verifica que dominios anteriores NO cambian (non-regression).

Clases de prueba:
  1. TestSSTDomainInference      — títulos SST → "sst".
  2. TestNoRegressionDomainInference — títulos no-SST → dominio original.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.academic_relevance_engine import _infer_domain


# ---------------------------------------------------------------------------
# 1. SST titles → "sst"
# ---------------------------------------------------------------------------

class TestSSTDomainInference:
    """Vacancy titles from the SST domain must resolve to domain="sst"."""

    @pytest.mark.parametrize("title", [
        "Coordinador SST",
        "Coordinador HSEQ",
        "Coordinador de Seguridad y Salud en el Trabajo",
        "Profesional SG-SST",
        "Profesional en Seguridad y Salud en el Trabajo",
        "Especialista SG-SST",
        "Inspector HSE",
        "Inspector HSEQ",
        "Lider HSEQ",
        "Líder HSEQ Planta",
        "Higiene Industrial",
        "Medico en Salud Ocupacional",
        "Auditor SG-SST",
        "Asesor ARL",
        "Capacitador SST",
        "SGSST Coordinador",
    ])
    def test_sst_title_infers_sst(self, title: str):
        domain = _infer_domain(title)
        assert domain == "sst", (
            f"Expected 'sst' for {title!r}, got {domain!r}"
        )


# ---------------------------------------------------------------------------
# 2. Non-regression — previously-inferred domains must not change
# ---------------------------------------------------------------------------

class TestNoRegressionDomainInference:
    """Titles that resolved to a specific non-SST domain before the SST
    changes must still resolve to the same domain."""

    @pytest.mark.parametrize("title,expected_domain", [
        # datos (data analytics / data science bucket name in engine)
        ("Data Analyst Senior",                     "datos"),
        ("Analista de Datos Junior",                "datos"),
        ("Data Scientist",                          "datos"),
        ("Machine Learning Engineer",               "datos"),
        # software
        ("Senior Software Engineer",                "software"),
        # cybersecurity → "seguridad" in engine
        ("Analista de Ciberseguridad",              "seguridad"),
        # education
        ("Docente de Preescolar",                   "education"),
        # project_management
        ("Project Manager",                         "project_management"),
        ("Gerente de Proyectos TI",                 "project_management"),
        # negocios_internacionales
        ("Analista de Comercio Exterior",           "negocios_internacionales"),
        ("Agente de Aduanas",                       "negocios_internacionales"),
        # marketing_commercial
        ("Especialista en Marketing Digital",       "marketing_commercial"),
        ("Community Manager",                       "marketing_commercial"),
        # finanzas
        ("Analista Financiero",                     "finanzas"),
    ])
    def test_prior_domain_unchanged(self, title: str, expected_domain: str):
        domain = _infer_domain(title)
        assert domain == expected_domain, (
            f"Domain changed for {title!r}: expected {expected_domain!r}, got {domain!r}"
        )
