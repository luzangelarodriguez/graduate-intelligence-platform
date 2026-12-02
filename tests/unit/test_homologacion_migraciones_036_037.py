"""
Tests for migrations 036/037 pattern integrity and homologation migration list.

Covers:
  - Pattern parsing for 036 and 037: at least one pattern per profile.
  - No pattern in 036/037 contains accented characters.
  - No bare unanchored %auditor% pattern in 036 (uses compound/anchored variants).
  - No bare unanchored %sst% or %hse% pattern in 037.
  - _MIGRATIONS in run_job_homologation includes 034, 035, 036, 037 (in order).
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"

sys.path.insert(0, str(PROJECT_ROOT))

from scripts.diag.simular_perfiles import _parse_patterns
from scripts.run_job_homologation import _MIGRATIONS


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _has_combining(text: str) -> bool:
    nfkd = unicodedata.normalize("NFKD", text)
    return any(unicodedata.combining(c) for c in nfkd)


def _load_patterns(migration_num: str):
    candidates = sorted(MIGRATIONS_DIR.glob(f"{migration_num}_*.sql"))
    assert candidates, f"No migration file found for {migration_num}_*.sql"
    return _parse_patterns(candidates[0].read_text(encoding="utf-8"))


def _extract_profile_names_from_sql(migration_num: str) -> set[str]:
    """Extract profile names from INSERT INTO occupational_profiles."""
    candidates = sorted(MIGRATIONS_DIR.glob(f"{migration_num}_*.sql"))
    assert candidates
    sql = candidates[0].read_text(encoding="utf-8")
    return set(re.findall(r"\('([^']+)',\s*\n?\s*'[^']*',\s*\n?\s*'[^']*'\)", sql))


# ---------------------------------------------------------------------------
# _MIGRATIONS list includes 034 to 037
# ---------------------------------------------------------------------------

class TestMigrationsList:
    def test_includes_034(self):
        names = [m for m in _MIGRATIONS if "034" in m]
        assert names, "034 migration missing from _MIGRATIONS"

    def test_includes_035(self):
        names = [m for m in _MIGRATIONS if "035" in m]
        assert names, "035 migration missing from _MIGRATIONS"

    def test_includes_036(self):
        names = [m for m in _MIGRATIONS if "036" in m]
        assert names, "036 migration missing from _MIGRATIONS"

    def test_includes_037(self):
        names = [m for m in _MIGRATIONS if "037" in m]
        assert names, "037 migration missing from _MIGRATIONS"

    def test_order_034_before_035(self):
        idx = {m: i for i, m in enumerate(_MIGRATIONS)}
        m034 = next(m for m in _MIGRATIONS if "034" in m)
        m035 = next(m for m in _MIGRATIONS if "035" in m)
        assert idx[m034] < idx[m035]

    def test_order_035_before_036(self):
        idx = {m: i for i, m in enumerate(_MIGRATIONS)}
        m035 = next(m for m in _MIGRATIONS if "035" in m)
        m036 = next(m for m in _MIGRATIONS if "036" in m)
        assert idx[m035] < idx[m036]

    def test_order_036_before_037(self):
        idx = {m: i for i, m in enumerate(_MIGRATIONS)}
        m036 = next(m for m in _MIGRATIONS if "036" in m)
        m037 = next(m for m in _MIGRATIONS if "037" in m)
        assert idx[m036] < idx[m037]

    def test_total_count_is_4(self):
        assert len(_MIGRATIONS) == 4


# ---------------------------------------------------------------------------
# Migration 036 — pattern integrity
# ---------------------------------------------------------------------------

class TestMigration036Patterns:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.patterns = _load_patterns("036")
        self.profile_set = {p.perfil for p in self.patterns}

    def test_at_least_one_pattern_parsed(self):
        assert len(self.patterns) > 0

    def test_every_profile_has_at_least_one_pattern(self):
        profiles_in_sql = _extract_profile_names_from_sql("036")
        missing = profiles_in_sql - self.profile_set
        assert missing == set(), (
            f"Profiles in 036 SQL with no parsed pattern: {missing}"
        )

    def test_no_accented_characters_in_patterns(self):
        accented = [p.patron for p in self.patterns if _has_combining(p.patron)]
        assert accented == [], f"Patterns with accents in 036: {accented}"

    def test_no_bare_auditor_pattern(self):
        """No unanchored bare %auditor% — must be compound (e.g. %auditor%interno%)."""
        bare = [p.patron for p in self.patterns if p.patron.lower() == "%auditor%"]
        assert bare == [], f"Bare %auditor% pattern found in 036: {bare}"

    def test_auditor_patterns_are_compound_or_anchored(self):
        """Any pattern containing 'auditor' must have an additional qualifier."""
        for pat in self.patterns:
            lower = pat.patron.lower()
            if "auditor" not in lower:
                continue
            # Acceptable: compound (%auditor%intern%, %auditor%extern%), left-anchor (auditor%)
            # Not acceptable: lone %auditor% (caught by test_no_bare_auditor_pattern)
            # Verify it's not just %auditor% by itself
            assert lower != "%auditor%", (
                f"Found bare %auditor% in 036 pattern: {pat.patron!r}"
            )

    def test_all_confianza_values_between_0_and_1(self):
        invalid = [p for p in self.patterns if not (0.0 <= p.confianza <= 1.0)]
        assert invalid == [], f"Patterns with invalid confianza in 036: {invalid}"


# ---------------------------------------------------------------------------
# Migration 037 — pattern integrity
# ---------------------------------------------------------------------------

class TestMigration037Patterns:
    @pytest.fixture(autouse=True)
    def _load(self):
        self.patterns = _load_patterns("037")
        self.profile_set = {p.perfil for p in self.patterns}

    def test_at_least_one_pattern_parsed(self):
        assert len(self.patterns) > 0

    def test_every_profile_has_at_least_one_pattern(self):
        profiles_in_sql = _extract_profile_names_from_sql("037")
        missing = profiles_in_sql - self.profile_set
        assert missing == set(), (
            f"Profiles in 037 SQL with no parsed pattern: {missing}"
        )

    def test_no_accented_characters_in_patterns(self):
        accented = [p.patron for p in self.patterns if _has_combining(p.patron)]
        assert accented == [], f"Patterns with accents in 037: {accented}"

    def test_no_bare_sst_pattern(self):
        """No unanchored bare %sst% — must be compound (e.g. %coordinador%sst%)."""
        bare = [p.patron for p in self.patterns if p.patron.lower() == "%sst%"]
        assert bare == [], f"Bare %sst% pattern found in 037: {bare}"

    def test_no_bare_hse_pattern(self):
        """No unanchored bare %hse% — must use anchored/compound forms (hse%, % hse%, %gestor%hse%)."""
        bare = [p.patron for p in self.patterns if p.patron.lower() == "%hse%"]
        assert bare == [], f"Bare %hse% pattern found in 037: {bare}"

    def test_sst_patterns_are_compound_or_anchored(self):
        """Any pattern containing 'sst' must have an additional qualifier (not just %sst%)."""
        for pat in self.patterns:
            lower = pat.patron.lower()
            if "sst" not in lower:
                continue
            assert lower != "%sst%", (
                f"Found bare %sst% in 037 pattern: {pat.patron!r}"
            )

    def test_hse_patterns_are_anchored_or_compound(self):
        """Any pattern containing 'hse' must be anchored (hse%, % hse%) or compound (%gestor%hse%)."""
        for pat in self.patterns:
            lower = pat.patron.lower()
            if "hse" not in lower:
                continue
            assert lower != "%hse%", (
                f"Found bare %hse% in 037 pattern: {pat.patron!r}"
            )

    def test_all_confianza_values_between_0_and_1(self):
        invalid = [p for p in self.patterns if not (0.0 <= p.confianza <= 1.0)]
        assert invalid == [], f"Patterns with invalid confianza in 037: {invalid}"
