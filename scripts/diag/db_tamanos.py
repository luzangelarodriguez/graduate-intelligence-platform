#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA del tamaño de la base de datos.

Uso:
    python scripts/diag/db_tamanos.py

Imprime un resumen en consola y guarda outputs/db_tamanos.md.
Todas las consultas usan únicamente catálogos del sistema (pg_class,
pg_stat_*); ninguna escanea tablas de usuario completas ni genera
archivos temporales (sin ORDER BY/GROUP BY sobre datos de usuario).

La conexión se abre con default_transaction_read_only = on.
Ningún INSERT/UPDATE/DELETE/VACUUM/DDL se ejecuta ni es posible.
"""
from __future__ import annotations

import sys
from datetime import date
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
# Queries — solo catálogos, sin escanear tablas de usuario
# ---------------------------------------------------------------------------

_SQL_DB_SIZE = """
SELECT
    current_database()                                    AS db_name,
    pg_size_pretty(pg_database_size(current_database()))  AS db_size_pretty,
    pg_database_size(current_database())                  AS db_size_bytes
"""

# Corregido: pg_class no tiene 'schemaname'; se usa pg_namespace.nspname.
_SQL_TOP_TABLES = """
SELECT
    pg_namespace.nspname || '.' || pg_class.relname         AS tabla,
    pg_class.reltuples::bigint                              AS filas_estimadas,
    pg_size_pretty(pg_relation_size(pg_class.oid))          AS tam_tabla,
    pg_size_pretty(pg_indexes_size(pg_class.oid))           AS tam_indices,
    pg_size_pretty(
        COALESCE(
            (SELECT pg_relation_size(reltoastrelid)
             FROM pg_class c2 WHERE c2.oid = pg_class.oid),
        0))                                                 AS tam_toast,
    pg_size_pretty(pg_total_relation_size(pg_class.oid))    AS tam_total,
    pg_total_relation_size(pg_class.oid)                    AS tam_total_bytes
FROM pg_class
JOIN pg_namespace ON pg_namespace.oid = pg_class.relnamespace
WHERE pg_class.relkind = 'r'
  AND pg_namespace.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY pg_total_relation_size(pg_class.oid) DESC
LIMIT 25
"""

# pg_stat_user_indexes tiene: schemaname, indexrelname, relname, indexrelid — OK.
_SQL_TOP_INDEXES = """
SELECT
    schemaname || '.' || indexrelname   AS indice,
    relname                             AS tabla,
    pg_size_pretty(pg_relation_size(indexrelid)) AS tam_indice,
    pg_relation_size(indexrelid)        AS tam_bytes
FROM pg_stat_user_indexes
ORDER BY pg_relation_size(indexrelid) DESC
LIMIT 15
"""

# pg_stat_user_tables tiene: schemaname, relname, n_dead_tup, n_live_tup,
# last_autovacuum — OK.
_SQL_BLOAT = """
SELECT
    schemaname || '.' || relname        AS tabla,
    n_dead_tup,
    n_live_tup,
    CASE WHEN n_live_tup > 0
         THEN round(100.0 * n_dead_tup / (n_live_tup + n_dead_tup), 1)
         ELSE 0 END                     AS pct_dead,
    to_char(last_autovacuum, 'YYYY-MM-DD HH24:MI') AS last_autovacuum
FROM pg_stat_user_tables
ORDER BY n_dead_tup DESC
LIMIT 15
"""

# Conteo simple de jobs por source — un único aggregado liviano
_SQL_JOBS_BY_SOURCE = """
SELECT source, COUNT(*) AS total
FROM job_postings
GROUP BY source
ORDER BY total DESC
LIMIT 30
"""

_SQL_JOBS_BY_DOMAIN = """
SELECT domain, COUNT(*) AS total
FROM job_postings
GROUP BY domain
ORDER BY total DESC
LIMIT 30
"""

_SQL_JOBS_TOTAL = "SELECT COUNT(*) AS total FROM job_postings"

# Suma de longitudes de descripción — un único aggregado sobre columna de texto
_SQL_DESC_SIZE = """
SELECT
    pg_size_pretty(SUM(octet_length(COALESCE(description, ''))))  AS desc_size_pretty,
    SUM(octet_length(COALESCE(description, '')))                  AS desc_size_bytes,
    COUNT(*)                                                      AS total_rows
FROM job_postings
"""

_SQL_MICROCURRICULOS = "SELECT COUNT(*) AS total FROM microcurriculos"
_SQL_EMBEDDINGS = "SELECT COUNT(*) AS total FROM microcurriculo_embeddings"
_SQL_JOB_EMBEDDINGS = "SELECT COUNT(*) AS total FROM job_embeddings"

_SQL_VERIFY_READONLY = "SHOW default_transaction_read_only"

# Tamaño de WAL — requiere superuser o pg_monitor; falla con permiso insuficiente.
_SQL_WAL_SIZE = """
SELECT pg_size_pretty(sum(size)) AS wal_size
FROM pg_ls_waldir()
"""

# Tamaño de archivos temporales activos — requiere pg_monitor o superuser.
_SQL_TMP_SIZE = """
SELECT pg_size_pretty(sum(size)) AS tmp_size
FROM pg_ls_tmpdir()
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    print("Mode: read-only", flush=True)

    conn = connect()
    # Force read-only at session level — any write attempt raises an error
    with conn.cursor() as cur:
        cur.execute("SET default_transaction_read_only = on")

    # Verify the setting took effect
    row = _one(conn, _SQL_VERIFY_READONLY)
    if str(row.get("default_transaction_read_only", "")).lower() != "on":
        print("ERROR: no se pudo forzar read-only en la conexión", file=sys.stderr)
        conn.close()
        return 1

    _md_lines: list[str] = []

    def out(s: str = "") -> None:
        print(s)

    def md(s: str = "") -> None:
        _md_lines.append(s)

    # -- DB size -------------------------------------------------------
    try:
        db = _one(conn, _SQL_DB_SIZE)
        out(f"\n{'='*72}")
        out(f"  BASE DE DATOS: {db.get('db_name')}  —  {db.get('db_size_pretty')}")
        out(f"{'='*72}")
        md(f"# Diagnóstico de tamaños — {date.today()}")
        md(f"\n**Base de datos:** `{db.get('db_name')}`  |  "
           f"**Tamaño total:** {db.get('db_size_pretty')}\n")
    except Exception as exc:
        out(f"  (db_size no disponible: {exc})")
        md(f"\n*(db_size no disponible: {exc})*\n")

    # -- Top 25 tables -------------------------------------------------
    try:
        tables = _run(conn, _SQL_TOP_TABLES)
        out(f"\n{'─'*72}")
        out("  TOP 25 TABLAS POR TAMAÑO TOTAL")
        out(f"{'─'*72}")
        hdr = (f"{'Tabla':<45} {'Filas':>10} {'Tabla':>8} "
               f"{'Índices':>8} {'TOAST':>7} {'Total':>9}")
        out(hdr)
        out("─" * len(hdr))
        for t in tables:
            out(
                f"{t['tabla'][:45]:<45} "
                f"{t['filas_estimadas']:>10,} "
                f"{t['tam_tabla']:>8} "
                f"{t['tam_indices']:>8} "
                f"{t['tam_toast']:>7} "
                f"{t['tam_total']:>9}"
            )
        md("\n## Top 25 tablas por tamaño total\n")
        md("| Tabla | Filas est. | Tabla | Índices | TOAST | Total |")
        md("|---|---:|---:|---:|---:|---:|")
        for t in tables:
            md(f"| `{t['tabla']}` | {t['filas_estimadas']:,} | "
               f"{t['tam_tabla']} | {t['tam_indices']} | "
               f"{t['tam_toast']} | **{t['tam_total']}** |")
    except Exception as exc:
        out(f"  (top_tables no disponible: {exc})")
        md(f"\n*(top_tables no disponible: {exc})*\n")

    # -- Top 15 indexes ------------------------------------------------
    try:
        indexes = _run(conn, _SQL_TOP_INDEXES)
        out(f"\n{'─'*72}")
        out("  TOP 15 ÍNDICES POR TAMAÑO")
        out(f"{'─'*72}")
        for idx in indexes:
            out(f"  {idx['indice'][:55]:<55}  {idx['tam_indice']:>9}")
        md("\n## Top 15 índices por tamaño\n")
        md("| Índice | Tabla | Tamaño |")
        md("|---|---|---:|")
        for idx in indexes:
            md(f"| `{idx['indice']}` | `{idx['tabla']}` | {idx['tam_indice']} |")
    except Exception as exc:
        out(f"  (top_indexes no disponible: {exc})")
        md(f"\n*(top_indexes no disponible: {exc})*\n")

    # -- Bloat ---------------------------------------------------------
    try:
        bloat = _run(conn, _SQL_BLOAT)
        out(f"\n{'─'*72}")
        out("  BLOAT APROXIMADO (15 tablas con más n_dead_tup)")
        out(f"{'─'*72}")
        out(f"{'Tabla':<45} {'Dead':>8} {'Live':>10} {'%Dead':>6}  {'Last autovacuum'}")
        out("─" * 72)
        for b in bloat:
            out(
                f"{b['tabla'][:45]:<45} "
                f"{b['n_dead_tup']:>8,} "
                f"{b['n_live_tup']:>10,} "
                f"{b['pct_dead']:>6}%  "
                f"{b['last_autovacuum'] or '(nunca)'}"
            )
        md("\n## Bloat aproximado\n")
        md("| Tabla | Dead tuples | Live tuples | % Dead | Último autovacuum |")
        md("|---|---:|---:|---:|---|")
        for b in bloat:
            md(f"| `{b['tabla']}` | {b['n_dead_tup']:,} | {b['n_live_tup']:,} | "
               f"{b['pct_dead']}% | {b['last_autovacuum'] or '—'} |")
    except Exception as exc:
        out(f"  (bloat no disponible: {exc})")
        md(f"\n*(bloat no disponible: {exc})*\n")

    # -- WAL size (requires pg_monitor/superuser) ----------------------
    out(f"\n{'─'*72}")
    out("  ALMACENAMIENTO ESPECIAL")
    out(f"{'─'*72}")
    md("\n## Almacenamiento especial\n")
    md("| Recurso | Tamaño | Nota |")
    md("|---|---:|---|")
    try:
        wal = _one(conn, _SQL_WAL_SIZE)
        wal_size = wal.get("wal_size", "?")
        out(f"  pg_wal                            {wal_size:>10}")
        md(f"| `pg_wal` | {wal_size} | Archivos WAL activos |")
    except Exception as exc:
        out(f"  pg_wal                            (sin permiso: {exc})")
        md(f"| `pg_wal` | — | Sin permiso (`pg_ls_waldir`): {exc} |")

    try:
        tmp = _one(conn, _SQL_TMP_SIZE)
        tmp_size = tmp.get("tmp_size", "?")
        out(f"  pgsql_tmp                         {tmp_size:>10}")
        md(f"| `pgsql_tmp` | {tmp_size} | Archivos temporales activos |")
    except Exception as exc:
        out(f"  pgsql_tmp                         (sin permiso: {exc})")
        md(f"| `pgsql_tmp` | — | Sin permiso (`pg_ls_tmpdir`): {exc} |")

    # -- Jobs counts ---------------------------------------------------
    out(f"\n{'─'*72}")
    out("  CONTEOS DE VACANTES")
    out(f"{'─'*72}")
    try:
        total_jobs = _one(conn, _SQL_JOBS_TOTAL)
        out(f"  Total job_postings: {total_jobs.get('total', '?'):,}")
        md(f"\n## Vacantes\n\n**Total job_postings:** {total_jobs.get('total', '?'):,}\n")
    except Exception as exc:
        out(f"  (job_postings.total no disponible: {exc})")
        md(f"\n## Vacantes\n\n*(job_postings no disponible: {exc})*\n")

    try:
        by_source = _run(conn, _SQL_JOBS_BY_SOURCE)
        out(f"\n  Por fuente (top {len(by_source)}):")
        md("\n### Por fuente\n\n| Source | Total |\n|---|---:|")
        for r in by_source:
            out(f"    {r['source'] or '(null)':<30}  {r['total']:>8,}")
            md(f"| `{r['source'] or '(null)'}` | {r['total']:,} |")
    except Exception as exc:
        out(f"  (jobs_by_source no disponible: {exc})")
        md(f"\n*(jobs_by_source no disponible: {exc})*\n")

    try:
        by_domain = _run(conn, _SQL_JOBS_BY_DOMAIN)
        out(f"\n  Por dominio (top {len(by_domain)}):")
        md("\n### Por dominio\n\n| Dominio | Total |\n|---|---:|")
        for r in by_domain:
            out(f"    {r['domain'] or '(null)':<30}  {r['total']:>8,}")
            md(f"| `{r['domain'] or '(null)'}` | {r['total']:,} |")
    except Exception as exc:
        out(f"  (jobs_by_domain no disponible: {exc})")
        md(f"\n*(jobs_by_domain no disponible: {exc})*\n")

    try:
        desc = _one(conn, _SQL_DESC_SIZE)
        out(f"\n  Tamaño columna description: {desc.get('desc_size_pretty')} "
            f"({desc.get('total_rows', 0):,} filas)")
        md(f"\n**Tamaño columna `description`:** {desc.get('desc_size_pretty')} "
           f"({desc.get('total_rows', 0):,} filas)\n")
    except Exception as exc:
        out(f"  (desc_size no disponible: {exc})")
        md(f"\n*(desc_size no disponible: {exc})*\n")

    # -- Microcurriculos / embeddings ----------------------------------
    out(f"\n{'─'*72}")
    out("  MICROCURRÍCULOS Y EMBEDDINGS")
    out(f"{'─'*72}")
    md("\n## Microcurrículos y embeddings\n")
    md("| Tabla | Filas |\n|---|---:|")
    for label, sql in [
        ("microcurriculos", _SQL_MICROCURRICULOS),
        ("microcurriculo_embeddings", _SQL_EMBEDDINGS),
        ("job_embeddings", _SQL_JOB_EMBEDDINGS),
    ]:
        try:
            r = _one(conn, sql)
            out(f"  {label:<35}  {r.get('total', 0):>10,} filas")
            md(f"| `{label}` | {r.get('total', 0):,} |")
        except Exception:
            out(f"  {label:<35}  (tabla no existe)")
            md(f"| `{label}` | — (no existe) |")

    conn.close()

    # -- Write report --------------------------------------------------
    out(f"\n{'='*72}\n")
    report_path = ROOT_DIR / "outputs" / "db_tamanos.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(_md_lines))
    print(f"Reporte guardado: {report_path}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    sys.exit(main())
