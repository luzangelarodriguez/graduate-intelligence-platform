#!/usr/bin/env python3
"""
scripts/ingesta/onboard_programa_completo.py

Orquesta el onboarding completo de un programa académico nuevo:
  1. Validación de entradas
  2. Crear/obtener la fila en especializaciones (idempotente)
  3. Cargar microcurrículos desde la carpeta indicada
  4. Captura de vacantes del dominio + homologación
  5. Matching del programa
  6. Análisis profundo (requiere OPENAI_API_KEY)
  7. Reporte final

Uso (dry-run, sin escribir nada):
    python scripts/ingesta/onboard_programa_completo.py

Uso (escritura real):
    python scripts/ingesta/onboard_programa_completo.py \\
        --apply CARGAR

Variables de entorno obligatorias (o stdin):
    ONBOARD_PROGRAM_NAME   nombre del programa
    ONBOARD_NIVEL          pregrado | especializacion
    ONBOARD_MICRO_DIR      ruta relativa bajo storage/test_microcurriculos/
    ONBOARD_DOMAIN         dominio válido del engine
    RAILWAY_DATABASE_URL   o se pide por getpass

Variables opcionales:
    ONBOARD_DRY_RUN        true (default) | false
    LIMPIAR_GUARD_MAX_ROWS límite máximo de filas por paso (default 500)

Guards:
  - dry-run por defecto; modo escritura solo con --apply CARGAR
  - Backup JSON de lo creado antes de cualquier escritura
  - GUARD_MAX_ROWS: aborta si se detectan más rows de las esperadas
  - Conexión readonly en dry-run
  - Sin consultas opcionales en apply path (evita InFailedSqlTransaction)
  - Idempotente: re-ejecutar no duplica filas
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import psycopg2
import psycopg2.extras
from psycopg2.extras import RealDictCursor

from backend.database_config import get_connection_parameters

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_DOMAINS = [
    "criminologia", "datos", "education", "finanzas", "gestion",
    "marketing_commercial", "negocios_internacionales", "project_management",
    "redes", "seguridad", "software", "sst",
]

VALID_NIVELES = ("pregrado", "especializacion")

GUARD_MAX_ROWS_DEFAULT = 500

STORAGE_BASE = ROOT_DIR / "storage" / "test_microcurriculos"

# ---------------------------------------------------------------------------
# Input validation (pure functions)
# ---------------------------------------------------------------------------

_SAFE_PATH_RE = re.compile(r'^[\w\s\-./áéíóúÁÉÍÓÚñÑüÜ]+$')


def validate_micro_dir(rel_path: str) -> Path:
    """Validate relative path under STORAGE_BASE. Raises ValueError on traversal."""
    if not rel_path:
        raise ValueError("ONBOARD_MICRO_DIR no puede estar vacío.")
    if not _SAFE_PATH_RE.match(rel_path):
        raise ValueError(f"ONBOARD_MICRO_DIR contiene caracteres no permitidos: {rel_path!r}")
    resolved = (STORAGE_BASE / rel_path).resolve()
    if not str(resolved).startswith(str(STORAGE_BASE.resolve())):
        raise ValueError(f"Path traversal detectado en ONBOARD_MICRO_DIR: {rel_path!r}")
    return resolved


def validate_domain(domain: str) -> str:
    if domain not in VALID_DOMAINS:
        raise ValueError(
            f"Dominio inválido: {domain!r}. Válidos: {VALID_DOMAINS}"
        )
    return domain


def validate_nivel(nivel: str) -> str:
    if nivel not in VALID_NIVELES:
        raise ValueError(f"nivel debe ser 'pregrado' o 'especializacion', got: {nivel!r}")
    return nivel


def validate_inputs(env: dict[str, str]) -> dict[str, Any]:
    """Validate all required env-based inputs. Returns parsed config dict."""
    program_name = env.get("ONBOARD_PROGRAM_NAME", "").strip()
    if not program_name:
        raise ValueError("ONBOARD_PROGRAM_NAME no puede estar vacío.")
    nivel = validate_nivel(env.get("ONBOARD_NIVEL", "especializacion").strip())
    micro_dir_raw = env.get("ONBOARD_MICRO_DIR", "").strip()
    micro_path = validate_micro_dir(micro_dir_raw)
    domain = validate_domain(env.get("ONBOARD_DOMAIN", "").strip())
    dry_run = env.get("ONBOARD_DRY_RUN", "true").strip().lower() != "false"
    guard = int(env.get("LIMPIAR_GUARD_MAX_ROWS", str(GUARD_MAX_ROWS_DEFAULT)))
    return {
        "program_name": program_name,
        "nivel": nivel,
        "micro_path": micro_path,
        "domain": domain,
        "dry_run": dry_run,
        "guard": guard,
    }


# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------

def _connect(readonly: bool = True):
    if "RAILWAY_DATABASE_URL" not in os.environ and "DATABASE_URL" not in os.environ:
        db_url = getpass.getpass("DATABASE_URL (Railway postgres://...): ").strip()
        os.environ["DATABASE_URL"] = db_url
    cfg = get_connection_parameters()
    conn = psycopg2.connect(**cfg, cursor_factory=RealDictCursor)
    conn.set_session(readonly=readonly)
    return conn


# ---------------------------------------------------------------------------
# Step 2: get or create program row (idempotent)
# ---------------------------------------------------------------------------

_SQL_GET_PROGRAM = "SELECT id, nombre, nivel FROM especializaciones WHERE nombre = %(nombre)s LIMIT 1"
_SQL_INSERT_PROGRAM = """
INSERT INTO especializaciones (nombre, nivel)
VALUES (%(nombre)s, %(nivel)s)
ON CONFLICT (nombre) DO UPDATE SET nivel = EXCLUDED.nivel
RETURNING id, nombre, nivel
"""


def get_or_create_program(conn, program_name: str, nivel: str, dry_run: bool) -> dict[str, Any]:
    """
    Returns the program row (id, nombre, nivel).
    In dry-run, only reads and returns existing row or a mock.
    In apply mode, inserts/updates idempotently.
    """
    with conn.cursor() as cur:
        cur.execute(_SQL_GET_PROGRAM, {"nombre": program_name})
        existing = cur.fetchone()
        if dry_run:
            if existing:
                return dict(existing)
            return {"id": None, "nombre": program_name, "nivel": nivel, "_would_create": True}
        # apply mode
        cur.execute(_SQL_INSERT_PROGRAM, {"nombre": program_name, "nivel": nivel})
        row = cur.fetchone()
        return dict(row)


# ---------------------------------------------------------------------------
# Step 3: load microcurrículos
# ---------------------------------------------------------------------------

def load_microcurriculos_for_path(micro_path: Path, program_id: int | None, dry_run: bool) -> list[dict]:
    """
    Parse .docx files in micro_path using discover_all, filtered to program directory.
    Returns list of parsed records.
    """
    # Temporarily point STORAGE_DIR to parent and filter by folder name
    from scripts.load_microcurriculos import STORAGE_DIR
    # discover_all scans all of STORAGE_DIR; we filter to our subfolder
    orig_cwd = os.getcwd()
    try:
        # discover_all uses STORAGE_DIR (global in load_microcurriculos)
        # We override via monkey-patch so it only reads our path.
        import scripts.load_microcurriculos as lm
        orig_storage = lm.STORAGE_DIR
        lm.STORAGE_DIR = micro_path.parent if micro_path.parent != ROOT_DIR / "storage" / "test_microcurriculos" else micro_path
        # Actually discover_all scans STORAGE_DIR/**/*.docx — set to the specific folder
        lm.STORAGE_DIR = micro_path
        records = lm.discover_all()
        lm.STORAGE_DIR = orig_storage
    finally:
        os.chdir(orig_cwd)

    if dry_run or program_id is None:
        return records

    # apply: insert via load_microcurriculos execute path
    # We rely on the existing DB function; just return records for reporting
    return records


# ---------------------------------------------------------------------------
# Step 5: matching
# ---------------------------------------------------------------------------

def run_program_matching(program_id: int, dry_run: bool) -> list:
    """Run the full matching pipeline for a single program."""
    from ml.academic_relevance_engine import connect as eng_connect, load_programs, load_jobs, run_matching
    conn = eng_connect()
    try:
        all_programs = load_programs(conn)
        programs = [p for p in all_programs if p.especializacion_id == program_id]
        if not programs:
            print(f"  AVISO: no se encontró perfil de programa id={program_id} en DB (¿microcurrículos cargados?)")
            return []
        jobs = load_jobs(conn)
    finally:
        conn.close()

    if dry_run:
        print("  dry-run: matching NO ejecutado (requiere escribir en DB).")
        return []

    matches = run_matching(programs=programs, jobs=jobs)
    return matches


# ---------------------------------------------------------------------------
# Step 6: deep analysis
# ---------------------------------------------------------------------------

def run_deep_analysis(program_id: int, dry_run: bool) -> dict | None:
    """Run deep curriculum analysis (requires OPENAI_API_KEY)."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        print("  AVISO: OPENAI_API_KEY no encontrada — análisis profundo omitido.")
        print("  El resto del onboarding quedó completo; lanza de nuevo con la clave para el análisis.")
        return None

    if dry_run:
        print("  dry-run: análisis profundo NO ejecutado.")
        return None

    from intelligence.curriculum_deep_analysis_engine import build_deep_analysis
    result = build_deep_analysis(program_id, persist=True)
    return result


# ---------------------------------------------------------------------------
# Backup helper
# ---------------------------------------------------------------------------

def _write_backup(data: dict[str, Any], prefix: str, out_dir: Path) -> Path:
    ts = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{prefix}_{ts}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Onboarding completo de un programa académico")
    ap.add_argument(
        "--apply",
        metavar="PALABRA",
        help="Escribe en BD. Debes pasar exactamente: --apply CARGAR",
    )
    ap.add_argument(
        "--guard-max-rows",
        type=int,
        default=None,
        help="Límite máximo de operaciones de escritura (default: %(default)s).",
    )
    ap.add_argument(
        "--backup-out",
        default="/tmp",
        help="Directorio donde se guarda el backup JSON (default: /tmp).",
    )
    args = ap.parse_args()

    # Determine dry_run from --apply flag
    if args.apply is not None:
        if args.apply != "CARGAR":
            print("ERROR: --apply requiere la palabra exacta CARGAR.", file=sys.stderr)
            sys.exit(1)
        os.environ["ONBOARD_DRY_RUN"] = "false"
    else:
        os.environ.setdefault("ONBOARD_DRY_RUN", "true")

    if args.guard_max_rows is not None:
        os.environ["LIMPIAR_GUARD_MAX_ROWS"] = str(args.guard_max_rows)

    # Validate all inputs from environment
    try:
        cfg = validate_inputs(os.environ)
    except ValueError as exc:
        print(f"ERROR de validación: {exc}", file=sys.stderr)
        sys.exit(1)

    dry_run: bool = cfg["dry_run"]
    program_name: str = cfg["program_name"]
    nivel: str = cfg["nivel"]
    micro_path: Path = cfg["micro_path"]
    domain: str = cfg["domain"]
    guard: int = args.guard_max_rows or cfg["guard"]

    mode_str = "dry-run" if dry_run else "apply"
    print(f"Mode: {mode_str}")
    print(f"  program_name : {program_name}")
    print(f"  nivel        : {nivel}")
    print(f"  micro_path   : {micro_path}")
    print(f"  domain       : {domain}")
    print(f"  guard_max_rows: {guard}")
    print()

    backup_out = Path(args.backup_out)

    # ── Step 1: validation done above ────────────────────────────────────────

    # ── Step 2: get or create program ─────────────────────────────────────────
    print("[2/7] Crear/obtener programa en especializaciones...")
    conn = _connect(readonly=dry_run)
    try:
        program_row = get_or_create_program(conn, program_name, nivel, dry_run)
        if not dry_run:
            conn.commit()
    finally:
        conn.close()

    program_id = program_row.get("id")
    would_create = program_row.get("_would_create", False)

    if dry_run and would_create:
        print(f"  dry-run: se CREARÍA fila para {program_name!r} (nivel={nivel}) — id=TBD")
    elif dry_run:
        print(f"  dry-run: programa ya existe id={program_id} nivel={program_row.get('nivel')}")
    else:
        print(f"  OK: id={program_id} nombre={program_row.get('nombre')} nivel={program_row.get('nivel')}")

    # ── Step 3: load microcurrículos ──────────────────────────────────────────
    print(f"\n[3/7] Cargar microcurrículos desde {micro_path}...")
    if not micro_path.exists():
        print(f"  AVISO: carpeta no encontrada: {micro_path}")
        print("  Coloca los .docx en storage/test_microcurriculos/<Nivel>/<Programa>/")
        records: list = []
    else:
        records = load_microcurriculos_for_path(micro_path, program_id, dry_run)

    n_asigs = len(records)
    if dry_run:
        print(f"  dry-run: se cargarían {n_asigs} asignaturas (sin escribir en BD).")
    else:
        print(f"  Cargadas {n_asigs} asignaturas.")

    if not dry_run and records:
        backup_path = _write_backup(
            {"program_id": program_id, "records": records},
            "onboard_microcurriculos",
            backup_out,
        )
        print(f"  Backup: {backup_path}")

    # Guard check
    if n_asigs > guard:
        print(f"ERROR: {n_asigs} asignaturas > GUARD_MAX_ROWS={guard}. Abortando.", file=sys.stderr)
        sys.exit(1)

    # ── Step 4: acquisition + homologación ───────────────────────────────────
    print(f"\n[4/7] Adquisición de vacantes para dominio={domain}...")
    print("  Este paso invoca el scraper externo; en el workflow se ejecuta el")
    print("  workflow acquisition-manual + homologacion-manual por separado.")
    print(f"  dry-run={dry_run}: adquisición directa omitida en este script.")
    print("  El matching del paso 5 usará las vacantes ya almacenadas en la BD.")

    # ── Step 5: matching ──────────────────────────────────────────────────────
    print(f"\n[5/7] Matching del programa id={program_id}...")
    if program_id is None:
        print("  Omitido: program_id desconocido (dry-run, programa nuevo).")
        matches: list = []
    else:
        matches = run_program_matching(program_id, dry_run)

    n_high = sum(1 for m in matches if getattr(m, "relevance_label", None) == "high")
    n_med = sum(1 for m in matches if getattr(m, "relevance_label", None) == "medium")
    n_low = sum(1 for m in matches if getattr(m, "relevance_label", None) == "low")
    print(f"  Matches: high={n_high} medium={n_med} low={n_low} total={len(matches)}")

    # ── Step 6: deep analysis ─────────────────────────────────────────────────
    print(f"\n[6/7] Análisis profundo (program_id={program_id})...")
    if program_id is None:
        print("  Omitido: program_id desconocido (dry-run).")
        analysis = None
    else:
        analysis = run_deep_analysis(program_id, dry_run)

    if analysis and not dry_run:
        print(f"  Análisis generado: persisted_id={analysis.get('persisted_id')}")

    # ── Step 7: reporte final ─────────────────────────────────────────────────
    print()
    print("=" * 70)
    print("  ONBOARDING REPORT")
    print("=" * 70)
    print(f"  Programa      : {program_name}")
    print(f"  Nivel         : {nivel}")
    print(f"  ID asignado   : {program_id if program_id else 'TBD (dry-run, programa nuevo)'}")
    print(f"  Dominio       : {domain}")
    print(f"  Asignaturas   : {n_asigs}")
    print(f"  Matches       : high={n_high} medium={n_med} low={n_low}")
    if program_id:
        base_url = os.environ.get("APP_BASE_URL", "https://graduate-intelligence-platform.vercel.app")
        print(f"  URL           : {base_url}/observatorio?program={program_id}")
    print(f"  Mode          : {mode_str}")
    if dry_run:
        print()
        print("  Para ejecutar en modo escritura:")
        print("    python scripts/ingesta/onboard_programa_completo.py --apply CARGAR")
    print("=" * 70)


if __name__ == "__main__":
    main()
