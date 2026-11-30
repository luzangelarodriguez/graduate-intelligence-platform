"""
Tests de los patrones ILIKE para el catálogo de perfiles ocupacionales
de Educación Infantil (migration 035).

Estrategia: Python-only, sin BD.
  - _ilike(text, pattern) simula ILIKE de PostgreSQL.
  - _best_match(title, catalog) aplica la misma lógica que el motor:
      mayor confianza gana; empate → id menor (orden de inserción).
  - CATALOG_032 y CATALOG_034 recogen los patrones de las migraciones anteriores.
  - CATALOG_035 recoge los patrones de la nueva migración.
  - CATALOG_ALL = CATALOG_032 + CATALOG_034 + CATALOG_035 (orden preservado).

Clases de prueba:
  1. TestNuevosPerfiles035       — títulos reales caen en el perfil esperado.
  2. TestSnapshotPerfiles032Y034 — perfiles anteriores NO cambian con los nuevos patrones.
  3. TestNoDuplicatePatterns     — ningún patrón de 035 duplica uno de 032 o 034.
  4. TestImportScript            — `python scripts/run_job_homologation.py --help`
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
# ILIKE helper (PostgreSQL semantics: case-insensitive, % = .*)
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
    # Docente de Preescolar
    Pattern("Docente de Preescolar",                    "%docente%preescolar%",             0.930),
    Pattern("Docente de Preescolar",                    "%docente%primera infancia%",       0.900),
    Pattern("Docente de Preescolar",                    "%docente%jard_n%",                 0.890),
    Pattern("Docente de Preescolar",                    "%maestro%preescolar%",             0.890),
    # Docente de Transición — 0.950/0.960 beats %docente%preescolar% 0.930
    Pattern("Docente de Transición",                    "%docente%grado transici_n%",       0.960),
    Pattern("Docente de Transición",                    "%docente%transici_n%",             0.950),
    Pattern("Docente de Transición",                    "%profesor%transici_n%",            0.930),
    # Pedagogo de Primera Infancia
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%primera infancia%",      0.950),
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%jard_n%",                0.900),
    Pattern("Pedagogo de Primera Infancia",             "%pedagogo%preescolar%",            0.890),
    # Docente Bilingüe de Preescolar — 0.960 beats %docente%preescolar% 0.930
    Pattern("Docente Bilingüe de Preescolar",           "%docente%biling_e%preescolar%",    0.960),
    Pattern("Docente Bilingüe de Preescolar",           "%biling_e%preescolar%",            0.930),
    # Auxiliar Pedagógico
    Pattern("Auxiliar Pedagógico",                      "%auxiliar%pedag_gic%",             0.930),
    # Auxiliar de Aula
    Pattern("Auxiliar de Aula",                         "%auxiliar%aula%",                  0.950),
    # Docente o Mentor de Inclusión — %auxiliar%pedag_gic%inclusi_n% 0.940 beats %auxiliar%pedag_gic% 0.930
    Pattern("Docente o Mentor de Inclusión",            "%auxiliar%pedag_gic%inclusi_n%",   0.940),
    Pattern("Docente o Mentor de Inclusión",            "%mentor%inclusi_n%",               0.930),
    Pattern("Docente o Mentor de Inclusión",            "%docente%inclusi_n%",              0.920),
    Pattern("Docente o Mentor de Inclusión",            "%inclusi_n%diversidad%escolar%",   0.880),
    # Coordinador de Preescolar
    Pattern("Coordinador de Preescolar",                "%coordinador%preescolar%",         0.950),
    Pattern("Coordinador de Preescolar",                "%coordinador%jard_n%",             0.930),
    # Coordinador de Convivencia Escolar — 0.960 beats %coordinador%preescolar% 0.950
    Pattern("Coordinador de Convivencia Escolar",       "%coordinador%convivencia%",        0.960),
    # Coordinador Académico
    Pattern("Coordinador Académico",                    "%coordinador%acad_mico%",          0.930),
    Pattern("Coordinador Académico",                    "%gestor%pedag_gic%",               0.820),
    # Director o Rector de Jardín o Colegio
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%jard_n%",                  0.950),
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%preescolar%",              0.940),
    Pattern("Director o Rector de Jardín o Colegio",   "%rector%colegio%",                 0.940),
    Pattern("Director o Rector de Jardín o Colegio",   "%director%jard_n%",                0.930),
    Pattern("Director o Rector de Jardín o Colegio",   "%director%colegio%",               0.920),
    Pattern("Director o Rector de Jardín o Colegio",   "rector%",                          0.800),
    Pattern("Director o Rector de Jardín o Colegio",   "% rector%",                        0.800),
    # Psicólogo/Orientador Escolar
    Pattern("Psicólogo/Orientador Escolar",             "%psic_logo%orientador%",           0.950),
    Pattern("Psicólogo/Orientador Escolar",             "%orientador%escolar%",             0.930),
    Pattern("Psicólogo/Orientador Escolar",             "%psic_logo%escolar%",              0.920),
    Pattern("Psicólogo/Orientador Escolar",             "%orientador%educativ%",            0.900),
]

CATALOG_ALL: list[Pattern] = CATALOG_032 + CATALOG_034 + CATALOG_035


# ---------------------------------------------------------------------------
# 1. Nuevos perfiles — títulos reales caen en el perfil correcto
# ---------------------------------------------------------------------------

class TestNuevosPerfiles035:
    """Real job titles from the Educación Infantil domain must resolve
    to the expected profile when all patterns (032 + 034 + 035) are active."""

    def test_docente_titular_preescolar(self):
        result = _best_match("Docente titular Preescolar", CATALOG_ALL)
        assert result == "Docente de Preescolar"

    def test_docente_bilingu_preescolar(self):
        # %docente%bilingu%preescolar% (0.960) beats %docente%preescolar% (0.930)
        result = _best_match("Docente Bilingue Preescolar", CATALOG_ALL)
        assert result == "Docente Bilingüe de Preescolar"

    def test_pedagogo_jardin(self):
        result = _best_match("Pedagogo de jardin", CATALOG_ALL)
        assert result == "Pedagogo de Primera Infancia"

    def test_docente_de_transicion(self):
        # %docente%transicion% (0.950) beats %docente%preescolar% if only "transicion" present
        result = _best_match("Docente de Transicion", CATALOG_ALL)
        assert result == "Docente de Transición"

    def test_coordinadora_preescolar_bilingu(self):
        # %coordinador%preescolar% (0.950) beats %bilingu%preescolar% (0.930)
        result = _best_match("Coordinadora de Preescolar Bilingue", CATALOG_ALL)
        assert result == "Coordinador de Preescolar"

    def test_auxiliar_de_aula(self):
        result = _best_match("Auxiliar de Aula", CATALOG_ALL)
        assert result == "Auxiliar de Aula"

    def test_auxiliar_pedagogico_para_la_inclusion(self):
        # %auxiliar%pedagogic%inclusion% (0.940) beats %auxiliar%pedagogic% (0.930)
        result = _best_match("Auxiliar Pedagogico para la Inclusion", CATALOG_ALL)
        assert result == "Docente o Mentor de Inclusión"

    def test_mentor_inclusion_diversidad(self):
        result = _best_match("Mentor de inclusion y diversidad escolar", CATALOG_ALL)
        assert result == "Docente o Mentor de Inclusión"

    def test_coordinador_convivencia_escolar(self):
        result = _best_match("Coordinador de Convivencia Escolar", CATALOG_ALL)
        assert result == "Coordinador de Convivencia Escolar"

    def test_rector_colegio(self):
        result = _best_match("Rector del colegio", CATALOG_ALL)
        assert result == "Director o Rector de Jardín o Colegio"

    def test_psicologo_orientador_educativo(self):
        # %psicologo%orientador% (0.950) matches even without "escolar"
        result = _best_match("psicologo orientador educativo", CATALOG_ALL)
        assert result == "Psicólogo/Orientador Escolar"

    def test_gestor_pedagogico(self):
        result = _best_match("Gestor Pedagogico", CATALOG_ALL)
        assert result == "Coordinador Académico"

    def test_auxiliar_pedagogico(self):
        result = _best_match("Auxiliar Pedagogico", CATALOG_ALL)
        assert result == "Auxiliar Pedagógico"

    def test_director_jardin(self):
        result = _best_match("Director de Jardin Infantil", CATALOG_ALL)
        assert result == "Director o Rector de Jardín o Colegio"

    def test_orientador_escolar(self):
        result = _best_match("Orientador Escolar", CATALOG_ALL)
        assert result == "Psicólogo/Orientador Escolar"

    def test_coordinador_jardin(self):
        result = _best_match("Coordinador de Jardin", CATALOG_ALL)
        assert result == "Coordinador de Preescolar"

    def test_maestro_preescolar(self):
        result = _best_match("Maestro de Preescolar", CATALOG_ALL)
        assert result == "Docente de Preescolar"

    # ── Positive: rector bare forms ──────────────────────────────────────────

    def test_rector_at_symbol(self):
        # "Rector@" starts with "rector" → rector% (0.800) → Director o Rector
        result = _best_match("Rector@", CATALOG_ALL)
        assert result == "Director o Rector de Jardín o Colegio"

    def test_rector_bare(self):
        # "Rector" starts with "rector" → rector% (0.800) → Director o Rector
        result = _best_match("Rector", CATALOG_ALL)
        assert result == "Director o Rector de Jardín o Colegio"

    # ── Positive: accented titles match via _ wildcard ───────────────────────

    def test_docente_transicion_bilingu_acentuado(self):
        # "Transición" (ó→_) matches %docente%transici_n% (0.950)
        result = _best_match("Docente de Transición Bilingüe", CATALOG_ALL)
        assert result == "Docente de Transición"

    def test_pedagogo_jardin_acentuado(self):
        # "jardín" (í→_) matches %pedagogo%jard_n% (0.900)
        result = _best_match("Pedagogo de jardín Girardot", CATALOG_ALL)
        assert result == "Pedagogo de Primera Infancia"

    def test_docente_bilingu_acentuado(self):
        # "Bilingüe" (ü→_) matches %docente%biling_e%preescolar% (0.960)
        result = _best_match("Docente Bilingüe Preescolar", CATALOG_ALL)
        assert result == "Docente Bilingüe de Preescolar"

    def test_auxiliar_pedagogico_inclusion_acentuado(self):
        # "Pedagógico" (ó→_), "Inclusión" (ó→_) → %auxiliar%pedag_gic%inclusi_n% (0.940)
        result = _best_match("Auxiliar Pedagógico para la Inclusión", CATALOG_ALL)
        assert result == "Docente o Mentor de Inclusión"

    def test_coordinador_academico_acentuado(self):
        # "Académico" (é→_) matches %coordinador%acad_mico% (0.930)
        result = _best_match("Coordinador Académico", CATALOG_ALL)
        assert result == "Coordinador Académico"

    def test_psicologo_orientador_acentuado(self):
        # "psicólogo" (ó→_) matches %psic_logo%orientador% (0.950)
        result = _best_match("psicólogo orientador educativo", CATALOG_ALL)
        assert result == "Psicólogo/Orientador Escolar"

    def test_coordinadora_preescolar_bilingu_acentuado(self):
        # %coordinador%preescolar% (0.950) beats %biling_e%preescolar% (0.930);
        # note: "bilingüe" appears after "preescolar" so %biling_e%preescolar% doesn't match anyway
        result = _best_match("Coordinadora de Preescolar Bilingüe", CATALOG_ALL)
        assert result == "Coordinador de Preescolar"

    def test_mentor_inclusion_acentuado(self):
        # "inclusión" (ó→_) matches %mentor%inclusi_n% (0.930)
        result = _best_match("Mentor de inclusión y diversidad escolar", CATALOG_ALL)
        assert result == "Docente o Mentor de Inclusión"

    # ── Negative: must NOT match any 035 pattern ─────────────────────────────

    def test_director_de_ventas_no_match(self):
        # "director" ends in "rector" but rector% and % rector% don't match it
        result = _best_match("Director de Ventas", CATALOG_035)
        assert result is None, f"False positive: {result!r}"

    def test_director_de_marketing_no_match(self):
        result = _best_match("Director de Marketing", CATALOG_035)
        assert result is None, f"False positive: {result!r}"

    def test_director_de_tecnologia_no_match(self):
        result = _best_match("Director de Tecnologia", CATALOG_035)
        assert result is None, f"False positive: {result!r}"

    def test_corrector_de_estilo_no_match(self):
        # "corrector" contains "rector" but doesn't start with it nor has " rector"
        result = _best_match("Corrector de estilo", CATALOG_035)
        assert result is None, f"False positive: {result!r}"

    def test_analista_inclusion_diversidad_no_match(self):
        # %inclusi_n%diversidad%escolar% requires "escolar" — still None without it
        result = _best_match("Analista de Inclusión y Diversidad", CATALOG_035)
        assert result is None, f"False positive: {result!r}"


# ---------------------------------------------------------------------------
# 2. Snapshot — perfiles 032 y 034 NO cambian de perfil con los nuevos patrones
# ---------------------------------------------------------------------------

class TestSnapshotPerfiles032Y034:
    """Titles that resolved under 032 or 034 must still resolve to the same
    profile when the 035 patterns are added (CATALOG_ALL)."""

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
    ])
    def test_prior_profile_unchanged(self, title: str, expected: str):
        catalog_prev = CATALOG_032 + CATALOG_034
        result_prev = _best_match(title, catalog_prev)
        result_all  = _best_match(title, CATALOG_ALL)
        assert result_prev == expected, f"Baseline broken for '{title}': {result_prev!r}"
        assert result_all == expected, (
            f"Profile changed after 035 for '{title}': was {expected!r}, got {result_all!r}"
        )

    def test_project_manager_not_captured_by_035(self):
        # 'Project Manager' (0.940) must beat any 035 pattern
        result = _best_match("Project Manager Jardin", CATALOG_ALL)
        # %director%jardin% (0.930) < %project manager% (0.940) → Gerente de Proyectos wins
        assert result == "Gerente de Proyectos"

    def test_director_datos_not_captured_by_035(self):
        # %director%datos% (0.930) must not be captured by %director%colegio% or similar
        result = _best_match("Director de Datos", CATALOG_ALL)
        assert result == "Director de Datos"

    def test_unmatched_title_stays_unmatched(self):
        result = _best_match("Marketing Digital Manager", CATALOG_ALL)
        assert result is None


# ---------------------------------------------------------------------------
# 3. No duplicate patterns with 032 or 034
# ---------------------------------------------------------------------------

class TestNoDuplicatePatterns:
    """Every patron in CATALOG_035 must be unique across the full catalog."""

    def test_no_patron_duplicated_across_all_migrations(self):
        patrones_prev = {p.patron for p in CATALOG_032 + CATALOG_034}
        duplicates = [
            (p.perfil, p.patron)
            for p in CATALOG_035
            if p.patron in patrones_prev
        ]
        assert not duplicates, (
            f"Patrones de 035 duplicados en 032/034:\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in duplicates)
        )

    def test_no_patron_duplicated_within_035(self):
        seen: set[str] = set()
        duplicates: list[str] = []
        for p in CATALOG_035:
            if p.patron in seen:
                duplicates.append(p.patron)
            seen.add(p.patron)
        assert not duplicates, f"Patrones duplicados dentro de 035: {duplicates}"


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
        # Only check for our script's own import errors, not the pre-existing
        # system warning from distutils-precedence.pth.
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
