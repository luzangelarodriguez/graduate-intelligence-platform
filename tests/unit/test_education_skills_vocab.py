"""
Tests unitarios para el vocabulario de Educación Infantil en academic_relevance_engine.

Estrategia: Python-only, sin BD.
Verifica que extract_skills_by_lookup detecta términos de educación inicial y
sus aliases en textos de vacantes realistas.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.academic_relevance_engine import extract_skills_by_lookup

# ---------------------------------------------------------------------------
# Textos de vacantes realistas
# ---------------------------------------------------------------------------

VACANTE_DOCENTE = """
Docente de preescolar con experiencia en estimulación temprana y desarrollo infantil.
Se requiere conocimiento de pedagogía Montessori, Reggio Emilia y metodologías lúdicas.
Habilidad para planeación curricular, evaluación formativa e inclusión educativa.
Manejo de TIC educativas y recursos didácticos. Trabajo con familia y comunidad.
Apoyo a niños con necesidades educativas especiales (NEE).
"""

VACANTE_AUXILIAR = """
Auxiliar pedagógica para jardín infantil. Conocimiento en desarrollo psicomotor,
estimulación adecuada, lectoescritura y juego simbólico. Experiencia con primera infancia.
Convivencia escolar, habilidades socioemocionales, resiliencia en el aula.
CDI o hogares comunitarios del ICBF. Docente de transición y grado preescolar.
"""

VACANTE_COORDINADORA = """
Coordinadora de preescolar con experiencia en educación inicial y atención a primera infancia.
Gestión de proyectos pedagógicos, malla curricular y planes de estudio.
Conocimiento de políticas públicas de infancia, derechos de la niñez, ICBF.
TIC en educación, herramientas digitales educativas. Tutora de primera infancia.
"""

VACANTE_DATA = """
Analista de datos con experiencia en Python, SQL, Power BI y machine learning.
Modelado estadístico, regresión logística, clustering, data warehouse.
Scikit-learn, TensorFlow, pandas. Comunicación efectiva y liderazgo.
"""

# Helper: set for membership checks
def _skills(text: str) -> set[str]:
    return set(extract_skills_by_lookup(text))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestEducationSkillsVocab(unittest.TestCase):

    def test_psicomotricidad_detected(self):
        skills = _skills("experiencia en psicomotricidad infantil")
        self.assertIn("psicomotricidad", skills)

    def test_psicomotriz_alias(self):
        skills = _skills("desarrollo psicomotriz del niño")
        self.assertIn("psicomotricidad", skills)

    def test_estimulacion_temprana(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("estimulacion temprana", skills)

    def test_estimulacion_alias(self):
        # bare "estimulacion" → canonical "estimulacion temprana"
        skills = _skills("técnicas de estimulacion para niños")
        self.assertIn("estimulacion temprana", skills)

    def test_desarrollo_infantil(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("desarrollo infantil", skills)

    def test_primera_infancia(self):
        skills = _skills(VACANTE_AUXILIAR)
        self.assertIn("primera infancia", skills)

    def test_early_childhood_alias(self):
        skills = _skills("early childhood specialist")
        self.assertIn("primera infancia", skills)

    def test_montessori(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("montessori", skills)

    def test_reggio_emilia(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("reggio emilia", skills)

    def test_lectoescritura(self):
        skills = _skills(VACANTE_AUXILIAR)
        self.assertIn("lectoescritura", skills)

    def test_inclusion_educativa(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("inclusion educativa", skills)

    def test_nee_alias_word_boundary(self):
        # "NEE" → "necesidades educativas especiales"
        skills = _skills("manejo de estudiantes con NEE en el aula")
        self.assertIn("necesidades educativas especiales", skills)

    def test_nee_no_false_positive_inner(self):
        # "INNER JOIN" must not trigger "nee" alias
        skills = _skills("SELECT * FROM a INNER JOIN b ON a.id = b.id")
        self.assertNotIn("necesidades educativas especiales", skills)

    def test_tic_educativas(self):
        skills = _skills(VACANTE_DOCENTE)
        self.assertIn("tic educativas", skills)

    def test_convivencia_alias(self):
        # "convivencia" → "convivencia escolar"
        skills = _skills(VACANTE_AUXILIAR)
        self.assertIn("convivencia escolar", skills)

    def test_abp_direct_lookup_word_boundary(self):
        # "ABP" is a direct SKILLS_LOOKUP entry → returned as "abp" (word-boundary protected)
        skills = _skills("metodología ABP para educación preescolar")
        self.assertIn("abp", skills)

    def test_pbl_alias_to_aprendizaje_basado(self):
        # "PBL" (project based learning) → "aprendizaje basado en proyectos" via SKILL_ALIASES
        skills = _skills("implementa PBL en el aula de preescolar")
        self.assertIn("aprendizaje basado en proyectos", skills)

    def test_full_vacante_auxiliar_min_8_edu_skills(self):
        edu_terms = {
            "psicomotricidad", "desarrollo psicomotor", "estimulacion temprana",
            "estimulacion adecuada", "primera infancia", "lectoescritura",
            "convivencia escolar", "habilidades socioemocionales", "resiliencia",
            "cdi", "hogares comunitarios", "icbf", "educacion preescolar",
            "docente de transicion", "jardin infantil",
        }
        skills = _skills(VACANTE_AUXILIAR)
        found_edu = edu_terms & skills
        self.assertGreaterEqual(
            len(found_edu), 8,
            msg=f"Only {len(found_edu)} education skills found: {found_edu}",
        )

    def test_no_false_positive_data_analytics(self):
        edu_terms = {
            "psicomotricidad", "desarrollo psicomotor", "estimulacion temprana",
            "primera infancia", "educacion inicial", "montessori", "reggio emilia",
            "lectoescritura", "juego simbolico", "jardin infantil",
            "docente de preescolar", "auxiliar pedagogica", "ludica",
        }
        skills = _skills(VACANTE_DATA)
        false_positives = edu_terms & skills
        self.assertEqual(
            len(false_positives), 0,
            msg=f"False positives in data analytics text: {false_positives}",
        )

    def test_vacante_coordinadora_min_6_edu_skills(self):
        edu_terms = {
            "educacion inicial", "primera infancia", "malla curricular",
            "plan de estudios", "politica publica de infancia", "derechos de la ninez",
            "icbf", "tecnologia educativa", "tic educativas",
            "herramientas digitales educativas", "tutora de primera infancia",
            "coordinadora de preescolar", "proyecto pedagogico",
        }
        skills = _skills(VACANTE_COORDINADORA)
        found_edu = edu_terms & skills
        self.assertGreaterEqual(
            len(found_edu), 6,
            msg=f"Only {len(found_edu)} education skills found: {found_edu}",
        )

    def test_motricidad_fina_alias(self):
        skills = _skills("trabaja motricidad fina con materiales didácticos")
        self.assertIn("psicomotricidad", skills)

    def test_preescolar_alias(self):
        skills = _skills("docente de preescolar en institución educativa")
        self.assertIn("educacion preescolar", skills)


if __name__ == "__main__":
    unittest.main()
