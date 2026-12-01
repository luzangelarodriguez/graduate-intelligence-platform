#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — dominio education, vacantes del programa 148.

Uso:
    python scripts/diag/diag_education_skills.py

Imprime:
  1) Vacantes del dominio education con texto de descripción y longitud promedio.
  2) Vacantes con al menos una skill extraída por extract_skills_by_lookup.
  3) Top 40 skills más frecuentes extraídas de esas vacantes.
  4) Skills del keep_skills_148.txt que aparecen en alguna vacante, con conteo.
  5) Top 30 palabras/frases en títulos y descripciones que NO están en
     SKILLS_LOOKUP, como candidatas a vocabulario.

La conexión se fuerza en modo solo lectura (readonly=True).
Ningún INSERT / UPDATE / DELETE / DDL es posible.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import List, Tuple

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

from ml.academic_relevance_engine import (  # noqa: E402
    SKILLS_LOOKUP,
    _infer_domain,
    _normalize,
    clean_job_text,
    connect,
    extract_skills_by_lookup,
)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_KEEP_FILE = ROOT_DIR / "scripts" / "ingesta" / "keep_skills_148.txt"

# ---------------------------------------------------------------------------
# Spanish stopwords (minimal — just very high-frequency function words)
# ---------------------------------------------------------------------------

_STOPWORDS = {
    "de", "la", "el", "en", "y", "a", "los", "del", "las", "un", "una",
    "con", "por", "para", "se", "al", "su", "es", "que", "no", "lo",
    "como", "o", "si", "mi", "me", "te", "le", "les", "nos", "sus",
    "más", "mas", "pero", "ni", "ya", "muy", "bien", "puede", "ser",
    "hacer", "tiene", "trabajo", "empresa", "cargo", "área", "area",
    "buscamos", "persona", "requisitos", "ofrecemos", "funciones",
    "formacion", "años", "ano", "conocimiento", "conocimientos",
    "manejo", "nivel", "experiencia", "habilidades", "capacidad",
    "minimo", "mínimo", "deseable", "requerido", "requerida",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(conn, sql: str, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        return [tuple(r.values()) if isinstance(r, dict) else tuple(r) for r in cur.fetchall()]


def _load_keep_skills() -> List[str]:
    if not _KEEP_FILE.exists():
        print(f"  ADVERTENCIA: keep_skills_148.txt no encontrado en {_KEEP_FILE}")
        return []
    lines = [ln.strip() for ln in _KEEP_FILE.read_text(encoding="utf-8").splitlines()]
    return [ln for ln in lines if ln]


def _fetch_education_vacantes(conn) -> List[Tuple[str, str]]:
    """Return (title, description) for all active vacantes inferred as 'education'."""
    rows_tables = _run(
        conn,
        "SELECT table_name FROM information_schema.tables"
        " WHERE table_schema = 'public'"
        "   AND table_name IN ('empleos', 'jobs')",
    )
    existing = {r[0] for r in rows_tables}

    parts: List[str] = []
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
    rows = _run(conn, sql)

    result = []
    for title, description in rows:
        combined = f"{title} {description}"
        if _infer_domain(combined) == "education":
            result.append((title, description))
    return result


def _vocab_candidates(
    vacantes: List[Tuple[str, str]],
    top_n: int = 30,
) -> List[Tuple[str, int]]:
    """Top N unigrams/bigrams in titles+descriptions not covered by SKILLS_LOOKUP."""
    skills_norm = {_normalize(s) for s in SKILLS_LOOKUP}
    # Build set of all individual tokens that appear inside any skill phrase
    skill_tokens: set = set()
    for s in skills_norm:
        skill_tokens.update(s.split())

    counter: Counter = Counter()
    for title, description in vacantes:
        tokens = [
            t for t in _normalize(f"{title} {description}").split()
            if len(t) >= 3 and t not in _STOPWORDS
        ]
        # Unigrams
        for t in tokens:
            if t not in skill_tokens:
                counter[t] += 1
        # Bigrams
        for i in range(len(tokens) - 1):
            bigram = f"{tokens[i]} {tokens[i+1]}"
            if bigram not in skills_norm:
                # only emit bigram if neither token is in skills_norm as unigram
                if bigram not in skill_tokens:
                    counter[bigram] += 1

    return counter.most_common(top_n)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Diagnóstico de solo lectura — dominio education, vacantes programa 148.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.parse_args()

    print("Mode: read-only")
    print("=" * 70)
    print("Diagnóstico educación — vacantes & skills del programa 148")
    print("=" * 70)

    keep_skills = _load_keep_skills()

    conn = connect()
    conn.set_session(readonly=True)
    try:
        # ── Fetch education vacantes ─────────────────────────────────────────
        print("\nCargando vacantes del dominio 'education'…")
        vacantes = _fetch_education_vacantes(conn)
        print(f"  Vacantes education encontradas: {len(vacantes)}")

        # ── 1) Conteo con texto de descripción y longitud promedio ───────────
        print("\n[1] Vacantes con texto de descripción:")
        with_desc = [(t, d) for t, d in vacantes if d.strip()]
        avg_len = (
            sum(len(d) for _, d in with_desc) / len(with_desc)
            if with_desc else 0.0
        )
        print(f"  Con descripción: {len(with_desc)} / {len(vacantes)}")
        print(f"  Longitud promedio de descripción: {avg_len:.0f} caracteres")

        # ── 2) Vacantes con al menos una skill ───────────────────────────────
        print("\n[2] Vacantes con al menos una skill (extract_skills_by_lookup):")
        with_skill = [
            (t, d)
            for t, d in vacantes
            if extract_skills_by_lookup(f"{t} {clean_job_text(d)}")
        ]
        print(f"  Con ≥1 skill: {len(with_skill)} / {len(vacantes)}")
        pct = len(with_skill) / len(vacantes) * 100 if vacantes else 0
        print(f"  Cobertura: {pct:.1f}%%")

        # ── 3) Top 40 skills más frecuentes ─────────────────────────────────
        print("\n[3] Top 40 skills más frecuentes en vacantes education:")
        skill_counter: Counter = Counter()
        for t, d in vacantes:
            for s in extract_skills_by_lookup(f"{t} {clean_job_text(d)}"):
                skill_counter[s] += 1
        for rank, (skill, cnt) in enumerate(skill_counter.most_common(40), 1):
            print(f"  {rank:>2}. {skill:<50}  {cnt:>4} vacantes")

        # ── 4) Skills de keep_skills_148.txt que aparecen en vacantes ────────
        print(f"\n[4] Skills de keep_skills_148.txt ({len(keep_skills)}) presentes en vacantes:")
        keep_norm = {_normalize(s): s for s in keep_skills}
        keep_counter: Counter = Counter()
        for t, d in vacantes:
            found = extract_skills_by_lookup(f"{t} {clean_job_text(d)}")
            found_norm = {_normalize(s) for s in found}
            for kn in keep_norm:
                if kn in found_norm:
                    keep_counter[kn] += 1

        present = [(keep_norm[kn], keep_counter[kn]) for kn in keep_norm if keep_counter[kn] > 0]
        absent  = [keep_norm[kn] for kn in keep_norm if keep_counter[kn] == 0]
        present.sort(key=lambda x: -x[1])

        print(f"  Presentes: {len(present)} / {len(keep_skills)}")
        for skill, cnt in present:
            print(f"    {skill:<50}  {cnt:>4} vacantes")
        if absent:
            print(f"\n  Ausentes ({len(absent)}):")
            for skill in sorted(absent):
                print(f"    - {skill}")

        # ── 5) Top 30 palabras/frases no cubiertas por SKILLS_LOOKUP ─────────
        print("\n[5] Top 30 candidatos a vocabulario (NO en SKILLS_LOOKUP):")
        candidates = _vocab_candidates(vacantes, top_n=30)
        for rank, (term, cnt) in enumerate(candidates, 1):
            print(f"  {rank:>2}. {term:<50}  {cnt:>4}")

        print("\n" + "=" * 70)
        print("Diagnóstico completado. Sin escrituras realizadas.")

    finally:
        conn.rollback()
        conn.close()


if __name__ == "__main__":
    main()
