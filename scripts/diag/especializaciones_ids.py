#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — tabla especializaciones.

Uso:
    python scripts/diag/especializaciones_ids.py

Imprime:
  a) Filas con id >= 140 (id, nombre, nivel, estado, modalidad).
  b) MAX(id) de la tabla.
  c) last_value e is_called de la secuencia asociada a especializaciones.id.
  d) Si existe una fila con id=148 y cuál es.

La conexión se fuerza en modo solo lectura (readonly=True).
Ningún INSERT / UPDATE / DELETE / DDL es posible.
"""
from __future__ import annotations

import argparse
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

from ml.academic_relevance_engine import connect


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(conn, sql: str, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Diagnóstico de solo lectura — tabla especializaciones.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.parse_args()

    print("Mode: read-only")
    print("=" * 70)
    print("Diagnóstico especializaciones — IDs y secuencia")
    print("=" * 70)

    conn = connect()
    conn.set_session(readonly=True)
    try:
        # ── a) Filas con id >= 140 ───────────────────────────────────────────
        print("\n[a] Filas con id >= 140:")
        rows_a = _run(
            conn,
            "SELECT id, nombre, nivel, estado, modalidad"
            " FROM especializaciones WHERE id >= 140 ORDER BY id",
        )
        if not rows_a:
            print("  (ninguna fila con id >= 140)")
        else:
            for r in rows_a:
                print(
                    f"  id={r[0]:<6} nombre={r[1]!r:<50}"
                    f" nivel={r[2]!r}  estado={r[3]!r}  modalidad={r[4]!r}"
                )

        # ── b) MAX(id) ───────────────────────────────────────────────────────
        print("\n[b] MAX(id) de especializaciones:")
        rows_b = _run(conn, "SELECT MAX(id) FROM especializaciones")
        max_id = rows_b[0][0] if rows_b else None
        print(f"  MAX(id) = {max_id}")

        # ── c) Secuencia ─────────────────────────────────────────────────────
        print("\n[c] Secuencia de especializaciones.id:")
        rows_seq = _run(
            conn,
            "SELECT pg_get_serial_sequence('especializaciones', 'id')",
        )
        seq_name = rows_seq[0][0] if rows_seq and rows_seq[0][0] else None
        if not seq_name:
            print("  (no se encontró secuencia — columna no es serial/GENERATED)")
        else:
            print(f"  Secuencia: {seq_name}")
            rows_sv = _run(
                conn,
                f"SELECT last_value, is_called FROM {seq_name}",
            )
            if rows_sv:
                lv, ic = rows_sv[0]
                print(f"  last_value = {lv}  is_called = {ic}")
            else:
                print("  (no se pudo leer la secuencia)")

        # ── d) id=148 ────────────────────────────────────────────────────────
        print("\n[d] Fila con id=148:")
        rows_d = _run(
            conn,
            "SELECT id, nombre FROM especializaciones WHERE id = 148",
        )
        if rows_d:
            r = rows_d[0]
            print(f"  EXISTE  id={r[0]}  nombre={r[1]!r}")
        else:
            print("  No existe id=148")

        print("\n" + "=" * 70)
        print("Diagnóstico completado. Sin escrituras realizadas.")

    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
