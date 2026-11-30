"""
Depura microcurriculo_skills de un programa eliminando las skills
que no están en la lista de conservación aprobada.

Solo opera sobre microcurriculo_skills cuyo microcurriculo tiene
specialization_id = --program-id. Nunca toca otras tablas ni otros programas.

Modos:
  Ensayo  (sin --apply): imprime qué se borraría, no escribe nada.
  Live    (--apply)    : escribe respaldo JSON → DELETE en transacción →
                         verifica conteo ANTES del commit → commit o rollback.

Protecciones:
  - Aborta si keep-set < 20 skills.
  - Aborta si se borraría > 90 % de las filas.
  - Respaldo escrito ANTES del borrado.
  - Verificación del conteo dentro de la misma transacción, ANTES del commit;
    si no coincide → rollback + exit 1.
  - Sin confirmación interactiva (la protección es el workflow y el respaldo).
  - Conexión vía connect() de ml.academic_relevance_engine (lee
    RAILWAY_DATABASE_URL del entorno, igual que run_semantic_matching.py).

Uso:
  python scripts/ingesta/depurar_skills_programa.py \\
      --program-id 147 \\
      --keep-file scripts/ingesta/keep_skills_147.txt

  python scripts/ingesta/depurar_skills_programa.py \\
      --program-id 147 \\
      --keep-file scripts/ingesta/keep_skills_147.txt \\
      --apply
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import Counter
import unicodedata
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.academic_relevance_engine import connect  # noqa: E402

# ---------------------------------------------------------------------------
# Normalización — mismo algoritmo que ingest_microcurriculos.py
# ---------------------------------------------------------------------------

def _norm(text: Any) -> str:
    """Lowercase, strip combining diacritics, collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", str(text).lower())
    return re.sub(
        r"\s+", " ", "".join(c for c in nfkd if not unicodedata.combining(c))
    ).strip()


# ---------------------------------------------------------------------------
# Keep-file
# ---------------------------------------------------------------------------

def load_keep_set(keep_file: Path) -> set[str]:
    """Return normalized set of skill names to keep."""
    text = keep_file.read_text(encoding="utf-8")
    result = {_norm(line) for line in text.splitlines() if line.strip()}
    if not result:
        raise ValueError(f"keep-file vacío: {keep_file}")
    return result


# ---------------------------------------------------------------------------
# Base de datos — compatible con RealDictCursor y cursor estándar
# ---------------------------------------------------------------------------

def fetch_rows(cur, program_id: int) -> list[dict]:
    """Fetch all microcurriculo_skills for the given program (read-only query).

    Works with both RealDictCursor (connect() default) and plain cursors
    (unit-test mocks that return tuples).
    """
    cur.execute(
        """
        SELECT ms.*
        FROM microcurriculo_skills ms
        JOIN microcurriculos mc ON ms.microcurriculo_id = mc.id
        WHERE mc.specialization_id = %s
        """,
        (program_id,),
    )
    rows = cur.fetchall()
    if not rows:
        return []
    # RealDictCursor returns dict-like rows; plain cursor returns tuples.
    if hasattr(rows[0], "keys"):
        return [dict(row) for row in rows]
    cols = [desc[0] for desc in cur.description]
    return [dict(zip(cols, row)) for row in rows]


# ---------------------------------------------------------------------------
# Clasificación
# ---------------------------------------------------------------------------

def classify(rows: list[dict], keep_set: set[str]) -> tuple[list[dict], list[dict]]:
    """Return (to_keep, to_delete) based on normalised skill_normalized column."""
    to_keep: list[dict] = []
    to_delete: list[dict] = []
    for row in rows:
        skill_val = row.get("skill_normalized") or row.get("skill_original") or ""
        skill_norm = _norm(skill_val)
        (to_keep if skill_norm in keep_set else to_delete).append(row)
    return to_keep, to_delete


# ---------------------------------------------------------------------------
# Respaldo
# ---------------------------------------------------------------------------

def write_backup(rows_to_delete: list[dict], backup_dir: Path, program_id: int) -> Path:
    """Write JSON backup of rows that will be deleted. Called BEFORE any DELETE."""
    ts = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    path = backup_dir / f"depurar_skills_{program_id}_{ts}.json"
    backup_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp": ts,
        "program_id": program_id,
        "deleted_rows": rows_to_delete,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
    return path


# ---------------------------------------------------------------------------
# Verificaciones de seguridad
# ---------------------------------------------------------------------------

def check_safety(n_keep: int, n_delete: int, total: int) -> str | None:
    """Return error message if safety thresholds are violated, else None."""
    if n_keep < 20:
        return f"solo {n_keep} filas a conservar (mínimo 20)"
    if total > 0 and n_delete / total > 0.90:
        pct = n_delete / total * 100
        return f"se borraría el {pct:.1f}% de las filas (máximo 90%)"
    return None


# ---------------------------------------------------------------------------
# Orquestación principal (testeable sin argparse)
# ---------------------------------------------------------------------------

def run(
    *,
    program_id: int,
    keep_file: Path,
    apply: bool,
    backup_dir: Path,
) -> int:
    keep_set = load_keep_set(keep_file)

    conn = connect()
    try:
        with conn.cursor() as cur:
            rows = fetch_rows(cur, program_id)
    finally:
        conn.close()

    if not rows:
        print(f"WARNING: No se encontraron filas para program_id={program_id}.")
        mode = "live" if apply else "dry-run"
        print(f"Mode: {mode}")
        return 0

    to_keep, to_delete = classify(rows, keep_set)
    total = len(rows)
    n_keep = len(to_keep)
    n_delete = len(to_delete)
    pct_delete = n_delete / total * 100 if total else 0.0

    keep_names_norm = {_norm(r.get("skill_normalized") or r.get("skill_original") or "") for r in to_keep}
    missing_from_program = sorted(keep_set - keep_names_norm)
    distinct_delete = len({_norm(r.get("skill_normalized") or r.get("skill_original") or "") for r in to_delete})
    distinct_keep = len(keep_names_norm)
    distinct_total = len({_norm(r.get("skill_normalized") or r.get("skill_original") or "") for r in rows})

    # Protección antes de cualquier escritura
    safety_error = check_safety(n_keep, n_delete, total)
    if safety_error:
        print(f"ERROR: {safety_error}. Abortando.", file=sys.stderr)
        return 1

    mode = "live" if apply else "dry-run"
    print(f"Mode: {mode}")
    print(f"Program ID       : {program_id}")
    print(f"Total filas      : {total}")
    print(f"Skills distintas : {distinct_total}  (programa)")
    print(f"A conservar      : {n_keep}  ({distinct_keep}/{len(keep_set)} skills del keep-file)")
    print(f"A borrar         : {n_delete}  ({distinct_delete} skills distintas)")
    print(f"% borrado        : {pct_delete:.1f}%")

    if to_delete:
        delete_counts = Counter(
            _norm(r.get("skill_normalized") or r.get("skill_original") or "") for r in to_delete
        )
        top10 = delete_counts.most_common(10)
        print("\nTop 10 skills a borrar (más frecuentes):")
        for skill, cnt in top10:
            print(f"  {cnt:4d}x  {skill or '(vacío)'}")

    if missing_from_program:
        print(
            f"\nAVISO — {len(missing_from_program)} skill(s) del keep-file "
            f"no existen en el programa (se ignorarán):"
        )
        for s in missing_from_program:
            print(f"  - {s}")

    if not apply:
        return 0

    # --- Live: respaldo → DELETE → verificar ANTES del commit → commit/rollback ---
    backup_path = write_backup(to_delete, backup_dir, program_id)
    print(f"\nRespaldo escrito : {backup_path}")

    ids_to_delete = [r["id"] for r in to_delete]
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM microcurriculo_skills WHERE id = ANY(%s)",
                (ids_to_delete,),
            )
            # Verificar dentro de la misma transacción, ANTES del commit.
            rows_after = fetch_rows(cur, program_id)
            n_after = len(rows_after)

            if n_after != n_keep:
                conn.rollback()
                print(
                    f"ERROR: conteo esperado {n_keep}, encontrado {n_after}. "
                    f"Rollback ejecutado.",
                    file=sys.stderr,
                )
                return 1

            conn.commit()

        print(f"Borradas         : {n_delete} filas")
        print(f"Filas restantes  : {n_after}")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _resolve_keep_file(program_id: int, explicit: Path | None) -> Path:
    """Return the keep-file path to use, or sys.exit(1) if not found."""
    if explicit is not None:
        p = explicit if explicit.is_absolute() else ROOT_DIR / explicit
        if not p.exists():
            print(
                f"ERROR: keep-file no encontrado: {p}", file=sys.stderr
            )
            sys.exit(1)
        return p
    # Auto-detect
    auto = ROOT_DIR / "scripts" / "ingesta" / f"keep_skills_{program_id}.txt"
    if not auto.exists():
        print(
            f"ERROR: No se encontró archivo de keep para programa {program_id}. "
            f"Usa --keep-file o crea {auto}.",
            file=sys.stderr,
        )
        sys.exit(1)
    return auto


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Depura microcurriculo_skills de un programa según lista aprobada.",
    )
    parser.add_argument("--program-id", type=int, required=True,
                        help="especializacion_id del programa.")
    parser.add_argument(
        "--keep-file",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "Archivo .txt con las habilidades a conservar (una por línea, "
            "minúsculas, sin tildes). Por defecto se usa "
            "scripts/ingesta/keep_skills_<program_id>.txt si existe."
        ),
    )
    parser.add_argument("--apply", action="store_true", default=False,
                        help="Aplica el borrado (default: ensayo).")
    parser.add_argument("--backup-dir", type=Path, default=Path("outputs"),
                        help="Directorio para el respaldo JSON (default: outputs/).")
    args = parser.parse_args(argv)

    keep_file = _resolve_keep_file(args.program_id, args.keep_file)

    sys.exit(
        run(
            program_id=args.program_id,
            keep_file=keep_file,
            apply=args.apply,
            backup_dir=args.backup_dir,
        )
    )


if __name__ == "__main__":
    main()
