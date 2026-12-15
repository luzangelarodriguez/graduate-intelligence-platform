"""Tests for the 'administracion' domain addition."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pytest


# ---------------------------------------------------------------------------
# onboard_programa_completo: VALID_DOMAINS
# ---------------------------------------------------------------------------

def test_administracion_in_valid_domains():
    from scripts.ingesta.onboard_programa_completo import VALID_DOMAINS
    assert "administracion" in VALID_DOMAINS


def test_valid_domains_still_has_known_domains():
    from scripts.ingesta.onboard_programa_completo import VALID_DOMAINS
    for domain in ("finanzas", "gestion", "negocios_internacionales", "sst", "education"):
        assert domain in VALID_DOMAINS, f"Domain {domain!r} unexpectedly missing"


# ---------------------------------------------------------------------------
# run_acquisition: FALLBACK_QUERIES and DEFAULT_DOMAINS
# ---------------------------------------------------------------------------

def test_administracion_in_fallback_queries():
    from scripts.run_acquisition import FALLBACK_QUERIES
    assert "administracion" in FALLBACK_QUERIES
    terms = FALLBACK_QUERIES["administracion"]
    assert len(terms) > 0
    # Must include the requested terms
    joined = " ".join(terms).lower()
    for expected in ("administrador de empresas", "analista administrativo", "gerente de operaciones"):
        assert expected in joined, f"Expected term {expected!r} not found in FALLBACK_QUERIES['administracion']"


def test_administracion_in_default_domains():
    from scripts.run_acquisition import DEFAULT_DOMAINS
    assert "administracion" in DEFAULT_DOMAINS


def test_administracion_search_terms_always_uses_fallback():
    """_get_search_terms_for_domain must always return hardcoded list for 'administracion'."""
    from scripts.run_acquisition import _get_search_terms_for_domain, FALLBACK_QUERIES
    # With no planner, returns fallback
    terms_no_plan = _get_search_terms_for_domain("administracion", None)
    assert terms_no_plan == FALLBACK_QUERIES["administracion"]
    # With a planner that would normally be used, still returns fallback
    fake_plan = {
        "elempleo": {
            "search_terms": ["ingeniero", "programador"],
        }
    }
    terms_with_plan = _get_search_terms_for_domain("administracion", fake_plan)
    assert terms_with_plan == FALLBACK_QUERIES["administracion"], (
        "_get_search_terms_for_domain must ignore planner for 'administracion'"
    )


def test_existing_domains_unchanged():
    """Verify previously existing domain queries are still present and unchanged."""
    from scripts.run_acquisition import FALLBACK_QUERIES, DEFAULT_DOMAINS
    for domain in ("finanzas", "negocios_internacionales", "sst", "education", "marketing_commercial"):
        assert domain in FALLBACK_QUERIES, f"FALLBACK_QUERIES missing domain {domain!r}"
        assert domain in DEFAULT_DOMAINS, f"DEFAULT_DOMAINS missing domain {domain!r}"


# ---------------------------------------------------------------------------
# scrapers/taxonomy/domain_taxonomy.py: DomainDefinition and skills
# ---------------------------------------------------------------------------

def test_administracion_domain_definition_exists():
    from scrapers.taxonomy.domain_taxonomy import DOMAIN_DEFINITIONS, DOMAIN_BY_CODE
    assert "administracion" in DOMAIN_BY_CODE
    domain = DOMAIN_BY_CODE["administracion"]
    assert domain.name
    assert len(domain.terms) > 0


def test_administracion_domain_terms_include_key_words():
    from scrapers.taxonomy.domain_taxonomy import DOMAIN_BY_CODE
    domain = DOMAIN_BY_CODE["administracion"]
    terms_joined = " ".join(domain.terms)
    for kw in ("administracion", "gestion comercial", "planeacion"):
        assert kw in terms_joined, f"Term {kw!r} missing from administracion domain terms"


def test_administracion_skills_defined():
    from scrapers.taxonomy.domain_taxonomy import SKILL_DEFINITIONS
    admin_skills = [s for s in SKILL_DEFINITIONS if s.domain == "administracion"]
    assert len(admin_skills) >= 7, f"Expected ≥7 skills for 'administracion', got {len(admin_skills)}"
    names = {s.canonical_name for s in admin_skills}
    for expected in ("planeacion estrategica", "gestion de talento humano", "presupuestos",
                     "indicadores kpi", "gestion de procesos", "analisis financiero basico",
                     "gestion comercial"):
        assert expected in names, f"Skill {expected!r} missing from administracion skills"


def test_existing_domain_definitions_unchanged():
    from scrapers.taxonomy.domain_taxonomy import DOMAIN_BY_CODE
    for code in ("finanzas", "management", "gestion_humana", "marketing", "transversal"):
        assert code in DOMAIN_BY_CODE, f"Domain {code!r} unexpectedly missing"


# ---------------------------------------------------------------------------
# Workflow onboard-programa-manual.yml: options must match VALID_DOMAINS
# ---------------------------------------------------------------------------

def test_workflow_domain_options_match_valid_domains():
    """The 'domain' input options in onboard-programa-manual.yml must equal VALID_DOMAINS."""
    import re
    from pathlib import Path
    from scripts.ingesta.onboard_programa_completo import VALID_DOMAINS

    workflow_path = Path(__file__).parents[2] / ".github" / "workflows" / "onboard-programa-manual.yml"
    text = workflow_path.read_text()

    # Extract the options block under 'domain:' (the second choice input)
    # Find the domain: block and its options list
    # We look for the lines after 'domain:' up to the next non-indented key
    domain_section_match = re.search(
        r"domain:.*?options:\s*\n((?:\s+-\s+\S+\n)+)",
        text,
        re.DOTALL,
    )
    assert domain_section_match, "Could not find 'domain' options block in workflow"
    options_text = domain_section_match.group(1)
    workflow_options = sorted(re.findall(r"^\s+-\s+(\S+)", options_text, re.MULTILINE))
    valid_sorted = sorted(VALID_DOMAINS)

    assert workflow_options == valid_sorted, (
        f"Workflow domain options {workflow_options} != VALID_DOMAINS {valid_sorted}. "
        "Update .github/workflows/onboard-programa-manual.yml to match."
    )
