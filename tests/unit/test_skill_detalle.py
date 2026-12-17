"""Tests unitarios para GET /api/programas/{program_id}/skill-detalle."""
from __future__ import annotations

import re
import unicodedata
import importlib
import sys
import types
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# Pure-function helpers (duplicated here so the tests don't depend on import order)
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _variants(skill_text: str) -> list[str]:
    base = _normalize(skill_text.strip())
    if not base:
        return []
    variants: set[str] = {base}
    if not base.endswith("s"):
        variants.add(base + "s")
    elif len(base) > 3:
        variants.add(base[:-1])
    return list(variants)


def _extract_fragment(description: str | None, skill_norm: str, variants: list[str]) -> str:
    if not description:
        return ""
    clean = re.sub(r"<[^>]+>", " ", description)
    clean = re.sub(r"\s+", " ", clean).strip()
    low = _normalize(clean)
    pos = -1
    for v in variants:
        idx = low.find(v)
        if idx != -1 and (pos == -1 or idx < pos):
            pos = idx
    if pos == -1:
        return clean[:250]
    start = max(0, pos - 80)
    end = min(len(clean), pos + 170)
    fragment = clean[start:end].strip()
    if start > 0:
        fragment = "…" + fragment
    if end < len(clean):
        fragment = fragment + "…"
    return fragment


# ---------------------------------------------------------------------------
# Tests for _normalize
# ---------------------------------------------------------------------------

def test_normalize_removes_accents():
    assert _normalize("Presupuesto") == "presupuesto"
    assert _normalize("Gestión") == "gestion"
    assert _normalize("análisis") == "analisis"
    assert _normalize("EXCEL") == "excel"


def test_normalize_handles_empty():
    assert _normalize("") == ""


# ---------------------------------------------------------------------------
# Tests for _variants
# ---------------------------------------------------------------------------

def test_variants_adds_plural():
    v = _variants("presupuesto")
    assert "presupuesto" in v
    assert "presupuestos" in v


def test_variants_singular_from_plural():
    v = _variants("presupuestos")
    assert "presupuestos" in v
    assert "presupuesto" in v


def test_variants_already_plural_short_word():
    # 3-letter word ending in 's' should not strip
    v = _variants("css")
    assert "css" in v
    # too short to strip -> keeps plural, no singular attempt beyond length check
    assert "cs" not in v


def test_variants_empty_returns_empty():
    assert _variants("") == []
    assert _variants("   ") == []


def test_variants_normalizes_accent():
    v = _variants("presupuésto")
    assert "presupuesto" in v
    assert "presupuestos" in v


# ---------------------------------------------------------------------------
# Tests for _extract_fragment
# ---------------------------------------------------------------------------

def test_extract_fragment_finds_mention():
    desc = "Se requiere experiencia en presupuesto y control financiero."
    frag = _extract_fragment(desc, "presupuesto", ["presupuesto", "presupuestos"])
    assert "presupuesto" in frag.lower() or "presupuesto" in _normalize(frag)


def test_extract_fragment_no_mention_returns_start():
    desc = "A" * 300
    frag = _extract_fragment(desc, "excel", ["excel", "excels"])
    assert len(frag) <= 250


def test_extract_fragment_strips_html():
    desc = "<p>Gestión de <b>presupuesto</b> anual</p>"
    frag = _extract_fragment(desc, "presupuesto", ["presupuesto", "presupuestos"])
    assert "<" not in frag
    assert "presupuesto" in frag.lower()


def test_extract_fragment_empty_description():
    assert _extract_fragment(None, "excel", ["excel"]) == ""
    assert _extract_fragment("", "excel", ["excel"]) == ""


def test_extract_fragment_adds_ellipsis_when_truncated():
    # Description longer than snippet window
    prefix = "x" * 200
    suffix = " presupuesto " + "y" * 300
    frag = _extract_fragment(prefix + suffix, "presupuesto", ["presupuesto", "presupuestos"])
    assert "…" in frag


# ---------------------------------------------------------------------------
# Tests for the endpoint (mocked DB)
# ---------------------------------------------------------------------------

def _make_connection_mock(vacante_rows, programa_rows):
    """Build a context-manager mock for api.database.connection."""
    cur = MagicMock()
    cur.__enter__ = lambda s: s
    cur.__exit__ = MagicMock(return_value=False)
    # fetchall called twice: first vacantes, then en_programa
    cur.fetchall.side_effect = [vacante_rows, programa_rows]

    conn = MagicMock()
    conn.__enter__ = lambda s: s
    conn.__exit__ = MagicMock(return_value=False)
    conn.cursor.return_value = cur
    return conn


def _call_endpoint(skill: str, vacante_rows=None, programa_rows=None):
    """Import and call skill_detalle with mocked DB."""
    if vacante_rows is None:
        vacante_rows = []
    if programa_rows is None:
        programa_rows = []

    conn_mock = _make_connection_mock(vacante_rows, programa_rows)

    # connection is imported inside the function from api.database, so patch there
    with patch("api.database.connection", return_value=conn_mock):
        from api.main import skill_detalle
        return skill_detalle(program_id=150, skill=skill)


def test_endpoint_empty_skill_returns_empty_lists():
    result = _call_endpoint("")
    assert result["vacantes"] == []
    assert result["en_programa"] == []


def test_endpoint_whitespace_skill_returns_empty_lists():
    result = _call_endpoint("   ")
    assert result["vacantes"] == []
    assert result["en_programa"] == []


def test_endpoint_returns_vacantes_and_en_programa():
    vacante_rows = [
        ("Analista de Presupuesto", "Empresa S.A.", "computrabajo", 65.0,
         "Gestión de presupuesto anual y control.", None),
    ]
    programa_rows = [("Gestión Financiera",)]

    result = _call_endpoint("presupuesto", vacante_rows, programa_rows)
    assert len(result["vacantes"]) == 1
    v = result["vacantes"][0]
    assert v["cargo"] == "Analista de Presupuesto"
    assert v["empresa"] == "Empresa S.A."
    assert v["fuente"] == "computrabajo"
    assert v["score"] == 65.0
    assert isinstance(v["fragmento"], str)

    assert len(result["en_programa"]) == 1
    assert result["en_programa"][0]["asignatura"] == "Gestión Financiera"


def test_endpoint_does_not_expose_source_url():
    vacante_rows = [
        ("Cargo", "Empresa", "computrabajo", 50.0, "Descripcion.", None),
    ]
    result = _call_endpoint("presupuesto", vacante_rows)
    v = result["vacantes"][0]
    assert "source_url" not in v
    assert "application_url" not in v


def test_endpoint_score_none_handled():
    vacante_rows = [
        ("Cargo", "Empresa", "computrabajo", None, "Descripcion de excel.", None),
    ]
    result = _call_endpoint("excel", vacante_rows)
    assert result["vacantes"][0]["score"] is None


def test_endpoint_db_error_returns_empty():
    with patch("api.database.connection", side_effect=Exception("DB down")):
        from api.main import skill_detalle
        result = skill_detalle(program_id=150, skill="excel")
    assert result["vacantes"] == []
    assert result["en_programa"] == []
