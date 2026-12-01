"""Unit tests for clean_job_text — portal boilerplate removal before skill extraction.

Positive cases: boilerplate is removed so false skills are no longer extracted.
Negative cases: legitimate skill mentions in real job requirements survive.
"""
import pytest
from ml.academic_relevance_engine import (
    clean_job_text,
    extract_skills_by_lookup,
)


# ---------------------------------------------------------------------------
# clean_job_text — unit tests (text transformation)
# ---------------------------------------------------------------------------


class TestSectionCut:
    def test_ofertas_similares_cut(self):
        text = "Docente de matemáticas con experiencia.\nOfertas similares\nNeuropsicólogo Clínico\nFonoaudiólogo"
        result = clean_job_text(text)
        assert "neuropsicolog" not in result.lower()
        assert "fonoaudiolog" not in result.lower()
        assert "docente" in result.lower()

    def test_empleos_similares_cut(self):
        text = "Instructor de primaria.\nEmpleos similares\nNeuropsicólogo infantil"
        result = clean_job_text(text)
        assert "neuropsicolog" not in result.lower()
        assert "instructor" in result.lower()

    def test_no_cut_when_no_header(self):
        text = "Docente con habilidades en matemáticas y comunicación."
        result = clean_job_text(text)
        assert "docente" in result.lower()
        assert "matemáticas" in result.lower()


class TestPortalLines:
    def test_comparte_oferta_con_familia_removed(self):
        text = "Empresa líder busca profesional.\nComparte esta oferta con tu familia y amigos.\nRequisitos: Excel."
        result = clean_job_text(text)
        assert "familia" not in result.lower()
        assert "excel" in result.lower()

    def test_alerta_de_empleo_removed(self):
        text = "Vacante: Analista de datos.\nAlertas de empleo para esta búsqueda.\nSalario: $3.000.000"
        result = clean_job_text(text)
        assert "alertas de empleo" not in result.lower()
        assert "analista" in result.lower()

    def test_media_salarial_removed(self):
        text = "Perfil: Ingeniero.\nMedia salarial del sector: $5.000.000\nExperiencia requerida: 2 años."
        result = clean_job_text(text)
        assert "media salarial" not in result.lower()
        assert "ingeniero" in result.lower()

    def test_postulate_button_removed(self):
        """'Postúlate' as a UI button line must be removed."""
        text = "Únete a nuestro equipo.\nPostúlate ahora.\nOfrecemos beneficios."
        result = clean_job_text(text)
        assert "postúlate" not in result.lower()
        assert "beneficios" in result.lower()

    def test_postularme_in_consent_not_a_portal_line(self):
        """'Al postularme autorizo...' is a consent sentence, not a portal UI line.
        The portal line filter must NOT drop the whole surrounding line.
        The consent sentence filter removes the clause, leaving surrounding content.
        """
        text = (
            "Empresa requiere Oficial de protección de datos.\n"
            "Al postularme autorizo el tratamiento de mis datos personales.\n"
            "Ofrecemos salario competitivo."
        )
        result = clean_job_text(text)
        assert "oficial" in result.lower()
        assert "salario competitivo" in result.lower()


class TestConsentSentences:
    def test_autorizo_tratamiento_datos_removed(self):
        text = (
            "Empresa requiere Oficial de protección de datos y privacidad. "
            "Al postularme autorizo el tratamiento de mis datos personales conforme a la ley."
        )
        result = clean_job_text(text)
        assert "al postularme autorizo" not in result.lower()
        # The job title part should survive
        assert "oficial" in result.lower()

    def test_habeas_data_removed(self):
        text = "Conocimiento en seguridad de la información. Habeas data: aplican términos de privacidad."
        result = clean_job_text(text)
        assert "habeas data" not in result.lower()
        assert "seguridad" in result.lower()

    def test_ley_1581_removed(self):
        text = "Perfil: Abogado. Al aplicar a esta oferta autorizo uso de datos según ley 1581 de 2012."
        result = clean_job_text(text)
        assert "1581" not in result
        assert "abogado" in result.lower()

    def test_tratamiento_datos_personales_removed(self):
        text = "Se requiere experiencia en compliance. Autorizo el tratamiento de mis datos personales."
        result = clean_job_text(text)
        assert "tratamiento de mis datos personales" not in result.lower()
        assert "compliance" in result.lower()


class TestLegalAbbreviations:
    def test_sas_dotted_removed(self):
        text = "Empresa: Soluciones Educativas S.A.S. Cargo: Docente."
        result = clean_job_text(text)
        assert "S.A.S." not in result
        assert "docente" in result.lower()

    def test_sa_dotted_removed(self):
        text = "Compañía Inversiones del Norte S.A. busca gerente."
        result = clean_job_text(text)
        assert "S.A." not in result
        assert "gerente" in result.lower()

    def test_ltda_removed(self):
        text = "Consultoría Técnica Ltda. requiere ingeniero."
        result = clean_job_text(text)
        assert "Ltda." not in result
        assert "ingeniero" in result.lower()

    def test_plain_sas_survives(self):
        """'SAS' as a software tool (no dots) must NOT be removed."""
        text = "Analista con experiencia en SAS Enterprise y SAS Base."
        result = clean_job_text(text)
        assert "SAS" in result

    def test_sas_software_in_context_survives(self):
        text = "Requerido: manejo de SAS, R y Python para análisis estadístico."
        result = clean_job_text(text)
        assert "SAS" in result


class TestEdgeCases:
    def test_empty_string(self):
        assert clean_job_text("") == ""

    def test_none_equivalent(self):
        # Function must accept empty-ish input without crash
        assert clean_job_text("   ") == ""

    def test_whitespace_normalised(self):
        text = "Docente    de   matemáticas."
        result = clean_job_text(text)
        assert "  " not in result


# ---------------------------------------------------------------------------
# Integration: false positives no longer extracted after cleaning
# ---------------------------------------------------------------------------


class TestNoFalseSkillsAfterCleaning:
    def test_familia_not_extracted_from_sharing_line(self):
        """'familia y comunidad' must not be extracted from portal sharing text."""
        desc = (
            "Docente de educación infantil con experiencia pedagógica.\n"
            "Comparte esta oferta con tu familia y amigos.\n"
            "Requisitos: título profesional en educación."
        )
        skills_before = extract_skills_by_lookup(f"Docente educación infantil {desc}")
        cleaned = clean_job_text(desc)
        skills_after = extract_skills_by_lookup(f"Docente educación infantil {cleaned}")
        # "familia y comunidad" should not appear after cleaning
        after_names = [s.lower() for s in skills_after]
        assert not any("familia" in s for s in after_names), (
            f"'familia y comunidad' still extracted after cleaning: {skills_after}"
        )

    def test_neuropsicolog_not_extracted_from_sidebar(self):
        """Skills from 'Ofertas similares' sidebar must not be extracted."""
        desc = (
            "Educador de primera infancia, enfoque Montessori.\n"
            "Ofertas similares\n"
            "Neuropsicólogo Clínico\n"
            "Fonoaudiólogo infantil\n"
        )
        cleaned = clean_job_text(desc)
        skills = extract_skills_by_lookup(f"Educador primera infancia {cleaned}")
        skill_names = [s.lower() for s in skills]
        assert not any("neuropsicolog" in s for s in skill_names), (
            f"'neuropsicolog' still extracted after cleaning: {skills}"
        )

    def test_sas_not_extracted_from_company_name(self):
        """'SAS' from 'S.A.S.' company suffix must not trigger the SAS skill."""
        desc = (
            "Empresa: Soluciones Pedagógicas S.A.S.\n"
            "Cargo: Docente de matemáticas.\n"
            "Requisitos: licenciatura en matemáticas."
        )
        cleaned = clean_job_text(desc)
        skills = extract_skills_by_lookup(f"Docente matemáticas {cleaned}")
        skill_names = [s.lower() for s in skills]
        assert not any(s == "sas" for s in skill_names), (
            f"'sas' still extracted from company name after cleaning: {skills}"
        )


# ---------------------------------------------------------------------------
# Negative cases: legitimate skill mentions must survive
# ---------------------------------------------------------------------------


class TestLegitimateSkillsSurvive:
    def test_proteccion_datos_in_job_title_survives(self):
        """Job description for 'Oficial de protección de datos y privacidad' must not be gutted.

        clean_job_text must leave the content intact; the ML lookup engine uses a
        different catalog than the backend engine so we only verify text survival here.
        """
        desc = (
            "Oficial de protección de datos y privacidad. "
            "Responsable del cumplimiento del RGPD y la gestión de incidentes de seguridad."
        )
        cleaned = clean_job_text(desc)
        # Neither "protección/proteccion" nor "privacidad" should be removed
        assert "oficial" in cleaned.lower(), "Job title 'oficial' was wrongly removed"
        assert "protec" in cleaned.lower() or "privac" in cleaned.lower(), (
            "Legitimate 'protección de datos y privacidad' content was wrongly removed by clean_job_text"
        )

    def test_sas_software_skill_survives(self):
        """'SAS' as a tool in a data analyst job must still be extracted after cleaning."""
        desc = "Analista estadístico con dominio de SAS Enterprise, R y Python."
        cleaned = clean_job_text(desc)
        skills = extract_skills_by_lookup(f"Analista estadístico {cleaned}")
        skill_names = [s.lower() for s in skills]
        assert any("sas" in s for s in skill_names), (
            f"SAS software skill not found after cleaning: {skills}"
        )
