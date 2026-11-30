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
  e) Filas donde nombre_ies ILIKE '%unir%' o '%internacional de la rioja%'
     con nivel académico de pregrado.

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

def _run(conn, sql: str, params=None) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [dict(r) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# Códigos SNIES de interés
# ---------------------------------------------------------------------------

TARGET_CODES = [107416, 108565, 109257, 109293]

# ---------------------------------------------------------------------------
# Queries fijas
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


def _build_rows_sql(col_names: list[str]) -> str:
    """Build SELECT for section [b] without trailing commas."""
    has_spec = "specialization_id" in col_names
    has_nombre_programa = "nombre_programa" in col_names
    has_nombre_ies = "nombre_ies" in col_names

    cols = ["codigo_snies", "anio", "matriculados", "graduados"]
    cols.append("specialization_id" if has_spec else "NULL AS specialization_id")
    if has_nombre_programa:
        cols.append("nombre_programa")
    if has_nombre_ies:
        cols.append("nombre_ies")

    select_cols = ",\n    ".join(cols)
    return (
        f"SELECT\n    {select_cols}\n"
        "FROM public.snies_estadisticas_programa\n"
        "WHERE codigo_snies = ANY(%(codes)s)\n"
        "ORDER BY codigo_snies, anio"
    )


def _build_unir_sql(col_names: list[str]) -> str | None:
    """Build SELECT for section [e]. Returns None if required columns are absent."""
    if "nombre_ies" not in col_names:
        return None

    has_spec = "specialization_id" in col_names
    has_nivel_ac = "nivel_academico" in col_names
    has_nivel_fo = "nivel_formacion" in col_names

    cols = ["codigo_snies", "nombre_programa", "anio", "matriculados", "graduados"]
    if "nombre_ies" in col_names:
        cols.append("nombre_ies")
    cols.append("specialization_id" if has_spec else "NULL AS specialization_id")
    if has_nivel_ac:
        cols.append("nivel_academico")
    if has_nivel_fo:
        cols.append("nivel_formacion")

    select_cols = ",\n    ".join(cols)

    nivel_parts: list[str] = []
    pregrado_terms = ["pregrado", "universitario", "tecnol", "técnico"]
    for col in (["nivel_academico"] if has_nivel_ac else []) + (["nivel_formacion"] if has_nivel_fo else []):
        for term in pregrado_terms:
            nivel_parts.append(f"{col} ILIKE '%%{term}%%'")

    nivel_filter = ""
    if nivel_parts:
        nivel_filter = "  AND (\n    " + "\n    OR ".join(nivel_parts) + "\n  )\n"

    return (
        f"SELECT\n    {select_cols}\n"
        "FROM public.snies_estadisticas_programa\n"
        "WHERE (\n"
        "  nombre_ies ILIKE '%%unir%%'\n"
        "  OR nombre_ies ILIKE '%%internacional de la rioja%%'\n"
        ")\n"
        f"{nivel_filter}"
        "ORDER BY codigo_snies, anio"
    )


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
    # Forzar modo solo lectura explícitamente sobre esta conexión.
    conn.set_session(readonly=True)
    try:
        # ── a) Columnas ──────────────────────────────────────────────────────
        print("\n[a] Columnas de snies_estadisticas_programa:")
        cols = _run(conn, _SQL_COLUMNS)
        col_names: list[str] = []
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
        has_spec = "specialization_id" in col_names
        has_nombre_programa = "nombre_programa" in col_names
        has_nombre_ies = "nombre_ies" in col_names

        sql_rows = _build_rows_sql(col_names)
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

        # ── e) Programas UNIR / Internacional de La Rioja (pregrado) ─────────
        print("\n[e] Programas UNIR / Internacional de La Rioja (pregrado):")
        sql_unir = _build_unir_sql(col_names)
        if sql_unir is None:
            print("  (columna nombre_ies no existe — sección omitida)")
        else:
            rows_e = _run(conn, sql_unir)
            if not rows_e:
                print("  (sin filas para UNIR / Internacional de la Rioja con nivel pregrado)")
            else:
                for r in rows_e:
                    parts = [
                        f"codigo={r.get('codigo_snies')}",
                        f"nombre_programa={r.get('nombre_programa', '')!r}",
                        f"anio={r.get('anio')}",
                        f"matriculados={r.get('matriculados')}",
                        f"graduados={r.get('graduados')}",
                        f"specialization_id={r.get('specialization_id')}",
                    ]
                    if "nombre_ies" in col_names:
                        parts.insert(1, f"nombre_ies={r.get('nombre_ies', '')!r}")
                    print("  " + "  ".join(parts))

        print("\n" + "=" * 70)
        print("Diagnóstico completado. Sin escrituras realizadas.")

    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
