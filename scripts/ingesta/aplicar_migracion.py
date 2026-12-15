"""aplicar_migracion.py — Aplica un archivo .sql de migraciones de forma controlada.

Uso:
    python scripts/ingesta/aplicar_migracion.py database/migrations/038_especializaciones_nivel_tipo.sql
    python scripts/ingesta/aplicar_migracion.py database/migrations/038_especializaciones_nivel_tipo.sql --apply CARGAR
"""
from __future__ import annotations

# Insert repo root into sys.path so `from backend...` works regardless of cwd.
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import argparse
import re
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor

MIGRATIONS_DIR = "database/migrations"
VALID_SQL_NAME = re.compile(r"^[0-9]{3}_[a-z0-9_]+\.sql$")
PREGRADO_IDS = (109, 146, 147, 148, 149, 150)


def validate_migration_path(sql_path: str) -> Path:
    """Validate that sql_path is inside database/migrations/ and has a valid name.
    Raises ValueError on path traversal or invalid name.
    """
    p = Path(sql_path)
    # Resolve without following symlinks; we work relative to cwd
    # Normalize to remove ".." components
    try:
        normalized = p.resolve()
    except Exception as exc:
        raise ValueError(f"Cannot resolve path: {sql_path}") from exc

    # Check that the filename matches the expected pattern
    if not VALID_SQL_NAME.match(p.name):
        raise ValueError(
            f"Invalid migration filename '{p.name}'. "
            "Expected pattern: NNN_some_name.sql (3 digits, lowercase letters/digits/underscores)"
        )

    # Check that the path is inside database/migrations/
    # We compare the parts of the given path (not resolved, to avoid leaking cwd info)
    # Normalize relative parts
    clean_parts = Path(os.path.normpath(sql_path)).parts
    # Must start with database/migrations or contain it without traversal
    if len(clean_parts) < 2 or clean_parts[-2] != "migrations" or clean_parts[-3] != "database":
        # Also accept just "database/migrations/<name>"
        # Try a simpler check: normpath should start with database/migrations/
        normalized_str = os.path.normpath(sql_path)
        if not normalized_str.startswith(os.path.join("database", "migrations") + os.sep) and \
           normalized_str != os.path.join("database", "migrations", p.name):
            raise ValueError(
                f"Path must be inside database/migrations/. Got: {sql_path}"
            )

    # Double-check: normpath must not go above database/migrations
    normalized_str = os.path.normpath(sql_path)
    if ".." in normalized_str:
        raise ValueError(f"Path traversal detected in: {sql_path}")

    return p


def ensure_database_url() -> None:
    """If RAILWAY_DATABASE_URL and DATABASE_URL are both missing, ask user interactively."""
    if os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL"):
        return
    # In CI or non-TTY contexts, skip the prompt
    if not sys.stdin.isatty():
        return
    try:
        import getpass
        db_url = getpass.getpass("DATABASE_URL (will not be echoed): ")
        if db_url.strip():
            os.environ["DATABASE_URL"] = db_url.strip()
    except Exception:
        pass


def get_connection() -> psycopg2.extensions.connection:
    """Return a psycopg2 connection using get_connection_parameters()."""
    from backend.database_config import get_connection_parameters

    params = get_connection_parameters()
    conn = psycopg2.connect(
        host=params["host"],
        port=params["port"],
        dbname=params["database"],
        user=params["user"],
        password=params["password"],
        sslmode=params.get("sslmode", "prefer"),
        connect_timeout=int(params.get("connect_timeout", 10)),
        cursor_factory=RealDictCursor,
    )
    return conn


def dry_run(sql_file: Path) -> None:
    """Show the SQL that would be executed and verify current state without writing anything."""
    print("Mode: dry-run")
    print()

    sql_content = sql_file.read_text(encoding="utf-8")
    print("=== SQL que se ejecutaría ===")
    print(sql_content)
    print("=== Fin del SQL ===")
    print()

    ensure_database_url()
    conn = get_connection()
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            # Check if column nivel_tipo already exists in especializaciones
            cur.execute(
                """
                SELECT column_name, data_type, column_default
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name   = 'especializaciones'
                  AND column_name  = 'nivel_tipo'
                """
            )
            col_row = cur.fetchone()
            if col_row:
                print(
                    f"Estado actual: columna nivel_tipo YA EXISTE "
                    f"(tipo={col_row['data_type']}, default={col_row['column_default']})"
                )
            else:
                print("Estado actual: columna nivel_tipo NO existe todavía")
            print()

            # Count total rows in especializaciones (use SAVEPOINT for optional query)
            conn.set_session(readonly=True)  # already set, harmless
            cur.execute("SELECT COUNT(*) AS total FROM especializaciones")
            count_row = cur.fetchone()
            total = count_row["total"] if count_row else 0
            print(f"Total filas en especializaciones: {total}")

            # Check which of the target ids already have nivel_tipo='pregrado'
            if col_row:
                cur.execute(
                    """
                    SELECT id FROM especializaciones
                    WHERE id = ANY(%s)
                      AND nivel_tipo = 'pregrado'
                    ORDER BY id
                    """,
                    (list(PREGRADO_IDS),),
                )
                already_pregrado = [r["id"] for r in cur.fetchall()]
                print(
                    f"De los ids {list(PREGRADO_IDS)}, ya tienen nivel_tipo='pregrado': "
                    f"{already_pregrado}"
                )
                pending = [i for i in PREGRADO_IDS if i not in already_pregrado]
                print(f"Pendientes de actualizar: {pending}")
            else:
                print(
                    f"Los ids {list(PREGRADO_IDS)} recibirían nivel_tipo='pregrado' tras la migración"
                )
    finally:
        conn.close()

    print()
    print("Dry-run completado. No se escribió nada. Para aplicar, usa --apply CARGAR")


def apply(sql_file: Path) -> None:
    """Execute the SQL in a single transaction and verify the results before committing."""
    print("Mode: apply")
    print()

    sql_content = sql_file.read_text(encoding="utf-8")

    ensure_database_url()
    conn = get_connection()
    try:
        conn.autocommit = False
        with conn.cursor() as cur:
            print("Ejecutando migración en una transacción...")
            cur.execute(sql_content)
            print("SQL ejecutado.")

            # Verify column exists
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name   = 'especializaciones'
                  AND column_name  = 'nivel_tipo'
                """
            )
            col_row = cur.fetchone()
            if not col_row:
                conn.rollback()
                print("ERROR: columna nivel_tipo NO existe tras la migración — ROLLBACK")
                sys.exit(1)
            print("Verificación 1 OK: columna nivel_tipo existe")

            # Verify pregrado ids
            cur.execute(
                """
                SELECT id FROM especializaciones
                WHERE id = ANY(%s)
                  AND nivel_tipo = 'pregrado'
                ORDER BY id
                """,
                (list(PREGRADO_IDS),),
            )
            pregrado_rows = [r["id"] for r in cur.fetchall()]
            missing = [i for i in PREGRADO_IDS if i not in pregrado_rows]
            if missing:
                conn.rollback()
                print(
                    f"ERROR: los ids {missing} NO tienen nivel_tipo='pregrado' — ROLLBACK"
                )
                sys.exit(1)
            print(f"Verificación 2 OK: ids {list(PREGRADO_IDS)} tienen nivel_tipo='pregrado'")

            conn.commit()
            print()
            print("Migración aplicada y verificada. COMMIT exitoso.")
    except Exception as exc:
        conn.rollback()
        print(f"ERROR durante la migración: {exc} — ROLLBACK")
        sys.exit(1)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Aplica una migración SQL de forma controlada (dry-run por defecto)."
    )
    parser.add_argument(
        "sql_file",
        help="Ruta al archivo .sql dentro de database/migrations/",
    )
    parser.add_argument(
        "--apply",
        metavar="CARGAR",
        default=None,
        help="Pasa 'CARGAR' para ejecutar la migración; cualquier otro valor es error",
    )
    args = parser.parse_args(argv)

    # Validate path first
    try:
        sql_path = validate_migration_path(args.sql_file)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    if not sql_path.exists():
        print(f"ERROR: archivo no encontrado: {sql_path}", file=sys.stderr)
        sys.exit(1)

    if args.apply is not None:
        if args.apply != "CARGAR":
            print(
                f"ERROR: --apply requiere exactamente 'CARGAR', recibido: '{args.apply}'",
                file=sys.stderr,
            )
            sys.exit(1)
        apply(sql_path)
    else:
        dry_run(sql_path)


if __name__ == "__main__":
    main()
