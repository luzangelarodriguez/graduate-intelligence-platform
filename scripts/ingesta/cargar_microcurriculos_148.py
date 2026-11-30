#!/usr/bin/env python3
"""
Carga microcurrículos del programa 148 (Licenciatura en Educación Infantil - UNIR).

Uso:
    python scripts/ingesta/cargar_microcurriculos_148.py               # dry-run
    python scripts/ingesta/cargar_microcurriculos_148.py --apply CARGAR  # live

La escritura en BD requiere pasar exactamente --apply CARGAR.
Sin ese flag el script opera en modo dry-run: lee y parsea los archivos,
muestra el preview completo pero no escribe nada en la base de datos.

Guards (abortan antes de cualquier escritura):
  - 0 archivos del programa 148 encontrados en --storage-dir → exit(1).
  - Algún archivo falla al parsear → exit(1), reporta nombre del archivo.

En modo live:
  - Guarda backup JSON en --backup-out antes de insertar.
  - Inserta en microcurriculos + microcurriculo_skills dentro de SAVEPOINTs.
  - Emite "Mode: live" solo tras el commit exitoso.
"""
from __future__ import annotations

import argparse
import json
import logging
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

logger = logging.getLogger(__name__)

# Fragmento de nombre de programa para filtrar los registros del 148
_PROG_148_FRAGMENTS = (
    "educacion infantil",
    "licenciatura en educacion",
    "primera infancia",
    "preescolar",
)


def _normalize_prog(text: str) -> str:
    import unicodedata
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _is_148_record(rec: dict) -> bool:
    prog_norm = _normalize_prog(rec.get("programa", ""))
    return any(frag in prog_norm for frag in _PROG_148_FRAGMENTS)


def _discover_148(storage_dir: Path) -> list[dict]:
    """
    Discover and parse all files under storage_dir, return only records
    that belong to program 148. Aborts with exit(1) if any file fails to parse.

    When storage_dir itself contains a 148 name fragment (e.g. the user passes
    --storage-dir to the specific LEI folder), ALL records from that folder are
    treated as belonging to program 148 regardless of the parsed 'programa' field.
    """
    import scripts.load_microcurriculos as lm

    # If the storage_dir path itself encodes the program name, trust it.
    storage_is_148 = any(
        frag in _normalize_prog(str(storage_dir)) for frag in _PROG_148_FRAGMENTS
    )

    # Temporarily override STORAGE_DIR in the module
    orig_storage = lm.STORAGE_DIR
    lm.STORAGE_DIR = storage_dir
    try:
        records_all = []
        for path in sorted(storage_dir.rglob("*")):
            if path.suffix.lower() not in (".docx", ".pdf"):
                continue
            if path.name.startswith("~$"):  # skip Word/Excel temp lock files
                continue
            try:
                folder = path.relative_to(storage_dir).parts[0]
                if path.suffix.lower() == ".docx":
                    if "criminolog" in folder.lower():
                        new_recs = lm.parse_criminologia_docx(path)
                    else:
                        parsed = lm.parse_standard_docx(path)
                        new_recs = [parsed] if parsed else []
                else:
                    name_lower = path.name.lower()
                    if "marketing" in name_lower and "publicidad" in name_lower:
                        new_recs = lm.parse_marketing_publicidad_pdf(path)
                    else:
                        new_recs = lm.parse_pdf_microcurriculum(path)
                records_all.extend(new_recs)
            except Exception as exc:
                logger.error(
                    "Guard fallido: el archivo '%s' no pudo parsearse — %s: %s. Abortando.",
                    path.name, type(exc).__name__, exc,
                )
                sys.exit(1)
    finally:
        lm.STORAGE_DIR = orig_storage

    return [r for r in records_all if _is_148_record(r) or storage_is_148]


def run(*, dry_run: bool, backup_out: Path, storage_dir: Path) -> None:
    import scripts.load_microcurriculos as lm

    logger.info("Buscando archivos del programa 148 en: %s", storage_dir)
    records = _discover_148(storage_dir)

    if not records:
        logger.error(
            "Guard fallido: 0 registros del programa 148 encontrados en '%s'. "
            "Coloca los archivos en una subcarpeta con 'educacion infantil', "
            "'licenciatura en educacion', 'primera infancia' o 'preescolar' en el nombre.",
            storage_dir,
        )
        sys.exit(1)

    logger.info("── Preview — programa 148 (%d registros) ──────────────────────", len(records))
    for r in records:
        n_skills = sum(len(v) for v in r["skills"].values())
        logger.info(
            "  %s | %s | RA=%d | skills=%d | src=%s",
            r["programa"], r["asignatura"],
            len(r["resultados_aprendizaje"]), n_skills, r["source_document"],
        )
    logger.info("────────────────────────────────────────────────────────────────")

    if dry_run:
        logger.info("Mode: dry-run")
        logger.info("DRY-RUN activo — no se aplica ningún cambio.")
        return

    # ── Live: connect, backup, insert ─────────────────────────────────────────
    conn = lm.get_conn()
    try:
        esps = lm.fetch_especializaciones(conn)
        existing_hashes = lm.fetch_existing_hashes(conn)

        new_records = [r for r in records if r["document_hash"] not in existing_hashes]

        # Backup JSON antes de insertar
        backup_data: list[dict] = []
        for r in new_records:
            esp_id = lm.match_esp_id(r["programa"], esps)
            backup_data.append({
                "programa": r["programa"],
                "asignatura": r["asignatura"],
                "document_hash": r["document_hash"],
                "specialization_id_planned": esp_id,
                "source_document": r["source_document"],
            })
        backup_out.parent.mkdir(parents=True, exist_ok=True)
        backup_out.write_text(
            json.dumps(backup_data, indent=2, default=str), encoding="utf-8"
        )
        logger.info("Backup JSON: %s (%d registros)", backup_out, len(backup_data))

        # Insert
        inserted = []
        failed = []
        esp_id_cache: dict[str, int | None] = {}

        for idx, rec in enumerate(new_records, 1):
            prog = rec["programa"]
            if prog not in esp_id_cache:
                eid = lm.match_esp_id(prog, esps)
                if eid is None:
                    eid = lm.upsert_especializacion(conn, prog, rec["domain_key"])
                    esps.append({"id": eid, "nombre": prog})
                esp_id_cache[prog] = eid
            esp_id = esp_id_cache[prog]
            esp_nombre = next((e["nombre"] for e in esps if e["id"] == esp_id), None)

            sp = f"sp_148_{idx}"
            with conn.cursor() as cur:
                cur.execute(f"SAVEPOINT {sp}")
            try:
                micro_id = lm.insert_record(conn, rec, esp_id, esp_nombre)
                n_skills = lm.insert_skills(conn, micro_id, rec)
                if esp_id:
                    lm.upsert_domain_mapping(conn, esp_id, prog, rec["domain_key"])
                inserted.append({"id": micro_id, "asignatura": rec["asignatura"], "skills": n_skills})
                logger.info("  ✓ id=%s  %s  (%d skills)", micro_id, rec["asignatura"], n_skills)
                with conn.cursor() as cur:
                    cur.execute(f"RELEASE SAVEPOINT {sp}")
            except Exception as exc:
                with conn.cursor() as cur:
                    cur.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                failed.append(rec["asignatura"])
                logger.error("  ✗ SKIP '%s' — %s: %s", rec["asignatura"], type(exc).__name__, exc)

        conn.commit()
        logger.info("Mode: live")
        logger.info("✓ %d insertados, %d omitidos.", len(inserted), len(failed))
        if failed:
            logger.warning("Omitidos: %s", failed)

    except Exception:
        conn.rollback()
        logger.exception("Error — rollback aplicado.")
        sys.exit(1)
    finally:
        conn.close()


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Carga microcurrículos del programa 148 "
            "(Licenciatura en Educación Infantil - UNIR)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--apply",
        metavar="PALABRA",
        default=None,
        help="Escribe 'CARGAR' para aplicar cambios en la BD. Sin este flag: dry-run.",
    )
    p.add_argument(
        "--backup-out",
        default="/tmp/micro_148_backup.json",
        metavar="PATH",
        help="Ruta del backup JSON (default: /tmp/micro_148_backup.json).",
    )
    p.add_argument(
        "--storage-dir",
        default="storage/test_microcurriculos",
        metavar="PATH",
        help=(
            "Directorio raíz donde buscar archivos del programa 148 "
            "(default: storage/test_microcurriculos)."
        ),
    )
    return p


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    args = _build_parser().parse_args()

    if args.apply is None:
        dry_run = True
    elif args.apply == "CARGAR":
        dry_run = False
    else:
        logger.error(
            "Para aplicar cambios debes pasar exactamente: --apply CARGAR (recibido: %r).",
            args.apply,
        )
        sys.exit(1)

    storage_dir = (ROOT_DIR / args.storage_dir).resolve()

    run(dry_run=dry_run, backup_out=Path(args.backup_out), storage_dir=storage_dir)


if __name__ == "__main__":
    main()
