#!/usr/bin/env python3
"""
Diagnóstico de solo lectura: programas con microcurrículos en la BD.

Imprime por programa: id, nombre y número de microcurrículos.
Conexión vía backend.database_config.get_connection_parameters (readonly=True).
"""
import sys
import os
import pathlib

# Allow running from any directory
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import psycopg2
import psycopg2.extras

print("Mode: read-only")


def _connect():
    from backend.database_config import get_connection_parameters

    cfg = get_connection_parameters()
    allowed = {"host", "port", "dbname", "user", "password", "sslmode", "connect_timeout"}
    kwargs = {k: v for k, v in cfg.items() if k in allowed}
    conn = psycopg2.connect(
        **kwargs,
        cursor_factory=psycopg2.extras.RealDictCursor,
    )
    conn.set_session(readonly=True)
    return conn


def _get_database_url_if_needed():
    """Prompt for DATABASE_URL if not set (local dev without Railway env)."""
    if not os.environ.get("DATABASE_URL") and not os.environ.get("RAILWAY_DATABASE_URL"):
        import getpass

        url = getpass.getpass("DATABASE_URL (no se muestra): ").strip()
        if url:
            os.environ["DATABASE_URL"] = url


def main():
    _get_database_url_if_needed()
    conn = _connect()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                e.id,
                e.nombre,
                COUNT(mc.id) AS n_microcurriculos
            FROM especializaciones e
            LEFT JOIN microcurriculos mc ON mc.specialization_id = e.id
            GROUP BY e.id, e.nombre
            HAVING COUNT(mc.id) > 0
            ORDER BY COUNT(mc.id) DESC, e.id
            """
        )
        rows = cur.fetchall()

    print(f"\n{'ID':>5}  {'Microcurrículos':>16}  Nombre")
    print("-" * 80)
    for r in rows:
        print(f"{r['id']:>5}  {r['n_microcurriculos']:>16}  {r['nombre']}")

    print(f"\nTotal programas con microcurrículos: {len(rows)}")
    total_mc = sum(r["n_microcurriculos"] for r in rows)
    print(f"Total microcurrículos en BD:         {total_mc}")

    # Also show programs in especializaciones with NO microcurrículos
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT e.id, e.nombre
            FROM especializaciones e
            WHERE NOT EXISTS (
                SELECT 1 FROM microcurriculos mc WHERE mc.specialization_id = e.id
            )
            ORDER BY e.id
            """
        )
        sin_mc = cur.fetchall()

    if sin_mc:
        print(f"\nProgramas SIN microcurrículos ({len(sin_mc)}) — no aparecerán en el selector:")
        for r in sin_mc:
            print(f"  {r['id']:>5}  {r['nombre']}")

    conn.close()


if __name__ == "__main__":
    main()
