"""
Tests unitarios para scripts/diag/simular_calibracion_score.py

Los tests validan las formulas de las variantes B-E, los umbrales de etiqueta,
el gate de dominio y el patron de conexion, sin necesidad de base de datos real.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch, call

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import pytest

# Importar helpers del script de diagnostico
from scripts.diag.simular_calibracion_score import (
    SCORE_HIGH,
    SCORE_MEDIUM,
    PERTINENCE_WEIGHT,
    SEMANTIC_WEIGHT,
    _DOMAIN_SKILL_GATE,
    _compute_variants,
    _label,
    _connect,
)


# ---------------------------------------------------------------------------
# test_variant_b_equals_density
# ---------------------------------------------------------------------------

def test_variant_b_equals_density():
    """Variante B debe igualar density_score almacenado."""
    row = {
        "pertinence_score": 50.0,
        "density_score": 70.0,
        "coverage_score": 20.0,
        "score_match": 45.0,
        "semantic_score": 55.0,
        "skills_en_comun": ["seguridad", "salud", "riesgo"],
        "skills_empleo": ["seguridad", "salud", "riesgo", "normativa"],
    }
    variants = _compute_variants(row, window=50)
    score_b, label_b = variants["B"]
    expected_pert_b = 70.0  # density_score
    expected_score_b = round(SEMANTIC_WEIGHT * 55.0 + PERTINENCE_WEIGHT * expected_pert_b, 2)
    assert variants["_pert_b"] == pytest.approx(expected_pert_b, abs=1e-6), (
        f"pert_b esperado {expected_pert_b}, obtenido {variants['_pert_b']}"
    )
    assert score_b == pytest.approx(expected_score_b, abs=0.01), (
        f"score_b esperado {expected_score_b}, obtenido {score_b}"
    )


# ---------------------------------------------------------------------------
# test_variant_d_coverage_cap
# ---------------------------------------------------------------------------

def test_variant_d_coverage_cap():
    """
    Variante D: coverage_capped = n_comunes / min(ventana_programa, 20).
    Con n_comunes=5, ventana=50, el cap es min(50,20)=20, coverage_capped = 5/20 = 0.25 (25%).
    """
    # 5 skills en comun; vacante con 8 skills (n_job)
    common = ["a", "b", "c", "d", "e"]
    job_skills = ["a", "b", "c", "d", "e", "f", "g", "h"]
    density = len(common) / len(job_skills) * 100  # 5/8 * 100 = 62.5

    row = {
        "pertinence_score": 30.0,
        "density_score": density,
        "coverage_score": 10.0,
        "score_match": 38.0,
        "semantic_score": 50.0,
        "skills_en_comun": common,
        "skills_empleo": job_skills,
    }
    variants = _compute_variants(row, window=50)

    cap_d = min(50, 20)  # 20
    expected_coverage_capped = 5 / cap_d * 100  # 25.0
    denom = expected_coverage_capped + density
    expected_pert_d = 2 * expected_coverage_capped * density / denom if denom > 0 else 0.0

    assert variants["_pert_d"] == pytest.approx(expected_pert_d, abs=0.01), (
        f"pert_d esperado {expected_pert_d:.4f}, obtenido {variants['_pert_d']}"
    )


# ---------------------------------------------------------------------------
# test_label_thresholds
# ---------------------------------------------------------------------------

def test_label_thresholds():
    """
    Umbrales: score >= 48 → high, >= 40 → medium, < 40 → low.
    Gate: n_domain >= 2 requerido para medium/high.
    """
    # score 48, 3 comunes, 3 de dominio → HIGH
    assert _label(48.0, 3, 3) == "high", "48.0 con gate ok debe ser high"

    # score 48 exacto pero con solo 1 comun → no cumple n_common>=2 para high
    assert _label(48.0, 1, 1) != "high"

    # score 40 exacto, 2 comunes, 2 de dominio → MEDIUM
    assert _label(40.0, 2, 2) == "medium", "40.0 con gate ok debe ser medium"

    # score 39.9 → LOW (por debajo del umbral medium)
    assert _label(39.9, 5, 5) == "low", "39.9 debe ser low"

    # score 60 pero gate falla (n_domain < 2) → LOW
    assert _label(60.0, 5, 1) == "low", "score alto pero gate fallido debe ser low"


# ---------------------------------------------------------------------------
# test_domain_gate_forces_low
# ---------------------------------------------------------------------------

def test_domain_gate_forces_low():
    """
    Si n_skills_no_genericas < _DOMAIN_SKILL_GATE, la etiqueta debe ser LOW
    incluso si el score es alto (ej. 60).
    """
    # Solo skills genericos en comun; score alto
    row = {
        "pertinence_score": 80.0,
        "density_score": 80.0,
        "coverage_score": 80.0,
        "score_match": 60.0,
        "semantic_score": 60.0,
        "skills_en_comun": ["comunicacion", "liderazgo"],  # ambas genericas
        "skills_empleo": ["comunicacion", "liderazgo", "gestion"],
    }
    variants = _compute_variants(row, window=50)

    # Todas las variantes deben ser LOW por el gate de dominio
    for var in ["A", "B", "C", "D", "E"]:
        score_v, label_v = variants[var]
        assert label_v == "low", (
            f"Variante {var}: score={score_v} con skills solo genericos "
            f"debe ser LOW, obtenido '{label_v}'"
        )


# ---------------------------------------------------------------------------
# test_connect_uses_get_connection_parameters_without_kwargs
# ---------------------------------------------------------------------------

def test_connect_uses_get_connection_parameters_without_kwargs():
    """
    _connect debe llamar get_connection_parameters() sin argumentos y
    llamar conn.set_session(readonly=True).
    No debe llamar psycopg2.connect con un DSN en crudo.
    """
    mock_cfg = {
        "host": "localhost",
        "port": 5432,
        "database": "testdb",
        "user": "user",
        "password": "pass",
        "sslmode": "require",
        "connect_timeout": 10,
    }
    mock_conn = MagicMock()

    with patch(
        "scripts.diag.simular_calibracion_score.os.environ.get",
        side_effect=lambda key, default=None: "postgresql://fake" if key == "RAILWAY_DATABASE_URL" else default,
    ), patch(
        "scripts.diag.simular_calibracion_score.psycopg2.connect",
        return_value=mock_conn,
    ) as mock_pg_connect, patch(
        "backend.database_config.get_connection_parameters",
        return_value=mock_cfg,
    ) as mock_get_cfg:
        conn = _connect()

    # get_connection_parameters llamado sin argumentos
    mock_get_cfg.assert_called_once_with()

    # psycopg2.connect no debe recibir un DSN posicional (string crudo)
    pos_args = mock_pg_connect.call_args[0] if mock_pg_connect.call_args else ()
    assert len(pos_args) == 0, (
        "psycopg2.connect no debe recibir un DSN en crudo como argumento posicional"
    )

    # set_session(readonly=True) debe haberse llamado
    mock_conn.set_session.assert_called_once_with(readonly=True)
