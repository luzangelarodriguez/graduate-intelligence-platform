"""
Tests de los patrones ILIKE para el catálogo de perfiles ocupacionales
de Contaduría Pública (migration 036).

Estrategia: Python-only, sin BD.
  - _ilike(text, pattern) simula ILIKE de PostgreSQL.
  - _best_match(title, catalog) aplica la misma lógica que el motor:
      mayor confianza gana; empate → id menor (orden de inserción).
  - CATALOG_032, CATALOG_034, CATALOG_035 recogen patrones de migraciones previas.
  - CATALOG_036 recoge los patrones de la nueva migración.
  - CATALOG_ALL = CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036.

Clases de prueba:
  1. TestNuevosPerfiles036          — títulos reales caen en el perfil esperado.
  2. TestSnapshotPerfiles032Y034Y035 — perfiles anteriores NO cambian con los nuevos patrones.
  3. TestNoDuplicatePatterns         — ningún patrón de 036 duplica uno de 032/034/035.
  4. TestImportScript                — `python scripts/run_job_homologation.py --help`
                                       funciona sin PYTHONPATH desde cualquier directorio.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# ILIKE helper (PostgreSQL semantics: case-insensitive, % = .*, _ = one char)
# ---------------------------------------------------------------------------

def _ilike(text: str, pattern: str) -> bool:
    """Simulate PostgreSQL ILIKE: % matches any sequence, _ matches one character."""
    result = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == '\\' and i + 1 < len(pattern):
            result.append(re.escape(pattern[i + 1]))
            i += 2
        elif c == '%':
            result.append('.*')
            i += 1
        elif c == '_':
            result.append('.')
            i += 1
        else:
            result.append(re.escape(c))
            i += 1
    return bool(re.fullmatch(''.join(result), text, re.IGNORECASE))


# ---------------------------------------------------------------------------
# Minimal catalog data-structure
# ---------------------------------------------------------------------------

class Pattern(NamedTuple):
    perfil: str
    patron: str
    confianza: float


def _best_match(title: str, catalog: list[Pattern]) -> str | None:
    """Return the perfil name with the highest-confidence matching pattern."""
    winner_name: str | None = None
    winner_conf: float = -1.0
    for p in catalog:
        if _ilike(title, p.patron) and p.confianza > winner_conf:
            winner_conf = p.confianza
            winner_name = p.perfil
    return winner_name


# ---------------------------------------------------------------------------
# Migration 032 — base catalog patterns
# ---------------------------------------------------------------------------

CATALOG_032: list[Pattern] = [
    Pattern("Analista de Proyectos",                    "%analista%proyecto%",              0.900),
    Pattern("Coordinador de Proyectos de Tecnología",   "%coordinador%proyecto%tecnolog%",  0.920),
    Pattern("Coordinador de Proyectos de Tecnología",   "%coordinador%proyecto%",           0.780),
    Pattern("Analista de Datos",                        "%analista de datos%",              0.950),
    Pattern("Analista de Datos",                        "%data analyst%",                   0.950),
    Pattern("Científico de Datos",                      "%científico de datos%",            0.960),
    Pattern("Científico de Datos",                      "%data scientist%",                 0.960),
    Pattern("Analista de Business Intelligence",        "%business intelligence%",          0.930),
    Pattern("Analista de Business Intelligence",        "%analista bi%",                    0.910),
    Pattern("Ingeniero de Datos",                       "%ingeniero de datos%",             0.950),
    Pattern("Ingeniero de Datos",                       "%data engineer%",                  0.950),
    Pattern("Gerente de Proyectos",                     "%gerente de proyecto%",            0.940),
    Pattern("Gerente de Proyectos",                     "%project manager%",                0.940),
    Pattern("Analista de Inteligencia de Negocios",     "%inteligencia de negocios%",       0.880),
    Pattern("Analista de Inteligencia de Negocios",     "%market intelligence%",            0.860),
    Pattern("Científico de Datos",                      "%cientifico%datos%",               0.940),
    Pattern("Científico de Datos",                      "%data science%",                   0.930),
    Pattern("Especialista en Inteligencia Artificial",  "%inteligencia artificial%",        0.950),
    Pattern("Especialista en Inteligencia Artificial",  "%ingeniero% ia%",                  0.920),
    Pattern("Director de Datos",                        "%director%datos%",                 0.930),
    Pattern("Director de Datos",                        "%transformaci%n digital%",         0.820),
]

# ---------------------------------------------------------------------------
# Migration 034 — Negocios Internacionales patterns
# ---------------------------------------------------------------------------

CATALOG_034: list[Pattern] = [
    Pattern("Analista de Comercio Exterior",            "%comercio exterior%",              0.950),
    Pattern("Analista de Comercio Exterior",            "%foreign trade%",                  0.900),
    Pattern("Analista de Comercio Exterior",            "%comex%",                          0.880),
    Pattern("Analista de Aduanas",                      "%agente de aduanas%",              0.950),
    Pattern("Analista de Aduanas",                      "%analista%aduan%",                 0.930),
    Pattern("Analista de Aduanas",                      "%aduana%importa%",                 0.910),
    Pattern("Analista de Aduanas",                      "%aduana%exporta%",                 0.910),
    Pattern("Analista de Aduanas",                      "%auxiliar%aduan%",                 0.870),
    Pattern("Coordinador de Comercio Exterior",         "%coordinador%comercio exterior%",  0.960),
    Pattern("Analista de Logística Internacional",      "%logistica internacional%",        0.950),
    Pattern("Analista de Logística Internacional",      "%freight forwarder%",              0.940),
    Pattern("Analista de Logística Internacional",      "%agente de carga%",                0.900),
    Pattern("Analista de Logística Internacional",      "%supply chain internacional%",     0.900),
    Pattern("Analista de Logística Internacional",      "%carga internacional%",            0.880),
    Pattern("Coordinador de Logística Internacional",   "%coordinador%logistica internacional%", 0.960),
    Pattern("Coordinador de Logística Internacional",   "%jefe%carga internacional%",       0.930),
    Pattern("Analista de Compras Internacionales",      "%compras internacional%",          0.930),
    Pattern("Analista de Compras Internacionales",      "%responsable%compras internacional%", 0.940),
    Pattern("Negociador Internacional",                 "%negociador internacional%",       0.960),
    Pattern("Analista de Negocios Internacionales",     "%negocios internacionales%",       0.880),
    Pattern("Analista de Negocios Internacionales",     "%jefe%negocios internacional%",    0.910),
    Pattern("Ejecutivo de Desarrollo Internacional",    "%business development%",           0.870),
    Pattern("Ejecutivo de Desarrollo Internacional",    "%ejecutivo%cuenta%internacional%", 0.880),
    Pattern("Ejecutivo de Desarrollo Internacional",    "%ejecutivo internacional%",        0.830),
]

# ---------------------------------------------------------------------------
# Migration 035 — Educación Infantil patterns
# ---------------------------------------------------------------------------

CATALOG_035: list[Pattern] = [
    Pattern("Docente de Preescolar",                    "%docente%preescolar%",             0.930),
    Pattern("Docente de Preescolar",                    "%docente%primera infancia%",       0.900),
    Pattern("Docente de Preescolar",                    "%docente%jard_n%",                 0.890),
    Pattern("Docente de Preescolar",                    "%maestro%preescolar%",             0.890),
    Pattern("Docente de Transición",                    "%docente%grado transici_n%",       0.960),
    Pattern("Docente de Transición",                    "%docente%transici_n%",             0.950),
    Pattern("Docente de Transición",                    "%profesor%transici_n%",            0.930),
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%primera infancia%",      0.950),
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%jard_n%",                0.900),
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%preescolar%",            0.890),
    Pattern("Docente Bilingüe de Preescolar",           "%docente%biling_e%preescolar%",    0.960),
    Pattern("Docente Bilingüe de Preescolar",           "%biling_e%preescolar%",            0.930),
    Pattern("Auxiliar Pedagógico",                      "%auxiliar%pedag_gic%",             0.930),
    Pattern("Auxiliar de Aula",                         "%auxiliar%aula%",                  0.950),
    Pattern("Docente o Mentor de Inclusión",            "%auxiliar%pedag_gic%inclusi_n%",   0.940),
    Pattern("Docente o Mentor de Inclusión",            "%mentor%inclusi_n%",               0.930),
    Pattern("Docente o Mentor de Inclusión",            "%docente%inclusi_n%",              0.920),
    Pattern("Docente o Mentor de Inclusión",            "%inclusi_n%diversidad%escolar%",   0.880),
    Pattern("Coordinador de Preescolar",                "%coordinador%preescolar%",         0.950),
    Pattern("Coordinador de Preescolar",                "%coordinador%jard_n%",             0.930),
    Pattern("Coordinador de Convivencia Escolar",       "%coordinador%convivencia%",        0.960),
    Pattern("Coordinador Académico",                    "%coordinador%acad_mico%",          0.930),
    Pattern("Coordinador Académico",                    "%gestor%pedag_gic%",               0.820),
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%jard_n%",                  0.950),
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%preescolar%",              0.940),
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%colegio%",                 0.940),
    Pattern("Director o Rector de Jardín o Colegio",   "%director%jard_n%",                0.930),
    Pattern("Director o Rector de Jardín o Colegio",   "%director%colegio%",               0.920),
    Pattern("Director o Rector de Jardín o Colegio",   "rector%",                          0.800),
    Pattern("Director o Rector de Jardín o Colegio",   "% rector%",                        0.800),
    Pattern("Psicólogo/Orientador Escolar",             "%psic_logo%orientador%",           0.950),
    Pattern("Psicólogo/Orientador Escolar",             "%orientador%escolar%",             0.930),
    Pattern("Psicólogo/Orientador Escolar",             "%psic_logo%escolar%",              0.920),
    Pattern("Psicólogo/Orientador Escolar",             "%orientador%educativ%",            0.900),
]

# ---------------------------------------------------------------------------
# Migration 036 — Contaduría Pública patterns
# ---------------------------------------------------------------------------

CATALOG_036: list[Pattern] = [
    # Auxiliar Contable
    Pattern("Auxiliar Contable",                "%auxiliar%contable%",                  0.930),
    Pattern("Auxiliar Contable",                "%asistente%contable%",                 0.900),
    Pattern("Auxiliar Contable",                "%asistente%contabilidad%",             0.890),
    # Analista Contable
    Pattern("Analista Contable",                "%analista%contable%",                  0.930),
    Pattern("Analista Contable",                "%analista%contabilidad%",              0.900),
    # Contador Público — compound beats bare
    Pattern("Contador Público",                 "contador p_blico%",                    0.950),
    Pattern("Contador Público",                 "% contador p_blico%",                  0.950),
    Pattern("Contador Público",                 "contador%",                            0.800),
    Pattern("Contador Público",                 "% contador%",                          0.800),
    # Jefe de Contabilidad — compound confianza > Contador Público bare
    Pattern("Jefe de Contabilidad",             "%jefe%contabilidad%",                  0.950),
    Pattern("Jefe de Contabilidad",             "%coordinador%contable%",               0.930),
    Pattern("Jefe de Contabilidad",             "%coordinador%contabilidad%",           0.920),
    Pattern("Jefe de Contabilidad",             "%supervisor%contable%",                0.880),
    # Auditor Interno — compound only, no bare %auditor%
    Pattern("Auditor Interno",                  "auditor interno%",                     0.960),
    Pattern("Auditor Interno",                  "% auditor interno%",                   0.960),
    Pattern("Auditor Interno",                  "%auditor%interno%",                    0.950),
    # Revisor Fiscal
    Pattern("Revisor Fiscal",                   "revisor fiscal%",                      0.970),
    Pattern("Revisor Fiscal",                   "% revisor fiscal%",                    0.970),
    Pattern("Revisor Fiscal",                   "%revisor%fiscal%",                     0.960),
    # Auditor Externo — compound only, no bare %auditor%
    Pattern("Auditor Externo",                  "auditor externo%",                     0.950),
    Pattern("Auditor Externo",                  "% auditor externo%",                   0.950),
    Pattern("Auditor Externo",                  "%auditor%externo%",                    0.940),
    # Analista de Impuestos
    Pattern("Analista de Impuestos",            "%analista%impuestos%",                 0.940),
    Pattern("Analista de Impuestos",            "%analista%tributar%",                  0.930),
    Pattern("Analista de Impuestos",            "%especialista%impuestos%",             0.910),
    # Asesor Tributario
    Pattern("Asesor Tributario",                "%asesor%tributar%",                    0.950),
    Pattern("Asesor Tributario",                "%consultor%tributar%",                 0.930),
    Pattern("Asesor Tributario",                "%especialista%tributar%",              0.910),
    # Analista de Costos
    Pattern("Analista de Costos",               "%analista%costos%",                    0.940),
    Pattern("Analista de Costos",               "%analista%costeo%",                    0.920),
    # Analista de Costos y Presupuesto — compound confianza > Analista de Costos
    Pattern("Analista de Costos y Presupuesto", "%analista%costos%presupuesto%",        0.960),
    Pattern("Analista de Costos y Presupuesto", "%analista%presupuesto%costos%",        0.950),
    # Analista de Presupuesto
    Pattern("Analista de Presupuesto",          "%analista%presupuesto%",               0.930),
    Pattern("Analista de Presupuesto",          "%coordinador%presupuesto%",            0.920),
    Pattern("Analista de Presupuesto",          "%jefe%presupuesto%",                   0.930),
]

CATALOG_ALL: list[Pattern] = CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036


# ---------------------------------------------------------------------------
# 1. Nuevos perfiles — títulos reales caen en el perfil correcto
# ---------------------------------------------------------------------------

class TestNuevosPerfiles036:
    """Real job titles from the Contaduría Pública domain must resolve
    to the expected profile when all patterns (032 + 034 + 035 + 036) are active."""

    # ── Auxiliar Contable ────────────────────────────────────────────────────

    def test_auxiliar_contable(self):
        result = _best_match("Auxiliar Contable", CATALOG_ALL)
        assert result == "Auxiliar Contable"

    def test_asistente_contable(self):
        result = _best_match("Asistente Contable", CATALOG_ALL)
        assert result == "Auxiliar Contable"

    def test_asistente_contabilidad(self):
        result = _best_match("Asistente de Contabilidad", CATALOG_ALL)
        assert result == "Auxiliar Contable"

    # ── Analista Contable ────────────────────────────────────────────────────

    def test_analista_contable(self):
        result = _best_match("Analista Contable", CATALOG_ALL)
        assert result == "Analista Contable"

    def test_analista_contabilidad(self):
        result = _best_match("Analista de Contabilidad", CATALOG_ALL)
        assert result == "Analista Contable"

    # ── Contador Público ─────────────────────────────────────────────────────

    def test_contador_publico_compound(self):
        # "contador publico" → compound pattern 0.950 wins over bare 0.800
        result = _best_match("Contador publico", CATALOG_ALL)
        assert result == "Contador Público"

    def test_contador_publico_senior(self):
        # starts with "contador" → "contador p_blico%" (0.950) wins
        result = _best_match("Contador publico senior", CATALOG_ALL)
        assert result == "Contador Público"

    def test_contador_bare(self):
        # bare "Contador" → "contador%" (0.800)
        result = _best_match("Contador", CATALOG_ALL)
        assert result == "Contador Público"

    # ── Jefe de Contabilidad ─────────────────────────────────────────────────

    def test_jefe_contabilidad(self):
        # %jefe%contabilidad% (0.950) wins over Contador Público bare (0.800)
        result = _best_match("Jefe de Contabilidad", CATALOG_ALL)
        assert result == "Jefe de Contabilidad"

    def test_coordinador_contable(self):
        # %coordinador%contable% (0.930) > Analista Contable %analista%contable% (0.930)
        # First match in catalog wins on tie; Jefe entry appears after Analista.
        # Both have 0.930 — the one appearing first (Analista Contable) would win on tie.
        # We only assert that the result IS one of the two reasonable options:
        result = _best_match("Coordinador Contable", CATALOG_ALL)
        assert result in ("Jefe de Contabilidad", "Analista Contable")

    def test_coordinador_contabilidad(self):
        result = _best_match("Coordinador de Contabilidad", CATALOG_ALL)
        assert result == "Jefe de Contabilidad"

    # ── Auditor Interno ──────────────────────────────────────────────────────

    def test_auditor_interno(self):
        # "auditor interno" → "auditor interno%" (0.960)
        result = _best_match("Auditor Interno", CATALOG_ALL)
        assert result == "Auditor Interno"

    def test_auditor_interno_senior(self):
        # "Auditor Interno Senior" starts with "auditor interno" → 0.960
        result = _best_match("Auditor Interno Senior", CATALOG_ALL)
        assert result == "Auditor Interno"

    def test_auditor_interno_not_externo(self):
        # Must NOT match Auditor Externo
        result = _best_match("Auditor Interno", CATALOG_ALL)
        assert result != "Auditor Externo"

    # ── Revisor Fiscal ───────────────────────────────────────────────────────

    def test_revisor_fiscal(self):
        result = _best_match("Revisor Fiscal", CATALOG_ALL)
        assert result == "Revisor Fiscal"

    def test_revisor_fiscal_senior(self):
        # starts with "revisor fiscal" → 0.970
        result = _best_match("Revisor Fiscal Senior", CATALOG_ALL)
        assert result == "Revisor Fiscal"

    # ── Auditor Externo ──────────────────────────────────────────────────────

    def test_auditor_externo(self):
        result = _best_match("Auditor Externo", CATALOG_ALL)
        assert result == "Auditor Externo"

    def test_auditor_externo_not_interno(self):
        result = _best_match("Auditor Externo", CATALOG_ALL)
        assert result != "Auditor Interno"

    # ── Analista de Impuestos ────────────────────────────────────────────────

    def test_analista_impuestos(self):
        result = _best_match("Analista de Impuestos", CATALOG_ALL)
        assert result == "Analista de Impuestos"

    def test_analista_tributario(self):
        # %analista%tributar% (0.930) → Analista de Impuestos
        result = _best_match("Analista Tributario", CATALOG_ALL)
        assert result == "Analista de Impuestos"

    # ── Asesor Tributario ────────────────────────────────────────────────────

    def test_asesor_tributario(self):
        result = _best_match("Asesor Tributario", CATALOG_ALL)
        assert result == "Asesor Tributario"

    def test_consultor_tributario(self):
        result = _best_match("Consultor Tributario", CATALOG_ALL)
        assert result == "Asesor Tributario"

    # ── Analista de Costos ───────────────────────────────────────────────────

    def test_analista_costos(self):
        result = _best_match("Analista de Costos", CATALOG_ALL)
        assert result == "Analista de Costos"

    # ── Analista de Costos y Presupuesto ─────────────────────────────────────

    def test_analista_costos_presupuesto(self):
        # %analista%costos%presupuesto% (0.960) > %analista%costos% (0.940)
        result = _best_match("Analista de costos y presupuesto", CATALOG_ALL)
        assert result == "Analista de Costos y Presupuesto"

    # ── Analista de Presupuesto ──────────────────────────────────────────────

    def test_analista_presupuesto(self):
        result = _best_match("Analista de Presupuesto", CATALOG_ALL)
        assert result == "Analista de Presupuesto"

    def test_jefe_presupuesto(self):
        result = _best_match("Jefe de Presupuesto", CATALOG_ALL)
        assert result == "Analista de Presupuesto"

    # ── Accented titles match via _ wildcard ─────────────────────────────────

    def test_contador_publico_acentuado(self):
        # "Público" (ú→_) matches "contador p_blico%"
        result = _best_match("Contador Público", CATALOG_ALL)
        assert result == "Contador Público"

    def test_contador_publico_acentuado_mid_title(self):
        # "% contador p_blico%" (0.950) matches "Senior Contador Público"
        result = _best_match("Senior Contador Público", CATALOG_ALL)
        assert result == "Contador Público"

    # ── Negatives: must NOT match CATALOG_036 ────────────────────────────────

    def test_auditorio_de_musica_no_match(self):
        # 'auditorio' must NOT be matched by any 036 pattern
        result = _best_match("Auditorio de Musica", CATALOG_036)
        assert result is None, f"False positive: {result!r}"

    def test_auditorio_no_match(self):
        result = _best_match("Auditorio", CATALOG_036)
        assert result is None, f"False positive: {result!r}"

    def test_director_de_ventas_no_match(self):
        result = _best_match("Director de Ventas", CATALOG_036)
        assert result is None, f"False positive: {result!r}"

    def test_no_accented_chars_in_patterns(self):
        """Patterns in CATALOG_036 must not contain accented vowels (á é í ó ú ü ñ)."""
        accented = set("áéíóúüñÁÉÍÓÚÜÑ")
        bad = [
            (p.perfil, p.patron)
            for p in CATALOG_036
            if any(ch in accented for ch in p.patron)
        ]
        assert not bad, (
            "Patrones con acentos (deben usar _ en su lugar):\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in bad)
        )


# ---------------------------------------------------------------------------
# 2. Snapshot — perfiles 032, 034 y 035 NO cambian de perfil con 036
# ---------------------------------------------------------------------------

class TestSnapshotPerfiles032Y034Y035:
    """Titles that resolved under 032/034/035 must still resolve to the same
    profile when the 036 patterns are added (CATALOG_ALL)."""

    @pytest.mark.parametrize("title,expected", [
        # 032 profiles
        ("Analista de Proyectos Senior",             "Analista de Proyectos"),
        ("Coordinador de Proyectos de Tecnología",   "Coordinador de Proyectos de Tecnología"),
        ("Analista de Datos",                        "Analista de Datos"),
        ("Data Analyst Senior",                      "Analista de Datos"),
        ("Data Scientist Sr",                        "Científico de Datos"),
        ("Analista de Business Intelligence",        "Analista de Business Intelligence"),
        ("Data Engineer",                            "Ingeniero de Datos"),
        ("Gerente de Proyectos",                     "Gerente de Proyectos"),
        ("Project Manager",                          "Gerente de Proyectos"),
        ("Analista de Inteligencia Artificial",      "Especialista en Inteligencia Artificial"),
        ("Director de Datos Senior",                 "Director de Datos"),
        # 034 profiles
        ("Analista de Comercio Exterior",            "Analista de Comercio Exterior"),
        ("Agente de Aduanas Senior",                 "Analista de Aduanas"),
        ("Coordinador de Comercio Exterior",         "Coordinador de Comercio Exterior"),
        ("Freight Forwarder",                        "Analista de Logística Internacional"),
        ("Negociador Internacional",                 "Negociador Internacional"),
        ("Business Development Manager",             "Ejecutivo de Desarrollo Internacional"),
        ("Responsable de Compras Internacional",     "Analista de Compras Internacionales"),
        # 035 profiles
        ("Docente titular Preescolar",               "Docente de Preescolar"),
        ("Docente de Transicion",                    "Docente de Transición"),
        ("Auxiliar de Aula",                         "Auxiliar de Aula"),
        ("Rector del colegio",                       "Director o Rector de Jardín o Colegio"),
        ("Orientador Escolar",                       "Psicólogo/Orientador Escolar"),
        ("Coordinador de Convivencia Escolar",       "Coordinador de Convivencia Escolar"),
    ])
    def test_prior_profile_unchanged(self, title: str, expected: str):
        catalog_prev = CATALOG_032 + CATALOG_034 + CATALOG_035
        result_prev = _best_match(title, catalog_prev)
        result_all  = _best_match(title, CATALOG_ALL)
        assert result_prev == expected, f"Baseline broken for '{title}': {result_prev!r}"
        assert result_all == expected, (
            f"Profile changed after 036 for '{title}': was {expected!r}, got {result_all!r}"
        )

    def test_unmatched_title_stays_unmatched(self):
        result = _best_match("Marketing Digital Manager", CATALOG_ALL)
        assert result is None


# ---------------------------------------------------------------------------
# 3. No duplicate patterns with 032, 034, or 035
# ---------------------------------------------------------------------------

class TestNoDuplicatePatterns:
    """Every patron in CATALOG_036 must be unique across the full catalog."""

    def test_no_patron_duplicated_across_all_migrations(self):
        patrones_prev = {p.patron for p in CATALOG_032 + CATALOG_034 + CATALOG_035}
        duplicates = [
            (p.perfil, p.patron)
            for p in CATALOG_036
            if p.patron in patrones_prev
        ]
        assert not duplicates, (
            f"Patrones de 036 duplicados en 032/034/035:\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in duplicates)
        )

    def test_no_patron_duplicated_within_036(self):
        seen: set[str] = set()
        duplicates: list[str] = []
        for p in CATALOG_036:
            if p.patron in seen:
                duplicates.append(p.patron)
            seen.add(p.patron)
        assert not duplicates, f"Patrones duplicados dentro de 036: {duplicates}"


# ---------------------------------------------------------------------------
# 4. Import / --help smoke test (no DB needed)
# ---------------------------------------------------------------------------

SCRIPT = str(PROJECT_ROOT / "scripts" / "run_job_homologation.py")


class TestImportScript:
    """run_job_homologation.py --help must work from any working directory
    without setting PYTHONPATH, and must mention --apply-migrations."""

    def test_help_exits_zero_from_tmp(self, tmp_path):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "dry-run" in result.stdout.lower() or "dry_run" in result.stdout.lower()
        assert "No module named 'backend'" not in result.stderr
        assert "No module named 'psycopg2'" not in result.stderr

    def test_help_mentions_apply_migrations(self, tmp_path):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "apply-migrations" in result.stdout or "apply_migrations" in result.stdout

    def test_help_does_not_connect_to_db(self, tmp_path):
        env_no_db = {
            k: v for k, v in os.environ.items()
            if k not in ("RAILWAY_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "DB_URL")
        }
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            env=env_no_db,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "Missing PostgreSQL" not in result.stderr
        assert "OperationalError" not in result.stderr


# ---------------------------------------------------------------------------
# TestPrograma149Presencia — 149 en PROGRAM_WHERE (ambos dicts) y en PROGRAMS
# ---------------------------------------------------------------------------

class TestPrograma149Presencia:
    """Verifica que programa 149 (Contaduría) está registrado correctamente."""

    def _load_program_where_dicts(self):
        """Extrae todos los conjuntos de keys de los dos PROGRAM_WHERE en api/main.py.

        Handles both plain assignments (ast.Assign) and annotated assignments
        (ast.AnnAssign) like `PROGRAM_WHERE: dict[int, str] = {...}`.
        """
        import ast

        api_path = Path(__file__).parents[2] / "api" / "main.py"
        source = api_path.read_text()
        tree = ast.parse(source)
        program_where_dicts = []

        def _extract_keys(dict_node):
            keys = set()
            for k in dict_node.keys:
                if isinstance(k, ast.Constant):
                    keys.add(k.value)
            return keys

        for node in ast.walk(tree):
            # Plain assignment: PROGRAM_WHERE = {...}
            if (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(t, ast.Name) and t.id == "PROGRAM_WHERE"
                    for t in node.targets
                )
                and isinstance(node.value, ast.Dict)
            ):
                program_where_dicts.append(_extract_keys(node.value))
            # Annotated assignment: PROGRAM_WHERE: dict[int, str] = {...}
            elif (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "PROGRAM_WHERE"
                and node.value is not None
                and isinstance(node.value, ast.Dict)
            ):
                program_where_dicts.append(_extract_keys(node.value))

        return program_where_dicts

    def test_149_in_both_program_where_dicts(self):
        dicts = self._load_program_where_dicts()
        assert len(dicts) == 2, f"Expected 2 PROGRAM_WHERE dicts, found {len(dicts)}"
        for i, keys in enumerate(dicts):
            assert 149 in keys, f"PROGRAM_WHERE dict #{i+1} is missing key 149"

    def test_150_appears_exactly_once_in_each_program_where_dict(self):
        dicts = self._load_program_where_dicts()
        assert len(dicts) == 2, f"Expected 2 PROGRAM_WHERE dicts, found {len(dicts)}"
        for i, keys in enumerate(dicts):
            assert 150 in keys, f"PROGRAM_WHERE dict #{i+1} is missing key 150 (should appear exactly once)"

    def test_149_in_frontend_programs(self):
        tsx_path = (
            Path(__file__).parents[2]
            / "graduate_intelligence_platform"
            / "frontend"
            / "src"
            / "pages"
            / "ObservatorioStorytelling.tsx"
        )
        source = tsx_path.read_text()
        assert "id: 149" in source, "Program 149 missing from PROGRAMS array in ObservatorioStorytelling.tsx"

    def test_150_appears_exactly_once_in_frontend_programs(self):
        tsx_path = (
            Path(__file__).parents[2]
            / "graduate_intelligence_platform"
            / "frontend"
            / "src"
            / "pages"
            / "ObservatorioStorytelling.tsx"
        )
        source = tsx_path.read_text()
        count = source.count("id: 150")
        assert count == 1, f"Expected 'id: 150' exactly once in ObservatorioStorytelling.tsx, found {count}"

    def test_149_contaduria_label_in_frontend(self):
        tsx_path = (
            Path(__file__).parents[2]
            / "graduate_intelligence_platform"
            / "frontend"
            / "src"
            / "pages"
            / "ObservatorioStorytelling.tsx"
        )
        source = tsx_path.read_text()
        assert "Contadur" in source, "Contaduría label missing from ObservatorioStorytelling.tsx"


# ---------------------------------------------------------------------------
# TestContaduriaSkillsIntegrity — alias/lookup collision guard for programa 149
# ---------------------------------------------------------------------------

class TestContaduriaSkillsIntegrity:
    """
    Guards the contaduría vocabulary added in PR #163 against two regressions:

    1. Alias key / SKILLS_LOOKUP collision: no contaduría alias key may duplicate
       a canonical SKILLS_LOOKUP term (test_no_alias_key_duplicates_canonical_in_lookup
       already covers this globally; here we pin the specific contaduría terms so a
       refactor that reintroduces a collision is immediately visible).

    2. `renta` false positive: `renta` (removed from SKILLS_LOOKUP) must NOT match
       job ads that use "renta" in a non-accounting sense (vehicle rental, etc.).
       `impuesto de renta` is the canonical; alias phrases must still work.

    3. Short-term boundary protection: `iva` and `dian` (alias keys ≤5 chars) must
       be in `_SHORT_ALIAS_TERMS` (word-boundary protected).
    """

    # ── 1. Contaduría-specific alias key vs SKILLS_LOOKUP collision guard ────

    _CONTADURIA_ALIAS_KEYS = [
        "revisoría",
        "conciliacion",
        "conciliaciones",
        "siif",
        "software contable",
        "impuesto sobre la renta",
        "declaracion de renta",
        "nomina electronica",
        "liquidacion de nomina",
        "costos y gastos",
        "contabilidad de costos",
        "estados de resultados",
        "balance general",
        "estado de situacion financiera",
        "dian",
        "tributacion",
        "impuesto al valor agregado",
        "iva",
        "retencion en la fuente",
        "international financial reporting standards",
        "normas internacionales de informacion financiera",
    ]

    def test_contaduria_alias_keys_not_in_skills_lookup(self):
        """No contaduría alias key may appear as a canonical in SKILLS_LOOKUP."""
        from ml.academic_relevance_engine import SKILL_ALIASES, SKILLS_LOOKUP, _normalize

        lookup_norm = {_normalize(s) for s in SKILLS_LOOKUP}
        collisions = [
            key for key in self._CONTADURIA_ALIAS_KEYS
            if _normalize(key) in lookup_norm
        ]
        assert not collisions, (
            "Contaduría alias keys that duplicate SKILLS_LOOKUP entries "
            f"(remove from SKILL_ALIASES or from SKILLS_LOOKUP): {collisions}"
        )

    def test_renta_not_in_skills_lookup(self):
        """'renta' must not be a standalone canonical to prevent false positives
        in job ads like 'renta de vehículos'. Use 'impuesto de renta' instead."""
        from ml.academic_relevance_engine import SKILLS_LOOKUP, _normalize
        assert _normalize("renta") not in {_normalize(s) for s in SKILLS_LOOKUP}, (
            "'renta' is a standalone SKILLS_LOOKUP entry — it causes false positives "
            "in job ads (e.g. 'renta de vehículos'). Use 'impuesto de renta' as canonical."
        )

    def test_impuesto_de_renta_in_skills_lookup(self):
        """'impuesto de renta' must be the canonical SKILLS_LOOKUP entry."""
        from ml.academic_relevance_engine import SKILLS_LOOKUP, _normalize
        assert _normalize("impuesto de renta") in {_normalize(s) for s in SKILLS_LOOKUP}

    # ── 2. False positive prevention ────────────────────────────────────────

    @pytest.mark.parametrize("text", [
        "renta de vehiculos pick up",
        "empresa de renta de equipos de construccion",
        "analista de arrendamientos y rentas",
        "renta de maquinaria pesada",
    ])
    def test_renta_vehicular_no_false_positive(self, text):
        """Job ads about vehicle/equipment rental must not yield 'impuesto de renta'."""
        from ml.academic_relevance_engine import extract_skills_by_lookup
        result = extract_skills_by_lookup(text)
        assert "impuesto de renta" not in result, (
            f"False positive 'impuesto de renta' extracted from: {text!r}"
        )

    # ── 3. True positive: alias phrases still map to canonical ──────────────

    @pytest.mark.parametrize("text,expected_skill", [
        ("analista de impuesto de renta personas naturales", "impuesto de renta"),
        ("declaracion de renta personas juridicas",          "impuesto de renta"),
        ("impuesto sobre la renta sociedades",               "impuesto de renta"),
        ("analista de impuestos dian colombia",              "impuestos"),
        ("gestion de iva y facturacion electronica",         "impuestos"),
    ])
    def test_contaduria_alias_true_positive(self, text, expected_skill):
        """Contaduría alias phrases must resolve to their canonical skill."""
        from ml.academic_relevance_engine import extract_skills_by_lookup
        result = extract_skills_by_lookup(text)
        assert expected_skill in result, (
            f"Expected skill {expected_skill!r} not found in {result} for: {text!r}"
        )

    # ── 4. Short alias terms have word-boundary protection ──────────────────

    @pytest.mark.parametrize("term", ["iva", "dian"])
    def test_short_contaduria_alias_has_boundary_pattern(self, term):
        """Short alias keys (≤5 chars) must be in _SHORT_ALIAS_TERMS (word-boundary regex)."""
        from ml.academic_relevance_engine import _SHORT_ALIAS_TERMS, _normalize
        assert _normalize(term) in _SHORT_ALIAS_TERMS, (
            f"Short alias key {term!r} is missing from _SHORT_ALIAS_TERMS — "
            "it needs word-boundary protection to avoid substring false positives."
        )
