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


def test_gestion_accepts_negocios_internacionales_jobs() -> None:
    # Vacantes reclasificadas de "gestion" a "negocios_internacionales" deben
    # seguir llegando a programas de gestión.
    assert _domains_compatible("gestion", "negocios_internacionales"), (
        "gestion programs must receive negocios_internacionales jobs because "
        "load_jobs reclassifies jobs at match time"
    )


def test_project_management_accepts_negocios_internacionales_jobs() -> None:
    assert _domains_compatible("project_management", "negocios_internacionales")


# ---------------------------------------------------------------------------
# (a) 5 vacantes realistas que antes eran "gestion", ahora "negocios_internacionales"
#     → _domains_compatible sigue siendo True para los programas que antes las aceptaban
# ---------------------------------------------------------------------------

_JOB_TEXTS_RECLASSIFIED = [
    "Analista de comercio exterior — gestión de importaciones y exportaciones para empresa colombiana",
    "Agente de aduanas con experiencia en trámites aduaneros, aforos y declaraciones de importación",
    "Coordinador de logística internacional y freight forwarding, cadena de suministro global",
    "Ejecutivo de cuenta internacional para manejo de exportaciones y relaciones con clientes externos",
    "Trader internacional en empresa de supply chain internacional y comercio exterior B2B",
]


@pytest.mark.parametrize("text", _JOB_TEXTS_RECLASSIFIED)
def test_reclassified_job_domain(text: str) -> None:
    assert _infer_domain(text) == "negocios_internacionales", (
        f"Expected negocios_internacionales but got different domain for: {text[:60]}"
    )


@pytest.mark.parametrize("text", _JOB_TEXTS_RECLASSIFIED)
def test_gestion_program_still_accepts_reclassified_jobs(text: str) -> None:
    job_domain = _infer_domain(text)
    assert _domains_compatible("gestion", job_domain), (
        f"gestion program must still accept job: {text[:60]}"
    )


@pytest.mark.parametrize("text", _JOB_TEXTS_RECLASSIFIED)
def test_project_management_program_still_accepts_reclassified_jobs(text: str) -> None:
    job_domain = _infer_domain(text)
    assert _domains_compatible("project_management", job_domain), (
        f"project_management program must still accept job: {text[:60]}"
    )


# ---------------------------------------------------------------------------
# (b) Snapshot de compatibilidad — solo diferencias introducidas por este PR
# ---------------------------------------------------------------------------

def test_compatibility_snapshot_additions_only() -> None:
    """
    Verifica que las ÚNICAS adiciones al snapshot de compatibilidad son:
      - gestion ahora acepta negocios_internacionales
      - project_management ahora acepta negocios_internacionales
    No se elimina ninguna entrada existente.
    """
    baseline = {
        "datos":    {"datos", "software"},
        "software": {"software", "datos"},
        "gestion":  {"gestion"},
        "seguridad":{"seguridad", "redes"},
        "redes":    {"redes", "seguridad"},
        "criminologia": {"criminologia"},
        "education":    {"education"},
        "finanzas": {"finanzas"},
        "project_management": {"project_management", "gestion"},
        "marketing_commercial": {"marketing_commercial"},
        "general":  {"general"},
    }
    current = {k: set(v) for k, v in _COMPATIBLE_DOMAINS.items()
               if k != "negocios_internacionales"}

    # Every baseline entry must be a SUBSET of current (nothing removed)
    for domain, old_set in baseline.items():
        cur_set = current.get(domain, set())
        assert old_set <= cur_set, (
            f"Compatibility entries removed for '{domain}': {old_set - cur_set}"
        )

    # Only allowed additions (negocios_internacionales + sst domain from programa-150)
    expected_additions = {
        "gestion": {"negocios_internacionales"},
        "project_management": {"negocios_internacionales"},
        "sst": {"sst"},
    }
    for domain, cur_set in current.items():
        old_set = baseline.get(domain, set())
        added = cur_set - old_set
        if added:
            allowed = expected_additions.get(domain, set())
            assert added == allowed, (
                f"Unexpected additions in '{domain}': {added - allowed}"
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
