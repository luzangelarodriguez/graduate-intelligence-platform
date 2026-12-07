#!/usr/bin/env python3
"""
Limpia las filas de job_skills con canonical_skill='proteccion de datos'
que son falsos positivos causados por el pie de Computrabajo
("política de privacidad") — confirmado en diagnóstico I7.

Criterio determinista: re-extrae con la taxonomía YA CORREGIDA
(sin alias "privacidad"/"privacy") sobre description+responsibilities+requirements
de cada vacante. Se borra la fila solo si la re-extracción NO produce la skill.
Las filas donde la skill sí se produce (mención real) se conservan.

Uso:
    python scripts/ingesta/limpiar_skill_proteccion_datos.py          # dry-run
    python scripts/ingesta/limpiar_skill_proteccion_datos.py \\
        --apply CARGAR                                                  # live

Guards:
  - GUARD_MAX_ROWS: aborta si se borrarían más filas de las esperadas.
  - Backup JSON escrito ANTES del DELETE.
  - Verificación de conteo en la misma transacción, antes del COMMIT.
  - Idempotente: re-ejecutar después de aplicar no borra nada más.

NO toca empleo_skills (solo reporta su conteo en modo dry-run).
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import json
import os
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
from scrapers.normalization.normalize_skills import extract_skills

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TARGET_SKILL = "proteccion de datos"
GUARD_MAX_ROWS_DEFAULT = 260  # 234 esperadas según simulacro 2026-12-07

# ---------------------------------------------------------------------------
# SQL constants
# ---------------------------------------------------------------------------

_SQL_CANDIDATES = """
SELECT js.id, js.job_id::text AS job_id, js.canonical_skill,
       js.skill_family, js.skill_category, js.confidence,
       js.created_at
FROM job_skills js
WHERE js.canonical_skill = 'proteccion de datos'
ORDER BY js.job_id::text
"""

_SQL_JOB_TEXT = """
SELECT id::text AS job_id,
       COALESCE(description, '') || ' ' || COALESCE(responsibilities, '') || ' ' || COALESCE(requirements, '') AS concat_text,
       COALESCE(source, 'jobs') AS source
FROM jobs
WHERE id::text = ANY(%(job_ids)s)
"""

_SQL_PROGRAM_BREAKDOWN = """
WITH latest AS (
    SELECT especializacion_id, MAX(run_id) AS run_id
    FROM ml_program_job_matches
    GROUP BY especializacion_id
)
SELECT m.especializacion_id, m.empleo_id
FROM ml_program_job_matches m
JOIN latest lr ON lr.especializacion_id = m.especializacion_id AND lr.run_id = m.run_id
WHERE m.empleo_id = ANY(%(job_ids)s)
"""

_SQL_DELETE = """
DELETE FROM job_skills
WHERE id = ANY(%(ids)s)
"""

_SQL_VERIFY = """
SELECT COUNT(*) AS n
FROM job_skills
WHERE id = ANY(%(ids)s)
"""

_SQL_EMPLEO_SKILLS_COUNT = """
SELECT COUNT(*) AS n
FROM empleo_skills
WHERE canonical_skill = 'proteccion de datos'
"""

_SQL_EMPLEO_SKILLS_EXISTS = (
    "SELECT to_regclass('public.empleo_skills') IS NOT NULL AS exists"
)

# ---------------------------------------------------------------------------
# Pure functions (testable)
# ---------------------------------------------------------------------------

def should_delete(concat_text: str) -> bool:
    """Return True if re-extraction with corrected taxonomy does NOT produce the skill."""
    skills = {m.skill_normalized for m in extract_skills(concat_text)}
    return TARGET_SKILL not in skills


def classify_rows(
    candidates: list[dict[str, Any]],
    job_texts: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split candidates into (to_delete, to_keep) lists."""
    to_delete: list[dict[str, Any]] = []
    to_keep: list[dict[str, Any]] = []
    for row in candidates:
        job_id = str(row["job_id"])
        text = job_texts.get(job_id, "")
        if should_delete(text):
            to_delete.append(row)
        else:
            to_keep.append(row)
    return to_delete, to_keep


def breakdown_by_source(
    rows: list[dict[str, Any]],
    job_sources: dict[str, str],
) -> dict[str, int]:
    """Count rows by job source."""
    counts: dict[str, int] = {}
    for row in rows:
        src = job_sources.get(str(row["job_id"]), "desconocido")
        counts[src] = counts.get(src, 0) + 1
    return counts


def breakdown_by_program(
    rows: list[dict[str, Any]],
    job_programs: dict[str, list[int]],
) -> dict[int, int]:
    """Count rows per program (especializacion_id)."""
    counts: dict[int, int] = {}
    for row in rows:
        programs = job_programs.get(str(row["job_id"]), [])
        for prog_id in programs:
            counts[prog_id] = counts.get(prog_id, 0) + 1
    return counts


def _check_empleo_skills(cur: Any) -> str:
    """Check empleo_skills existence safely via to_regclass; returns a one-line status string."""
    cur.execute(_SQL_EMPLEO_SKILLS_EXISTS)
    row = cur.fetchone()
    if row and row["exists"]:
        cur.execute(_SQL_EMPLEO_SKILLS_COUNT)
        count_row = cur.fetchone()
        n = int(count_row["n"]) if count_row else 0
        return f"empleo_skills check: table exists; {n} rows with canonical_skill='{TARGET_SKILL}' — NOT touched"
    return "empleo_skills check: table does not exist — NOT touched"


def _count_remaining(cur: Any, ids: list) -> int:
    """Count how many of the given ids still exist in job_skills (use after DELETE)."""
    cur.execute(_SQL_VERIFY, {"ids": ids})
    rows = cur.fetchall()
    return int(rows[0]["n"]) if rows else 0

# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------

def _connect(readonly: bool = True) -> psycopg2.extensions.connection:
    if not (os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")):
        db_url = getpass.getpass("DATABASE_URL postgresql://...> ")
        if not db_url:
            sys.exit("ERROR: DATABASE_URL vacío.")
        os.environ["DATABASE_URL"] = db_url
    cfg = get_connection_parameters()
    conn = psycopg2.connect(
        host=str(cfg["host"]),
        port=int(cfg["port"]),
        dbname=str(cfg["database"]),
        user=str(cfg["user"]),
        password=str(cfg["password"]),
        sslmode=str(cfg["sslmode"]),
        connect_timeout=int(cfg["connect_timeout"]),
        cursor_factory=RealDictCursor,
    )
    conn.set_session(readonly=readonly)
    return conn


def _query(cur: Any, sql: str, params: dict | None = None) -> list[dict]:
    cur.execute(sql, params or {})
    return [dict(r) for r in cur.fetchall()]

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

def run(*, dry_run: bool, backup_out: Path, guard_max_rows: int) -> None:
    if dry_run:
        print("Mode: dry-run")
    conn = _connect(readonly=dry_run)
    try:
        with conn.cursor() as cur:
            # 1. Fetch all candidate rows
            candidates = _query(cur, _SQL_CANDIDATES)
            total = len(candidates)
            print(f"Total job_skills rows with canonical_skill='{TARGET_SKILL}': {total}")

            if total == 0:
                print("  → 0 to delete, 0 to keep — nothing to do.")
                if not dry_run:
                    print("Mode: apply")
                return

            # 2. Fetch job texts
            job_ids = list({str(r["job_id"]) for r in candidates})
            job_rows = _query(cur, _SQL_JOB_TEXT, {"job_ids": job_ids})
            job_texts = {r["job_id"]: r["concat_text"] for r in job_rows}
            job_sources = {r["job_id"]: r["source"] for r in job_rows}

            # 3. Classify rows
            to_delete, to_keep = classify_rows(candidates, job_texts)
            print(f"  → to delete: {len(to_delete)}")
            print(f"  → to keep (real mention): {len(to_keep)}")

            # 4. Source breakdown
            del_sources = breakdown_by_source(to_delete, job_sources)
            kep_sources = breakdown_by_source(to_keep, job_sources)
            all_sources = sorted(set(list(del_sources) + list(kep_sources)))
            print("Breakdown by source (jobs.source):")
            for src in all_sources:
                d = del_sources.get(src, 0)
                k = kep_sources.get(src, 0)
                print(f"  {src}: {d} delete, {k} keep")

            # 5. Program breakdown (optional — isolated with SAVEPOINT)
            try:
                cur.execute("SAVEPOINT prog_breakdown")
                prog_rows = _query(cur, _SQL_PROGRAM_BREAKDOWN, {"job_ids": job_ids})
                cur.execute("RELEASE SAVEPOINT prog_breakdown")
                job_programs: dict[str, list[int]] = {}
                for pr in prog_rows:
                    jid = str(pr["empleo_id"])
                    pid = int(pr["especializacion_id"])
                    job_programs.setdefault(jid, []).append(pid)
                del_progs = breakdown_by_program(to_delete, job_programs)
                kep_progs = breakdown_by_program(to_keep, job_programs)
                all_progs = sorted(set(list(del_progs) + list(kep_progs)))
                print("Breakdown by program (ml_program_job_matches latest run):")
                for prog_id in all_progs:
                    d = del_progs.get(prog_id, 0)
                    k = kep_progs.get(prog_id, 0)
                    print(f"  prog {prog_id}: {d} delete, {k} keep")
                if not all_progs:
                    print("  (no matching rows in ml_program_job_matches)")
            except Exception as exc:
                cur.execute("ROLLBACK TO SAVEPOINT prog_breakdown")
                print(f"  (program breakdown not available: {exc})")

            # 6. Top 10 kept rows
            if to_keep:
                print(f"Top {min(10, len(to_keep))} kept rows (job_id, source, context snippet):")
                for row in to_keep[:10]:
                    jid = str(row["job_id"])
                    src = job_sources.get(jid, "?")
                    snippet = job_texts.get(jid, "")[:120].replace("\n", " ")
                    print(f"  job_id={jid}  source={src}  snippet={snippet!r}")

            # 7. empleo_skills check (safe: uses to_regclass, never aborts the transaction)
            print(_check_empleo_skills(cur))

            # 8. GUARD_MAX_ROWS
            n_delete = len(to_delete)
            if n_delete > guard_max_rows:
                print(
                    f"GUARD_MAX_ROWS = {guard_max_rows} → ABORT: would delete {n_delete} rows "
                    f"(exceeds guard). Adjust --guard-max-rows if correct."
                )
                sys.exit(1)
            else:
                print(f"GUARD_MAX_ROWS = {guard_max_rows} (would delete {n_delete} rows — OK)")

            if dry_run:
                print("DRY-RUN activo — no se aplica ningún cambio.")
                print("Run with --apply CARGAR to execute.")
                return

            # --- APPLY MODE ---
            print("Mode: apply")

            if n_delete == 0:
                print("Nothing to delete — already clean.")
                conn.commit()
                return

            # Sanity check: confirm transaction is healthy before DELETE
            cur.execute("SELECT 1 AS ok")
            cur.fetchone()

            # 9. Backup JSON
            ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup_path = backup_out / f"limpiar_skill_proteccion_datos_{ts}.json"
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_text(
                json.dumps([dict(r) for r in to_delete], indent=2, default=str),
                encoding="utf-8",
            )
            print(f"Backup written to: {backup_path} ({n_delete} rows)")

            # 10. DELETE in transaction
            delete_ids = [r["id"] for r in to_delete]
            cur.execute(_SQL_DELETE, {"ids": delete_ids})
            deleted = cur.rowcount
            print(f"DELETE executed: {deleted} rows")

            # 11. Verify in same transaction
            remaining = _count_remaining(cur, delete_ids)
            if remaining != 0:
                print(
                    f"ERROR: Verification failed — expected 0 remaining, found {remaining}. Rollback.",
                    file=sys.stderr,
                )
                conn.rollback()
                sys.exit(1)

            conn.commit()
            print(f"Verification: expected 0, found {remaining} remaining ✓")
            print("Done.")

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Limpia job_skills con canonical_skill='proteccion de datos' falsos positivos. "
            "Dry-run por defecto; --apply CARGAR para ejecutar."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--apply",
        metavar="PALABRA",
        default=None,
        help="Escribe 'CARGAR' para aplicar cambios en la BD. Sin este flag: dry-run.",
    )
    p.add_argument(
        "--backup-out",
        default="/tmp",
        metavar="DIR",
        help="Directorio donde se escribe el backup JSON (default: /tmp).",
    )
    p.add_argument(
        "--guard-max-rows",
        type=int,
        default=GUARD_MAX_ROWS_DEFAULT,
        metavar="N",
        help=f"Aborta si se borrarían más de N filas (default: {GUARD_MAX_ROWS_DEFAULT}).",
    )
    return p


def main() -> None:
    args = _build_parser().parse_args()

    if args.apply is None:
        dry_run = True
    elif args.apply == "CARGAR":
        dry_run = False
    else:
        sys.exit(
            f"ERROR: Para aplicar cambios debes pasar exactamente: --apply CARGAR "
            f"(recibido: {args.apply!r})."
        )

    run(
        dry_run=dry_run,
        backup_out=Path(args.backup_out),
        guard_max_rows=args.guard_max_rows,
    )


if __name__ == "__main__":
    main()
