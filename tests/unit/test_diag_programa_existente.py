"""
Unit tests for scripts/diag/programa_existente.py.

No real DB required — uses mock cursors.

Run with:
    pytest tests/unit/test_diag_programa_existente.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.diag.programa_existente import (
    fetch_programa,
    fetch_microcurriculos,
    fetch_skills_by_micro,
    fetch_fk_references,
    build_sources_info,
    print_report,
)


# ── Mock infrastructure ───────────────────────────────────────────────────────

class _MockCursor:
    """
    Minimal mock cursor. Each call to execute() pops the next response
    from the queue provided at construction time.
    """

    def __init__(self, responses: list):
        self._responses = list(responses)
        self._current: list | tuple | None = None

    def execute(self, sql, params=None):
        if self._responses:
            self._current = self._responses.pop(0)
        else:
            self._current = []

    def fetchone(self):
        if isinstance(self._current, (list, tuple)) and len(self._current) > 0:
            if isinstance(self._current[0], (list, tuple)):
                return self._current[0]
            return self._current
        return self._current if self._current else None

    def fetchall(self):
        if self._current is None:
            return []
        if isinstance(self._current, list):
            return self._current
        return [self._current]


# ── Shared fixtures ───────────────────────────────────────────────────────────

_PROGRAMA_ROW = (42, "Negocios Internacionales", "Pregrado", "Activo", "Virtual")

_MICRO_ROWS = [
    (101, "Comercio Electrónico", "4", "3", "consolidado.pdf",
     "ai_gpt4o_mini", "ab12cd34ef567890", "2025-01-15"),
    (102, "Marketing Digital", "2", "3", "marketing.docx",
     "ai_gpt4o_mini", "ff00aa11bb223344", "2025-02-20"),
]

_SKILLS_ROWS_101 = [("dominio", 4), ("herramienta", 2), ("tecnica", 1)]
_SKILLS_ROWS_102 = [("dominio", 3), ("transversal", 1)]

_FK_ROWS = [
    ("microcurriculo_skills", "microcurriculo_id", "microcurriculos", "id"),
    ("microcurriculo_program_contexts", "microcurriculo_id", "microcurriculos", "id"),
]


# ── TestFetchPrograma ─────────────────────────────────────────────────────────

class TestFetchPrograma:

    def test_programa_found(self):
        cur = _MockCursor([_PROGRAMA_ROW])
        result = fetch_programa(cur, 42)
        assert result is not None
        assert result["id"] == 42
        assert result["nombre"] == "Negocios Internacionales"

    def test_programa_not_found(self):
        cur = _MockCursor([[]])  # fetchone returns None effectively
        # _MockCursor with empty list → fetchone returns None
        cur2 = _MockCursor([None])
        result = fetch_programa(cur2, 999)
        assert result is None

    def test_programa_not_found_empty_response(self):
        class _EmptyCursor:
            def execute(self, sql, params=None): pass
            def fetchone(self): return None
            def fetchall(self): return []

        result = fetch_programa(_EmptyCursor(), 999)
        assert result is None


# ── TestFetchMicrocurriculos ──────────────────────────────────────────────────

class TestFetchMicrocurriculos:

    def test_returns_list(self):
        cur = _MockCursor([_MICRO_ROWS])
        result = fetch_microcurriculos(cur, 42)
        assert len(result) == 2

    def test_fields_present(self):
        cur = _MockCursor([_MICRO_ROWS])
        result = fetch_microcurriculos(cur, 42)
        m = result[0]
        assert "asignatura" in m
        assert "document_hash" in m
        assert "extraction_method" in m

    def test_hash_field_is_string(self):
        cur = _MockCursor([_MICRO_ROWS])
        result = fetch_microcurriculos(cur, 42)
        for m in result:
            assert isinstance(m["document_hash"], str)


# ── TestFetchSkillsByMicro ────────────────────────────────────────────────────

class TestFetchSkillsByMicro:

    def test_returns_dict(self):
        cur = _MockCursor([_SKILLS_ROWS_101])
        result = fetch_skills_by_micro(cur, 101)
        assert isinstance(result, dict)
        assert result["dominio"] == 4
        assert result["herramienta"] == 2

    def test_empty_skills(self):
        cur = _MockCursor([[]])
        result = fetch_skills_by_micro(cur, 999)
        assert result == {}


# ── TestBuildSourcesInfo ──────────────────────────────────────────────────────

class TestBuildSourcesInfo:

    def _micros(self, sources):
        return [{"asignatura": f"Asig{i}", "source_document": s}
                for i, s in enumerate(sources)]

    def test_distinct_count(self):
        micros = self._micros(["a.pdf", "b.docx", "a.pdf"])
        info = build_sources_info(micros)
        assert len(info) == 2

    def test_consolidated_flagged_when_more_than_5(self):
        micros = self._micros(["big.pdf"] * 6)
        info = build_sources_info(micros)
        assert info[0]["consolidated"] is True

    def test_single_not_flagged(self):
        micros = self._micros(["solo.docx"])
        info = build_sources_info(micros)
        assert info[0]["consolidated"] is False


# ── TestPrintReport ───────────────────────────────────────────────────────────

class TestPrintReport:

    def _make_report(self, **kwargs):
        programa = {
            "id": 42, "nombre": "Negocios Internacionales",
            "nivel": "Pregrado", "estado": "Activo", "modalidad": "Virtual",
        }
        micros = [
            {
                "id": 101, "asignatura": "Comercio Electrónico",
                "semestre": "4", "creditos": "3",
                "source_document": "consolidado.pdf",
                "extraction_method": "ai_gpt4o_mini",
                "document_hash": "ab12cd34ef567890",
                "created_at": "2025-01-15",
            },
            {
                "id": 102, "asignatura": "Marketing Digital",
                "semestre": "2", "creditos": "3",
                "source_document": "marketing.docx",
                "extraction_method": "ai_gpt4o_mini",
                "document_hash": "ff00aa11bb223344",
                "created_at": None,
            },
        ]
        skills_map = {101: {"dominio": 4, "tecnica": 1}, 102: {"dominio": 3}}
        fk_refs = [
            {"table": "microcurriculo_skills", "fk_col": "microcurriculo_id",
             "foreign_table": "microcurriculos", "foreign_col": "id", "count": 5},
        ]
        sources_info = build_sources_info(micros)
        defaults = dict(
            programa=programa, micros=micros, skills_map=skills_map,
            fk_refs=fk_refs, sources_info=sources_info,
            prueba_count=0, prueba_note="",
        )
        defaults.update(kwargs)
        return print_report(**defaults)

    def test_programa_found_prints_nombre(self):
        report = self._make_report()
        assert "Negocios Internacionales" in report

    def test_microcurriculos_count(self):
        report = self._make_report()
        assert "Microcurrículos (2)" in report

    def test_hash_truncated_to_8(self):
        report = self._make_report()
        # Full hash is "ab12cd34ef567890"; only first 8 chars should appear
        assert "ab12cd34" in report
        # The characters beyond the first 8 should NOT appear as a hash label
        assert "ef567890" not in report

    def test_source_documents_counted(self):
        report = self._make_report()
        assert "2 distintos" in report

    def test_fk_references_printed(self):
        report = self._make_report()
        assert "microcurriculo_skills" in report
        assert "5 filas" in report

    def test_created_at_none_shows_dash(self):
        report = self._make_report()
        assert "created=—" in report

    def test_no_credentials_in_output(self):
        fake_url = "postgres://user:supersecret@host/db"
        report = self._make_report()
        assert fake_url not in report
        assert "supersecret" not in report

    def test_prueba_note_shown_when_set(self):
        report = self._make_report(prueba_note="(filtro no disponible)")
        assert "filtro no disponible" in report

    def test_zero_prueba_rows(self):
        report = self._make_report(prueba_count=0)
        assert "0 microcurrículos" in report

    def test_consolidated_flagged_in_report(self):
        # 6 micros from same source → flagged
        micros_consolidated = [
            {
                "id": i, "asignatura": f"Asig{i}",
                "semestre": "1", "creditos": "3",
                "source_document": "big.pdf",
                "extraction_method": "ai_gpt4o_mini",
                "document_hash": f"hash{i:016d}",
                "created_at": None,
            }
            for i in range(6)
        ]
        skills_map = {m["id"]: {} for m in micros_consolidated}
        sources_info = build_sources_info(micros_consolidated)
        report = print_report(
            programa={"id": 1, "nombre": "P", "nivel": "N",
                      "estado": "E", "modalidad": "M"},
            micros=micros_consolidated,
            skills_map=skills_map,
            fk_refs=[],
            sources_info=sources_info,
            prueba_count=0,
        )
        assert "posible consolidado" in report
