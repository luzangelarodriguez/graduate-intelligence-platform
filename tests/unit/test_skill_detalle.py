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


# ---------------------------------------------------------------------------
# Test estático: columnas m.<x> del SQL deben existir en el CTE o en el JOIN
# ---------------------------------------------------------------------------

def test_skill_detalle_sql_columns_come_from_join_not_cte():
    """Verifica que m.role_alignment ya no aparece en el SQL de skill_detalle
    y que mm.role_alignment sí.

    El CTE market_sample expone: match_id, especializacion_id, empleo_id,
    skills_empleo, relevance_label, rnk.  Cualquier otra columna de ml_program_job_matches
    debe accederse a través del alias mm (JOIN ml_program_job_matches mm ON mm.id = m.match_id).
    """
    import re
    import pathlib
    import textwrap

    main_path = pathlib.Path(__file__).parent.parent.parent / "api" / "main.py"
    source = main_path.read_text()

    # Extraer solo el bloque de la función skill_detalle
    # (desde su decorador @app.get hasta el siguiente @app. de nivel raíz)
    marker = '@app.get("/api/programas/{program_id}/skill-detalle"'
    start = source.find(marker)
    assert start != -1, "No se encontró la función skill_detalle en main.py"
    rest = source[start + len(marker):]
    next_route = rest.find("\n@app.")
    func_source = source[start: start + len(marker) + (next_route if next_route != -1 else len(rest))]

    # Columnas que el CTE market_sample expone directamente
    cte_columns = {
        "match_id", "especializacion_id", "empleo_id",
        "skills_empleo", "relevance_label", "rnk",
    }

    # Columnas usadas como m.<col> dentro del SQL de skill_detalle
    # (el alias m = market_sample)
    m_cols_found = set(re.findall(r'\bm\.(\w+)', func_source))
    not_in_cte = m_cols_found - cte_columns

    assert not_in_cte == set(), (
        f"Columnas referenciadas como m.<col> que no están en el CTE market_sample: "
        f"{not_in_cte}. Deben accederse via mm (ml_program_job_matches) o j (jobs)."
    )

    # El fix debe usar mm.role_alignment para el score
    assert "mm.role_alignment" in func_source, (
        "mm.role_alignment no encontrado en skill_detalle — el fix no está aplicado."
    )
    # La versión rota (m.role_alignment con alias del CTE) no debe aparecer en SQL.
    # Usamos \bm\. para no confundir con mm.role_alignment.
    bad_sql_lines = [
        line for line in func_source.splitlines()
        if not line.strip().startswith("#")
        and re.search(r'(?<![a-z])m\.role_alignment', line)
    ]
    assert bad_sql_lines == [], (
        f"m.role_alignment (alias del CTE) aparece en SQL: {bad_sql_lines}"
    )


# ---------------------------------------------------------------------------
# Test de integración (se salta si no hay DATABASE_URL)
# ---------------------------------------------------------------------------

def test_skill_detalle_live_db():
    """Llama al endpoint real si DATABASE_URL está disponible en el entorno."""
    import os
    import pytest

    if not os.environ.get("DATABASE_URL") and not os.environ.get("RAILWAY_DATABASE_URL"):
        pytest.skip("DATABASE_URL no disponible — test de integración omitido")

    from api.main import skill_detalle
    result = skill_detalle(program_id=150, skill="excel")
    # Con BD real: debe devolver las claves correctas y sin error
    assert "vacantes" in result
    assert "en_programa" in result
    assert isinstance(result["vacantes"], list)
    assert isinstance(result["en_programa"], list)
    # score debe ser float o None si hay vacantes
    for v in result["vacantes"]:
        assert "cargo" in v
        assert "fragmento" in v
        assert "source_url" not in v
