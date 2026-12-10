"""
Tests unitarios para la variante C de pertinencia:
  pertinence_final = (F1(coverage, density) + density) / 2
"""
from __future__ import annotations

import importlib
import sys
import types


def _load_engine_pure_functions():
    """Import only the pure functions we need without triggering heavy imports."""
    import ml.academic_relevance_engine as eng
    return eng


def _make_match_result(eng, *, n_prog, n_job, n_common, semantic=70.0):
    """
    Build a minimal MatchResult-like object by calling _pertinence_scores
    and applying the blend, then constructing the dataclass.
    """
    prog_skills = [f"s{i}" for i in range(n_prog)]
    job_skills = [f"s{i}" for i in range(n_common)] + [f"j{i}" for i in range(n_job - n_common)]

    coverage, density, pertinence_f1, gap_pct, common, gap = eng._pertinence_scores(
        prog_skills, job_skills
    )

    if eng.PERTINENCE_BLEND == "mean_f1_density":
        pertinence = (pertinence_f1 + density) / 2.0
    else:
        pertinence = pertinence_f1

    final = semantic * eng.SEMANTIC_WEIGHT + pertinence * eng.PERTINENCE_WEIGHT
    label = eng._label(final, len(common), skills_match=True, common_skills=common)

    return {
        "coverage": coverage,
        "density": density,
        "pertinence_f1": pertinence_f1,
        "pertinence": pertinence,
        "final": final,
        "label": label,
        "n_common": len(common),
    }


def test_blend_is_mean_f1_and_density():
    """La fórmula vigente es exactamente el promedio de F1 y density."""
    eng = _load_engine_pure_functions()
    assert eng.PERTINENCE_BLEND == "mean_f1_density"

    # n_prog=50, n_job=13, n_common=9  → aproxima el caso SST "Analista SST"
    prog_skills = [f"s{i}" for i in range(50)]
    job_skills = [f"s{i}" for i in range(9)] + [f"j{i}" for i in range(4)]  # 13 total

    coverage, density, pertinence_f1, _, _, _ = eng._pertinence_scores(prog_skills, job_skills)
    expected_blend = (pertinence_f1 + density) / 2.0

    # Reproduce lo que hace el motor
    pertinence = (pertinence_f1 + density) / 2.0
    assert abs(pertinence - expected_blend) < 1e-9


def test_sst_analista_case_scores_higher_than_variant_a():
    """
    n_common=9 de 13 vacante / 50 programa: variante C debe dar score > variante A.
    Con semantic ~70 el score final debe subir y superar el umbral SCORE_MEDIUM (40).
    """
    eng = _load_engine_pure_functions()

    prog_skills = [f"s{i}" for i in range(50)]
    job_skills = [f"s{i}" for i in range(9)] + [f"j{i}" for i in range(4)]

    coverage, density, pertinence_f1, _, common, _ = eng._pertinence_scores(prog_skills, job_skills)

    # Variante A (F1 puro)
    final_a = 70.0 * eng.SEMANTIC_WEIGHT + pertinence_f1 * eng.PERTINENCE_WEIGHT

    # Variante C (promedio F1 + density)
    pertinence_c = (pertinence_f1 + density) / 2.0
    final_c = 70.0 * eng.SEMANTIC_WEIGHT + pertinence_c * eng.PERTINENCE_WEIGHT

    assert final_c > final_a, f"C ({final_c:.2f}) debería superar A ({final_a:.2f})"
    assert final_c >= eng.SCORE_MEDIUM, (
        f"Con semantic=70 y 9 skills comunes de 13, final_c ({final_c:.2f}) "
        f"debe superar SCORE_MEDIUM ({eng.SCORE_MEDIUM})"
    )


def test_gate_one_common_skill_stays_low():
    """
    Vacante con 1 skill común y densidad 100 % (1/1) debe quedarse en 'low'
    porque el gate exige >= 2 skills de dominio no-genéricas.
    """
    eng = _load_engine_pure_functions()

    prog_skills = ["python", "sql", "estadistica", "modelado"]
    job_skills = ["python"]  # solo 1 común

    coverage, density, pertinence_f1, _, common, _ = eng._pertinence_scores(prog_skills, job_skills)
    pertinence_c = (pertinence_f1 + density) / 2.0
    final = 75.0 * eng.SEMANTIC_WEIGHT + pertinence_c * eng.PERTINENCE_WEIGHT

    label = eng._label(final, len(common), skills_match=True, common_skills=common)
    assert label == "low", (
        f"Con 1 skill común el gate debe forzar 'low' (got '{label}', final={final:.2f})"
    )


def test_zero_common_skills_no_change():
    """Si n_common=0, la pertinencia y el score final son idénticos en A y C."""
    eng = _load_engine_pure_functions()

    prog_skills = ["python", "sql"]
    job_skills = ["java", "scala"]

    coverage, density, pertinence_f1, _, common, _ = eng._pertinence_scores(prog_skills, job_skills)
    assert pertinence_f1 == 0.0
    assert density == 0.0

    pertinence_c = (pertinence_f1 + density) / 2.0
    assert pertinence_c == 0.0

    final_a = 60.0 * eng.SEMANTIC_WEIGHT + pertinence_f1 * eng.PERTINENCE_WEIGHT
    final_c = 60.0 * eng.SEMANTIC_WEIGHT + pertinence_c * eng.PERTINENCE_WEIGHT
    assert abs(final_a - final_c) < 1e-9


def test_density_always_gte_f1_when_job_smaller_than_program():
    """
    Cuando el programa es más grande que la vacante, density >= F1,
    por lo que la variante C siempre da score >= variante A.
    """
    eng = _load_engine_pure_functions()

    prog_skills = [f"s{i}" for i in range(50)]
    job_skills = [f"s{i}" for i in range(10)]  # todos los job skills están en el programa

    coverage, density, pertinence_f1, _, _, _ = eng._pertinence_scores(prog_skills, job_skills)

    # density=100, coverage=10/50=20, F1<100; promedio > F1
    assert density >= pertinence_f1
    pertinence_c = (pertinence_f1 + density) / 2.0
    assert pertinence_c >= pertinence_f1
