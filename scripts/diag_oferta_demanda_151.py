"""
Diagnóstico de solo lectura: nombres de programa en mineducacion_programas_virtuales
que coinciden con administración de empresas, y verificación de SNIES para id=151.

Uso:
    python scripts/diag_oferta_demanda_151.py

Requiere DATABASE_URL en entorno o lo pide por getpass.
"""
import sys
import os
from pathlib import Path

# repo root en sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import getpass
import psycopg2
from psycopg2.extras import RealDictCursor
from backend.database_config import get_connection_parameters

print("Mode: read-only")


def _connect():
    if "DATABASE_URL" not in os.environ:
        os.environ["DATABASE_URL"] = getpass.getpass("DATABASE_URL: ")
    cfg = get_connection_parameters()
    conn = psycopg2.connect(
        host=cfg["host"],
        port=cfg["port"],
        dbname=cfg["dbname"],
        user=cfg["user"],
        password=cfg["password"],
        sslmode=cfg.get("sslmode", "require"),
        connect_timeout=cfg.get("connect_timeout", 10),
        cursor_factory=RealDictCursor,
    )
    conn.set_session(readonly=True)
    return conn


def main():
    conn = _connect()
    cur = conn.cursor()

    # 1. ¿Existe columna de nivel/formación en mineducacion_programas_virtuales?
    cur.execute("""
        SELECT column_name
        FROM information_schema.columns
        WHERE table_name = 'mineducacion_programas_virtuales'
        ORDER BY ordinal_position
    """)
    cols = [r["column_name"] for r in cur.fetchall()]
    print(f"\n--- Columnas de mineducacion_programas_virtuales ({len(cols)} total) ---")
    nivel_cols = [c for c in cols if any(k in c.lower() for k in ["nivel", "formacion", "tipo", "grado", "modalidad"])]
    print(f"Columnas relacionadas con nivel/formación: {nivel_cols or '(ninguna detectada)'}")
    print(f"Todas las columnas: {cols}")

    # 2. Nombres distintos que coinciden con administración de empresas
    cur.execute("""
        SELECT nombre_programa, COUNT(*) AS n
        FROM mineducacion_programas_virtuales
        WHERE nombre_programa ILIKE '%administraci_n%empresas%'
          AND estado ILIKE '%activ%'
          AND modalidad ILIKE '%virtual%'
        GROUP BY nombre_programa
        ORDER BY n DESC, nombre_programa
    """)
    rows = cur.fetchall()
    print(f"\n--- Programas 'administración de empresas' activos virtuales: {len(rows)} nombres distintos ---")
    total = sum(r["n"] for r in rows)
    print(f"Total filas: {total}")
    for r in rows[:40]:
        print(f"  [{r['n']:4d}]  {r['nombre_programa']}")
    if len(rows) > 40:
        print(f"  ... y {len(rows) - 40} más")

    # 3. ¿Existe columna nivel_formacion o similar? Si sí, distribución
    for col in nivel_cols:
        cur.execute(f"""
            SELECT {col}, COUNT(*) AS n
            FROM mineducacion_programas_virtuales
            WHERE nombre_programa ILIKE '%administraci_n%empresas%'
              AND estado ILIKE '%activ%'
              AND modalidad ILIKE '%virtual%'
            GROUP BY {col}
            ORDER BY n DESC
        """)
        rows2 = cur.fetchall()
        print(f"\n  Distribución de '{col}' en ese filtro:")
        for r in rows2:
            print(f"    {r[col]}: {r['n']}")

    # 4. ¿Existe 108026 en snies_estadisticas_programa con specialization_id=151?
    cur.execute("""
        SELECT specialization_id, codigo_snies, anio, matriculados, graduados
        FROM snies_estadisticas_programa
        WHERE codigo_snies = 108026 OR specialization_id = 151
        ORDER BY anio
    """)
    snies_rows = cur.fetchall()
    print(f"\n--- snies_estadisticas_programa para SNIES=108026 / esp_id=151: {len(snies_rows)} filas ---")
    for r in snies_rows:
        print(f"  esp_id={r['specialization_id']}  snies={r['codigo_snies']}  anio={r['anio']}  "
              f"matriculados={r['matriculados']}  graduados={r['graduados']}")
    if not snies_rows:
        print("  (ninguna: necesita enlazar_snies_programas para 108026→151)")

    # 5. Muestra rápida de posibles ruido: turismo, hotelería, deportiva, negocios internacionales
    cur.execute("""
        SELECT nombre_programa, COUNT(*) AS n
        FROM mineducacion_programas_virtuales
        WHERE nombre_programa ILIKE '%administraci_n%empresas%'
          AND estado ILIKE '%activ%'
          AND modalidad ILIKE '%virtual%'
          AND (
               nombre_programa ILIKE '%tur_sm%'
            OR nombre_programa ILIKE '%hotel%'
            OR nombre_programa ILIKE '%deporti%'
            OR nombre_programa ILIKE '%negocios internacionales%'
            OR nombre_programa ILIKE '%especializaci_n%'
            OR nombre_programa ILIKE '%maestr_a%'
          )
        GROUP BY nombre_programa
        ORDER BY n DESC
    """)
    noise = cur.fetchall()
    print(f"\n--- Posible ruido a excluir (turismo/hotelería/deportiva/negocios int./posgrado): {len(noise)} ---")
    for r in noise[:20]:
        print(f"  [{r['n']:4d}]  {r['nombre_programa']}")

    conn.close()
    print("\nDiagnóstico completado (solo lectura).")


if __name__ == "__main__":
    main()
