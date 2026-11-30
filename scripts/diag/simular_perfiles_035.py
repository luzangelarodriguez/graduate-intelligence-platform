#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — simulación de patrones de la migración 035.

Uso:
    python scripts/diag/simular_perfiles_035.py

Parsea los patrones e INSERT de job_profile_mappings de la migración
035_occupational_profiles_educacion_infantil.sql, los evalúa con ILIKE
contra los títulos de las vacantes activas en la base de datos y muestra:

  1) Por perfil: cuántas vacantes coinciden y 5 títulos de ejemplo.
  2) Lista aparte de coincidencias cuyo título NO pertenece al dominio
     'education' (posibles falsos positivos).

La conexión se fuerza en modo solo lectura (readonly=True).
Ningún INSERT / UPDATE / DELETE / DDL es posible.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

from ml.academic_relevance_engine import _infer_domain, connect  # noqa: E402

_MIGRATION_PATH = (
    ROOT_DIR / "database" / "migrations"
    / "035_occupational_profiles_educacion_infantil.sql"
)

_EXAMPLES_PER_PROFILE = 5


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------

class _Pattern(NamedTuple):
    patron: str
    perfil: str
    confianza: float


# ---------------------------------------------------------------------------
# Parse migration SQL — extract (patron, perfil, confianza) triples
# ---------------------------------------------------------------------------

_INSERT_RE = re.compile(
    r"SELECT\s+id\s*,\s*'([^']+)'\s*,\s*([\d.]+)\s*\n"
    r"\s*FROM\s+public\.occupational_profiles\s+WHERE\s+nombre\s*=\s*'([^']+)'",
    re.MULTILINE,
)


def _parse_patterns(sql_text: str) -> list[_Pattern]:
    results: list[_Pattern] = []
    for m in _INSERT_RE.finditer(sql_text):
        patron, confianza_str, perfil = m.group(1), m.group(2), m.group(3)
        results.append(_Pattern(patron=patron, perfil=perfil, confianza=float(confianza_str)))
    return results


# ---------------------------------------------------------------------------
# ILIKE helper (PostgreSQL semantics: case-insensitive, % = .*)
# ---------------------------------------------------------------------------

def _ilike(text: str, pattern: str) -> bool:
    """Simulate PostgreSQL ILIKE: % matches any sequence, _ matches one character."""
    result = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == '\\' and i + 1 < len(pattern):
            result.append(re.escape(pattern[i + 1]))
            i += 2
        elif c == '%':
            result.append('.*')
            i += 1
        elif c == '_':
            result.append('.')
            i += 1
        else:
            result.append(re.escape(c))
            i += 1
    return bool(re.fullmatch(''.join(result), text, re.IGNORECASE))


def _best_match(title: str, catalog: list[_Pattern]) -> _Pattern | None:
    winner: _Pattern | None = None
    for p in catalog:
        if _ilike(title, p.patron):
            if winner is None or p.confianza > winner.confianza:
                winner = p
    return winner


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _run(conn, sql: str, params=None) -> list[tuple]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in cur.fetchall()]


def _fetch_active_titles(conn) -> list[tuple[str, str]]:
    """Return (title, description) for all active vacantes."""
    rows_tables = _run(
        conn,
        "SELECT table_name FROM information_schema.tables"
        " WHERE table_schema = 'public'"
        "   AND table_name IN ('empleos', 'jobs')",
    )
    existing = {r[0] for r in rows_tables}

    parts: list[str] = []
    if "empleos" in existing:
        parts.append(
            "SELECT COALESCE(titulo,'') AS title,"
            "       TRIM(COALESCE(descripcion,'') || ' ' ||"
            "            COALESCE(responsabilidades,'') || ' ' ||"
            "            COALESCE(requisitos,'')) AS description"
            " FROM empleos"
            " WHERE COALESCE(activo, TRUE) = TRUE"
        )
    if "jobs" in existing:
        parts.append(
            "SELECT COALESCE(title,'') AS title,"
            "       TRIM(COALESCE(description,'') || ' ' ||"
            "            COALESCE(responsibilities,'') || ' ' ||"
            "            COALESCE(requirements,'')) AS description"
            " FROM jobs"
            " WHERE COALESCE(activo, TRUE) = TRUE"
        )

    if not parts:
        print("  ADVERTENCIA: no se encontraron tablas de vacantes (empleos / jobs).")
        return []

    sql = " UNION ALL ".join(f"({p})" for p in parts)
    return _run(conn, sql)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("Mode: read-only")
    print("=" * 70)
    print("Simulación de patrones — Migración 035 (Educación Infantil)")
    print("=" * 70)

    # 1. Parse migration
    if not _MIGRATION_PATH.exists():
        print(f"ERROR: migración no encontrada en {_MIGRATION_PATH}")
        sys.exit(1)
    catalog = _parse_patterns(_MIGRATION_PATH.read_text(encoding="utf-8"))
    profiles_seen = sorted({p.perfil for p in catalog})
    print(f"\nPatrones parseados : {len(catalog)}")
    print(f"Perfiles distintos : {len(profiles_seen)}")

    # 2. Connect and load titles
    conn = connect()
    conn.set_session(readonly=True)
    try:
        print("\nCargando vacantes activas…")
        vacantes = _fetch_active_titles(conn)
        print(f"Vacantes totales   : {len(vacantes)}")

        # 3. Apply patterns
        matched_by_profile: dict[str, list[str]] = defaultdict(list)
        false_positives: list[tuple[str, str, str]] = []  # (perfil, title, domain)

        for title, description in vacantes:
            winner = _best_match(title, catalog)
            if winner is None:
                continue
            matched_by_profile[winner.perfil].append(title)
            domain = _infer_domain(f"{title} {description}")
            if domain != "education":
                false_positives.append((winner.perfil, title, domain or "unknown"))

        # 4. Report by profile
        total_matched = sum(len(v) for v in matched_by_profile.values())
        print(f"Vacantes con match : {total_matched} / {len(vacantes)}")
        print()

        # Group profiles by family (parse order preserved in catalog)
        # Build family → profiles mapping in insertion order
        family_order: dict[str, list[str]] = {}
        seen_profiles: set[str] = set()
        # Extract family from SQL comments (heuristic: profile order)
        # Since we don't store family in catalog, use INSERT order groups
        profile_order = []
        for p in catalog:
            if p.perfil not in seen_profiles:
                profile_order.append(p.perfil)
                seen_profiles.add(p.perfil)

        for perfil in profile_order:
            titles = matched_by_profile.get(perfil, [])
            count = len(titles)
            examples = titles[:_EXAMPLES_PER_PROFILE]
            print(f"  {perfil:<45}  {count:>4} vacantes")
            for t in examples:
                print(f"    · {t}")
            if not titles:
                print("    (sin coincidencias)")
            print()

        # 5. False positives
        print("─" * 70)
        print(f"[Falsos positivos potenciales — dominio != education]")
        if not false_positives:
            print("  Ninguno detectado.")
        else:
            print(f"  {'Perfil':<42} {'Título':<35} {'Dominio'}")
            print(f"  {'─'*42} {'─'*35} {'─'*12}")
            for perfil, title, domain in false_positives[:50]:
                print(f"  {perfil:<42} {title[:35]:<35} {domain}")
            if len(false_positives) > 50:
                print(f"  … y {len(false_positives) - 50} más.")

        print()
        print("=" * 70)
        print("Simulación completada. Sin escrituras realizadas.")

    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
