"""
Tests de los patrones ILIKE para el catálogo de perfiles ocupacionales
de Negocios Internacionales (migration 034).

Estrategia: Python-only, sin BD.
  - _ilike(text, pattern) simula ILIKE de PostgreSQL.
  - _best_match(title, catalog) aplica la misma lógica que el motor:
      mayor confianza gana; empate → id menor (orden de inserción).
  - CATALOG_032 recoge los patrones de la migración base.
  - CATALOG_034 recoge los patrones de la nueva migración.
  - CATALOG_ALL = CATALOG_032 + CATALOG_034 (orden preservado).

Clases de prueba:
  1. TestNuevosPerfiles032      — títulos reales caen en el perfil esperado.
  2. TestSnapshotPerfiles032    — perfiles existentes NO cambian con los nuevos patrones.
  3. TestImportScript           — `python scripts/run_job_homologation.py --help`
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
    # % splits into wildcard segments; _ is single-char wildcard
    parts = pattern.split("%")
    regex = ".*".join(
        re.escape(p).replace(r"\_", ".") for p in parts
    )
    return bool(re.fullmatch(regex, text, re.IGNORECASE))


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
    for idx, p in enumerate(catalog):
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
    # Analista de Comercio Exterior
    Pattern("Analista de Comercio Exterior",            "%comercio exterior%",              0.950),
    Pattern("Analista de Comercio Exterior",            "%foreign trade%",                  0.900),
    Pattern("Analista de Comercio Exterior",            "%comex%",                          0.880),
    # Analista de Aduanas
    Pattern("Analista de Aduanas",                      "%agente de aduanas%",              0.950),
    Pattern("Analista de Aduanas",                      "%analista%aduan%",                 0.930),
    Pattern("Analista de Aduanas",                      "%aduana%importa%",                 0.910),
    Pattern("Analista de Aduanas",                      "%aduana%exporta%",                 0.910),
    Pattern("Analista de Aduanas",                      "%auxiliar%aduan%",                 0.870),
    # Coordinador de Comercio Exterior (0.960 > %comercio exterior% 0.950)
    Pattern("Coordinador de Comercio Exterior",         "%coordinador%comercio exterior%",  0.960),
    # Analista de Logística Internacional
    Pattern("Analista de Logística Internacional",      "%logistica internacional%",        0.950),
    Pattern("Analista de Logística Internacional",      "%freight forwarder%",              0.940),
    Pattern("Analista de Logística Internacional",      "%agente de carga%",                0.900),
    Pattern("Analista de Logística Internacional",      "%supply chain internacional%",     0.900),
    Pattern("Analista de Logística Internacional",      "%carga internacional%",            0.880),
    # Coordinador de Logística Internacional (0.960 > %logistica internacional% 0.950)
    Pattern("Coordinador de Logística Internacional",   "%coordinador%logistica internacional%", 0.960),
    Pattern("Coordinador de Logística Internacional",   "%jefe%carga internacional%",       0.930),
    # Analista de Compras Internacionales
    Pattern("Analista de Compras Internacionales",      "%compras internacional%",          0.930),
    Pattern("Analista de Compras Internacionales",      "%responsable%compras internacional%", 0.940),
    # Negociador Internacional
    Pattern("Negociador Internacional",                 "%negociador internacional%",       0.960),
    # Analista de Negocios Internacionales
    Pattern("Analista de Negocios Internacionales",     "%negocios internacionales%",       0.880),
    Pattern("Analista de Negocios Internacionales",     "%jefe%negocios internacional%",    0.910),
    # Ejecutivo de Desarrollo Internacional
    Pattern("Ejecutivo de Desarrollo Internacional",    "%business development%",           0.870),
    Pattern("Ejecutivo de Desarrollo Internacional",    "%ejecutivo%cuenta%internacional%", 0.880),
    Pattern("Ejecutivo de Desarrollo Internacional",    "%ejecutivo internacional%",        0.830),
]

CATALOG_ALL: list[Pattern] = CATALOG_032 + CATALOG_034


# ---------------------------------------------------------------------------
# 1. Nuevos perfiles — títulos reales caen en el perfil correcto
# ---------------------------------------------------------------------------

class TestNuevosPerfilesNegocios:
    """Real job titles from the Negocios Internacionales domain must resolve
    to the expected profile when all patterns (032 + 034) are active."""

    def test_analista_aduanas_jr(self):
        assert _best_match("Analista de Aduanas Jr", CATALOG_ALL) == "Analista de Aduanas"

    def test_agente_de_aduanas(self):
        assert _best_match("Agente de Aduanas Senior", CATALOG_ALL) == "Analista de Aduanas"

    def test_auxiliar_aduanas(self):
        assert _best_match("Auxiliar de Aduanas", CATALOG_ALL) == "Analista de Aduanas"

    def test_analista_comercio_exterior(self):
        assert _best_match("Analista de Comercio Exterior", CATALOG_ALL) == "Analista de Comercio Exterior"

    def test_coordinador_comercio_exterior(self):
        result = _best_match("Coordinador de Comercio Exterior", CATALOG_ALL)
        assert result == "Coordinador de Comercio Exterior"

    def test_coordinador_logistica_internacional(self):
        # DB stores titles without accents (see migration 032 encoding-fix comment)
        result = _best_match("Coordinador de logistica internacional", CATALOG_ALL)
        assert result == "Coordinador de Logística Internacional"

    def test_jefe_carga_internacional(self):
        # jefe%carga internacional% (0.930) > carga internacional% (0.880) → Coordinador wins
        result = _best_match("Jefe de carga internacional", CATALOG_ALL)
        assert result == "Coordinador de Logística Internacional"

    def test_freight_forwarder(self):
        assert _best_match("Freight Forwarder", CATALOG_ALL) == "Analista de Logística Internacional"

    def test_agente_de_carga(self):
        assert _best_match("Agente de Carga Internacional", CATALOG_ALL) == "Analista de Logística Internacional"

    def test_negociador_internacional(self):
        assert _best_match("Negociador Internacional", CATALOG_ALL) == "Negociador Internacional"

    def test_jefe_negocios_internacionales(self):
        # jefe%negocios internacional% (0.910) > negocios internacionales% (0.880)
        result = _best_match("Jefe de Negocios Internacionales", CATALOG_ALL)
        assert result == "Analista de Negocios Internacionales"

    def test_responsable_compras_internacionales(self):
        result = _best_match("Responsable de Compras Internacional", CATALOG_ALL)
        assert result == "Analista de Compras Internacionales"

    def test_analista_compras_internacionales(self):
        result = _best_match("Analista de Compras Internacionales", CATALOG_ALL)
        assert result == "Analista de Compras Internacionales"

    def test_business_development(self):
        result = _best_match("Business Development Manager", CATALOG_ALL)
        assert result == "Ejecutivo de Desarrollo Internacional"

    def test_foreign_trade_analyst(self):
        result = _best_match("Foreign Trade Analyst", CATALOG_ALL)
        assert result == "Analista de Comercio Exterior"


# ---------------------------------------------------------------------------
# 2. Snapshot — perfiles 032 NO cambian de perfil con los nuevos patrones
# ---------------------------------------------------------------------------

class TestSnapshotPerfiles032:
    """Titles that resolved to a 032 profile must still resolve to the same
    profile when the 034 patterns are added (CATALOG_ALL)."""

    @pytest.mark.parametrize("title,expected", [
        ("Analista de Proyectos Senior",             "Analista de Proyectos"),
        ("Coordinador de Proyectos de Tecnología",   "Coordinador de Proyectos de Tecnología"),
        ("Analista de Datos",                        "Analista de Datos"),
        ("Data Analyst Senior",                      "Analista de Datos"),
        ("Científico de Datos",                      "Científico de Datos"),
        ("Data Scientist Sr",                        "Científico de Datos"),
        ("Analista de Business Intelligence",        "Analista de Business Intelligence"),
        ("Business Intelligence Analyst",            "Analista de Business Intelligence"),
        ("Ingeniero de Datos",                       "Ingeniero de Datos"),
        ("Data Engineer",                            "Ingeniero de Datos"),
        ("Gerente de Proyectos",                     "Gerente de Proyectos"),
        ("Project Manager",                          "Gerente de Proyectos"),
        ("Analista de Inteligencia Artificial",      "Especialista en Inteligencia Artificial"),
        ("Director de Datos Senior",                 "Director de Datos"),
        ("Data Science Analyst",                     "Científico de Datos"),
    ])
    def test_032_profile_unchanged(self, title: str, expected: str):
        result_032 = _best_match(title, CATALOG_032)
        result_all = _best_match(title, CATALOG_ALL)
        assert result_032 == expected, f"Baseline broken for '{title}': {result_032!r}"
        assert result_all == expected, (
            f"Profile changed after 034 for '{title}': was {expected!r}, got {result_all!r}"
        )

    def test_marketing_manager_unmatched_in_032(self):
        """'Marketing Digital Manager' has no profile in 032 and should stay unmatched after 034."""
        assert _best_match("Marketing Digital Manager", CATALOG_032) is None
        assert _best_match("Marketing Digital Manager", CATALOG_ALL) is None

    def test_analista_proyecto_not_captured_by_new_patterns(self):
        title = "Analista de Proyectos"
        result = _best_match(title, CATALOG_ALL)
        assert result == "Analista de Proyectos", (
            f"New 034 patterns must not capture '{title}': got {result!r}"
        )

    def test_project_manager_not_captured_by_new_patterns(self):
        result = _best_match("Project Manager Comercio", CATALOG_ALL)
        # 'Project Manager' pattern (0.940) must beat any 034 pattern
        assert result == "Gerente de Proyectos"


# ---------------------------------------------------------------------------
# 3. Import / --help smoke test (no DB needed)
# ---------------------------------------------------------------------------

SCRIPT = str(PROJECT_ROOT / "scripts" / "run_job_homologation.py")


class TestImportScript:
    """run_job_homologation.py must be importable and --help must work
    from any working directory without setting PYTHONPATH."""

    def test_help_exits_zero_from_tmp(self, tmp_path):
        result = subprocess.run(
            [sys.executable, SCRIPT, "--help"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        assert "dry-run" in result.stdout.lower() or "dry_run" in result.stdout.lower()
        assert "ModuleNotFoundError" not in result.stderr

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
