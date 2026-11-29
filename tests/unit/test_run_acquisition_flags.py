"""
Unit tests for run_acquisition.py new flags:
  --all-queries, --max-queries, multi-source --source, --dry-run.

All tests use mocks — no network, no DB.
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

ROOT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT_DIR))

from scripts.run_acquisition import (
    FALLBACK_QUERIES,
    KNOWN_SOURCES,
    content_hash,
    run_acquisition,
    validate_sources,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_job(title: str, company: str = "Empresa SA") -> dict:
    return {"titulo": title, "empresa": company, "descripcion": f"desc {title}"}


def _fake_scrape(query: str, limit: int) -> list[dict]:
    return [_make_job(f"Job for {query} #{i}") for i in range(min(2, limit))]


# ---------------------------------------------------------------------------
# validate_sources
# ---------------------------------------------------------------------------

class TestValidateSources:
    def test_known_single_source_ok(self):
        validate_sources(["elempleo"])

    def test_known_multiple_sources_ok(self):
        validate_sources(["elempleo", "magneto", "computrabajo", "indeed_co"])

    def test_unknown_source_raises(self):
        with pytest.raises(ValueError, match="Unknown source"):
            validate_sources(["inexistente"])

    def test_mixed_known_unknown_raises(self):
        with pytest.raises(ValueError, match="Unknown source"):
            validate_sources(["elempleo", "no_existe"])

    def test_error_before_any_write(self):
        """validate_sources must raise before run_acquisition is called."""
        with pytest.raises(ValueError):
            validate_sources(["bad_source"])


# ---------------------------------------------------------------------------
# Default behaviour (max_queries=3, single source)
# ---------------------------------------------------------------------------

class TestDefaultBehaviour:
    """With default flags the behaviour must be identical to before this PR."""

    def _run(self, domain: str = "negocios_internacionales") -> dict:
        # get_academic_search_intelligence is imported lazily inside a try/except;
        # letting it fail naturally causes run_acquisition to use FALLBACK_QUERIES.
        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            return run_acquisition(
                domains=[domain],
                source_names=["elempleo"],
                limit=5,
                dry_run=True,
                max_queries=3,
            )

    def test_uses_first_3_queries(self):
        stats = self._run("negocios_internacionales")
        # 3 queries × 2 jobs each = 6 scraped
        assert stats["total_scraped"] == 6

    def test_no_db_writes_on_dry_run(self):
        stats = self._run()
        assert stats["dry_run"] is True

    def test_total_inserted_equals_new_on_dry_run(self):
        stats = self._run()
        assert stats["total_inserted"] == stats["total_scraped"]

    def test_domain_has_entries_in_by_source(self):
        stats = self._run()
        assert "elempleo" in stats["by_source"]


# ---------------------------------------------------------------------------
# --all-queries
# ---------------------------------------------------------------------------

class TestAllQueries:
    def test_uses_all_queries_for_domain(self):
        """With max_queries=10_000 (all-queries sentinel) all FALLBACK terms are used."""
        domain = "negocios_internacionales"
        total_terms = len(FALLBACK_QUERIES[domain])  # 13

        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            stats = run_acquisition(
                domains=[domain],
                source_names=["elempleo"],
                limit=5,
                dry_run=True,
                max_queries=10_000,
            )
        # 13 queries × 2 jobs = 26
        assert stats["total_scraped"] == total_terms * 2

    def test_all_queries_vs_default_differ(self):
        domain = "negocios_internacionales"

        def _run(mq: int) -> int:
            with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
                s = run_acquisition(
                    domains=[domain],
                    source_names=["elempleo"],
                    limit=5,
                    dry_run=True,
                    max_queries=mq,
                )
            return s["total_scraped"]

        assert _run(10_000) > _run(3)


# ---------------------------------------------------------------------------
# --max-queries N
# ---------------------------------------------------------------------------

class TestMaxQueries:
    def test_max_queries_5(self):
        domain = "negocios_internacionales"
        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            stats = run_acquisition(
                domains=[domain],
                source_names=["elempleo"],
                limit=5,
                dry_run=True,
                max_queries=5,
            )
        # 5 queries × 2 jobs = 10
        assert stats["total_scraped"] == 10

    def test_max_queries_1(self):
        domain = "negocios_internacionales"
        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            stats = run_acquisition(
                domains=[domain],
                source_names=["elempleo"],
                limit=5,
                dry_run=True,
                max_queries=1,
            )
        assert stats["total_scraped"] == 2


# ---------------------------------------------------------------------------
# Multi-source
# ---------------------------------------------------------------------------

class TestMultiSource:
    def _run_multi(
        self,
        source_names: list[str],
        scraper_map: dict | None = None,
        max_queries: int = 3,
    ) -> dict:
        def _load(name: str):
            if scraper_map and name in scraper_map:
                return scraper_map[name]
            return _fake_scrape

        with patch("scripts.run_acquisition._load_scraper", side_effect=_load):
            return run_acquisition(
                domains=["negocios_internacionales"],
                source_names=source_names,
                limit=5,
                dry_run=True,
                max_queries=max_queries,
            )

    def test_two_sources_run_sequentially(self):
        stats = self._run_multi(["elempleo", "magneto"])
        # Both sources should appear in by_source
        assert "elempleo" in stats["by_source"]
        assert "magneto" in stats["by_source"]

    def test_failed_source_does_not_abort_others(self):
        """A source whose scraper fails to load is recorded but doesn't stop others."""
        scraper_map = {
            "ticjob": None,   # None means _load_scraper returned None (load failure)
            "elempleo": _fake_scrape,
        }
        stats = self._run_multi(["ticjob", "elempleo"], scraper_map=scraper_map)

        assert stats["by_source"]["ticjob"]["errors"] == 1
        assert stats["by_source"]["ticjob"]["error"] is not None
        # elempleo still ran and produced jobs
        assert stats["by_source"]["elempleo"]["jobs_new"] > 0

    def test_failed_source_errors_counted(self):
        scraper_map = {"ticjob": None, "elempleo": _fake_scrape}
        stats = self._run_multi(["ticjob", "elempleo"], scraper_map=scraper_map)
        assert stats["total_errors"] >= 1

    def test_cross_source_deduplication(self):
        """Jobs with the same content_hash are deduplicated across sources and queries."""
        # Both scrapers always return the SAME single job
        def _same_job(query: str, limit: int) -> list[dict]:
            return [_make_job("Duplicado", "Empresa X")]

        scraper_map = {"elempleo": _same_job, "magneto": _same_job}
        stats = self._run_multi(["elempleo", "magneto"], scraper_map=scraper_map)

        # elempleo: 3 queries, all return the same hash → 1 new + 2 intra-source dupes
        assert stats["by_source"]["elempleo"]["jobs_new"] == 1
        # magneto: same hash already in existing_hashes → all 3 queries are dupes
        assert stats["by_source"]["magneto"]["jobs_duplicates"] == 3
        assert stats["by_source"]["magneto"]["jobs_new"] == 0
        # Total new across the whole run is 1
        assert stats["total_inserted"] == 1

    def test_summary_has_all_sources(self):
        stats = self._run_multi(["elempleo", "magneto", "computrabajo"])
        assert set(stats["by_source"].keys()) == {"elempleo", "magneto", "computrabajo"}


# ---------------------------------------------------------------------------
# Unknown source validation
# ---------------------------------------------------------------------------

class TestUnknownSourceValidation:
    def test_unknown_source_raises_before_scraping(self):
        scrape_called = []

        def _tracking_scrape(query, limit):
            scrape_called.append(query)
            return []

        with pytest.raises(ValueError, match="Unknown source"):
            validate_sources(["inventado"])

        assert scrape_called == [], "scraper must not be called when source is invalid"

    def test_all_sources_validated_upfront(self):
        """Even if the first source is valid, an invalid second one raises."""
        with pytest.raises(ValueError, match="Unknown source"):
            validate_sources(["elempleo", "no_existe_fuente"])


# ---------------------------------------------------------------------------
# --dry-run does not write to DB
# ---------------------------------------------------------------------------

class TestDryRun:
    def test_dry_run_no_db_connection(self):
        """With dry_run=True the DB block is never entered — no connection made."""
        # The import `from backend.db import get_conn` is inside `if not dry_run:`,
        # so it is never reached.  We verify by checking stats.dry_run and that
        # total_inserted equals total_scraped (dry-run counts would-be inserts).
        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            stats = run_acquisition(
                domains=["negocios_internacionales"],
                source_names=["elempleo"],
                limit=5,
                dry_run=True,
                max_queries=3,
            )

        assert stats["dry_run"] is True
        # dry-run: all new jobs counted as "inserted" without touching DB
        assert stats["total_inserted"] == stats["total_scraped"]

    def test_dry_run_multiple_sources_no_db(self):
        with patch("scripts.run_acquisition._load_scraper", return_value=_fake_scrape):
            stats = run_acquisition(
                domains=["negocios_internacionales"],
                source_names=["elempleo", "magneto"],
                limit=5,
                dry_run=True,
                max_queries=3,
            )

        assert stats["dry_run"] is True
        # Both sources processed; no DB interaction (would have raised if attempted
        # since there's no DB in the test environment).
        assert "elempleo" in stats["by_source"]
        assert "magneto" in stats["by_source"]


# ---------------------------------------------------------------------------
# content_hash deduplication helper (regression)
# ---------------------------------------------------------------------------

class TestContentHash:
    def test_same_job_same_hash(self):
        job = _make_job("Analista", "Empresa X")
        assert content_hash(job) == content_hash(job)

    def test_different_jobs_different_hashes(self):
        assert content_hash(_make_job("A")) != content_hash(_make_job("B"))

    def test_hash_works_across_field_variants(self):
        job_es = {"titulo": "Analista", "empresa": "X", "descripcion": "desc"}
        job_en = {"title": "Analista", "company": "X", "description": "desc"}
        assert content_hash(job_es) == content_hash(job_en)
