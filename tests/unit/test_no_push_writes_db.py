"""
Test estático que verifica que ningún workflow que use RAILWAY_DATABASE_URL
se dispara con trigger `push`.

Lista blanca: ci.yml (solo acciones de lectura)
"""
import os
import glob
import yaml
import pytest

WORKFLOWS_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", ".github", "workflows"
)

# Workflows en lista blanca que pueden tener trigger push sin riesgo de escritura
# (solo hacen operaciones de lectura o no usan RAILWAY_DATABASE_URL para escritura)
PUSH_WHITELIST = {"ci.yml"}


def _uses_database_url(workflow_content: str) -> bool:
    """Devuelve True si el workflow referencia RAILWAY_DATABASE_URL."""
    return "RAILWAY_DATABASE_URL" in workflow_content


def _has_push_trigger(workflow_data: dict) -> bool:
    """Devuelve True si el workflow tiene trigger push."""
    on = workflow_data.get("on") or workflow_data.get(True)
    if on is None:
        return False
    if isinstance(on, str):
        return on == "push"
    if isinstance(on, list):
        return "push" in on
    if isinstance(on, dict):
        return "push" in on
    return False


def get_workflow_files():
    """Retorna todos los archivos .yml en .github/workflows."""
    pattern = os.path.join(WORKFLOWS_DIR, "*.yml")
    return glob.glob(pattern)


@pytest.mark.parametrize("workflow_path", get_workflow_files())
def test_no_push_trigger_with_database_writes(workflow_path):
    """
    Verifica que si un workflow usa RAILWAY_DATABASE_URL y tiene trigger push,
    esté en la lista blanca explícita.
    """
    filename = os.path.basename(workflow_path)

    with open(workflow_path, "r", encoding="utf-8") as f:
        content = f.read()

    if not _uses_database_url(content):
        # No usa la DB, no hay riesgo de escritura automática
        return

    with open(workflow_path, "r", encoding="utf-8") as f:
        try:
            data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            pytest.fail(f"No se pudo parsear {filename}: {e}")

    if not data:
        return

    has_push = _has_push_trigger(data)

    if has_push and filename not in PUSH_WHITELIST:
        pytest.fail(
            f"RIESGO DE SEGURIDAD: El workflow '{filename}' usa RAILWAY_DATABASE_URL "
            f"y tiene trigger 'push', lo que puede ejecutar escrituras en base de datos "
            f"sin aprobación humana. Para permitirlo explícitamente, agrégalo a "
            f"PUSH_WHITELIST en este test con justificación de que solo hace lecturas."
        )
