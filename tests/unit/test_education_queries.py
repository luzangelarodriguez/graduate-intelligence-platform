"""
Tests unitarios para FALLBACK_QUERIES["education"] en scripts/run_acquisition.py.

Sin BD, sin scraping. Verifica que:
  - El dominio education no contiene queries de neuropsicología.
  - Contiene queries de licenciatura en educación infantil.
  - Los dominios 109/146/147 no fueron modificados.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_acquisition import FALLBACK_QUERIES, _get_search_terms_for_domain


class TestEducationQueries(unittest.TestCase):

    def test_education_key_exists(self):
        self.assertIn("education", FALLBACK_QUERIES)

    def test_no_neuropsicologia_in_education(self):
        queries = FALLBACK_QUERIES["education"]
        combined = " ".join(q.lower() for q in queries)
        self.assertNotIn("neuropsicolog", combined)

    def test_no_neuropsicologo_in_education(self):
        queries = FALLBACK_QUERIES["education"]
        combined = " ".join(q.lower() for q in queries)
        self.assertNotIn("neuropsicologo", combined)
        self.assertNotIn("neuropsicólogo", combined)

    def test_contains_docente_preescolar(self):
        queries = FALLBACK_QUERIES["education"]
        combined = " ".join(q.lower() for q in queries)
        self.assertIn("preescolar", combined)

    def test_contains_primera_infancia(self):
        queries = FALLBACK_QUERIES["education"]
        combined = " ".join(q.lower() for q in queries)
        self.assertIn("primera infancia", combined)

    def test_contains_auxiliar_pedagogica(self):
        queries = FALLBACK_QUERIES["education"]
        combined = " ".join(q.lower() for q in queries)
        self.assertIn("auxiliar", combined)

    def test_at_least_8_queries(self):
        self.assertGreaterEqual(len(FALLBACK_QUERIES["education"]), 8)

    def test_domain_109_unchanged(self):
        queries_109 = FALLBACK_QUERIES.get("software", [])
        combined = " ".join(q.lower() for q in queries_109)
        self.assertNotIn("preescolar", combined)
        self.assertNotIn("primera infancia", combined)

    def test_domain_146_unchanged(self):
        queries_146 = FALLBACK_QUERIES.get("negocios_internacionales", [])
        combined = " ".join(q.lower() for q in queries_146)
        self.assertNotIn("preescolar", combined)
        self.assertNotIn("primera infancia", combined)

    def test_domain_147_unchanged(self):
        queries_147 = FALLBACK_QUERIES.get("negocios_internacionales", [])
        combined = " ".join(q.lower() for q in queries_147)
        self.assertNotIn("neuropsicolog", combined)

    def test_get_search_terms_education_no_neuropsicologia(self):
        terms = _get_search_terms_for_domain("education", None)
        combined = " ".join(t.lower() for t in terms)
        self.assertNotIn("neuropsicolog", combined)

    def test_get_search_terms_education_has_preescolar(self):
        terms = _get_search_terms_for_domain("education", None)
        combined = " ".join(t.lower() for t in terms)
        self.assertIn("preescolar", combined)


if __name__ == "__main__":
    unittest.main()
