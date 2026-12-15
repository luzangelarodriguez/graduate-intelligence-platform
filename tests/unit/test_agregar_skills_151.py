"""
Tests for the program-151 skills ingesta files and map.

Covers:
  - Every skill in agregar_skills_151.txt has an entry in MAP[151]
  - Every destination asignatura in MAP[151] is in the fixed list of 58
    subject names derived from the .docx files
  - All destinations are non-empty strings
  - Existing maps (148, 149, 150) are not changed by this PR
"""
from __future__ import annotations

import sys
import unicodedata
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ingesta.agregar_skills_programa import (
    _ASIGNATURA_MAP_BY_PROGRAM,
    _norm,
)

INGESTA_DIR = PROJECT_ROOT / "scripts" / "ingesta"

# ---------------------------------------------------------------------------
# Exact subject names as extracted from the 58 .docx files for program 151
# ---------------------------------------------------------------------------

_EXPECTED_ASIGNATURAS_151: frozenset[str] = frozenset({
    "Constitución Política, Ética y Responsabilidad Social",
    "Fundamentos de Economía",
    "Introducción a la Contabilidad",
    "Administración de Empresas: Introducción y Organización",
    "Legislación Laboral Colombiana",
    "Dirección de la innovación",
    "Gerencia Financiera",
    "Introducción a la publicidad programática",
    "Contabilidad de Costos",
    "Contexto Económico Colombiano Latinoamericano",
    "Estrategias de Marketing Digital",
    "Gestión del Talento Humano II",
    "Práctica Empresarial",
    "Análisis de mercados y valores financieros",
    "El Ámbito Digital y la Internacionalización de la Empresa",
    "Taller de Lectura y Escritura",
    "Fundamentos de Derecho Mercantil y Sociedades",
    "Fundamentos de Matemáticas",
    "Matemática Financiera",
    "Teoría y Comportamiento Organizacional",
    "Inglés I",
    "Introducción a las TIC",
    "Metodología de la investigación en escenario virtual",
    "Microeconomía",
    "Inglés II",
    "Macroeconomía",
    "Matemáticas Empresariales",
    "Contabilidad Financiera",
    "Gerencia Comercial",
    "Habilidades Directivas",
    "CONFLICTO Y NEGOCIACIÓN",
    "Economía Mundial",
    "Estadística",
    "Inglés III",
    "INVESTIGACIÓN I",
    "Régimen tributario empresarial",
    "Electiva I: Coaching y Liderazgo",
    "Electiva de Profundización I: Sistema de Gestión de la Calidad ISO 9001",
    "Electiva de Profundización, Optativa I. Plan de Marketing Digital",
    "Gerencia del Talento Humano I",
    "Inglés IV",
    "Econometría",
    "Electiva II: Innovación",
    "Gerencia de Operaciones",
    "Investigación II",
    "COMERCIO ELECTRÓNICO Y MODELOS DE NEGOCIO EN INTERNET",
    "Gerencia Estratégica de la Empresa I",
    "Creación y gestión de empresas en el entorno digital",
    "Electiva de Profundización II: Sistema de Gestión Ambiental ISO 14001",
    "Gestión Pública y de Responsabilidad Social",
    "Electiva de Profundización IV: Community Management y Social Media",
    "Trabajo de fin de Grado",
    "Mentor mentoring",
    "Electiva III: Estrategia y Desarrollo de Negocios en YouTube",
    "Gerencia Estratégica de la Empresa II",
    "Gestión de la calidad en Seguridad y Salud en el Trabajo",
    "Tecnología e Información en la Empresa Digital",
    "Electiva de profundización, Optativa II. Marketing Móvil",
})


def _load_agregar_file(program_id: int) -> list[tuple[str, str]]:
    path = INGESTA_DIR / f"agregar_skills_{program_id}.txt"
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        skill, origen = line.split("|", 1)
        result.append((skill.strip(), origen.strip()))
    return result


# ---------------------------------------------------------------------------
# Map 151 coverage
# ---------------------------------------------------------------------------

class TestMap151Coverage:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.skills = _load_agregar_file(151)
        self.map_151 = _ASIGNATURA_MAP_BY_PROGRAM[151]

    def test_all_skills_have_mapping(self):
        """Every skill in agregar_skills_151.txt has an entry in MAP[151]."""
        missing = [sk for sk, _ in self.skills if _norm(sk) not in self.map_151]
        assert missing == [], f"Skills sin mapeo en MAP[151]: {missing}"

    def test_all_destinations_non_empty(self):
        """Every destination asignatura is a non-empty string."""
        for key, dest in self.map_151.items():
            assert dest and dest.strip(), f"Destino vacío para clave {key!r} en MAP[151]"

    def test_all_destinations_in_expected_asignaturas(self):
        """Every destination asignatura is in the known list of 58 subjects."""
        unknown = {
            dest for dest in self.map_151.values()
            if dest not in _EXPECTED_ASIGNATURAS_151
        }
        assert not unknown, (
            f"Asignaturas destino desconocidas en MAP[151] "
            f"(no están en los .docx del programa):\n"
            + "\n".join(f"  {d!r}" for d in sorted(unknown))
        )

    def test_expected_asignaturas_has_58_entries(self):
        """Sanity check: the reference set has exactly 58 subjects."""
        assert len(_EXPECTED_ASIGNATURAS_151) == 58

    def test_txt_has_expected_skill_count(self):
        """agregar_skills_151.txt must have at least 67 entries (59 curriculo + 8 perfil_egreso)."""
        assert len(self.skills) >= 67

    def test_all_origins_valid(self):
        """All origin values are 'curriculo' or 'perfil_egreso'."""
        invalid = [(sk, orig) for sk, orig in self.skills
                   if orig not in {"curriculo", "perfil_egreso"}]
        assert invalid == [], f"Origins inválidos: {invalid}"


# ---------------------------------------------------------------------------
# Existing maps not changed
# ---------------------------------------------------------------------------

class TestExistingMapsUntouched:
    def test_map_148_key_count(self):
        assert len(_ASIGNATURA_MAP_BY_PROGRAM[148]) == 9

    def test_map_149_key_count(self):
        assert len(_ASIGNATURA_MAP_BY_PROGRAM[149]) == 19

    def test_map_150_key_count(self):
        assert len(_ASIGNATURA_MAP_BY_PROGRAM[150]) == 24
