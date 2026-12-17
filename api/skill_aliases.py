"""
Explicit alias map for skill canonicalization in process_job_skill_rows.

Keys are the norm_match() outputs (lowercase, diacritics removed, qualifiers
stripped, English plurals depluralized).  Values are the canonical display form
to use when grouping frequencies across job vacancies.

Bidirectional equivalence groups: map all variants of a concept to the same
canonical key so that cross_analyze() finds matches even when market and
program use different names for the same competency.

Do NOT add stemming or broad plural rules here — only explicit, audited pairs.
"""
from __future__ import annotations

# Keys = norm_match(raw_skill); values = canonical display form.
SKILL_ALIASES: dict[str, str] = {
    # Spanish plurals not handled by _depluralize (which only strips consonant+'s').
    "reportes":                   "reporte",
    # English plural already handled by norm_match (dashboards → dashboard via
    # _depluralize); explicit entry ensures the display name is "dashboard"
    # rather than the raw "dashboards" when first seen in that form.
    "dashboard":                  "dashboard",
    # Role-title vs. function name: "analista de datos" is a job title;
    # "analisis de datos" is the skill domain.  Grouped intentionally.
    "analista de datos":          "analisis de datos",

    # ── Equivalence group: inteligencia artificial ────────────────────────────
    "ia":                         "inteligencia artificial",
    "i a":                        "inteligencia artificial",

    # ── Equivalence group: bases de datos (SQL y variantes) ──────────────────
    # Keeps "bases de datos" as the canonical so the program skill matches
    # job skills that mention only the specific engine.
    "sql":                        "bases de datos",
    "nosql":                      "bases de datos",
    "mysql":                      "bases de datos",
    "postgresql":                 "bases de datos",
    "postgres":                   "bases de datos",
    "base de dato":               "bases de datos",  # would match if depluralized
    "base de datos":              "bases de datos",  # stays as-is (vowel before s)
    "bd":                         "bases de datos",

    # ── Equivalence group: API ────────────────────────────────────────────────
    "api rest":                   "api",
    "apis rest":                  "api",
    "rest api":                   "api",

    # ── Equivalence group: presupuesto ────────────────────────────────────────
    "presupuesto":                "presupuestos",

    # ── Equivalence group: cadena de suministro ───────────────────────────────
    "cadena de abastecimiento":   "cadena de suministro",
    "supply chain":               "cadena de suministro",

    # ── Equivalence group: indicadores KPI ───────────────────────────────────
    # "kpis" → "metricas" via SINONIMOS; "indicadores" is kept explicit here.
    "kpi":                        "indicadores kpi",
    "kpis":                       "indicadores kpi",
    "indicadores":                "indicadores kpi",
    "key performance indicator":  "indicadores kpi",
    "key performance indicators": "indicadores kpi",
}
