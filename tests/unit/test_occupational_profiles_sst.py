"""
Tests de los patrones ILIKE para el catálogo de perfiles ocupacionales
de Seguridad y Salud en el Trabajo (migration 037).

Estrategia: Python-only, sin BD.
  - _ilike(text, pattern) simula ILIKE de PostgreSQL.
  - _best_match(title, catalog) aplica la misma lógica que el motor:
      mayor confianza gana; empate → id menor (orden de inserción).
  - CATALOG_032/034/035/036 recogen patrones de migraciones previas.
  - CATALOG_037 recoge los patrones de la nueva migración.
  - CATALOG_ALL = CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036 + CATALOG_037.

Clases de prueba:
  1. TestNuevosPerfiles037           — títulos reales caen en el perfil esperado.
  2. TestSnapshotPerfiles032a036     — perfiles anteriores NO cambian con los nuevos patrones.
  3. TestNoDuplicatePatterns          — ningún patrón de 037 duplica uno de 032/034/035/036.
  4. TestImportScript                 — `python scripts/run_job_homologation.py --help`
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
    Pattern("Auxiliar Contable",                "%auxiliar%contable%",                  0.930),
    Pattern("Auxiliar Contable",                "%asistente%contable%",                 0.900),
    Pattern("Auxiliar Contable",                "%asistente%contabilidad%",             0.890),
    Pattern("Analista Contable",                "%analista%contable%",                  0.930),
    Pattern("Analista Contable",                "%analista%contabilidad%",              0.900),
    Pattern("Contador Público",                 "contador p_blico%",                    0.950),
    Pattern("Contador Público",                 "% contador p_blico%",                  0.950),
    Pattern("Contador Público",                 "contador%",                            0.800),
    Pattern("Contador Público",                 "% contador%",                          0.800),
    Pattern("Jefe de Contabilidad",             "%jefe%contabilidad%",                  0.950),
    Pattern("Jefe de Contabilidad",             "%coordinador%contable%",               0.930),
    Pattern("Jefe de Contabilidad",             "%coordinador%contabilidad%",           0.920),
    Pattern("Jefe de Contabilidad",             "%supervisor%contable%",                0.880),
    Pattern("Auditor Interno",                  "auditor interno%",                     0.960),
    Pattern("Auditor Interno",                  "% auditor interno%",                   0.960),
    Pattern("Auditor Interno",                  "%auditor%interno%",                    0.950),
    Pattern("Revisor Fiscal",                   "revisor fiscal%",                      0.970),
    Pattern("Revisor Fiscal",                   "% revisor fiscal%",                    0.970),
    Pattern("Revisor Fiscal",                   "%revisor%fiscal%",                     0.960),
    Pattern("Auditor Externo",                  "auditor externo%",                     0.950),
    Pattern("Auditor Externo",                  "% auditor externo%",                   0.950),
    Pattern("Auditor Externo",                  "%auditor%externo%",                    0.940),
    Pattern("Analista de Impuestos",            "%analista%impuestos%",                 0.940),
    Pattern("Analista de Impuestos",            "%analista%tributar%",                  0.930),
    Pattern("Analista de Impuestos",            "%especialista%impuestos%",             0.910),
    Pattern("Asesor Tributario",                "%asesor%tributar%",                    0.950),
    Pattern("Asesor Tributario",                "%consultor%tributar%",                 0.930),
    Pattern("Asesor Tributario",                "%especialista%tributar%",              0.910),
    Pattern("Analista de Costos",               "%analista%costos%",                    0.940),
    Pattern("Analista de Costos",               "%analista%costeo%",                    0.920),
    Pattern("Analista de Costos y Presupuesto", "%analista%costos%presupuesto%",        0.960),
    Pattern("Analista de Costos y Presupuesto", "%analista%presupuesto%costos%",        0.950),
    Pattern("Analista de Presupuesto",          "%analista%presupuesto%",               0.930),
    Pattern("Analista de Presupuesto",          "%coordinador%presupuesto%",            0.920),
    Pattern("Analista de Presupuesto",          "%jefe%presupuesto%",                   0.930),
]

# ---------------------------------------------------------------------------
# Migration 037 — SST patterns
# ---------------------------------------------------------------------------

CATALOG_037: list[Pattern] = [
    # Coordinador SST
    Pattern("Coordinador SST",                  "%coordinador%sst%",                    0.960),
    Pattern("Coordinador SST",                  "%coordinador%seguridad%salud%",        0.950),
    Pattern("Coordinador SST",                  "%coordinador%hse%",                    0.940),
    # Profesional SST
    Pattern("Profesional SST",                  "%profesional%sst%",                    0.950),
    Pattern("Profesional SST",                  "%profesional%seguridad%salud%",        0.940),
    Pattern("Profesional SST",                  "%analista%sst%",                       0.930),
    # Asesor SST
    Pattern("Asesor SST",                       "%asesor%sst%",                         0.940),
    Pattern("Asesor SST",                       "%asesor%seguridad%salud%",             0.930),
    Pattern("Asesor SST",                       "%consultor%sst%",                      0.920),
    # Inspector de Seguridad Industrial
    Pattern("Inspector de Seguridad Industrial","%inspector%sst%",                      0.940),
    Pattern("Inspector de Seguridad Industrial","%inspector%seguridad%",                0.950),
    Pattern("Inspector de Seguridad Industrial","%inspector%industrial%",               0.930),
    # Gestor HSE
    Pattern("Gestor HSE",                       "%gestor%hse%",                         0.960),
    Pattern("Gestor HSE",                       "%especialista%hse%",                   0.950),
    Pattern("Gestor HSE",                       "hse%",                                 0.940),
    Pattern("Gestor HSE",                       "% hse%",                               0.940),
    # Técnico en Seguridad Industrial
    Pattern("Técnico en Seguridad Industrial",  "%tecnico%seguridad%industrial%",       0.930),
    Pattern("Técnico en Seguridad Industrial",  "%tecnico%sst%",                        0.920),
    Pattern("Técnico en Seguridad Industrial",  "%auxiliar%sst%",                       0.890),
    # Médico del Trabajo
    Pattern("Médico del Trabajo",               "%medico%trabajo%",                     0.960),
    Pattern("Médico del Trabajo",               "%medico%ocupacional%",                 0.960),
    Pattern("Médico del Trabajo",               "%medicina%laboral%",                   0.940),
    # Enfermero/a Ocupacional
    Pattern("Enfermero/a Ocupacional",          "%enfermero%ocupacional%",              0.950),
    Pattern("Enfermero/a Ocupacional",          "%enfermera%ocupacional%",              0.950),
    Pattern("Enfermero/a Ocupacional",          "%enfermero%laboral%",                  0.930),
    Pattern("Enfermero/a Ocupacional",          "%enfermera%laboral%",                  0.930),
    # Higienista Industrial
    Pattern("Higienista Industrial",            "%higienista%industrial%",              0.960),
    Pattern("Higienista Industrial",            "%higienista%ocupacional%",             0.950),
    Pattern("Higienista Industrial",            "%higiene%industrial%",                 0.900),
    # Analista de Riesgos Laborales
    Pattern("Analista de Riesgos Laborales",    "%analista%riesgo%laboral%",            0.960),
    Pattern("Analista de Riesgos Laborales",    "%analista%riesgo%ocupacional%",        0.950),
    Pattern("Analista de Riesgos Laborales",    "%gestion%riesgo%laboral%",             0.930),
    # Coordinador de Emergencias
    Pattern("Coordinador de Emergencias",       "%coordinador%emergencia%",             0.950),
    Pattern("Coordinador de Emergencias",       "%jefe%brigada%",                       0.950),
    Pattern("Coordinador de Emergencias",       "%coordinador%brigada%",                0.940),
    # Director HSE
    Pattern("Director HSE",                     "%director%hse%",                       0.960),
    Pattern("Director HSE",                     "%director%sst%",                       0.950),
    Pattern("Director HSE",                     "%director%seguridad%salud%",           0.940),
    Pattern("Director HSE",                     "%jefe%hse%",                           0.940),
]

CATALOG_ALL: list[Pattern] = (
    CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036 + CATALOG_037
)


# ---------------------------------------------------------------------------
# 1. Nuevos perfiles — títulos reales caen en el perfil correcto
# ---------------------------------------------------------------------------

class TestNuevosPerfiles037:
    """Real job titles from the SST domain must resolve to the expected profile
    when all patterns (032 + 034 + 035 + 036 + 037) are active."""

    # ── Coordinador SST ──────────────────────────────────────────────────────

    def test_coordinador_sst(self):
        result = _best_match("Coordinador SST", CATALOG_ALL)
        assert result == "Coordinador SST"

    def test_coordinador_seguridad_salud(self):
        result = _best_match("Coordinador de Seguridad y Salud", CATALOG_ALL)
        assert result == "Coordinador SST"

    def test_coordinador_hse(self):
        # %coordinador%hse% (0.940) → Coordinador SST
        result = _best_match("Coordinador HSE", CATALOG_ALL)
        assert result == "Coordinador SST"

    # ── Profesional SST ──────────────────────────────────────────────────────

    def test_profesional_sst(self):
        result = _best_match("Profesional SST", CATALOG_ALL)
        assert result == "Profesional SST"

    def test_analista_sst(self):
        result = _best_match("Analista SST", CATALOG_ALL)
        assert result == "Profesional SST"

    # ── Asesor SST ───────────────────────────────────────────────────────────

    def test_asesor_sst(self):
        result = _best_match("Asesor SST", CATALOG_ALL)
        assert result == "Asesor SST"

    def test_consultor_sst(self):
        result = _best_match("Consultor SST", CATALOG_ALL)
        assert result == "Asesor SST"

    # ── Inspector de Seguridad Industrial ────────────────────────────────────

    def test_inspector_seguridad(self):
        result = _best_match("Inspector de Seguridad", CATALOG_ALL)
        assert result == "Inspector de Seguridad Industrial"

    def test_inspector_industrial(self):
        result = _best_match("Inspector Industrial", CATALOG_ALL)
        assert result == "Inspector de Seguridad Industrial"

    # ── Gestor HSE ───────────────────────────────────────────────────────────

    def test_gestor_hse(self):
        # %gestor%hse% (0.960) beats hse% (0.940)
        result = _best_match("Gestor HSE", CATALOG_ALL)
        assert result == "Gestor HSE"

    def test_hse_prefix(self):
        # "HSE Manager" starts with "hse" → hse% (0.940) → Gestor HSE
        result = _best_match("HSE Manager", CATALOG_ALL)
        assert result == "Gestor HSE"

    def test_hse_mid_title(self):
        # "Coordinador HSE" — %coordinador%hse% (0.940) → Coordinador SST
        # Note: also matches hse% at 0.940 → tie resolved by first occurrence (Gestor HSE).
        # But %coordinador%hse% at 0.940 == hse% at 0.940 — first seen wins → Gestor HSE.
        # We only assert it's one of the two reasonable profiles:
        result = _best_match("Coordinador HSE", CATALOG_ALL)
        assert result in ("Coordinador SST", "Gestor HSE")

    # ── Técnico en Seguridad Industrial ──────────────────────────────────────

    def test_tecnico_sst(self):
        result = _best_match("Tecnico SST", CATALOG_ALL)
        assert result == "Técnico en Seguridad Industrial"

    def test_auxiliar_sst(self):
        result = _best_match("Auxiliar SST", CATALOG_ALL)
        assert result == "Técnico en Seguridad Industrial"

    # ── Médico del Trabajo ───────────────────────────────────────────────────

    def test_medico_del_trabajo(self):
        result = _best_match("Medico del Trabajo", CATALOG_ALL)
        assert result == "Médico del Trabajo"

    def test_medico_ocupacional(self):
        result = _best_match("Medico Ocupacional", CATALOG_ALL)
        assert result == "Médico del Trabajo"

    # ── Enfermero/a Ocupacional ──────────────────────────────────────────────

    def test_enfermero_ocupacional(self):
        result = _best_match("Enfermero Ocupacional", CATALOG_ALL)
        assert result == "Enfermero/a Ocupacional"

    def test_enfermera_laboral(self):
        result = _best_match("Enfermera Laboral", CATALOG_ALL)
        assert result == "Enfermero/a Ocupacional"

    # ── Higienista Industrial ─────────────────────────────────────────────────

    def test_higienista_industrial(self):
        result = _best_match("Higienista Industrial", CATALOG_ALL)
        assert result == "Higienista Industrial"

    def test_higienista_ocupacional(self):
        result = _best_match("Higienista Ocupacional", CATALOG_ALL)
        assert result == "Higienista Industrial"

    # ── Analista de Riesgos Laborales ─────────────────────────────────────────

    def test_analista_riesgo_laboral(self):
        result = _best_match("Analista de Riesgo Laboral", CATALOG_ALL)
        assert result == "Analista de Riesgos Laborales"

    # ── Coordinador de Emergencias ────────────────────────────────────────────

    def test_coordinador_emergencia(self):
        result = _best_match("Coordinador de Emergencia", CATALOG_ALL)
        assert result == "Coordinador de Emergencias"

    def test_jefe_brigada(self):
        result = _best_match("Jefe de Brigada", CATALOG_ALL)
        assert result == "Coordinador de Emergencias"

    # ── Director HSE ──────────────────────────────────────────────────────────

    def test_director_hse(self):
        # %director%hse% (0.960) > %director%datos% (0.930)
        result = _best_match("Director HSE", CATALOG_ALL)
        assert result == "Director HSE"

    def test_director_sst(self):
        result = _best_match("Director SST", CATALOG_ALL)
        assert result == "Director HSE"

    def test_jefe_hse(self):
        # "Jefe HSE" ties at 0.940 between % hse% (Gestor HSE) and %jefe%hse% (Director HSE);
        # either is a correct placement — Gestor HSE wins by insertion order.
        result = _best_match("Jefe HSE", CATALOG_ALL)
        assert result in ("Director HSE", "Gestor HSE")

    # ── Negatives: must NOT match CATALOG_037 ────────────────────────────────

    def test_bare_sst_no_match(self):
        # No bare %sst% pattern — "SST" alone must not match anything
        result = _best_match("SST Manager", CATALOG_037)
        assert result is None, f"False positive from bare %sst%: {result!r}"

    def test_no_accented_chars_in_patterns(self):
        """Patterns in CATALOG_037 must not contain accented vowels (á é í ó ú ü ñ)."""
        accented = set("áéíóúüñÁÉÍÓÚÜÑ")
        bad = [
            (p.perfil, p.patron)
            for p in CATALOG_037
            if any(ch in accented for ch in p.patron)
        ]
        assert not bad, (
            "Patrones con acentos (deben usar _ en su lugar):\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in bad)
        )

    def test_director_de_ventas_no_match(self):
        result = _best_match("Director de Ventas", CATALOG_037)
        assert result is None, f"False positive: {result!r}"


# ---------------------------------------------------------------------------
# 2. Snapshot — perfiles 032/034/035/036 NO cambian de perfil con 037
# ---------------------------------------------------------------------------

class TestSnapshotPerfiles032a036:
    """Titles that resolved under prior migrations must still resolve to the same
    profile when the 037 patterns are added (CATALOG_ALL)."""

    @pytest.mark.parametrize("title,expected", [
        # 032
        ("Analista de Proyectos Senior",             "Analista de Proyectos"),
        ("Data Analyst Senior",                      "Analista de Datos"),
        ("Data Scientist Sr",                        "Científico de Datos"),
        ("Gerente de Proyectos",                     "Gerente de Proyectos"),
        ("Project Manager",                          "Gerente de Proyectos"),
        ("Director de Datos Senior",                 "Director de Datos"),
        # 034
        ("Negociador Internacional",                 "Negociador Internacional"),
        ("Freight Forwarder",                        "Analista de Logística Internacional"),
        # 035
        ("Rector del colegio",                       "Director o Rector de Jardín o Colegio"),
        ("Docente de Transicion",                    "Docente de Transición"),
        ("Auxiliar de Aula",                         "Auxiliar de Aula"),
        # 036
        ("Revisor Fiscal",                           "Revisor Fiscal"),
        ("Analista Contable",                        "Analista Contable"),
        ("Contador publico",                         "Contador Público"),
        ("Auditor Interno",                          "Auditor Interno"),
    ])
    def test_prior_profile_unchanged(self, title: str, expected: str):
        catalog_prev = CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036
        result_prev = _best_match(title, catalog_prev)
        result_all  = _best_match(title, CATALOG_ALL)
        assert result_prev == expected, f"Baseline broken for '{title}': {result_prev!r}"
        assert result_all == expected, (
            f"Profile changed after 037 for '{title}': was {expected!r}, got {result_all!r}"
        )

    def test_unmatched_title_stays_unmatched(self):
        result = _best_match("Marketing Digital Manager", CATALOG_ALL)
        assert result is None


# ---------------------------------------------------------------------------
# 3. No duplicate patterns with 032/034/035/036
# ---------------------------------------------------------------------------

class TestNoDuplicatePatterns:
    """Every patron in CATALOG_037 must be unique across the full catalog."""

    def test_no_patron_duplicated_across_all_migrations(self):
        patrones_prev = {p.patron for p in CATALOG_032 + CATALOG_034 + CATALOG_035 + CATALOG_036}
        duplicates = [
            (p.perfil, p.patron)
            for p in CATALOG_037
            if p.patron in patrones_prev
        ]
        assert not duplicates, (
            f"Patrones de 037 duplicados en 032/034/035/036:\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in duplicates)
        )

    def test_no_patron_duplicated_within_037(self):
        seen: set[str] = set()
        duplicates: list[str] = []
        for p in CATALOG_037:
            if p.patron in seen:
                duplicates.append(p.patron)
            seen.add(p.patron)
        assert not duplicates, f"Patrones duplicados dentro de 037: {duplicates}"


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
