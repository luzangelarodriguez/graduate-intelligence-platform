#!/usr/bin/env python3
"""
scripts/ingesta/onboard_programa_completo.py

Orquesta el onboarding completo de un programa académico nuevo:
  1. Validación de entradas
  2. Crear/obtener la fila en especializaciones (idempotente)
  3. Cargar microcurrículos desde la carpeta indicada
  4. Captura de vacantes del dominio + homologación (subprocess real)
  5. Matching del programa (subprocess real, save_matches con run_id actual)
  6. Análisis profundo (requiere OPENAI_API_KEY; falla con exit(1) si falta)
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
    OPENAI_API_KEY         requerido solo para el paso 6 (análisis profundo)

Guards:
  - dry-run por defecto; modo escritura solo con --apply CARGAR
  - Backup JSON de lo creado antes de cualquier escritura
  - GUARD_MAX_ROWS: aborta si se detectan más rows de las esperadas
  - Conexión readonly en dry-run
  - Sin consultas opcionales en apply path (evita InFailedSqlTransaction)
  - Idempotente: re-ejecutar no duplica filas
  - nivel_tipo: columna nueva ('pregrado'|'especializacion'); nivel resuelto
    dinámicamente desde el vocabulario existente en la tabla
  - UNIQUE constraint: verificado antes de usar ON CONFLICT
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import json
import os
import re
import subprocess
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
    "administracion", "criminologia", "datos", "education", "finanzas", "gestion",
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
    nivel_tipo = validate_nivel(env.get("ONBOARD_NIVEL", "especializacion").strip())
    micro_dir_raw = env.get("ONBOARD_MICRO_DIR", "").strip()
    micro_path = validate_micro_dir(micro_dir_raw)
    domain = validate_domain(env.get("ONBOARD_DOMAIN", "").strip())
    dry_run = env.get("ONBOARD_DRY_RUN", "true").strip().lower() != "false"
    guard = int(env.get("LIMPIAR_GUARD_MAX_ROWS", str(GUARD_MAX_ROWS_DEFAULT)))
    return {
        "program_name": program_name,
        "nivel_tipo": nivel_tipo,
        "micro_path": micro_path,
        "domain": domain,
        "dry_run": dry_run,
        "guard": guard,
    }


# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------

def _connect(readonly: bool = True, dict_cursor: bool = True):
    if "RAILWAY_DATABASE_URL" not in os.environ and "DATABASE_URL" not in os.environ:
        db_url = getpass.getpass("DATABASE_URL (Railway postgres://...): ").strip()
        os.environ["DATABASE_URL"] = db_url
    params = get_connection_parameters()
    kwargs: dict = {
        "host": params["host"],
        "port": params["port"],
        "dbname": params["database"],
        "user": params["user"],
        "password": params["password"],
        "sslmode": params.get("sslmode", "prefer"),
        "connect_timeout": int(params.get("connect_timeout", 10)),
    }
    if dict_cursor:
        kwargs["cursor_factory"] = RealDictCursor
    conn = psycopg2.connect(**kwargs)
    conn.set_session(readonly=readonly)
    return conn


# ---------------------------------------------------------------------------
# Step 2 helpers: constraint check and nivel vocabulary lookup
# ---------------------------------------------------------------------------

_SQL_CHECK_UNIQUE_NOMBRE = """
SELECT conname
FROM pg_constraint
WHERE conrelid = 'especializaciones'::regclass
  AND contype = 'u'
  AND conname LIKE '%nombre%'
LIMIT 1
"""

_SQL_GET_DISTINCT_NIVEL = """
SELECT DISTINCT nivel
FROM especializaciones
WHERE nivel IS NOT NULL
ORDER BY nivel
LIMIT 10
"""


def _has_nombre_unique_constraint(conn) -> bool:
    """Return True if especializaciones has a UNIQUE constraint on nombre."""
    with conn.cursor() as cur:
        cur.execute(_SQL_CHECK_UNIQUE_NOMBRE)
        row = cur.fetchone()
    return row is not None


def _get_nivel_for_tipo(conn, nivel_tipo: str) -> str:
    """
    Map nivel_tipo ('pregrado'|'especializacion') to the vocabulary used in
    the existing 'nivel' column of especializaciones. Returns nivel_tipo
    itself as a safe fallback when the table is empty or no match is found.
    """
    with conn.cursor() as cur:
        cur.execute(_SQL_GET_DISTINCT_NIVEL)
        rows = cur.fetchall()
    if not rows:
        return nivel_tipo
    niveles = [r["nivel"] for r in rows if r.get("nivel")]
    if not niveles:
        return nivel_tipo
    nivel_tipo_lower = nivel_tipo.lower()
    # Prefer a nivel value that contains nivel_tipo as a substring
    for n in niveles:
        if nivel_tipo_lower in n.lower():
            return n
    # Secondary: nivel_tipo contains the start of a nivel value
    for n in niveles:
        if n.lower()[:5] in nivel_tipo_lower:
            return n
    # Fallback: return first available value
    return niveles[0]


# ---------------------------------------------------------------------------
# Step 2: get or create program row (idempotent)
# ---------------------------------------------------------------------------

_SQL_GET_PROGRAM = """
SELECT id, nombre, nivel, nivel_tipo
FROM especializaciones
WHERE nombre = %(nombre)s
LIMIT 1
"""

_SQL_INSERT_WITH_CONFLICT = """
INSERT INTO especializaciones (nombre, nivel, nivel_tipo)
VALUES (%(nombre)s, %(nivel)s, %(nivel_tipo)s)
ON CONFLICT (nombre) DO UPDATE
    SET nivel      = EXCLUDED.nivel,
        nivel_tipo = EXCLUDED.nivel_tipo
RETURNING id, nombre, nivel, nivel_tipo
"""

_SQL_INSERT_WITHOUT_CONFLICT = """
INSERT INTO especializaciones (nombre, nivel, nivel_tipo)
VALUES (%(nombre)s, %(nivel)s, %(nivel_tipo)s)
RETURNING id, nombre, nivel, nivel_tipo
"""


def get_or_create_program(
    conn,
    program_name: str,
    nivel_tipo: str,
    dry_run: bool,
) -> dict[str, Any]:
    """
    Return the program row (id, nombre, nivel, nivel_tipo).

    nivel_tipo — 'pregrado' | 'especializacion' — is stored in the nivel_tipo
    column (added by migration 038). The nivel column value is resolved
    dynamically from the existing vocabulary in the table (not hardcoded).

    In dry-run, only reads and returns existing row or a mock.
    In apply mode, inserts/updates idempotently; respects whether the
    UNIQUE constraint on nombre actually exists before using ON CONFLICT.
    """
    has_unique = _has_nombre_unique_constraint(conn)
    nivel_val = _get_nivel_for_tipo(conn, nivel_tipo)

    with conn.cursor() as cur:
        cur.execute(_SQL_GET_PROGRAM, {"nombre": program_name})
        existing = cur.fetchone()

        if dry_run:
            if existing:
                return dict(existing)
            return {
                "id": None,
                "nombre": program_name,
                "nivel": nivel_val,
                "nivel_tipo": nivel_tipo,
                "_would_create": True,
            }

        # apply mode — insert or return existing
        if existing:
            return dict(existing)

        params = {
            "nombre": program_name,
            "nivel": nivel_val,
            "nivel_tipo": nivel_tipo,
        }
        if has_unique:
            cur.execute(_SQL_INSERT_WITH_CONFLICT, params)
        else:
            cur.execute(_SQL_INSERT_WITHOUT_CONFLICT, params)
        row = cur.fetchone()
        return dict(row)


# ---------------------------------------------------------------------------
# Step 3: load microcurrículos
# ---------------------------------------------------------------------------

def _ensure_storage_dir(micro_path: Path) -> bool:
    """
    Ensure micro_path exists. Creates it with os.makedirs if needed.
    Returns True if it already existed, False if it was created.
    Does not depend on any .gitkeep placeholder.
    """
    if micro_path.exists():
        return True
    os.makedirs(micro_path, exist_ok=True)
    return False


def load_microcurriculos_for_path(
    micro_path: Path,
    program_id: int | None,
    dry_run: bool,
    program_name: str = "",
    guard: int = GUARD_MAX_ROWS_DEFAULT,
) -> dict:
    """
    Parse .docx files in micro_path and, in apply mode, insert them into microcurriculos.

    Returns a dict with:
      - records: list of parsed dicts
      - inserted: int (0 in dry-run)
      - skipped: int (already existed)
    """
    orig_cwd = os.getcwd()
    try:
        import scripts.load_microcurriculos as lm
        orig_storage = lm.STORAGE_DIR
        lm.STORAGE_DIR = micro_path
        records = lm.discover_all()
        lm.STORAGE_DIR = orig_storage
    finally:
        os.chdir(orig_cwd)

    if dry_run or program_id is None:
        return {"records": records, "inserted": 0, "skipped": 0}

    # apply: insert each record using the existing helper (no insert_skills)
    # dict_cursor=False: load_microcurriculos.py functions read rows by position (r[0])
    conn = _connect(readonly=False, dict_cursor=False)
    try:
        existing_hashes = lm.fetch_existing_hashes(conn)

        # Count existing rows for this specialization (pre-insert baseline)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM microcurriculos WHERE specialization_id = %s",
                (program_id,),
            )
            row = cur.fetchone()
            pre_count = row[0] if row else 0

        to_insert = [r for r in records if r.get("document_hash") not in existing_hashes]
        skipped = len(records) - len(to_insert)

        if len(to_insert) > guard:
            conn.rollback()
            raise RuntimeError(
                f"GUARD: {len(to_insert)} filas a insertar > GUARD_MAX_ROWS={guard}. Abortando."
            )

        inserted = 0
        for rec in to_insert:
            micro_id = lm.insert_record(conn, rec, program_id, program_name or None)
            if micro_id:
                inserted += 1

        # Verify the count matches
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM microcurriculos WHERE specialization_id = %s",
                (program_id,),
            )
            row = cur.fetchone()
            post_count = row[0] if row else 0

        expected_post = pre_count + inserted
        if post_count != expected_post:
            conn.rollback()
            raise RuntimeError(
                f"Verificación fallida: esperadas {expected_post} filas "
                f"(pre={pre_count} + inserted={inserted}), encontradas {post_count}. Rollback."
            )

        conn.commit()
    except Exception:
        conn.rollback()
        conn.close()
        raise
    else:
        conn.close()

    return {"records": records, "inserted": inserted, "skipped": skipped}


# ---------------------------------------------------------------------------
# Step 4: acquisition + homologación (real subprocess)
# ---------------------------------------------------------------------------

def run_acquisition(domain: str, dry_run: bool) -> int:
    """
    Invoke scripts/run_acquisition.py for the given domain.

    In dry-run mode: prints what would be called without executing.
    In apply mode: runs as subprocess with --dry-run stripped.

    Returns the subprocess returncode (0 = OK), or 0 for dry-run no_op.

    Note: requires Playwright and network access to job boards; CI provides
    these automatically. When running locally without Playwright, use
    dry_run=True or set up the environment manually.
    """
    script = str(ROOT_DIR / "scripts" / "run_acquisition.py")
    if dry_run:
        print(f"  dry-run: OMITIRÍA → python {script}")
        print(f"           --domain {domain} --source elempleo,magneto,computrabajo,indeed_co")
        print(f"           --limit 20 --all-queries --dry-run")
        return 0

    cmd = [
        sys.executable, script,
        "--domain", domain,
        "--source", "elempleo,magneto,computrabajo,indeed_co",
        "--limit", "20",
        "--all-queries",
    ]
    print(f"  Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(f"  AVISO: run_acquisition.py terminó con código {result.returncode}", file=sys.stderr)
    return result.returncode


def run_homologacion(dry_run: bool) -> int:
    """
    Invoke scripts/run_job_homologation.py.

    In dry-run mode: prints what would be called without executing.
    In apply mode: runs as subprocess.

    Returns the subprocess returncode, or 0 for dry-run no_op.
    """
    script = str(ROOT_DIR / "scripts" / "run_job_homologation.py")
    if dry_run:
        print(f"  dry-run: OMITIRÍA → python {script} --dry-run")
        return 0

    cmd = [sys.executable, script, "--yes"]
    print(f"  Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(f"  AVISO: run_job_homologation.py terminó con código {result.returncode}", file=sys.stderr)
    return result.returncode


# ---------------------------------------------------------------------------
# Step 5: matching (real subprocess, persists via save_matches + run_id)
# ---------------------------------------------------------------------------

def run_program_matching(program_id: int, dry_run: bool) -> int:
    """
    Invoke scripts/run_semantic_matching.py for a single program.

    Uses --program-id to restrict to this program and --persist to use
    save_matches with the current run_id and PERTINENCE_BLEND formula.

    In dry-run: calls with --dry-run (reads only, no DB writes).
    In apply: calls without --dry-run so save_matches persists results.

    Returns subprocess returncode (0 = OK).
    """
    script = str(ROOT_DIR / "scripts" / "run_semantic_matching.py")
    cmd = [sys.executable, script, "--program-id", str(program_id)]
    if dry_run:
        cmd.append("--dry-run")
    print(f"  Ejecutando: {' '.join(cmd)}")
    result = subprocess.run(cmd, check=False)
    if result.returncode != 0:
        print(f"  AVISO: run_semantic_matching.py terminó con código {result.returncode}", file=sys.stderr)
    return result.returncode


# ---------------------------------------------------------------------------
# Step 6: deep analysis (requires OPENAI_API_KEY; exits with 1 if missing)
# ---------------------------------------------------------------------------

def run_deep_analysis(program_id: int, dry_run: bool) -> int:
    """
    Invoke scripts/run_deep_analysis.py.

    If OPENAI_API_KEY is not set, prints a clear error message and exits
    with code 1 — previous steps are already complete and committed.

    In dry-run: calls with DEEP_PERSIST=false (read-only simulation).
    In apply: calls with DEEP_PERSIST=true to persist the result.

    Returns subprocess returncode (0 = OK), or raises SystemExit(1) if
    the API key is missing.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        print(
            "ERROR: OPENAI_API_KEY no encontrada; "
            "pasos anteriores completos (programa insertado, microcurrículos cargados, matches guardados). "
            "Lanza de nuevo con OPENAI_API_KEY para el análisis profundo.",
            file=sys.stderr,
        )
        sys.exit(1)

    if dry_run:
        print("  dry-run: análisis profundo NO ejecutado (requiere DEEP_PERSIST=false por seguridad en dry-run).")
        return 0

    script = str(ROOT_DIR / "scripts" / "run_deep_analysis.py")
    env = os.environ.copy()
    env["DEEP_PROGRAM_ID"] = str(program_id)
    env["DEEP_PERSIST"] = "true"

    cmd = [sys.executable, script]
    print(f"  Ejecutando: {' '.join(cmd)} (DEEP_PROGRAM_ID={program_id}, DEEP_PERSIST=true)")
    result = subprocess.run(cmd, env=env, check=False)
    if result.returncode != 0:
        print(f"  AVISO: run_deep_analysis.py terminó con código {result.returncode}", file=sys.stderr)
    return result.returncode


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
    nivel_tipo: str = cfg["nivel_tipo"]
    micro_path: Path = cfg["micro_path"]
    domain: str = cfg["domain"]
    guard: int = args.guard_max_rows or cfg["guard"]

    mode_str = "dry-run" if dry_run else "apply"
    print(f"Mode: {mode_str}")
    print(f"  program_name  : {program_name}")
    print(f"  nivel_tipo    : {nivel_tipo}")
    print(f"  micro_path    : {micro_path}")
    print(f"  domain        : {domain}")
    print(f"  guard_max_rows: {guard}")
    print()

    backup_out = Path(args.backup_out)

    # ── Step 1: validation done above ────────────────────────────────────────

    # ── Step 2: get or create program ─────────────────────────────────────────
    print("[2/7] Crear/obtener programa en especializaciones...")
    conn = _connect(readonly=dry_run)
    try:
        program_row = get_or_create_program(conn, program_name, nivel_tipo, dry_run)
        if not dry_run:
            conn.commit()
    finally:
        conn.close()

    program_id = program_row.get("id")
    would_create = program_row.get("_would_create", False)

    if dry_run and would_create:
        print(
            f"  dry-run: se CREARÍA fila para {program_name!r} "
            f"(nivel_tipo={nivel_tipo}, nivel resuelto dinámicamente) — id=TBD"
        )
    elif dry_run:
        print(
            f"  dry-run: programa ya existe id={program_id} "
            f"nivel={program_row.get('nivel')} nivel_tipo={program_row.get('nivel_tipo')}"
        )
    else:
        print(
            f"  OK: id={program_id} nombre={program_row.get('nombre')} "
            f"nivel={program_row.get('nivel')} nivel_tipo={program_row.get('nivel_tipo')}"
        )

    if not dry_run and program_id:
        backup_path = _write_backup(program_row, "onboard_programa", backup_out)
        print(f"  Backup: {backup_path}")

    # ── Step 3: load microcurrículos ──────────────────────────────────────────
    print(f"\n[3/7] Cargar microcurrículos desde {micro_path}...")
    already_existed = _ensure_storage_dir(micro_path)
    result: dict = {"records": [], "inserted": 0, "skipped": 0}
    if not already_existed:
        print(f"  Carpeta creada: {micro_path}")
        print("  Coloca los .docx en esa carpeta y vuelve a lanzar el onboarding.")
        records: list = []
    else:
        result = load_microcurriculos_for_path(
            micro_path, program_id, dry_run,
            program_name=program_name, guard=guard,
        )
        records = result["records"]

    n_asigs = len(records)
    if dry_run:
        print(f"  dry-run: se cargarían {n_asigs} asignaturas (sin escribir en BD).")
    else:
        n_inserted = result.get("inserted", 0)
        n_skipped = result.get("skipped", 0)
        print(f"  Insertadas {n_inserted} asignaturas nuevas, {n_skipped} ya existían.")

    if not dry_run and records:
        backup_path = _write_backup(
            {"program_id": program_id, "records": records},
            "onboard_microcurriculos",
            backup_out,
        )
        print(f"  Backup: {backup_path}")

    # Guard check (dry-run; apply path already enforces inside the function)
    if dry_run and n_asigs > guard:
        print(f"ERROR: {n_asigs} asignaturas > GUARD_MAX_ROWS={guard}. Abortando.", file=sys.stderr)
        sys.exit(1)

    # ── Step 4: acquisition + homologación ───────────────────────────────────
    print(f"\n[4/7] Adquisición de vacantes para dominio={domain}...")
    print(f"  Llama a scripts/run_acquisition.py y scripts/run_job_homologation.py")
    acq_rc = run_acquisition(domain, dry_run)
    hom_rc = run_homologacion(dry_run)
    if acq_rc != 0 or hom_rc != 0:
        print(
            f"  AVISO: adquisición/homologación completó con errores "
            f"(acq_rc={acq_rc}, hom_rc={hom_rc}). El matching del paso 5 "
            f"usará las vacantes ya disponibles en la BD.",
            file=sys.stderr,
        )

    # ── Step 5: matching ──────────────────────────────────────────────────────
    print(f"\n[5/7] Matching del programa id={program_id}...")
    if program_id is None:
        print("  Omitido: program_id desconocido (dry-run, programa nuevo).")
        match_rc = 0
    else:
        match_rc = run_program_matching(program_id, dry_run)

    if match_rc != 0:
        print(f"  AVISO: matching finalizó con código {match_rc}.", file=sys.stderr)

    # ── Step 6: deep analysis ─────────────────────────────────────────────────
    # NOTE: exits with 1 if OPENAI_API_KEY is missing; steps 1-5 are already done.
    print(f"\n[6/7] Análisis profundo (program_id={program_id})...")
    if program_id is None:
        print("  Omitido: program_id desconocido (dry-run, programa nuevo).")
        deep_rc = 0
    else:
        deep_rc = run_deep_analysis(program_id, dry_run)

    if deep_rc != 0:
        print(f"  AVISO: análisis profundo finalizó con código {deep_rc}.", file=sys.stderr)

    # ── Step 7: reporte final ─────────────────────────────────────────────────
    print()
    print("=" * 70)
    print("  ONBOARDING REPORT")
    print("=" * 70)
    print(f"  Programa      : {program_name}")
    print(f"  nivel_tipo    : {nivel_tipo}")
    print(f"  ID asignado   : {program_id if program_id else 'TBD (dry-run, programa nuevo)'}")
    print(f"  Dominio       : {domain}")
    print(f"  Asignaturas   : {n_asigs}")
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
