#!/usr/bin/env python3
"""
Análisis curricular profundo de un programa.

Uso (vía workflow o CLI):
    DEEP_PROGRAM_ID=9 DEEP_PERSIST=false python scripts/run_deep_analysis.py

Variables de entorno:
    DEEP_PROGRAM_ID   ID entero positivo de la especialización (obligatorio)
    DEEP_PERSIST      "true" para insertar resultado en program_deep_analysis (default: false)
    RAILWAY_DATABASE_URL  Conexión BD (obligatorio)
    OPENAI_API_KEY    Clave OpenAI (obligatorio)

Salida:
    Línea "Mode: dry-run" o "Mode: live" al inicio.
    Resumen legible con secciones, número de asignaturas y modelo usado.
    JSON completo del resultado a /tmp/deep_analysis_result.json (artefacto CI).
    En modo live imprime el id de la fila insertada.
"""
from __future__ import annotations

import json
import os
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


def _validate_program_id() -> int:
    raw = os.environ.get("DEEP_PROGRAM_ID", "").strip()
    if not raw:
        print("ERROR: DEEP_PROGRAM_ID no está definida.", file=sys.stderr)
        sys.exit(1)
    try:
        value = int(raw)
    except ValueError:
        print(f"ERROR: DEEP_PROGRAM_ID='{raw}' no es un entero.", file=sys.stderr)
        sys.exit(1)
    if value <= 0:
        print(f"ERROR: DEEP_PROGRAM_ID debe ser un entero positivo (recibido: {value}).", file=sys.stderr)
        sys.exit(1)
    return value


def _parse_persist() -> bool:
    return os.environ.get("DEEP_PERSIST", "false").strip().lower() == "true"


def _count_competencias(analysis: dict) -> int:
    cats = (
        "herramientas_tecnicas",
        "competencias_metodologicas",
        "habilidades_transversales",
        "gestion_y_negocio",
        "marcos_estandares_referentes",
    )
    return sum(len(analysis.get(c) or []) for c in cats)


def main() -> None:
    program_id = _validate_program_id()
    persist = _parse_persist()
    mode = "live" if persist else "dry-run"

    print(f"Mode: {mode}")
    print("=" * 70)
    print(f"Análisis Curricular Profundo — program_id={program_id}")
    print("=" * 70)

    from intelligence.curriculum_deep_analysis_engine import build_deep_analysis

    result = build_deep_analysis(program_id, persist=persist)

    analysis = result["analysis"]
    program_name = result["program_name"]
    model_version = result["model_version"]
    generated_at = result["generated_at"]
    persisted_id = result.get("persisted_id")

    # ── Conteo de asignaturas (campo no devuelto directamente por el motor;
    #    lo reconstruimos desde las asignaturas referenciadas en las competencias)
    all_asignaturas: set[str] = set()
    for cat in (
        "herramientas_tecnicas",
        "competencias_metodologicas",
        "habilidades_transversales",
        "gestion_y_negocio",
        "marcos_estandares_referentes",
    ):
        for item in analysis.get(cat) or []:
            for a in item.get("asignaturas") or []:
                all_asignaturas.add(a)

    n_competencias = _count_competencias(analysis)

    # ── Resumen legible ──────────────────────────────────────────────────────
    print()
    print(f"  Programa           : {program_name}")
    print(f"  Modelo             : {model_version}")
    print(f"  Generado           : {generated_at}")
    print(f"  Orientación        : {analysis.get('orientacion_predominante', '—')}")
    print(f"  Competencia global : {analysis.get('competencia_global', '—')}")
    print()
    print(f"  Asignaturas referenciadas : {len(all_asignaturas)}")
    print(f"  Competencias totales      : {n_competencias}")
    print()

    sections = [
        ("herramientas_tecnicas",        "Herramientas técnicas"),
        ("competencias_metodologicas",   "Competencias metodológicas"),
        ("habilidades_transversales",    "Habilidades transversales"),
        ("gestion_y_negocio",            "Gestión y negocio"),
        ("marcos_estandares_referentes", "Marcos / estándares"),
        ("fortalezas",                   "Fortalezas"),
        ("debilidades",                  "Debilidades"),
        ("perfil_ocupacional",           "Perfil ocupacional"),
        ("recomendaciones_priorizadas",  "Recomendaciones priorizadas"),
    ]

    for key, label in sections:
        items = analysis.get(key) or []
        count = len(items)
        print(f"  {label:<35}  {count:>3} elemento(s)")
        if key in ("herramientas_tecnicas", "competencias_metodologicas",
                   "marcos_estandares_referentes"):
            for item in items[:5]:
                ev = item.get("evidencia", "?")
                print(f"    · [{ev}] {item.get('nombre', '')}")
            if count > 5:
                print(f"    … y {count - 5} más")
        elif key == "debilidades":
            for item in items[:3]:
                impacto = item.get("impacto", "?")
                origen = item.get("origen", "?")
                print(f"    · [{impacto}/{origen}] {item.get('hallazgo', '')}")
            if count > 3:
                print(f"    … y {count - 3} más")
        print()

    print("─" * 70)
    print(f"Síntesis ejecutiva:")
    sintesis = analysis.get("sintesis_ejecutiva", "")
    for line in (sintesis or "—").splitlines():
        print(f"  {line}")

    if mode == "live":
        print()
        print("─" * 70)
        if persisted_id and persisted_id > 0:
            print(f"Fila insertada en program_deep_analysis — id={persisted_id}")
        else:
            print("ADVERTENCIA: modo live pero persist falló o devolvió id inválido.")

    print()
    print("=" * 70)
    print(f"Análisis completado. Mode: {mode}")

    # ── Artefacto JSON ───────────────────────────────────────────────────────
    out_path = Path("/tmp/deep_analysis_result.json")
    out_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"JSON completo guardado en {out_path}")


if __name__ == "__main__":
    main()
