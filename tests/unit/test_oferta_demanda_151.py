"""
Tests estáticos para las dos entradas 151 de PROGRAM_WHERE en api/main.py:
- oferta_demanda (con nivel_academico = 'Pregrado')
- función de competidores (primera PROGRAM_WHERE, sin filtro de nivel)
"""
import re
from pathlib import Path

import pytest

MAIN_PATH = Path(__file__).resolve().parents[2] / "api" / "main.py"
SRC = MAIN_PATH.read_text(encoding="utf-8")

# Encuentra todas las definiciones de PROGRAM_WHERE (no los .get())
_PW_DEF_POSITIONS = [m.start() for m in re.finditer(r"PROGRAM_WHERE\s*(?::\s*dict\[int,\s*str\]\s*)?\s*=\s*\{", SRC)]
assert len(_PW_DEF_POSITIONS) == 2, (
    f"Se esperaban 2 definiciones de PROGRAM_WHERE, encontradas {len(_PW_DEF_POSITIONS)}"
)


def _extract_pw_at(pos: int) -> dict:
    """Extrae el dict PROGRAM_WHERE cuya apertura { está en pos."""
    brace_pos = SRC.index("{", pos)
    depth = 0
    end = brace_pos
    for i, ch in enumerate(SRC[brace_pos:], brace_pos):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    raw = SRC[brace_pos : end + 1]
    result = {}
    for m in re.finditer(r"(\d+):\s*\"\"\"(.*?)\"\"\"", raw, re.DOTALL):
        result[int(m.group(1))] = m.group(2)
    return result


_PW_COMP = _extract_pw_at(_PW_DEF_POSITIONS[0])   # competidores (primera)
_PW_OFERTA = _extract_pw_at(_PW_DEF_POSITIONS[1])  # oferta_demanda (segunda)


class TestOfertaDemanda151:
    def test_151_present(self):
        assert 151 in _PW_OFERTA, "El programa 151 no está en PROGRAM_WHERE de oferta_demanda"

    def test_uses_exact_phrase(self):
        w = _PW_OFERTA[151]
        assert "administraci_n de empresas" in w or "administracion de empresas" in w

    def test_no_loose_percent_pattern(self):
        w = _PW_OFERTA[151]
        assert not re.search(r"ILIKE\s+'%administraci_n%'\s*\)", w)

    def test_nivel_academico_pregrado(self):
        w = _PW_OFERTA[151]
        assert "nivel_academico" in w and "Pregrado" in w, (
            "El filtro de oferta_demanda 151 debe incluir nivel_academico = 'Pregrado'"
        )

    def test_excludes_sst(self):
        w = _PW_OFERTA[151]
        assert "sst" in w.lower() or "seguridad%salud" in w.lower()

    def test_turismo_pattern_corrected(self):
        w = _PW_OFERTA[151]
        assert "%tur_smo%" in w, "Debe usar '%tur_smo%' (no '%tur_sm%')"

    def test_no_posgrado_exclusion(self):
        # Eliminadas: las exclusiones de posgrado se reemplazan con nivel_academico = 'Pregrado'
        w = _PW_OFERTA[151]
        assert "especializaci_n" not in w and "maestr_a" not in w and "doctorado" not in w

    def test_excludes_negocios_internacionales(self):
        w = _PW_OFERTA[151]
        assert "negocios internacionales" in w.lower()

    def test_existing_programs_untouched(self):
        for pid in (148, 149, 150):
            assert pid in _PW_OFERTA, f"Programa {pid} desapareció de PROGRAM_WHERE oferta_demanda"

    def test_150_not_contaminated(self):
        w = _PW_OFERTA[150]
        assert "seguridad" in w.lower() and "salud" in w.lower()
        assert "administraci_n de empresas" not in w.lower()


class TestCompetidores151:
    def test_151_present(self):
        assert 151 in _PW_COMP, "El programa 151 no está en PROGRAM_WHERE de competidores"

    def test_uses_exact_phrase(self):
        w = _PW_COMP[151]
        assert "administraci_n de empresas" in w or "administracion de empresas" in w

    def test_no_loose_percent_pattern(self):
        w = _PW_COMP[151]
        assert not re.search(r"ILIKE\s+'%administraci_n%'\s*\)", w)

    def test_no_nivel_academico_filter(self):
        # El endpoint de competidores aplica el nivel via FILTERS, no en PROGRAM_WHERE
        w = _PW_COMP[151]
        assert "nivel_academico" not in w, (
            "PROGRAM_WHERE de competidores no debe contener nivel_academico (lo aplica FILTERS)"
        )

    def test_excludes_sst(self):
        w = _PW_COMP[151]
        assert "sst" in w.lower() or "seguridad%salud" in w.lower()

    def test_turismo_pattern_corrected(self):
        w = _PW_COMP[151]
        assert "%tur_smo%" in w, "Debe usar '%tur_smo%' (no '%tur_sm%')"

    def test_existing_programs_untouched(self):
        for pid in (148, 149, 150):
            assert pid in _PW_COMP, f"Programa {pid} desapareció de PROGRAM_WHERE competidores"
