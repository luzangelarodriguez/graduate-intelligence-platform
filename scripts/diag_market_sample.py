#!/usr/bin/env python3
"""
Diagnóstico de muestra de mercado (market_sample).

Compara, por programa, el tamaño de la muestra ANTES y DESPUÉS del filtro
  AND m.relevance_label IN ('high','medium')
  AND jsonb_array_length(m.skills_en_comun) >= 2

Para el programa 151 muestra 10 vacantes que PASAN y 10 que QUEDAN FUERA.

Uso:
    python scripts/diag_market_sample.py [--program-id 151]

Solo lectura — no modifica la base de datos.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

import psycopg2
import psycopg2.extras
from backend.database_config import get_connection_parameters

# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SQL_SUMMARY = """
WITH latest_runs AS (
    SELECT especializacion_id, MAX(run_id) AS run_id
    FROM ml_program_job_matches
    GROUP BY especializacion_id
),
all_matches AS (
    SELECT
        m.especializacion_id,
        m.empleo_id,
        m.relevance_label,
        jsonb_array_length(m.skills_en_comun) AS n_skills,
        RANK() OVER (
            PARTITION BY m.empleo_id
            ORDER BY m.role_alignment DESC
        ) AS rnk
    FROM ml_program_job_matches m
    JOIN latest_runs lr
      ON lr.especializacion_id = m.especializacion_id
     AND lr.run_id = m.run_id
    JOIN jobs j ON j.id::text = m.empleo_id
    WHERE m.role_alignment IS NOT NULL
      AND m.empleo_id IS NOT NULL
      AND COALESCE(j.activo, TRUE) = TRUE
),
rank1 AS (
    SELECT * FROM all_matches WHERE rnk = 1
)
SELECT
    e.id                                            AS program_id,
    e.nombre                                        AS nombre,
    COUNT(*)                                        AS total_actual,
    COUNT(*) FILTER (
        WHERE r.relevance_label IN ('high','medium')
          AND r.n_skills >= 2
    )                                               AS total_filtrado,
    COUNT(*) FILTER (WHERE r.relevance_label = 'high')   AS n_high,
    COUNT(*) FILTER (WHERE r.relevance_label = 'medium') AS n_medium,
    COUNT(*) FILTER (WHERE r.relevance_label = 'low')    AS n_low
FROM rank1 r
JOIN especializaciones e ON e.id = r.especializacion_id
{where_clause}
GROUP BY e.id, e.nombre
ORDER BY e.id
"""

_SQL_SAMPLE_PASS = """
WITH latest_runs AS (
    SELECT especializacion_id, MAX(run_id) AS run_id
    FROM ml_program_job_matches
    GROUP BY especializacion_id
),
ranked AS (
    SELECT
        j.title,
        m.relevance_label,
        jsonb_array_length(m.skills_en_comun) AS n_skills,
        RANK() OVER (
            PARTITION BY m.empleo_id
            ORDER BY m.role_alignment DESC
        ) AS rnk
    FROM ml_program_job_matches m
    JOIN latest_runs lr
      ON lr.especializacion_id = m.especializacion_id
     AND lr.run_id = m.run_id
    JOIN jobs j ON j.id::text = m.empleo_id
    WHERE m.especializacion_id = %(prog_id)s
      AND m.role_alignment IS NOT NULL
      AND m.empleo_id IS NOT NULL
      AND COALESCE(j.activo, TRUE) = TRUE
      AND m.relevance_label IN ('high','medium')
      AND jsonb_array_length(m.skills_en_comun) >= 2
)
SELECT title, relevance_label, n_skills
FROM ranked WHERE rnk = 1
ORDER BY relevance_label DESC, n_skills DESC
LIMIT 10
"""

_SQL_SAMPLE_FAIL = """
WITH latest_runs AS (
    SELECT especializacion_id, MAX(run_id) AS run_id
    FROM ml_program_job_matches
    GROUP BY especializacion_id
),
ranked AS (
    SELECT
        j.title,
        m.relevance_label,
        jsonb_array_length(m.skills_en_comun) AS n_skills,
        RANK() OVER (
            PARTITION BY m.empleo_id
            ORDER BY m.role_alignment DESC
        ) AS rnk
    FROM ml_program_job_matches m
    JOIN latest_runs lr
      ON lr.especializacion_id = m.especializacion_id
     AND lr.run_id = m.run_id
    JOIN jobs j ON j.id::text = m.empleo_id
    WHERE m.especializacion_id = %(prog_id)s
      AND m.role_alignment IS NOT NULL
      AND m.empleo_id IS NOT NULL
      AND COALESCE(j.activo, TRUE) = TRUE
      AND NOT (m.relevance_label IN ('high','medium')
               AND jsonb_array_length(m.skills_en_comun) >= 2)
)
SELECT title, relevance_label, n_skills
FROM ranked WHERE rnk = 1
ORDER BY m.role_alignment DESC
LIMIT 10
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program-id", type=int, default=None,
                        help="Si se especifica, filtra solo ese programa")
    args = parser.parse_args()

    print("Mode: read-only")

    cfg = get_connection_parameters()
    conn = psycopg2.connect(
        host=str(cfg["host"]),
        port=int(cfg["port"]),
        dbname=str(cfg["database"]),
        user=str(cfg["user"]),
        password=str(cfg["password"]),
        sslmode=str(cfg["sslmode"]),
        connect_timeout=int(cfg["connect_timeout"]),
        cursor_factory=psycopg2.extras.RealDictCursor,
    )
    conn.set_session(readonly=True)

    try:
        with conn.cursor() as cur:
            # ── Tabla resumen ──────────────────────────────────────────────
            where = "WHERE e.id = %(prog_id)s" if args.program_id else ""
            params = {"prog_id": args.program_id} if args.program_id else {}
            cur.execute(_SQL_SUMMARY.format(where_clause=where), params)
            rows = cur.fetchall()

            print()
            print(f"{'ID':>4}  {'Programa':<40}  {'Actual':>6}  {'Filtrado':>8}  {'High':>4}  {'Med':>4}  {'Low':>4}")
            print("-" * 80)
            for r in rows:
                nombre = (r["nombre"] or "")[:40]
                print(
                    f"{r['program_id']:>4}  {nombre:<40}  "
                    f"{r['total_actual']:>6}  {r['total_filtrado']:>8}  "
                    f"{r['n_high']:>4}  {r['n_medium']:>4}  {r['n_low']:>4}"
                )

            # ── Detalle programa 151 ───────────────────────────────────────
            focus = args.program_id or 151
            print()
            print(f"── Programa {focus}: vacantes que PASAN el filtro (top 10) ──")
            cur.execute(_SQL_SAMPLE_PASS, {"prog_id": focus})
            for r in cur.fetchall():
                print(f"  [{r['relevance_label']:6}  {r['n_skills']:2} skills]  {r['title']}")

            print()
            print(f"── Programa {focus}: vacantes que QUEDAN FUERA (top 10) ──")

            # Workaround: _SQL_SAMPLE_FAIL references m.role_alignment in ORDER BY
            # outside CTE — fix by inlining order inside CTE
            sql_fail_fixed = _SQL_SAMPLE_FAIL.replace(
                "ORDER BY m.role_alignment DESC", "ORDER BY n_skills DESC, relevance_label"
            )
            cur.execute(sql_fail_fixed, {"prog_id": focus})
            for r in cur.fetchall():
                print(f"  [{r['relevance_label']:6}  {r['n_skills']:2} skills]  {r['title']}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
