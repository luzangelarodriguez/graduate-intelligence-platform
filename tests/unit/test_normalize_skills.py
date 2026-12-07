"""
Unit tests for scrapers/normalization/normalize_skills.py — alias behavior
after removing "privacy"/"privacidad" from proteccion de datos.
"""
from __future__ import annotations


class TestProteccionDatosAlias:
    """After alias removal, only 'habeas data' (and the canonical itself) match."""

    def test_politica_de_privacidad_no_produce_skill(self) -> None:
        from scrapers.normalization.normalize_skills import extract_skills

        text = "condiciones legales incluidas en el aviso legal y la politica de privacidad"
        skills = [m.skill_normalized for m in extract_skills(text)]
        assert "proteccion de datos" not in skills

    def test_privacidad_sola_no_produce_skill(self) -> None:
        from scrapers.normalization.normalize_skills import extract_skills

        text = "revisar la politica de privacidad de datos"
        skills = [m.skill_normalized for m in extract_skills(text)]
        assert "proteccion de datos" not in skills

    def test_habeas_data_produces_skill(self) -> None:
        from scrapers.normalization.normalize_skills import extract_skills

        skills = [m.skill_normalized for m in extract_skills("cumplimiento habeas data en la empresa")]
        assert "proteccion de datos" in skills

    def test_proteccion_de_datos_literal_produces_skill(self) -> None:
        from scrapers.normalization.normalize_skills import extract_skills

        skills = [m.skill_normalized for m in extract_skills("manejo de proteccion de datos personales")]
        assert "proteccion de datos" in skills
