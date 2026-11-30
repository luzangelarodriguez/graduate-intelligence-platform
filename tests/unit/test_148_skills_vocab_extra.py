"""
Tests unitarios para los 55 skills canónicos del programa 148 (keep_skills_148).
Verifica que extract_skills_by_lookup detecta cada canónico a partir de una frase
realista de vacante, y que no hay colisiones con dominios 109/146/147.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.academic_relevance_engine import extract_skills_by_lookup


def _has(skill: str, text: str) -> bool:
    """True si skill está en la lista devuelta por extract_skills_by_lookup(text)."""
    return skill in extract_skills_by_lookup(text)


class TestKeepSkills148(unittest.TestCase):
    # 1
    def test_desarrollo_psicomotor(self):
        self.assertTrue(_has("desarrollo psicomotor",
            "Se busca especialista en desarrollo psicomotor infantil"))
    # 2
    def test_educacion_psicomotriz(self):
        self.assertTrue(_has("educacion psicomotriz",
            "Docente con experiencia en educacion psicomotriz para preescolar"))
    # 3
    def test_coordinacion_motriz(self):
        self.assertTrue(_has("coordinacion motriz",
            "Evaluación de coordinacion motriz en niños de 3 años"))
    # 4
    def test_desarrollo_del_nino(self):
        self.assertTrue(_has("desarrollo del nino",
            "Conocimientos en desarrollo del nino de 0 a 6 años"))
    # 5
    def test_desarrollo_del_lenguaje(self):
        self.assertTrue(_has("desarrollo del lenguaje",
            "Apoyo en desarrollo del lenguaje oral y escrito en preescolar"))
    # 6
    def test_adquisicion_del_lenguaje(self):
        self.assertTrue(_has("adquisicion del lenguaje",
            "Estudio de adquisicion del lenguaje en etapa preescolar"))
    # 7
    def test_desarrollo_socioemocional(self):
        self.assertTrue(_has("desarrollo socioemocional",
            "Apoyo al desarrollo socioemocional de los estudiantes"))
    # 8
    def test_desarrollo_cognitivo(self):
        self.assertTrue(_has("desarrollo cognitivo",
            "Estimulacion del desarrollo cognitivo en primera infancia"))
    # 9
    def test_desarrollo_integral_de_los_ninos(self):
        self.assertTrue(_has("desarrollo integral de los ninos",
            "Programa para el desarrollo integral de los ninos en CDI"))
    # 10
    def test_atencion_temprana(self):
        self.assertTrue(_has("atencion temprana",
            "Programa de atencion temprana para ninos con rezago del desarrollo"))
    # 11
    def test_atencion_integral_a_la_primera_infancia(self):
        self.assertTrue(_has("atencion integral a la primera infancia",
            "Brinda atencion integral a la primera infancia en centros comunitarios"))
    # 12
    def test_politica_publica_de_infancia(self):
        self.assertTrue(_has("politica publica de infancia",
            "Conoce la politica publica de infancia del ICBF"))
    # 13
    def test_politica_educativa(self):
        self.assertTrue(_has("politica educativa",
            "Aplica la politica educativa del Ministerio de Educacion Nacional"))
    # 14
    def test_educacion_inclusiva(self):
        self.assertTrue(_has("educacion inclusiva",
            "Especialista en educacion inclusiva y diversidad en el aula"))
    # 15
    def test_inclusion_educativa(self):
        self.assertTrue(_has("inclusion educativa",
            "Implementa estrategias de inclusion educativa"))
    # 16
    def test_educacion_para_la_diversidad(self):
        self.assertTrue(_has("educacion para la diversidad",
            "Experiencia en educacion para la diversidad en contextos rurales"))
    # 17
    def test_dificultades_de_aprendizaje(self):
        self.assertTrue(_has("dificultades de aprendizaje",
            "Atiende dificultades de aprendizaje en el aula de primaria"))
    # 18
    def test_trastorno_del_espectro_autista(self):
        self.assertTrue(_has("trastorno del espectro autista",
            "Apoyo a niños con trastorno del espectro autista en inclusion"))
    # 19
    def test_evaluacion_formativa(self):
        self.assertTrue(_has("evaluacion formativa",
            "Aplica evaluacion formativa continua en el proceso de ensenanza"))
    # 20
    def test_planeacion_didactica(self):
        self.assertTrue(_has("planeacion didactica",
            "Elabora planeacion didactica semanal por competencias"))
    # 20b via alias
    def test_planeacion_didactica_via_alias_lesson_planning(self):
        self.assertTrue(_has("planeacion didactica",
            "Experience in lesson planning for early childhood classrooms"))
    # 21
    def test_planeacion_de_actividades_pedagogicas(self):
        self.assertTrue(_has("planeacion de actividades pedagogicas",
            "Diseña planeacion de actividades pedagogicas mensuales"))
    # 22
    def test_estrategias_didacticas(self):
        self.assertTrue(_has("estrategias didacticas",
            "Implementa estrategias didacticas innovadoras en el aula"))
    # 23
    def test_material_didactico(self):
        self.assertTrue(_has("material didactico",
            "Elabora material didactico para el nivel preescolar"))
    # 24
    def test_recursos_didacticos(self):
        self.assertTrue(_has("recursos didacticos",
            "Gestiona recursos didacticos del aula de transicion"))
    # 25
    def test_informes_pedagogicos(self):
        self.assertTrue(_has("informes pedagogicos",
            "Redacta informes pedagogicos de desarrollo infantil por periodo"))
    # 26
    def test_diseno_curricular(self):
        self.assertTrue(_has("diseno curricular",
            "Participa en el diseno curricular del programa de preescolar"))
    # 27
    def test_convivencia_escolar(self):
        self.assertTrue(_has("convivencia escolar",
            "Promueve la convivencia escolar en el jardin infantil"))
    # 28
    def test_resolucion_de_conflictos(self):
        self.assertTrue(_has("resolucion de conflictos",
            "Habilidad para la resolucion de conflictos entre pares"))
    # 29
    def test_mediacion_escolar(self):
        self.assertTrue(_has("mediacion escolar",
            "Implementa programas de mediacion escolar en primaria"))
    # 30
    def test_relaciones_familia_escuela(self):
        self.assertTrue(_has("relaciones familia escuela",
            "Fortalece las relaciones familia-escuela mediante talleres"))
    # 30b via alias
    def test_relaciones_familia_escuela_via_alias(self):
        self.assertTrue(_has("relaciones familia escuela",
            "Capacidad de trabajo con familias y comunidad educativa"))
    # 31
    def test_escuela_de_padres(self):
        self.assertTrue(_has("escuela de padres",
            "Coordina la escuela de padres y madres de familia"))
    # 32
    def test_orientacion_familiar(self):
        self.assertTrue(_has("orientacion familiar",
            "Brinda orientacion familiar a los cuidadores del menor"))
    # 33
    def test_educacion_emocional(self):
        self.assertTrue(_has("educacion emocional",
            "Implementa programa de educacion emocional en transicion"))
    # 34
    def test_resiliencia(self):
        self.assertTrue(_has("resiliencia",
            "Fomenta la resiliencia en los estudiantes de primera infancia"))
    # 35
    def test_educacion_en_valores(self):
        self.assertTrue(_has("educacion en valores",
            "Promueve la educacion en valores ciudadanos y convivencia"))
    # 36
    def test_autonomia_personal(self):
        self.assertTrue(_has("autonomia personal",
            "Desarrolla la autonomia personal del menor en el salon"))
    # 37
    def test_habitos_y_rutinas(self):
        self.assertTrue(_has("habitos y rutinas",
            "Establece habitos y rutinas en el salon de clases de preescolar"))
    # 38
    def test_lectoescritura(self):
        self.assertTrue(_has("lectoescritura",
            "Ensenanza de lectoescritura inicial en grado transicion"))
    # 39
    def test_comprension_lectora(self):
        self.assertTrue(_has("comprension lectora",
            "Desarrollo de comprension lectora en ninos de 5 a 7 anos"))
    # 40
    def test_pensamiento_logico_matematico(self):
        self.assertTrue(_has("pensamiento logico matematico",
            "Estimula el pensamiento logico matematico en preescolar"))
    # 41
    def test_educacion_ambiental(self):
        self.assertTrue(_has("educacion ambiental",
            "Integra educacion ambiental al curriculo de primera infancia"))
    # 42
    def test_juego_en_educacion(self):
        self.assertTrue(_has("juego en educacion",
            "Uso del juego en educacion inicial como estrategia pedagogica"))
    # 43
    def test_juego_motor(self):
        self.assertTrue(_has("juego motor",
            "Diseña actividades de juego motor al aire libre para preescolar"))
    # 44
    def test_gamificacion(self):
        self.assertTrue(_has("gamificacion",
            "Aplica gamificacion en el aula de preescolar"))
    # 44b via alias
    def test_gamificacion_via_alias_gamification(self):
        self.assertTrue(_has("gamificacion",
            "Experience with gamification strategies in early childhood"))
    # 45
    def test_estrategias_ludico_pedagogicas(self):
        self.assertTrue(_has("estrategias ludico pedagogicas",
            "Diseña estrategias ludico pedagogicas para ninos de 3 a 5 anos"))
    # 46
    def test_aprendizaje_cooperativo(self):
        self.assertTrue(_has("aprendizaje cooperativo",
            "Fomenta el aprendizaje cooperativo entre los estudiantes"))
    # 47
    def test_innovacion_educativa(self):
        self.assertTrue(_has("innovacion educativa",
            "Lidera proyectos de innovacion educativa en el jardin"))
    # 48
    def test_investigacion_educativa(self):
        self.assertTrue(_has("investigacion educativa",
            "Participa en proyectos de investigacion educativa"))
    # 49
    def test_neuroeducacion(self):
        self.assertTrue(_has("neuroeducacion",
            "Aplica principios de neuroeducacion en la planificacion"))
    # 49b via alias
    def test_neuroeducacion_via_alias(self):
        self.assertTrue(_has("neuroeducacion",
            "Knowledge of neuroeducation and brain-based approaches"))
    # 50
    def test_competencias_digitales(self):
        self.assertTrue(_has("competencias digitales",
            "Desarrolla competencias digitales en los estudiantes de preescolar"))
    # 51
    def test_tic_en_educacion_infantil(self):
        self.assertTrue(_has("tic en educacion infantil",
            "Integra tic en educacion infantil de forma ludica"))
    # 52
    def test_nutricion(self):
        self.assertTrue(_has("nutricion",
            "Conocimientos de nutricion infantil y alimentacion complementaria"))
    # 53
    def test_higiene(self):
        self.assertTrue(_has("higiene",
            "Fomenta habitos de higiene personal en el aula de transicion"))
    # 54
    def test_habitos_saludables(self):
        self.assertTrue(_has("habitos saludables",
            "Promueve habitos saludables en la infancia temprana"))
    # 55
    def test_promocion_de_la_salud(self):
        self.assertTrue(_has("promocion de la salud",
            "Implementa estrategias de promocion de la salud en centros CDI"))


class TestAntiCollision(unittest.TestCase):
    """Los nuevos términos no deben eliminar skills de los dominios 109/146/147."""

    def test_domain_109_machine_learning_still_detected(self):
        skills = extract_skills_by_lookup(
            "Se requiere experiencia en machine learning, python y deep learning"
        )
        self.assertIn("machine learning", skills)
        self.assertIn("python", skills)

    def test_domain_146_marketing_still_detected(self):
        skills = extract_skills_by_lookup(
            "Perfil con experiencia en marketing digital, seo y redes sociales"
        )
        self.assertIn("marketing digital", skills)
        self.assertIn("seo", skills)

    def test_domain_147_criminologia_still_detected(self):
        skills = extract_skills_by_lookup(
            "Conocimientos en psicologia criminal, criminalistica y derecho penal"
        )
        self.assertIn("psicologia criminal", skills)
        self.assertIn("criminalistica", skills)


if __name__ == "__main__":
    unittest.main()
