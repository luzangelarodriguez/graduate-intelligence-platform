"""
Diagnóstico: brechas antes y después de los cambios de calibración de skills.

Muestra, para los programas 109, 13 y 151 (y opcionalmente los que se pasen por
argumento), las brechas y la cobertura con el algoritmo ANTERIOR (threshold 15 %,
sin equivalencias, sin asignaturas) y el NUEVO (threshold 5 %, equivalencias,
asignaturas incluidas).

Uso:
    python scripts/diag_brechas_antes_despues.py [program_id ...]
    # sin argumentos usa 109 13 151

Requiere DATABASE_URL o RAILWAY_DATABASE_URL en el entorno.
Solo lectura (readonly=True).
"""
from __future__ import annotations

import getpass
import math
import os
import sys
from pathlib import Path

# ── repo root en el path ────────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg2
import psycopg2.extras

from backend.database_config import get_connection_parameters

# ── Importa la lógica actualizada ──────────────────────────────────────────────
from api.skills_analysis_logic import (
    HARD_CAP,
    SOFT_MIN,
    canonical_key,
    cross_analyze,
    frequency_threshold,
    process_job_skill_rows,
)

DEFAULT_PROGRAMS = [109, 13, 151]

# ── SQL ─────────────────────────────────────────────────────────────────────────
_SQL_MARKET_SKILLS = """
    WITH latest_runs AS (
        SELECT especializacion_id, MAX(run_id) AS run_id
        FROM ml_program_job_matches
        GROUP BY especializacion_id
    ),
    ranked AS (
        SELECT m.id AS match_id,
               m.especializacion_id,
               m.empleo_id,
               m.skills_empleo,
               m.relevance_label,
               RANK() OVER (
                   PARTITION BY m.especializacion_id, m.empleo_id
                   ORDER BY m.score_match DESC
               ) AS rnk
        FROM ml_program_job_matches m
        JOIN latest_runs lr
          ON lr.especializacion_id = m.especializacion_id
         AND lr.run_id = m.run_id
        WHERE m.relevance_label IN ('high', 'medium')
          AND jsonb_array_length(m.skills_en_comun) >= 2
    ),
    market_sample AS (SELECT * FROM ranked WHERE rnk = 1),
    exploded AS (
        SELECT m.match_id, se.skill_text AS skill
        FROM market_sample m,
             jsonb_array_elements_text(m.skills_empleo) AS se(skill_text)
        WHERE m.especializacion_id = %s
    )
    SELECT match_id, skill FROM exploded
"""

_SQL_PROG_SKILLS = """
    SELECT COALESCE(ms.skill_normalized, ms.skill_original) AS skill_name,
           COUNT(*) AS cobertura,
           ARRAY_REMOVE(ARRAY_AGG(DISTINCT m.asignatura), NULL) AS asignaturas
    FROM microcurriculo_skills ms
    JOIN microcurriculos m ON m.id = ms.microcurriculo_id
    WHERE m.specialization_id = %s
      AND COALESCE(ms.skill_normalized, ms.skill_original) IS NOT NULL
    GROUP BY COALESCE(ms.skill_normalized, ms.skill_original)
    ORDER BY cobertura DESC
"""

_SQL_PROGRAM_NAME = "SELECT nombre FROM especializaciones WHERE id = %s"


# ── Algoritmo ANTERIOR (15 %, sin equivalencias, sin asignaturas) ───────────────

def _old_frequency_threshold(n_matches: int) -> int:
    return max(2, math.ceil(0.15 * n_matches))


def _old_process(rows: list[dict]) -> tuple[list[dict], int]:
    from api.skills_analysis_logic import (
        RUIDO_SIEMPRE,
        norm,
        norm_match,
        subsume_job_skills,
    )
    from api.skill_aliases import SKILL_ALIASES as _CURRENT_ALIASES

    # Reproduce el comportamiento anterior: sin EQUIVALENCIAS, threshold 15 %
    # (sin la lista de SQL, kpi→metricas, etc. — usamos SINONIMOS originales
    # que ya existían, solo excluimos las nuevas entradas de SKILL_ALIASES).
    _OLD_ALIASES: dict[str, str] = {
        "reportes": "reporte",
        "dashboard": "dashboard",
        "analista de datos": "analisis de datos",
    }

    def old_canonical(skill: str) -> str:
        from api.skills_analysis_logic import SINONIMOS, _depluralize, _QUALIFIER_RE
        import re, unicodedata
        text = unicodedata.normalize("NFD", skill.lower())
        text = "".join(c for c in text if unicodedata.category(c) != "Mn")
        text = re.sub(r"[-._]+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        text = _QUALIFIER_RE.sub("", text)
        text = re.sub(r"\s+", " ", text).strip()
        text = " ".join(_depluralize(w) for w in text.split())
        # old SINONIMOS included kpis→metricas, indicadores→metricas
        old_sinonimos = {
            "mercadeo": "marketing",
            "redes sociales": "social media",
            "e commerce": "e commerce",
            "ecommerce": "e commerce",
            "comercio electronico": "e commerce",
            "indicadores": "metricas",
            "kpis": "metricas",
        }
        text = old_sinonimos.get(text, text)
        return _OLD_ALIASES.get(text, text)

    jobs: dict[str, list[str]] = {}
    for row in rows:
        mid = str(row["match_id"])
        skill = row.get("skill") or ""
        if skill and "skillmatch" not in skill.lower():
            jobs.setdefault(mid, []).append(skill)

    n_matches = len(jobs)
    threshold = _old_frequency_threshold(n_matches)
    freq: dict[str, int] = {}
    for job_skills_raw in jobs.values():
        job_skills = subsume_job_skills(job_skills_raw)
        seen: set[str] = set()
        for skill in job_skills:
            if norm(skill) in RUIDO_SIEMPRE:
                continue
            key = old_canonical(skill)
            if key in seen:
                continue
            seen.add(key)
            freq[key] = freq.get(key, 0) + 1

    display: dict[str, str] = {}
    for row in rows:
        skill = row.get("skill") or ""
        if not skill or "skillmatch" in skill.lower():
            continue
        key = old_canonical(skill)
        if key not in display:
            display[key] = _OLD_ALIASES.get(norm_match(skill), skill)

    candidates = sorted(
        [{"skill": display[k], "frecuencia": v}
         for k, v in freq.items() if v >= threshold and k in display],
        key=lambda x: -x["frecuencia"],
    )
    return candidates[:HARD_CAP], n_matches


def _connect() -> psycopg2.extensions.connection:
    db_url = os.environ.get("DATABASE_URL") or os.environ.get("RAILWAY_DATABASE_URL")
    if not db_url:
        db_url = getpass.getpass("DATABASE_URL: ")
        os.environ["DATABASE_URL"] = db_url
    cfg = get_connection_parameters()
    allowed = {"host", "port", "dbname", "user", "password", "sslmode", "connect_timeout"}
    kwargs = {k: v for k, v in cfg.items() if k in allowed}
    conn = psycopg2.connect(**kwargs, cursor_factory=psycopg2.extras.RealDictCursor)
    conn.set_session(readonly=True)
    return conn


def analyze_program(conn, program_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute(_SQL_PROGRAM_NAME, (program_id,))
        row = cur.fetchone()
        nombre = row["nombre"] if row else f"Programa {program_id}"

        cur.execute(_SQL_MARKET_SKILLS, (program_id,))
        raw_rows = [dict(r) for r in cur.fetchall()]

        cur.execute(_SQL_PROG_SKILLS, (program_id,))
        prog_rows = [dict(r) for r in cur.fetchall()]

    skills_programa_base = [
        {
            "skill":       r["skill_name"],
            "asignaturas": list(r["asignaturas"]) if r["asignaturas"] else [],
            "cobertura":   len(list(r["asignaturas"])) if r["asignaturas"] else 1,
        }
        for r in prog_rows if r["skill_name"]
    ]

    # ── ANTES ──────────────────────────────────────────────────────────────────
    old_market, n_before = _old_process(raw_rows)
    old_analysis = cross_analyze(old_market, skills_programa_base, n_before)

    # ── DESPUÉS ────────────────────────────────────────────────────────────────
    new_market, n_after = process_job_skill_rows(
        [{"match_id": r["match_id"], "skill": r["skill"]} for r in raw_rows]
    )
    # Add asignaturas (new behavior)
    skills_programa_new = list(skills_programa_base)
    existing_keys = {canonical_key(s["skill"]) for s in skills_programa_new}
    for r in prog_rows:
        for asig in (r["asignaturas"] or []):
            if asig and canonical_key(asig) not in existing_keys:
                skills_programa_new.append({"skill": asig, "asignaturas": [asig], "cobertura": 1})
                existing_keys.add(canonical_key(asig))

    new_market_plain = [{"skill": s["skill"], "frecuencia": s["frecuencia"]} for s in new_market]
    new_analysis = cross_analyze(new_market_plain, skills_programa_new, n_after)

    # ── Imprimir ───────────────────────────────────────────────────────────────
    sep = "─" * 70
    print(f"\n{sep}")
    print(f"Programa {program_id}: {nombre}")
    print(sep)
    print(f"{'':30s}  {'ANTES':>8}  {'DESPUÉS':>8}")
    print(f"{'Skills de mercado':30s}  {len(old_market):>8}  {len(new_market):>8}")
    print(f"{'Fortalezas':30s}  {len(old_analysis['fortalezas']):>8}  {len(new_analysis['fortalezas']):>8}")
    print(f"{'Brechas':30s}  {len(old_analysis['brechas']):>8}  {len(new_analysis['brechas']):>8}")
    print(f"{'Cobertura %':30s}  {old_analysis['cobertura_pct']:>8.1f}  {new_analysis['cobertura_pct']:>8.1f}")
    print(f"{'Transversales':30s}  {len(old_analysis['transversales']):>8}  {len(new_analysis['transversales']):>8}")
    print(f"{'Vacantes en muestra':30s}  {n_before:>8}  {n_after:>8}")

    old_brecha_names = {s["skill"].lower() for s in old_analysis["brechas"]}
    new_brecha_names = {s["skill"].lower() for s in new_analysis["brechas"]}
    resolved = old_brecha_names - new_brecha_names
    new_gaps = new_brecha_names - old_brecha_names

    if resolved:
        print(f"\n  Brechas resueltas ({len(resolved)}):")
        for s in sorted(resolved):
            print(f"    - {s}")
    if new_gaps:
        print(f"\n  Brechas nuevas ({len(new_gaps)}):")
        for s in sorted(new_gaps):
            print(f"    + {s}")

    print(f"\n  Top brechas DESPUÉS (hasta 10):")
    for b in new_analysis["brechas"][:10]:
        print(f"    {b['skill']:40s}  {b['frecuencia_mercado']:>3} vacantes")


def main() -> None:
    print("Mode: read-only")
    ids = [int(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else DEFAULT_PROGRAMS
    conn = _connect()
    try:
        for pid in ids:
            analyze_program(conn, pid)
    finally:
        conn.close()
    print("\nDiagnóstico completado.")


if __name__ == "__main__":
    main()
