"""
Tests estáticos para PROGRAM_WHERE del programa 151 (Administración de Empresas) en oferta_demanda.
"""
import ast
import re
import sys
from pathlib import Path
import pytest

MAIN_PATH = Path(__file__).resolve().parents[2] / "api" / "main.py"
SRC = MAIN_PATH.read_text(encoding="utf-8")


def _extract_program_where_oferta_demanda() -> dict:
    """
    Extrae el PROGRAM_WHERE de oferta_demanda (segunda ocurrencia, la que contiene _EMPTY).
    Devuelve {id: where_string}.
    """
    # Busca la sección de PROGRAM_WHERE dentro de oferta_demanda
    # La función empieza en 'def oferta_demanda'
    start = SRC.index("def oferta_demanda")
    section = SRC[start:]
    # Extrae el dict literal PROGRAM_WHERE
    dict_start = section.index("PROGRAM_WHERE: dict[int, str] = {")
    dict_body_start = section.index("{", dict_start)
    # Avanza hasta el cierre del dict (balanceo de llaves)
    depth = 0
    end = dict_body_start
    for i, ch in enumerate(section[dict_body_start:], dict_body_start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    raw = section[dict_body_start : end + 1]
    # Evalúa como dict Python (claves int, valores str)
    result = {}
    # Extrae entradas con regex: número: """..."""
    for m in re.finditer(r"(\d+):\s*\"\"\"(.*?)\"\"\"", raw, re.DOTALL):
        result[int(m.group(1))] = m.group(2)
    return result


_PW = _extract_program_where_oferta_demanda()


class TestProgramWhere151:
    def test_151_present(self):
        assert 151 in _PW, "El programa 151 no está en PROGRAM_WHERE de oferta_demanda"

    def test_filter_uses_exact_phrase_not_loose_percent(self):
        w = _PW[151]
        # El filtro debe usar 'administraci_n de empresas' (con espacio antes de 'de')
        # y NO el patrón suelto '%administraci_n%' sin más restricción
        assert "administraci_n de empresas" in w or "administracion de empresas" in w, (
            "El filtro 151 debe usar la frase exacta 'administraci_n de empresas' o sin acento"
        )
        # No debe haber un patrón suelto %administraci_n% como única condición
        assert not re.search(r"ILIKE\s+'%administraci_n%'\s*\)", w), (
            "El filtro no debe contener '%administraci_n%' suelto (sin más palabras)"
        )

    def test_excludes_sst(self):
        w = _PW[151]
        assert "sst" in w.lower() or "seguridad%salud" in w.lower(), (
            "El filtro 151 debe excluir SST/seguridad salud para no confundirse con programa 150"
        )

    def test_excludes_posgrado(self):
        w = _PW[151]
        assert "especializaci_n" in w.lower() or "maestr_a" in w.lower(), (
            "El filtro 151 debe excluir especializaciones y maestrías"
        )

    def test_excludes_negocios_internacionales(self):
        w = _PW[151]
        assert "negocios internacionales" in w.lower(), (
            "El filtro 151 debe excluir 'negocios internacionales'"
        )

    def test_existing_programs_untouched(self):
        """Los programas 150, 149, 148 siguen en el diccionario sin cambios."""
        for pid in (148, 149, 150):
            assert pid in _PW, f"El programa {pid} desapareció de PROGRAM_WHERE"

    def test_150_not_contaminated(self):
        """La entrada 150 sigue siendo solo SST."""
        w = _PW[150]
        assert "seguridad" in w.lower() and "salud" in w.lower()
        assert "administraci_n de empresas" not in w.lower()
