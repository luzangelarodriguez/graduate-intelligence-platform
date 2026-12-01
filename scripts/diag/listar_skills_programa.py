#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — lista las skills de un programa.

Uso:
    python scripts/diag/listar_skills_programa.py --program-id 149

Variables de entorno:
    RAILWAY_DATABASE_URL   Conexión BD (obligatorio)
    DIAG_PROGRAM_ID        Alternativa a --program-id (ej. desde workflow)

Consulta sobre microcurriculo_skills ms JOIN microcurriculos m
ON m.id = ms.microcurriculo_id WHERE m.specialization_id = <program_id>.

Salida:
  1. Totales: filas, asignaturas distintas, skills distintas.
  2. Skills distintas ordenadas por frecuencia desc, luego alfabético:
       "Nx skill | tipo_skill | k asignaturas"
  3. Por asignatura: id, nombre y conteo de skills.

Ningún INSERT / UPDATE / DELETE / DDL se ejecuta.
La conexión se fuerza en modo solo lectura (readonly=True).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

from ml.academic_relevance_engine import connect  # noqa: E402


# ---------------------------------------------------------------------------
# Normalización (strip diacritics, lowercase, collapse whitespace)
# ---------------------------------------------------------------------------

def _norm(text: Any) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text).lower())
    return re.sub(
        r"\s+", " ", "".join(c for c in nfkd if not unicodedata.combining(c))
    ).strip()


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SQL = """
SELECT
    ms.id               AS ms_id,
    ms.skill_normalized,
    ms.tipo_skill,
    m.id                AS microcurriculo_id,
    m.asignatura
FROM microcurriculo_skills ms
JOIN microcurriculos m ON m.id = ms.microcurriculo_id
WHERE m.specialization_id = %s
ORDER BY ms.skill_normalized, m.asignatura
"""


def build_query() -> str:
    """Return the parametrised SELECT for unit testing."""
    return _SQL.strip()


def fetch_rows(conn, program_id: int) -> list[dict]:
    """Execute the query and return rows as dicts. Handles both cursor types."""
    with conn.cursor() as cur:
        cur.execute(_SQL, (program_id,))
        raw = cur.fetchall()
    if not raw:
        return []
    if hasattr(raw[0], "keys"):
        return [dict(r) for r in raw]
    cols = [desc[0] for desc in cur.description]
    return [dict(zip(cols, row)) for row in raw]


# ---------------------------------------------------------------------------
# Report builders (pure, testeable)
# ---------------------------------------------------------------------------

def build_skill_summary(rows: list[dict]) -> list[tuple[int, str, str, int]]:
    """Return list of (count, skill_normalized, tipo_skill, n_asignaturas) sorted."""
    freq: Counter[tuple[str, str]] = Counter()
    per_skill_asig: dict[tuple[str, str], set] = defaultdict(set)

    for r in rows:
        skill = _norm(r.get("skill_normalized") or "")
        tipo = _norm(r.get("tipo_skill") or "—")
        asig = _norm(r.get("asignatura") or "")
        if skill:
            freq[(skill, tipo)] += 1
            per_skill_asig[(skill, tipo)].add(asig)

    result = [
        (cnt, skill, tipo, len(per_skill_asig[(skill, tipo)]))
        for (skill, tipo), cnt in freq.items()
    ]
    result.sort(key=lambda t: (-t[0], t[1]))
    return result


def build_asignatura_summary(rows: list[dict]) -> list[tuple[int, str, int]]:
    """Return list of (microcurriculo_id, asignatura, n_skills) sorted by id."""
    asig_skills: dict[tuple[int, str], set] = defaultdict(set)
    for r in rows:
        mid = r.get("microcurriculo_id") or 0
        asig = str(r.get("asignatura") or "")
        skill = _norm(r.get("skill_normalized") or "")
        if skill:
            asig_skills[(mid, asig)].add(skill)

    result = [
        (mid, asig, len(skills))
        for (mid, asig), skills in asig_skills.items()
    ]
    result.sort(key=lambda t: t[0])
    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Diagnóstico de SOLO LECTURA: lista skills de un programa.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--program-id",
        type=int,
        default=int(os.environ["DIAG_PROGRAM_ID"])
        if "DIAG_PROGRAM_ID" in os.environ
        else None,
        required="DIAG_PROGRAM_ID" not in os.environ,
        help="specialization_id del programa (obligatorio).",
    )
    args = p.parse_args()
    program_id: int = args.program_id

    print("Mode: read-only")
    print("=" * 70)
    print(f"Diagnóstico skills — specialization_id = {program_id}")
    print("=" * 70)

    conn = connect()
    conn.set_session(readonly=True)
    try:
        rows = fetch_rows(conn, program_id)
    finally:
        conn.rollback()
        conn.close()

    if not rows:
        print(f"\nNo se encontraron filas para specialization_id={program_id}.")
        print("=" * 70)
        print("Diagnóstico completado. Sin escrituras realizadas.")
        return

    # ── 1. Totales ──────────────────────────────────────────────────────────
    total_filas = len(rows)
    distintas_asig = len({
        _norm(r.get("asignatura") or "")
        for r in rows
        if r.get("asignatura")
    })
    distintas_skills = len({
        _norm(r.get("skill_normalized") or "")
        for r in rows
        if r.get("skill_normalized")
    })

    print(f"\n[1] Totales")
    print(f"  Filas totales            : {total_filas}")
    print(f"  Asignaturas distintas    : {distintas_asig}")
    print(f"  Skills distintas         : {distintas_skills}")

    # ── 2. Skills distintas ─────────────────────────────────────────────────
    print(f"\n[2] Skills distintas ({distintas_skills}) — ordenadas por frecuencia desc")
    skill_summary = build_skill_summary(rows)
    for cnt, skill, tipo, n_asig in skill_summary:
        print(f"  {cnt:4d}×  {skill or '(vacío)'}  |  {tipo}  |  {n_asig} asignatura{'s' if n_asig != 1 else ''}")

    # ── 3. Por asignatura ───────────────────────────────────────────────────
    print(f"\n[3] Por asignatura ({distintas_asig})")
    asig_summary = build_asignatura_summary(rows)
    for mid, asig, n_skills in asig_summary:
        print(f"  id={mid}  {asig or '(sin nombre)'}  →  {n_skills} skill{'s' if n_skills != 1 else ''}")

    print("\n" + "=" * 70)
    print("Diagnóstico completado. Sin escrituras realizadas.")


if __name__ == "__main__":
    main()
