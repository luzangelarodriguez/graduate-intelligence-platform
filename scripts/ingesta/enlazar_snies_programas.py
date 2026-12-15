#!/usr/bin/env python3
"""
Enlaza códigos SNIES con specialization_id en snies_estadisticas_programa.

Mapa fijo (solo filas con nombre_ies ILIKE '%INTERNACIONAL DE LA RIOJA%'
y specialization_id IS NULL; nunca sobrescribe un enlace existente):

    108565 → specialization_id=146  (Negocios Internacionales)
    109257 → specialization_id=147  (Negocios Internacionales)
    109293 → specialization_id=148  (Educación Infantil)
    108027 → specialization_id=149  (Contaduría Pública)
    109058 → specialization_id=150  (Administración de la Seguridad y Salud en el Trabajo)
    108026 → specialization_id=151  (Administración de Empresas; 1085 matriculados 2025)

    107416 → ya enlazado (id=109); NO se toca.

Uso:
    python scripts/ingesta/enlazar_snies_programas.py              # dry-run
    python scripts/ingesta/enlazar_snies_programas.py --apply CARGAR  # live

Guards (abortan antes de cualquier escritura):
  - Si algún código afectaría más de 5 filas pendientes → abort.
  - Si algún código tiene 0 filas pendientes Y ya está enlazado al spec_id correcto
    → se omite silenciosamente (idempotente).
  - Si algún código tiene 0 filas pendientes Y 0 filas enlazadas al spec_id correcto
    → abort (el código no existe en la tabla o apunta a otro programa);
    el mensaje de error indica qué otros spec_ids tiene ese código.
  - Si TODOS los códigos están ya enlazados → "nada que hacer", sin error.

En modo live:
  - Escribe el backup en --backup-out (default: /tmp/snies_enlazar_backup.json).
  - Verifica el enlace en la misma transacción antes del COMMIT.
  - Emite "Mode: live" solo tras el COMMIT exitoso.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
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

# ---------------------------------------------------------------------------
# Mapa fijo SNIES → specialization_id
# ---------------------------------------------------------------------------

SNIES_MAP: dict[int, int] = {
    108565: 146,  # Negocios Internacionales
    109257: 147,  # Negocios Internacionales
    109293: 148,  # Educación Infantil
    108027: 149,  # Contaduría Pública
    109058: 150,  # Administración de la Seguridad y Salud en el Trabajo
    108026: 151,  # Administración de Empresas (pregrado UNIR; 1085 matriculados 2025)
}

NOMBRE_IES_FILTER = "%INTERNACIONAL DE LA RIOJA%"
GUARD_MAX_ROWS = 5

# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SQL_PREVIEW = """
SELECT
    id,
    codigo_snies,
    anio,
    nombre_programa,
    specialization_id
FROM public.snies_estadisticas_programa
WHERE codigo_snies    = %(codigo)s
  AND specialization_id IS NULL
  AND nombre_ies ILIKE %(nombre_ies)s
ORDER BY anio
"""

_SQL_UPDATE = """
UPDATE public.snies_estadisticas_programa
SET specialization_id = %(spec_id)s
WHERE codigo_snies    = %(codigo)s
  AND specialization_id IS NULL
  AND nombre_ies ILIKE %(nombre_ies)s
RETURNING id, codigo_snies, anio
"""

_SQL_VERIFY = """
SELECT COUNT(*) AS n
FROM public.snies_estadisticas_programa
WHERE codigo_snies    = %(codigo)s
  AND specialization_id = %(spec_id)s
  AND nombre_ies ILIKE %(nombre_ies)s
"""

_SQL_DIAGNOSE = """
SELECT specialization_id, COUNT(*) AS n
FROM public.snies_estadisticas_programa
WHERE codigo_snies    = %(codigo)s
  AND nombre_ies ILIKE %(nombre_ies)s
GROUP BY specialization_id
ORDER BY n DESC
"""

# ---------------------------------------------------------------------------
# Conexión (psycopg2 directo; write-capable)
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


def _run(cur, sql: str, params: dict) -> list[dict]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------

def run(*, dry_run: bool, backup_out: Path) -> None:
    conn = _connect()
    try:
        with conn.cursor() as cur:

            # ── 1. Preview + guards ─────────────────────────────────────────
            preview: dict[int, list[dict]] = {}  # codes with pending rows
            skipped: set[int] = set()             # codes already linked correctly

            for codigo, spec_id in SNIES_MAP.items():
                rows_null = _run(cur, _SQL_PREVIEW, {
                    "codigo": codigo,
                    "nombre_ies": NOMBRE_IES_FILTER,
                })
                n_null = len(rows_null)

                if n_null > GUARD_MAX_ROWS:
                    logger.error(
                        "Guard fallido: código %s afectaría %d filas (máximo %d). Abortando.",
                        codigo, n_null, GUARD_MAX_ROWS,
                    )
                    sys.exit(1)

                if n_null > 0:
                    preview[codigo] = rows_null
                    continue

                # n_null == 0: check if already linked to the correct spec_id
                rows_linked = _run(cur, _SQL_VERIFY, {
                    "spec_id": spec_id,
                    "codigo": codigo,
                    "nombre_ies": NOMBRE_IES_FILTER,
                })
                n_linked = rows_linked[0]["n"] if rows_linked else 0

                if n_linked > 0:
                    logger.info(
                        "  Código %s ya enlazado a specialization_id=%s (%d filas). Se omite.",
                        codigo, spec_id, n_linked,
                    )
                    skipped.add(codigo)
                    continue

                # n_null == 0 and n_linked == 0: code missing or linked to wrong program
                rows_diag = _run(cur, _SQL_DIAGNOSE, {
                    "codigo": codigo,
                    "nombre_ies": NOMBRE_IES_FILTER,
                })
                if rows_diag:
                    diag_info = ", ".join(
                        f"spec_id={r['specialization_id']} ({r['n']} filas)" for r in rows_diag
                    )
                    logger.error(
                        "Guard fallido: código %s tiene 0 filas pendientes y no está enlazado "
                        "a spec_id=%s. Otros enlaces encontrados: %s. Abortando.",
                        codigo, spec_id, diag_info,
                    )
                else:
                    logger.error(
                        "Guard fallido: código %s no existe en la tabla (0 filas totales para UNIR). "
                        "Abortando.",
                        codigo,
                    )
                sys.exit(1)

            # ── 2. Imprimir estado ──────────────────────────────────────────
            if preview:
                logger.info("── Filas a enlazar (preview) ────────────────────────")
                for codigo, rows in preview.items():
                    spec_id = SNIES_MAP[codigo]
                    logger.info("  codigo=%s → specialization_id=%s (%d filas)", codigo, spec_id, len(rows))
                    for r in rows:
                        logger.info(
                            "    id=%-8s anio=%s nombre_programa=%r spec_actual=%s",
                            r["id"], r["anio"], r.get("nombre_programa", ""), r["specialization_id"],
                        )
                logger.info("────────────────────────────────────────────────────")
            if skipped:
                logger.info("  Códigos ya enlazados (omitidos): %s", sorted(skipped))

            if not preview:
                logger.info("Nada que hacer: todos los códigos ya están enlazados.")
                if dry_run:
                    logger.info("Mode: dry-run")
                else:
                    logger.info("Mode: live")
                return

            if dry_run:
                logger.info("Mode: dry-run")
                logger.info("DRY-RUN activo — no se aplica ningún cambio.")
                return

            # ── 3. Backup JSON ──────────────────────────────────────────────
            backup: list[dict] = []
            for codigo, rows in preview.items():
                for r in rows:
                    backup.append({
                        "id": r["id"],
                        "codigo_snies": r["codigo_snies"],
                        "anio": r["anio"],
                        "specialization_id_prev": r["specialization_id"],
                        "specialization_id_new": SNIES_MAP[codigo],
                    })
            backup_out.parent.mkdir(parents=True, exist_ok=True)
            backup_out.write_text(json.dumps(backup, indent=2, default=str), encoding="utf-8")
            logger.info("Backup JSON: %s (%d filas)", backup_out, len(backup))

            # ── 4. UPDATE en transacción ────────────────────────────────────
            updated_total = 0
            for codigo in preview:
                spec_id = SNIES_MAP[codigo]
                rows_upd = _run(cur, _SQL_UPDATE, {
                    "spec_id": spec_id,
                    "codigo": codigo,
                    "nombre_ies": NOMBRE_IES_FILTER,
                })
                updated_total += len(rows_upd)
                logger.info("  UPDATE codigo=%s → %d filas actualizadas", codigo, len(rows_upd))

            # ── 5. Verificación en la misma transacción ─────────────────────
            for codigo in preview:
                spec_id = SNIES_MAP[codigo]
                rows_ok = _run(cur, _SQL_VERIFY, {
                    "spec_id": spec_id,
                    "codigo": codigo,
                    "nombre_ies": NOMBRE_IES_FILTER,
                })
                n_verified = rows_ok[0]["n"] if rows_ok else 0
                expected = len(preview[codigo])
                if n_verified != expected:
                    logger.error(
                        "Verificación fallida: código %s esperaba %d filas enlazadas, encontró %d. "
                        "Rollback.",
                        codigo, expected, n_verified,
                    )
                    conn.rollback()
                    sys.exit(1)
                logger.info("  Verificado código=%s: %d filas con specialization_id=%s", codigo, n_verified, spec_id)

            conn.commit()
            logger.info("Mode: live")
            logger.info("✓ %d filas enlazadas y verificadas.", updated_total)

    except Exception:
        conn.rollback()
        logger.exception("Error — rollback aplicado.")
        sys.exit(1)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Enlaza códigos SNIES con specialization_id (UNIR / Int. de La Rioja).",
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
        default="/tmp/snies_enlazar_backup.json",
        metavar="PATH",
        help="Ruta del backup JSON (default: /tmp/snies_enlazar_backup.json).",
    )
    return p


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    args = _build_parser().parse_args()

    if args.apply is None:
        dry_run = True
    elif args.apply == "CARGAR":
        dry_run = False
    else:
        logger.error(
            "Para aplicar cambios debes pasar exactamente: --apply CARGAR (recibido: %r).",
            args.apply,
        )
        sys.exit(1)

    run(dry_run=dry_run, backup_out=Path(args.backup_out))


if __name__ == "__main__":
    main()
