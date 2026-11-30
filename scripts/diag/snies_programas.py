#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — tabla snies_estadisticas_programa.

Uso:
    python scripts/diag/snies_programas.py

Imprime:
  a) Columnas de snies_estadisticas_programa (information_schema),
     indicando si existe specialization_id.
  b) Filas por año para los códigos SNIES 107416, 108565, 109257, 109293.
  c) Cuántas filas tienen specialization_id NOT NULL y a qué programas apuntan.
  d) Si los 4 códigos existen en la tabla mineducacion (m.codigo_snies_programa).

La conexión se abre con default_transaction_read_only = on.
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

def _run(conn, sql: str, params=None) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [dict(r) for r in cur.fetchall()]


def _one(conn, sql: str, params=None) -> dict:
    rows = _run(conn, sql, params)
    return rows[0] if rows else {}


# ---------------------------------------------------------------------------
# Códigos SNIES de interés
# ---------------------------------------------------------------------------

TARGET_CODES = [107416, 108565, 109257, 109293]

# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

_SQL_COLUMNS = """
SELECT
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name   = 'snies_estadisticas_programa'
ORDER BY ordinal_position
"""

_SQL_ROWS_BY_CODE = """
SELECT
    codigo_snies,
    anio,
    matriculados,
    graduados,
    {spec_col}
    {extra_cols}
FROM public.snies_estadisticas_programa
WHERE codigo_snies = ANY(%(codes)s)
ORDER BY codigo_snies, anio
"""

_SQL_SPEC_NOT_NULL = """
SELECT
    specialization_id,
    COUNT(*) AS n_filas
FROM public.snies_estadisticas_programa
WHERE specialization_id IS NOT NULL
GROUP BY specialization_id
ORDER BY n_filas DESC
"""

_SQL_MINEDUCACION_CODES = """
SELECT
    codigo_snies_programa,
    COUNT(*) AS n_filas
FROM public.mineducacion
WHERE codigo_snies_programa = ANY(%(codes)s)
GROUP BY codigo_snies_programa
ORDER BY codigo_snies_programa
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Diagnóstico de solo lectura — snies_estadisticas_programa.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.parse_args()

    print("Mode: read-only")
    print("=" * 70)
    print("Diagnóstico SNIES — snies_estadisticas_programa")
    print("=" * 70)

    conn = connect()
    try:
        # ── a) Columnas ──────────────────────────────────────────────────────
        print("\n[a] Columnas de snies_estadisticas_programa:")
        cols = _run(conn, _SQL_COLUMNS)
        if not cols:
            print("  (tabla no encontrada o sin columnas visibles)")
        else:
            col_names = [c["column_name"] for c in cols]
            has_spec = "specialization_id" in col_names
            for c in cols:
                marker = " <-- EXISTS" if c["column_name"] == "specialization_id" else ""
                print(f"  {c['column_name']:<35} {c['data_type']:<20} nullable={c['is_nullable']}{marker}")
            print(f"\n  specialization_id presente: {'SÍ' if has_spec else 'NO'}")

        # ── b) Filas por código ──────────────────────────────────────────────
        print(f"\n[b] Filas por año para códigos {TARGET_CODES}:")
        has_spec = any(c["column_name"] == "specialization_id" for c in cols) if cols else False
        has_nombre_programa = any(c["column_name"] == "nombre_programa" for c in cols) if cols else False
        has_nombre_ies = any(c["column_name"] == "nombre_ies" for c in cols) if cols else False

        spec_col = "specialization_id," if has_spec else "NULL AS specialization_id,"
        extra_parts = []
        if has_nombre_programa:
            extra_parts.append("nombre_programa")
        if has_nombre_ies:
            extra_parts.append("nombre_ies")
        extra_cols = (", ".join(extra_parts) + ",") if extra_parts else ""

        sql_rows = _SQL_ROWS_BY_CODE.format(spec_col=spec_col, extra_cols=extra_cols)
        rows_b = _run(conn, sql_rows, {"codes": TARGET_CODES})
        if not rows_b:
            print(f"  (sin filas para los códigos {TARGET_CODES})")
        else:
            for r in rows_b:
                parts = [
                    f"codigo={r['codigo_snies']}",
                    f"anio={r['anio']}",
                    f"matriculados={r.get('matriculados')}",
                    f"graduados={r.get('graduados')}",
                    f"specialization_id={r.get('specialization_id')}",
                ]
                if has_nombre_programa:
                    parts.append(f"nombre_programa={r.get('nombre_programa', '')!r}")
                if has_nombre_ies:
                    parts.append(f"nombre_ies={r.get('nombre_ies', '')!r}")
                print("  " + "  ".join(parts))

        # ── c) specialization_id NOT NULL ────────────────────────────────────
        print("\n[c] Filas con specialization_id NOT NULL:")
        if not has_spec:
            print("  (columna specialization_id no existe — omitido)")
        else:
            rows_c = _run(conn, _SQL_SPEC_NOT_NULL)
            if not rows_c:
                print("  (ninguna fila con specialization_id NOT NULL)")
            else:
                total_spec = sum(r["n_filas"] for r in rows_c)
                print(f"  Total filas con specialization_id NOT NULL: {total_spec}")
                for r in rows_c:
                    print(f"  specialization_id={r['specialization_id']}  n_filas={r['n_filas']}")

        # ── d) Tabla mineducacion ────────────────────────────────────────────
        print(f"\n[d] Códigos en mineducacion (campo codigo_snies_programa):")
        rows_d = _run(conn, _SQL_MINEDUCACION_CODES, {"codes": TARGET_CODES})
        found_codes = {r["codigo_snies_programa"] for r in rows_d}
        for code in TARGET_CODES:
            if code in found_codes:
                n = next(r["n_filas"] for r in rows_d if r["codigo_snies_programa"] == code)
                print(f"  {code}  ENCONTRADO  ({n} filas)")
            else:
                print(f"  {code}  NO encontrado")

        print("\n" + "=" * 70)
        print("Diagnóstico completado. Sin escrituras realizadas.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
