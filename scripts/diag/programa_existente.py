#!/usr/bin/env python3
"""
scripts/diag/programa_existente.py

Read-only diagnostic for a given especializacion_id.

Usage:
    python scripts/diag/programa_existente.py --id 42

DATABASE_URL is read from the environment or via getpass (never printed).
Requires: psycopg2
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))


# ── DB fetch helpers ──────────────────────────────────────────────────────────

def fetch_programa(cur, esp_id: int) -> dict | None:
    cur.execute(
        """
        SELECT id, nombre, nivel, estado, modalidad
        FROM especializaciones
        WHERE id = %s
        """,
        (esp_id,),
    )
    row = cur.fetchone()
    if not row:
        return None
    return {"id": row[0], "nombre": row[1], "nivel": row[2],
            "estado": row[3], "modalidad": row[4]}


def fetch_microcurriculos(cur, esp_id: int) -> list[dict]:
    cur.execute(
        """
        SELECT m.id, m.asignatura, m.semestre, m.creditos,
               m.source_document, m.extraction_method,
               m.document_hash, m.created_at
        FROM microcurriculos m
        WHERE m.specialization_id = %s
        ORDER BY m.asignatura
        """,
        (esp_id,),
    )
    rows = cur.fetchall()
    result = []
    for row in rows:
        result.append({
            "id": row[0],
            "asignatura": row[1],
            "semestre": row[2],
            "creditos": row[3],
            "source_document": row[4],
            "extraction_method": row[5],
            "document_hash": row[6] or "",
            "created_at": row[7],
        })
    return result


def fetch_skills_by_micro(cur, micro_id: int) -> dict[str, int]:
    cur.execute(
        """
        SELECT tipo_skill, count(*)
        FROM microcurriculo_skills
        WHERE microcurriculo_id = %s
        GROUP BY tipo_skill
        ORDER BY tipo_skill
        """,
        (micro_id,),
    )
    return {row[0]: int(row[1]) for row in cur.fetchall()}


def fetch_fk_references(cur, esp_id: int, micro_ids: list[int]) -> list[dict]:
    """
    Returns list of dicts: {table, fk_col, foreign_table, foreign_col, count}
    for every table that has an FK pointing at especializaciones or microcurriculos.
    """
    cur.execute(
        """
        SELECT
            tc.table_name,
            kcu.column_name,
            ccu.table_name  AS foreign_table,
            ccu.column_name AS foreign_column
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema    = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.table_schema    = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema    = 'public'
          AND ccu.table_name IN ('especializaciones', 'microcurriculos')
        ORDER BY tc.table_name
        """,
    )
    fk_rows = cur.fetchall()

    refs: list[dict] = []
    for table_name, fk_col, foreign_table, foreign_col in fk_rows:
        try:
            if foreign_table == "especializaciones":
                cur.execute(
                    f"SELECT count(*) FROM {table_name} WHERE {fk_col} = %s",
                    (esp_id,),
                )
            else:  # microcurriculos
                if not micro_ids:
                    row_count = 0
                else:
                    cur.execute(
                        f"SELECT count(*) FROM {table_name} WHERE {fk_col} IN %s",
                        (tuple(micro_ids),),
                    )
                    row = cur.fetchone()
                    row_count = int(row[0]) if row else 0
                    refs.append({
                        "table": table_name,
                        "fk_col": fk_col,
                        "foreign_table": foreign_table,
                        "foreign_col": foreign_col,
                        "count": row_count,
                    })
                    continue
            row = cur.fetchone()
            row_count = int(row[0]) if row else 0
        except Exception as exc:
            row_count = f"ERROR: {exc}"
        refs.append({
            "table": table_name,
            "fk_col": fk_col,
            "foreign_table": foreign_table,
            "foreign_col": foreign_col,
            "count": row_count,
        })
    return refs


# ── Report builder ────────────────────────────────────────────────────────────

def build_sources_info(micros: list[dict]) -> list[dict]:
    src_map: dict[str, list[str]] = defaultdict(list)
    for m in micros:
        src_map[m["source_document"] or "—"].append(m["asignatura"])
    result = []
    for src, asigs in sorted(src_map.items()):
        consolidated = len(asigs) > 5
        result.append({"source": src, "count": len(asigs),
                       "consolidated": consolidated, "asignaturas": asigs})
    return result


def check_prueba_rows(micros: list[dict]) -> tuple[int, str]:
    try:
        from api.microcurriculo_filters import es_fila_de_prueba
    except ImportError:
        return 0, "(filtro no disponible — api.microcurriculo_filters no importable)"
    n = sum(
        1 for m in micros
        if es_fila_de_prueba(m.get("source_document") or "", m.get("asignatura"))
    )
    return n, ""


def print_report(
    programa: dict,
    micros: list[dict],
    skills_map: dict[int, dict[str, int]],
    fk_refs: list[dict],
    sources_info: list[dict],
    prueba_count: int,
    prueba_note: str = "",
) -> str:
    lines: list[str] = []

    sep = "═" * 56
    lines.append(sep)
    lines.append(f" Diagnóstico: id={programa['id']}  {programa['nombre']}")
    lines.append(sep)

    lines.append("")
    lines.append("[1] Programa")
    lines.append(f"  id       : {programa['id']}")
    lines.append(f"  nombre   : {programa['nombre']}")
    lines.append(f"  nivel    : {programa['nivel']}")
    lines.append(f"  estado   : {programa['estado']}")
    lines.append(f"  modalidad: {programa['modalidad']}")

    lines.append("")
    lines.append(f"[2] Microcurrículos ({len(micros)})")
    for m in micros:
        lines.append(f"  {m['asignatura']}")
        created = str(m["created_at"])[:10] if m["created_at"] else "—"
        lines.append(
            f"    semestre={m['semestre'] or '—'}  "
            f"créditos={m['creditos'] or '—'}  "
            f"source={m['source_document'] or '—'}  "
            f"method={m['extraction_method'] or '—'}"
        )
        lines.append(
            f"    hash={m['document_hash'][:8] or '—'}  "
            f"created={created}"
        )
        sk = skills_map.get(m["id"], {})
        if sk:
            sk_str = "  ".join(f"{t}={n}" for t, n in sorted(sk.items()))
            lines.append(f"    skills: {sk_str}")
        else:
            lines.append("    skills: (ninguna)")

    lines.append("")
    lines.append(f"[3] Source documents ({len(sources_info)} distintos)")
    for s in sources_info:
        tag = "  [posible consolidado]" if s["consolidated"] else ""
        lines.append(f"  {s['source']}  →  {s['count']} asignatura(s){tag}")

    lines.append("")
    lines.append("[4] Filas de prueba")
    if prueba_note:
        lines.append(f"  {prueba_note}")
    else:
        lines.append(
            f"  {prueba_count} microcurrículos serían ocultados por es_fila_de_prueba."
        )

    lines.append("")
    lines.append("[5] Referencias FK")
    if fk_refs:
        for ref in fk_refs:
            lines.append(
                f"  {ref['table']:<45}  {ref['fk_col']} → "
                f"{ref['foreign_table']}.{ref['foreign_col']}  :  {ref['count']} filas"
            )
    else:
        lines.append("  (ninguna FK encontrada)")

    lines.append("")
    return "\n".join(lines)


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Diagnóstico de solo lectura para un programa (especializacion_id)."
    )
    parser.add_argument("--id", dest="esp_id", type=int, required=True,
                        help="ID de la especializacion a diagnosticar")
    args = parser.parse_args()

    db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
        "  DATABASE_URL (postgres://user:pass@host/db): "
    )
    if not db_url:
        sys.exit("ERROR: DATABASE_URL vacío.")

    import psycopg2  # type: ignore
    try:
        conn = psycopg2.connect(db_url)
    except Exception as exc:
        sys.exit(f"ERROR al conectar a la BD: {exc}")

    try:
        with conn.cursor() as cur:
            programa = fetch_programa(cur, args.esp_id)
            if not programa:
                sys.exit(
                    f"ERROR: no encontrado — no existe especializacion con id={args.esp_id}"
                )

            try:
                micros = fetch_microcurriculos(cur, args.esp_id)
            except Exception as exc:
                micros = []
                print(f"  AVISO: error al leer microcurrículos: {exc}")

            micro_ids = [m["id"] for m in micros]
            skills_map: dict[int, dict[str, int]] = {}
            for m in micros:
                try:
                    skills_map[m["id"]] = fetch_skills_by_micro(cur, m["id"])
                except Exception as exc:
                    skills_map[m["id"]] = {}

            try:
                fk_refs = fetch_fk_references(cur, args.esp_id, micro_ids)
            except Exception as exc:
                fk_refs = []
                print(f"  AVISO: error al leer FKs: {exc}")

        sources_info = build_sources_info(micros)
        prueba_count, prueba_note = check_prueba_rows(micros)

        report = print_report(
            programa, micros, skills_map, fk_refs,
            sources_info, prueba_count, prueba_note,
        )
        print(report)

    finally:
        conn.close()


if __name__ == "__main__":
    main()
