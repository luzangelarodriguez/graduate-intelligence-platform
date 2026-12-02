#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — simulación de patrones de una migración.

Uso:
    python scripts/diag/simular_perfiles.py --migration 036
    python scripts/diag/simular_perfiles.py --migration 037
    python scripts/diag/simular_perfiles.py --migration 035 --dominio education

Busca database/migrations/<NNN>_*.sql, parsea los patrones e INSERT de
job_profile_mappings y los evalúa con ILIKE contra los títulos de las
vacantes activas en la base de datos. Muestra:

  1) Por perfil: cuántas vacantes coinciden y 5 títulos de ejemplo.
  2) Lista aparte de coincidencias cuyo título NO pertenece al dominio
     esperado (posibles falsos positivos).

Dominio esperado por defecto:
  035 → education
  036 → finanzas
  037 → sst
  Cualquier otro número → se requiere --dominio explícito.

La conexión se fuerza en modo solo lectura (readonly=True).
Ningún INSERT / UPDATE / DELETE / DDL es posible.
"""
from __future__ import annotations

import argparse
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

_MIGRATIONS_DIR = ROOT_DIR / "database" / "migrations"
_EXAMPLES_PER_PROFILE = 5

_DEFAULT_DOMAIN: dict[str, str] = {
    "035": "education",
    "036": "finanzas",
    "037": "sst",
}


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------

class _Pattern(NamedTuple):
    patron: str
    perfil: str
    confianza: float


# ---------------------------------------------------------------------------
# Migration discovery
# ---------------------------------------------------------------------------

def _find_migration(migration_num: str) -> Path:
    """Return path to database/migrations/<NNN>_*.sql or raise SystemExit."""
    candidates = sorted(_MIGRATIONS_DIR.glob(f"{migration_num}_*.sql"))
    if not candidates:
        print(
            f"ERROR: no se encontró ningún archivo en "
            f"{_MIGRATIONS_DIR} que coincida con {migration_num}_*.sql",
            file=sys.stderr,
        )
        sys.exit(1)
    return candidates[0]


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
    p = argparse.ArgumentParser(
        description="Simulación SOLO LECTURA de patrones de una migración.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--migration",
        required=True,
        metavar="NNN",
        help="Número de migración de 3 dígitos (p. ej. 036). "
             "Busca database/migrations/<NNN>_*.sql.",
    )
    p.add_argument(
        "--dominio",
        default=None,
        metavar="DOMINIO",
        help=(
            "Dominio esperado para detectar falsos positivos "
            "(default: education para 035, finanzas para 036, sst para 037)."
        ),
    )
    args = p.parse_args()

    migration_num = args.migration.strip().zfill(3)
    migration_path = _find_migration(migration_num)

    expected_domain = args.dominio or _DEFAULT_DOMAIN.get(migration_num)
    if not expected_domain:
        print(
            f"ERROR: --dominio es obligatorio para la migración {migration_num} "
            f"(no hay dominio por defecto definido).",
            file=sys.stderr,
        )
        sys.exit(1)

    print("Mode: read-only")
    print("=" * 70)
    print(f"Simulación de patrones — Migración {migration_num} ({migration_path.name})")
    print(f"Dominio esperado     : {expected_domain}")
    print("=" * 70)

    # 1. Parse migration
    catalog = _parse_patterns(migration_path.read_text(encoding="utf-8"))
    profiles_seen = sorted({p.perfil for p in catalog})
    print(f"\nPatrones parseados : {len(catalog)}")
    print(f"Perfiles distintos : {len(profiles_seen)}")

    if not catalog:
        print("ADVERTENCIA: no se encontraron patrones en la migración.")
        sys.exit(0)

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
            if domain != expected_domain:
                false_positives.append((winner.perfil, title, domain or "unknown"))

        # 4. Report by profile
        total_matched = sum(len(v) for v in matched_by_profile.values())
        print(f"Vacantes con match : {total_matched} / {len(vacantes)}")
        print()

        # Build profile order from catalog insertion order
        seen_profiles: set[str] = set()
        profile_order: list[str] = []
        for pat in catalog:
            if pat.perfil not in seen_profiles:
                profile_order.append(pat.perfil)
                seen_profiles.add(pat.perfil)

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
        print(f"[Falsos positivos potenciales — dominio != {expected_domain}]")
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
