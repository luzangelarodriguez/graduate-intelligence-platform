#!/usr/bin/env python3
"""
Búsqueda de SOLO LECTURA en snies_estadisticas_programa por patrones de nombre.

Uso:
    python scripts/diag/snies_buscar_programas.py [--patrones PAT1,PAT2,...]

Variables de entorno:
    RAILWAY_DATABASE_URL   Conexión BD (obligatorio)
    SNIES_PATRONES         Patrones separados por coma (si no se pasa --patrones)

Filtra:
  - nombre_ies ILIKE '%%unir%%' o '%%internacional de la rioja%%'
  - nombre_programa ILIKE cualquiera de los patrones recibidos

Imprime por fila:
  codigo_snies, nombre_programa, nivel (si existe), anio,
  matriculados, graduados, specialization_id

Usa unaccent() si la extensión está disponible en la BD; si no,
sustituye las vocales acentuadas del patrón por '_' (wildcard de un carácter).

La conexión se fuerza en modo solo lectura (readonly=True).
Ningún INSERT / UPDATE / DELETE / DDL es posible.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Optional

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
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_PATRONES = "contadur,seguridad,salud en el trabajo"

# ---------------------------------------------------------------------------
# Accent-to-underscore normalisation (used when unaccent is unavailable)
# ---------------------------------------------------------------------------

_ACCENT_RE = re.compile(r"[áéíóúüÁÉÍÓÚÜàèìòùÀÈÌÒÙâêîôûÂÊÎÔÛãõÃÕñÑ]")


def _accent_to_wildcard(pattern: str) -> str:
    """Replace accented characters with the SQL single-char wildcard '_'."""
    return _ACCENT_RE.sub("_", pattern)


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _run(conn, sql: str, params=None) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [dict(r) for r in cur.fetchall()]


def _has_unaccent(conn) -> bool:
    """Return True if the unaccent extension is installed in this database."""
    rows = _run(
        conn,
        "SELECT 1 FROM pg_extension WHERE extname = 'unaccent'",
    )
    return bool(rows)


def _column_names(conn) -> list[str]:
    """Return column names of snies_estadisticas_programa, or [] if absent."""
    rows = _run(
        conn,
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name   = 'snies_estadisticas_programa'
        ORDER BY ordinal_position
        """,
    )
    return [r["column_name"] for r in rows]


# ---------------------------------------------------------------------------
# SQL builders
# ---------------------------------------------------------------------------

def build_search_sql(
    col_names: list[str],
    patrones: list[str],
    use_unaccent: bool,
) -> Optional[tuple[str, dict]]:
    """Build the SELECT for the program search section.

    Returns (sql, params) or None if required columns are absent.

    The function uses parametrised queries throughout — no f-string
    interpolation of user-supplied values.
    """
    if "nombre_programa" not in col_names or "nombre_ies" not in col_names:
        return None

    has_spec = "specialization_id" in col_names
    has_nivel_ac = "nivel_academico" in col_names
    has_nivel_fo = "nivel_formacion" in col_names

    # SELECT columns
    sel_cols = ["codigo_snies", "nombre_programa"]
    if has_nivel_ac:
        sel_cols.append("nivel_academico")
    if has_nivel_fo:
        sel_cols.append("nivel_formacion")
    sel_cols += ["anio", "matriculados", "graduados", "nombre_ies"]
    sel_cols.append("specialization_id" if has_spec else "NULL AS specialization_id")
    select_part = ",\n    ".join(sel_cols)

    # IES filter (fixed, no user input)
    ies_filter = (
        "(\n"
        "  nombre_ies ILIKE '%%unir%%'\n"
        "  OR nombre_ies ILIKE '%%internacional de la rioja%%'\n"
        ")"
    )

    # Pattern filter — one bind parameter per pattern
    params: dict[str, str] = {}
    programa_parts: list[str] = []
    for i, pat in enumerate(patrones):
        key = f"pat{i}"
        if use_unaccent:
            programa_parts.append(
                f"unaccent(nombre_programa) ILIKE unaccent(%%({key})s)"
            )
            params[key] = f"%{pat}%"
        else:
            norm = _accent_to_wildcard(pat)
            programa_parts.append(f"nombre_programa ILIKE %%({key})s")
            params[key] = f"%{norm}%"

    if not programa_parts:
        return None

    programa_filter = "(\n  " + "\n  OR ".join(programa_parts) + "\n)"

    sql = (
        f"SELECT\n    {select_part}\n"
        "FROM public.snies_estadisticas_programa\n"
        f"WHERE {ies_filter}\n"
        f"  AND {programa_filter}\n"
        "ORDER BY codigo_snies, anio"
    )
    return sql, params


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Búsqueda de solo lectura en snies_estadisticas_programa.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--patrones",
        default=os.environ.get("SNIES_PATRONES", DEFAULT_PATRONES),
        help=(
            "Patrones separados por coma para filtrar nombre_programa "
            f"(default: '{DEFAULT_PATRONES}')"
        ),
    )
    args = p.parse_args()

    patrones: list[str] = [
        s.strip() for s in args.patrones.split(",") if s.strip()
    ]
    if not patrones:
        print("ERROR: se requiere al menos un patrón.", file=sys.stderr)
        sys.exit(1)

    print("Mode: read-only")
    print("=" * 70)
    print("Búsqueda SNIES — snies_estadisticas_programa")
    print(f"IES: UNIR / Internacional de La Rioja")
    print(f"Patrones nombre_programa: {patrones}")
    print("=" * 70)

    conn = connect()
    conn.set_session(readonly=True)
    try:
        # ── a) Columnas disponibles ──────────────────────────────────────────
        print("\n[a] Columnas de snies_estadisticas_programa:")
        try:
            col_names = _column_names(conn)
            if not col_names:
                print("  (tabla no encontrada o sin columnas visibles)")
            else:
                print(f"  {len(col_names)} columnas: {', '.join(col_names)}")
                print(f"  specialization_id presente: {'SÍ' if 'specialization_id' in col_names else 'NO'}")
        except Exception as exc:
            print(f"  ERROR en [a]: {exc}")
            col_names = []

        # ── b) ¿Unaccent disponible? ─────────────────────────────────────────
        print("\n[b] Verificación de extensión unaccent:")
        try:
            use_unaccent = _has_unaccent(conn)
            print(f"  unaccent: {'disponible' if use_unaccent else 'NO disponible — se usará _ como comodín para acentos'}")
        except Exception as exc:
            print(f"  ERROR en [b]: {exc}")
            use_unaccent = False

        # ── c) Búsqueda de programas ─────────────────────────────────────────
        print(f"\n[c] Programas encontrados para los patrones {patrones}:")
        try:
            result = build_search_sql(col_names, patrones, use_unaccent)
            if result is None:
                print("  (columnas nombre_programa o nombre_ies ausentes — sección omitida)")
            else:
                sql, params = result
                rows = _run(conn, sql, params)
                if not rows:
                    print("  (sin resultados para los filtros dados)")
                else:
                    print(f"  Total filas: {len(rows)}")
                    for r in rows:
                        nivel = (
                            r.get("nivel_academico")
                            or r.get("nivel_formacion")
                            or "—"
                        )
                        parts = [
                            f"codigo_snies={r.get('codigo_snies')}",
                            f"nombre_programa={r.get('nombre_programa', '')!r}",
                            f"nivel={nivel!r}",
                            f"anio={r.get('anio')}",
                            f"matriculados={r.get('matriculados')}",
                            f"graduados={r.get('graduados')}",
                            f"specialization_id={r.get('specialization_id')}",
                        ]
                        print("  " + "  ".join(parts))
        except Exception as exc:
            print(f"  ERROR en [c]: {exc}")

        print("\n" + "=" * 70)
        print("Búsqueda completada. Sin escrituras realizadas.")

    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
