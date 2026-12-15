#!/usr/bin/env python3
"""
Motor de homologación ocupacional — Fase B.

Aplica los patrones ILIKE de job_profile_mappings sobre jobs.title y actualiza:
  - jobs.perfil_id              → FK al perfil ganador (mayor confianza)
  - jobs.homologacion_estado    → 'auto'
  - jobs.homologacion_confianza → confianza del patrón que matcheó

Comportamiento:
  - Solo procesa jobs con homologacion_estado = 'pending' (idempotente por defecto).
  - Si un job matchea múltiples patrones, gana el de mayor confianza.
  - Jobs sin match quedan en 'pending' sin modificación.
  - Con --rerun también reprocesa jobs ya en estado 'auto'.
  - Con --dry-run muestra el plan sin tocar la base de datos ni pedir confirmación.
  - En modo live, requiere confirmación interactiva o --yes/-y para proceder.
    Sin --yes y sin terminal interactiva (p.ej. CI) el script aborta con exit 1.
  - Con --apply-migrations aplica las migraciones 034 a 037 antes de la homologación
    (todas son idempotentes). Solo tiene efecto en modo live (no dry-run).

Uso:
    python scripts/run_job_homologation.py --dry-run
    python scripts/run_job_homologation.py --yes
    python scripts/run_job_homologation.py --rerun --yes
    python scripts/run_job_homologation.py --dry-run --limit 100
    python scripts/run_job_homologation.py --apply-migrations --yes
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

import psycopg2
import psycopg2.extras
from backend.database_config import get_connection_parameters

logger = logging.getLogger(__name__)

_MIGRATIONS = [
    "034_occupational_profiles_negocios_internacionales.sql",
    "035_occupational_profiles_educacion_infantil.sql",
    "036_occupational_profiles_contaduria.sql",
    "037_occupational_profiles_sst.sql",
]


# ---------------------------------------------------------------------------
# Migraciones (idempotentes — ON CONFLICT DO NOTHING)
# ---------------------------------------------------------------------------

def _apply_migrations(conn: "psycopg2.extensions.connection") -> None:
    migrations_dir = ROOT_DIR / "database" / "migrations"
    for filename in _MIGRATIONS:
        path = migrations_dir / filename
        sql = path.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            cur.execute(sql)
        conn.commit()
        logger.info("Migration applied: %s", filename)


# ---------------------------------------------------------------------------
# Conexión (psycopg2 directo, sin cargar el motor de embeddings)
# ---------------------------------------------------------------------------

def _connect() -> psycopg2.extensions.connection:
    cfg = get_connection_parameters()
    return psycopg2.connect(
        host=str(cfg["host"]),
        port=int(cfg["port"]),
        dbname=str(cfg["database"]),
        user=str(cfg["user"]),
        password=str(cfg["password"]),
        sslmode=str(cfg["sslmode"]),
        connect_timeout=int(cfg["connect_timeout"]),
        cursor_factory=psycopg2.extras.RealDictCursor,
    )


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

# Simula el mejor match por job: mayor confianza, desempate por jpm.id menor.
# Incluye perfil_id_actual para detectar cambios de perfil (conflictos) en --rerun.
_SIMULATE_SQL = """
WITH candidatos AS (
    SELECT
        j.id                  AS job_id,
        j.title,
        j.perfil_id           AS perfil_id_actual,
        jpm.perfil_id,
        jpm.confianza,
        ROW_NUMBER() OVER (
            PARTITION BY j.id
            ORDER BY jpm.confianza DESC, jpm.id ASC
        ) AS rn
    FROM public.jobs j
    JOIN public.job_profile_mappings jpm
        ON j.title ILIKE jpm.patron
       AND jpm.activo = TRUE
    JOIN public.occupational_profiles op
        ON op.id = jpm.perfil_id
       AND op.activo = TRUE
    WHERE j.homologacion_estado = ANY(%(estados)s)
      AND j.activo = TRUE
      {limit_clause}
)
SELECT job_id, title, perfil_id_actual, perfil_id, confianza
FROM candidatos
WHERE rn = 1
ORDER BY job_id
"""

# Backup de solo las filas que serán modificadas.
_BACKUP_SQL = """
CREATE TABLE IF NOT EXISTS public.{backup_table} AS
SELECT * FROM public.jobs WHERE id = ANY(%(ids)s)
"""

# UPDATE real: DISTINCT ON garantiza un solo registro por job_id.
_UPDATE_SQL = """
UPDATE public.jobs AS j
SET
    perfil_id              = best.perfil_id,
    homologacion_estado    = 'auto',
    homologacion_confianza = best.confianza,
    updated_at             = now()
FROM (
    SELECT DISTINCT ON (j2.id)
        j2.id         AS job_id,
        jpm.perfil_id,
        jpm.confianza
    FROM public.jobs j2
    JOIN public.job_profile_mappings jpm
        ON j2.title ILIKE jpm.patron
       AND jpm.activo = TRUE
    JOIN public.occupational_profiles op
        ON op.id = jpm.perfil_id
       AND op.activo = TRUE
    WHERE j2.homologacion_estado = ANY(%(estados)s)
      AND j2.activo = TRUE
      {limit_clause}
    ORDER BY j2.id, jpm.confianza DESC, jpm.id ASC
) AS best
WHERE j.id = best.job_id
RETURNING j.id
"""

# UPDATE solo-nuevos: igual que _UPDATE_SQL pero con la condición j.perfil_id IS NULL
# en el WHERE final, de modo que jobs que ya tengan un perfil asignado no se toquen,
# aunque aparezcan en la simulación como candidatos con un perfil distinto.
_UPDATE_SQL_SOLO_NUEVOS = """
UPDATE public.jobs AS j
SET
    perfil_id              = best.perfil_id,
    homologacion_estado    = 'auto',
    homologacion_confianza = best.confianza,
    updated_at             = now()
FROM (
    SELECT DISTINCT ON (j2.id)
        j2.id         AS job_id,
        jpm.perfil_id,
        jpm.confianza
    FROM public.jobs j2
    JOIN public.job_profile_mappings jpm
        ON j2.title ILIKE jpm.patron
       AND jpm.activo = TRUE
    JOIN public.occupational_profiles op
        ON op.id = jpm.perfil_id
       AND op.activo = TRUE
    WHERE j2.homologacion_estado = ANY(%(estados)s)
      AND j2.activo = TRUE
      {limit_clause}
    ORDER BY j2.id, jpm.confianza DESC, jpm.id ASC
) AS best
WHERE j.id = best.job_id
  AND j.perfil_id IS NULL
RETURNING j.id
"""


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

def run(*, dry_run: bool, rerun: bool, solo_nuevos: bool = False, limit: int | None,
        yes: bool = False, apply_migrations: bool = False) -> None:
    if solo_nuevos and not rerun:
        logger.error("--solo-nuevos requiere --rerun (sin --rerun no hay jobs 'auto' en scope).")
        sys.exit(1)

    if solo_nuevos:
        logger.info("Modo: solo nuevos — solo se actualizarán jobs con perfil_id IS NULL")
    if rerun:
        logger.info("Rerun: true — se reprocesarán también jobs en estado 'auto' (ya clasificados)")
    else:
        logger.info("Rerun: false — solo se procesan jobs en estado 'pending'")
    estados = ["pending", "auto"] if rerun else ["pending"]
    limit_subquery = (
        f"AND j.id IN ("
        f"  SELECT id FROM public.jobs"
        f"  WHERE homologacion_estado = ANY(%(estados)s) AND activo = TRUE"
        f"  ORDER BY id LIMIT {limit}"
        f")"
        if limit else ""
    )
    limit_subquery_upd = limit_subquery.replace("j.id IN", "j2.id IN", 1) if limit else ""

    conn = _connect()
    try:
        if apply_migrations and not dry_run:
            logger.info("── Aplicando migraciones 034 a 037 ─────────────────")
            _apply_migrations(conn)
            logger.info("────────────────────────────────────────────────────")

        with conn.cursor() as cur:
            # ── 1. Simulación (siempre, incluido dry-run) ──────────────────
            cur.execute(
                _SIMULATE_SQL.format(limit_clause=limit_subquery),
                {"estados": estados},
            )
            rows = cur.fetchall()
            total = len(rows)

            if total == 0:
                logger.info("No hay jobs pendientes que matcheen algún patrón. Nada que hacer.")
                return

            job_ids = [r["job_id"] for r in rows]

            # Resumen por perfil — separar NULL→perfil (nuevos) de perfil→OTRO (conflictos).
            # Usa .get() para tolerar filas sin perfil_id_actual (tratadas como NULL).
            from collections import Counter
            nuevos = [r for r in rows if r.get("perfil_id_actual") is None]
            cambios = [r for r in rows if r.get("perfil_id_actual") is not None
                       and r.get("perfil_id_actual") != r["perfil_id"]]
            sin_cambio = [r for r in rows if r.get("perfil_id_actual") is not None
                          and r.get("perfil_id_actual") == r["perfil_id"]]
            perfil_counts: Counter = Counter(r["perfil_id"] for r in rows)

            all_perfil_ids = list(
                set(perfil_counts.keys())
                | {r.get("perfil_id_actual") for r in cambios if r.get("perfil_id_actual")}
            )
            cur.execute(
                "SELECT id, nombre FROM public.occupational_profiles WHERE id = ANY(%s)",
                (all_perfil_ids,),
            )
            nombres = {r["id"]: r["nombre"] for r in cur.fetchall()}

            logger.info("── Plan de homologación ─────────────────────────────")
            if solo_nuevos:
                logger.info("  Modo: solo nuevos")
                logger.info("  Jobs que se ACTUALIZARÁN (perfil_id IS NULL): %d", len(nuevos))
                logger.info("  Jobs OMITIDOS (ya tienen perfil, --solo-nuevos activo): %d",
                            len(cambios) + len(sin_cambio))
                if cambios:
                    logger.info("  — de los omitidos, %d tendrían cambio de perfil", len(cambios))
            else:
                logger.info("  Jobs a actualizar : %d", total)
                logger.info("  Nuevos (NULL → perfil)   : %d", len(nuevos))
                logger.info("  Ya clasificados (sin cambio): %d", len(sin_cambio))
                logger.info("  Cambio de perfil (conflictos posibles): %d", len(cambios))
            logger.info("  Distribución por perfil de destino:")
            rows_en_scope = nuevos if solo_nuevos else rows
            scope_counts: Counter = Counter(r["perfil_id"] for r in rows_en_scope)
            for pid, cnt in sorted(scope_counts.items(), key=lambda x: -x[1]):
                logger.info("    %-45s  %d jobs", nombres.get(pid, f"id={pid}"), cnt)
            if not solo_nuevos and cambios:
                logger.info("  ── Detalle de cambios de perfil ──────────────────")
                for r in cambios:
                    pid_ant = r.get("perfil_id_actual")
                    anterior = nombres.get(pid_ant, f"id={pid_ant}")
                    nuevo_p = nombres.get(r["perfil_id"], f"id={r['perfil_id']}")
                    logger.info(
                        "    job_id=%-8s  '%s'  %s → %s",
                        r["job_id"], r["title"][:60], anterior, nuevo_p,
                    )
            logger.info("─────────────────────────────────────────────────────")

            if dry_run:
                logger.info("Mode: dry-run")
                logger.info("DRY-RUN activo — no se aplica ningún cambio ni se pide confirmación.")
                return

            # ── 2. Confirmación interactiva ────────────────────────────────
            expected_updates = len(nuevos) if solo_nuevos else total
            if not yes:
                if not sys.stdin.isatty():
                    logger.error(
                        "Modo live sin terminal interactiva y sin --yes. "
                        "Pasa --yes para confirmar en entornos no interactivos."
                    )
                    sys.exit(1)
                respuesta = input(
                    f"\n¿Confirmas actualizar {expected_updates} jobs en producción? "
                    "Escribe 'si' para continuar: "
                ).strip().lower()
                if respuesta != "si":
                    logger.info("Operación cancelada por el usuario.")
                    conn.rollback()
                    return

            logger.info("Mode: live")

            # ── 3. Backup de filas que se tocarán ─────────────────────────
            fecha = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_table = f"backup_homologacion_{fecha}"
            backup_ids = [r["job_id"] for r in nuevos] if solo_nuevos else job_ids
            cur.execute(
                _BACKUP_SQL.format(backup_table=backup_table),
                {"ids": backup_ids},
            )
            logger.info("Backup creado: public.%s (%d filas)", backup_table, len(backup_ids))

            # ── 4. UPDATE real ─────────────────────────────────────────────
            sql_update = _UPDATE_SQL_SOLO_NUEVOS if solo_nuevos else _UPDATE_SQL
            cur.execute(
                sql_update.format(limit_clause=limit_subquery_upd),
                {"estados": estados},
            )
            updated_ids = [r["id"] for r in cur.fetchall()]

            # ── 5. Verificación antes del commit ───────────────────────────
            if len(updated_ids) != expected_updates:
                conn.rollback()
                logger.error(
                    "Verificación fallida: se esperaban %d actualizaciones, "
                    "se produjeron %d. Rollback aplicado.",
                    expected_updates, len(updated_ids),
                )
                sys.exit(1)

            conn.commit()
            logger.info(
                "✓ %d jobs actualizados a homologacion_estado='auto'. "
                "Backup en public.%s",
                len(updated_ids),
                backup_table,
            )

    except Exception:
        conn.rollback()
        logger.exception("Error durante la homologación — rollback aplicado.")
        sys.exit(1)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Motor de homologación ocupacional (Fase B).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Muestra el plan sin modificar la base de datos ni pedir confirmación.",
    )
    p.add_argument(
        "--rerun",
        action="store_true",
        help="Reprocesa también jobs con estado 'auto' (útil tras ampliar el catálogo).",
    )
    p.add_argument(
        "--solo-nuevos",
        action="store_true",
        dest="solo_nuevos",
        help=(
            "Con --rerun: actualiza SOLO jobs cuyo perfil_id actual es NULL. "
            "Jobs que ya tienen un perfil asignado NO se modifican, aunque el nuevo "
            "ganador sea distinto. Requiere --rerun."
        ),
    )
    p.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Procesa solo los primeros N jobs (para pruebas).",
    )
    p.add_argument(
        "--yes", "-y",
        action="store_true",
        help=(
            "Omite la confirmación interactiva en modo live. "
            "Obligatorio cuando stdin no es una terminal (CI, cron)."
        ),
    )
    p.add_argument(
        "--apply-migrations",
        action="store_true",
        dest="apply_migrations",
        help=(
            "Aplica las migraciones 034 a 037 (idempotentes) antes de la homologación. "
            "Solo tiene efecto en modo live (ignorado con --dry-run)."
        ),
    )
    return p


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    args = _build_parser().parse_args()
    run(
        dry_run=args.dry_run,
        rerun=args.rerun,
        solo_nuevos=args.solo_nuevos,
        limit=args.limit,
        yes=args.yes,
        apply_migrations=args.apply_migrations,
    )


if __name__ == "__main__":
    main()
