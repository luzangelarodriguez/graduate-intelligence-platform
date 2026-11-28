"""
Tests for the negocios_internacionales domain added to the matching engine.

Coverage:
  (a) snapshot: _infer_domain on existing programs unchanged after adding new domain
  (b) new domain: 'Pregrado en Negocios Internacionales' → 'negocios_internacionales'
  (c) compatibility: negocios_internacionales accepts gestion; gestion unchanged
  (d) acquisition config: DEFAULT_DOMAINS / FALLBACK_QUERIES / DOMAIN_SPANISH_QUERIES
"""
from __future__ import annotations

import pytest

from ml.academic_relevance_engine import (
    _COMPATIBLE_DOMAINS,
    _DOMAIN_BUCKETS,
    _domains_compatible,
    _infer_domain,
)


# ---------------------------------------------------------------------------
# (a) Snapshot — existing programs must be unchanged
# ---------------------------------------------------------------------------

EXISTING_PROGRAM_DOMAINS = [
    ("Especialización en Visual Analytics y Big Data", "datos"),
    ("Maestría en Inteligencia Artificial", "general"),
    ("Especialización en Criminología", "criminologia"),
    ("Especialización en Neuropsicología y Educación", "education"),
    ("Especialización en Dirección y Gestión de Proyectos", "project_management"),
    ("Ingeniería Informática", "general"),
    ("Pregrado en Marketing y Publicidad", "marketing_commercial"),
]


@pytest.mark.parametrize("program_name,expected_domain", EXISTING_PROGRAM_DOMAINS)
def test_existing_programs_domain_unchanged(program_name: str, expected_domain: str) -> None:
    assert _infer_domain(program_name, program_name=program_name) == expected_domain


# ---------------------------------------------------------------------------
# (b) New domain: Negocios Internacionales
# ---------------------------------------------------------------------------

def test_negocios_internacionales_program_infers_new_domain() -> None:
    assert _infer_domain(
        "Pregrado en Negocios Internacionales",
        program_name="Pregrado en Negocios Internacionales",
    ) == "negocios_internacionales"


def test_negocios_internacionales_domain_in_buckets() -> None:
    assert "negocios_internacionales" in _DOMAIN_BUCKETS


def test_negocios_internacionales_bucket_before_gestion() -> None:
    keys = list(_DOMAIN_BUCKETS.keys())
    assert keys.index("negocios_internacionales") < keys.index("gestion"), (
        "negocios_internacionales must appear before gestion in _DOMAIN_BUCKETS "
        "so it wins ties when 'negocios' matches both buckets"
    )


def test_negocios_internacionales_bucket_keywords() -> None:
    kws = _DOMAIN_BUCKETS["negocios_internacionales"]
    required = {
        "comercio exterior", "comercio internacional", "negocios internacionales",
        "aduana", "aduanas", "importaciones", "exportaciones", "logistica internacional",
    }
    assert required.issubset(set(kws)), f"Missing keywords: {required - set(kws)}"


@pytest.mark.parametrize("text", [
    "analista de comercio exterior",
    "importaciones y exportaciones",
    "logistica internacional",
    "agente de aduanas Colombia",
])
def test_negocios_internacionales_keyword_texts_infer_domain(text: str) -> None:
    assert _infer_domain(text) == "negocios_internacionales"


# ---------------------------------------------------------------------------
# (c) Compatibility
# ---------------------------------------------------------------------------

def test_negocios_internacionales_compatible_with_gestion() -> None:
    assert "gestion" in _COMPATIBLE_DOMAINS["negocios_internacionales"]
    assert _domains_compatible("negocios_internacionales", "gestion")
    assert _domains_compatible("negocios_internacionales", "negocios_internacionales")


def test_gestion_compatible_domains_unchanged() -> None:
    assert _COMPATIBLE_DOMAINS["gestion"] == {"gestion"}, (
        "_COMPATIBLE_DOMAINS['gestion'] must not be modified by the new domain"
    )


def test_gestion_does_not_accept_negocios_internacionales_jobs() -> None:
    assert not _domains_compatible("gestion", "negocios_internacionales"), (
        "gestion programs should not receive negocios_internacionales jobs "
        "(asymmetric compatibility is intentional)"
    )


# ---------------------------------------------------------------------------
# (d) Acquisition configuration
# ---------------------------------------------------------------------------

def test_negocios_internacionales_in_fallback_queries() -> None:
    from scripts.run_acquisition import FALLBACK_QUERIES
    assert "negocios_internacionales" in FALLBACK_QUERIES
    queries = FALLBACK_QUERIES["negocios_internacionales"]
    assert len(queries) >= 5
    assert any("comercio exterior" in q for q in queries)
    assert any("aduanas" in q or "agente de aduanas" in q for q in queries)


def test_negocios_internacionales_in_default_domains() -> None:
    from scripts.run_acquisition import DEFAULT_DOMAINS
    assert "negocios_internacionales" in DEFAULT_DOMAINS


def test_negocios_internacionales_in_domain_spanish_queries() -> None:
    from graduate_intelligence_platform.backend.app.academic_job_acquisition import (
        DOMAIN_SPANISH_QUERIES,
    )
    assert "negocios_internacionales" in DOMAIN_SPANISH_QUERIES
    queries = DOMAIN_SPANISH_QUERIES["negocios_internacionales"]
    assert len(queries) >= 5
    assert any("comercio exterior" in q for q in queries)
