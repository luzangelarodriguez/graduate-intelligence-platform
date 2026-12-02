"""
Tests for skills ingesta files and the per-program map refactor.

Covers:
  - Every skill in agregar_skills_149.txt has an entry in MAP[149]
  - Every skill in agregar_skills_150.txt has an entry in MAP[150]
  - Every destination asignatura in maps 149 and 150 is a non-empty string
  - Map for program 148 is unchanged (same 9 keys and values)
  - keep_skills_149.txt: >=20 lines, no duplicates, no accented characters
  - keep_skills_150.txt: >=20 lines, no duplicates, no accented characters
  - Every skill in agregar_149/150 (normalized) is a canonical SKILLS_LOOKUP term
"""
from __future__ import annotations

import sys
import unicodedata
import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ingesta.agregar_skills_programa import (
    _ASIGNATURA_MAP_BY_PROGRAM,
    _norm,
)
from ml.academic_relevance_engine import SKILLS_LOOKUP

INGESTA_DIR = PROJECT_ROOT / "scripts" / "ingesta"

_MAP_148_EXPECTED: dict[str, str] = {
    "pedagogia":               "Didáctica General",
    "pedagogia infantil":      "Didáctica General",
    "docencia":                "Didáctica General",
    "ensenanza":               "Didáctica General",
    "primera infancia":        "Educación Temprana",
    "educacion preescolar":    "Educación Temprana",
    "educacion inicial":       "Educación Temprana",
    "jardin infantil":         "Educación Temprana",
    "desarrollo infantil":     "Educación Temprana",
}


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


def _load_keep_file(program_id: int) -> list[str]:
    path = INGESTA_DIR / f"keep_skills_{program_id}.txt"
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _has_accent(text: str) -> bool:
    nfkd = unicodedata.normalize("NFKD", text)
    return any(unicodedata.combining(c) for c in nfkd)


# ---------------------------------------------------------------------------
# Map 148 unchanged
# ---------------------------------------------------------------------------

class TestMap148Unchanged:
    def test_keys_match(self):
        assert set(_ASIGNATURA_MAP_BY_PROGRAM[148].keys()) == set(_MAP_148_EXPECTED.keys())

    def test_values_match(self):
        for key, expected_val in _MAP_148_EXPECTED.items():
            assert _ASIGNATURA_MAP_BY_PROGRAM[148][key] == expected_val, (
                f"Map 148 changed for key {key!r}: "
                f"expected {expected_val!r}, got {_ASIGNATURA_MAP_BY_PROGRAM[148][key]!r}"
            )

    def test_no_extra_keys(self):
        assert len(_ASIGNATURA_MAP_BY_PROGRAM[148]) == len(_MAP_148_EXPECTED)


# ---------------------------------------------------------------------------
# Map 149 — every skill in agregar_149.txt has an entry
# ---------------------------------------------------------------------------

class TestMap149Coverage:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.skills = _load_agregar_file(149)
        self.map_149 = _ASIGNATURA_MAP_BY_PROGRAM[149]

    def test_all_skills_have_mapping(self):
        missing = [sk for sk, _ in self.skills if _norm(sk) not in self.map_149]
        assert missing == [], f"Skills sin mapeo en MAP[149]: {missing}"

    def test_all_destinations_non_empty(self):
        for key, dest in self.map_149.items():
            assert dest and dest.strip(), f"Destino vacío para clave {key!r} en MAP[149]"

    def test_map_contains_all_19_keys(self):
        assert len(self.map_149) == 19


# ---------------------------------------------------------------------------
# Map 150 — every skill in agregar_150.txt has an entry
# ---------------------------------------------------------------------------

class TestMap150Coverage:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.skills = _load_agregar_file(150)
        self.map_150 = _ASIGNATURA_MAP_BY_PROGRAM[150]

    def test_all_skills_have_mapping(self):
        missing = [sk for sk, _ in self.skills if _norm(sk) not in self.map_150]
        assert missing == [], f"Skills sin mapeo en MAP[150]: {missing}"

    def test_all_destinations_non_empty(self):
        for key, dest in self.map_150.items():
            assert dest and dest.strip(), f"Destino vacío para clave {key!r} en MAP[150]"

    def test_map_contains_all_24_keys(self):
        assert len(self.map_150) == 24


# ---------------------------------------------------------------------------
# keep_skills_149.txt integrity
# ---------------------------------------------------------------------------

class TestKeepSkills149:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.skills = _load_keep_file(149)

    def test_at_least_20_lines(self):
        assert len(self.skills) >= 20, f"keep_skills_149.txt tiene solo {len(self.skills)} líneas"

    def test_no_duplicates(self):
        seen = set()
        dupes = []
        for s in self.skills:
            if s in seen:
                dupes.append(s)
            seen.add(s)
        assert dupes == [], f"Duplicados en keep_skills_149.txt: {dupes}"

    def test_no_accented_characters(self):
        accented = [s for s in self.skills if _has_accent(s)]
        assert accented == [], f"Skills con tilde en keep_skills_149.txt: {accented}"

    def test_exact_count_162(self):
        assert len(self.skills) == 162, f"Se esperaban 162 skills, hay {len(self.skills)}"


# ---------------------------------------------------------------------------
# keep_skills_150.txt integrity
# ---------------------------------------------------------------------------

class TestKeepSkills150:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.skills = _load_keep_file(150)

    def test_at_least_20_lines(self):
        assert len(self.skills) >= 20, f"keep_skills_150.txt tiene solo {len(self.skills)} líneas"

    def test_no_duplicates(self):
        seen = set()
        dupes = []
        for s in self.skills:
            if s in seen:
                dupes.append(s)
            seen.add(s)
        assert dupes == [], f"Duplicados en keep_skills_150.txt: {dupes}"

    def test_no_accented_characters(self):
        accented = [s for s in self.skills if _has_accent(s)]
        assert accented == [], f"Skills con tilde en keep_skills_150.txt: {accented}"

    def test_exact_count_145(self):
        assert len(self.skills) == 145, f"Se esperaban 145 skills, hay {len(self.skills)}"


# ---------------------------------------------------------------------------
# Every skill in agregar_149/150 is a canonical SKILLS_LOOKUP term
# ---------------------------------------------------------------------------

class TestAgregarSkillsAreCanonical:
    def test_agregar_149_all_canonical(self):
        skills = _load_agregar_file(149)
        not_canonical = [
            sk for sk, _ in skills
            if _norm(sk) not in SKILLS_LOOKUP
        ]
        assert not_canonical == [], (
            f"Skills de agregar_149 no canónicas en SKILLS_LOOKUP: {not_canonical}"
        )

    def test_agregar_150_all_canonical(self):
        skills = _load_agregar_file(150)
        not_canonical = [
            sk for sk, _ in skills
            if _norm(sk) not in SKILLS_LOOKUP
        ]
        assert not_canonical == [], (
            f"Skills de agregar_150 no canónicas en SKILLS_LOOKUP: {not_canonical}"
        )
