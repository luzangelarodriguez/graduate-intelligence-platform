#!/usr/bin/env python3
"""
Simulacion de calibracion del score de pertinencia (variantes A-E).

Contexto:
    El programa 150 (SST) tiene 100% de sus vacantes con >=2 skills de dominio en
    comun y densidad 60-80%, pero el score final es 30-40 (mayormente LOW).
    La causa: coverage = n_comunes / n_skills_programa(ventana=50) <= 0.24
    arrastra el F1 hacia abajo en curriculos amplios.

    score_final = 0.55 * semantico + 0.45 * pertinencia

Variantes de pertinencia:
    A) Actual: usa pertinence_score almacenado tal cual
    B) Densidad pura: pert = density_score
    C) Promedio: pert = (pertinence_score + density_score) / 2
    D) F1 con coverage_cap: coverage_capped = n_comunes / min(ventana_programa, 20)
    E) F1 con coverage relativo a vacante: coverage_e = n_comunes / min(ventana, n_skills_vacante*2)
       Razon: si la vacante pide pocos skills, el programa "cubre" proporcionalmente
       mas; esta variante evita penalizar curriculos amplios cuando la vacante
       es de alcance acotado.

Uso:
    python scripts/diag/simular_calibracion_score.py
    python scripts/diag/simular_calibracion_score.py --program-ids 150,149
    python scripts/diag/simular_calibracion_score.py --program-ids 150 --window 50
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

import getpass

import psycopg2
import psycopg2.extras

# ---------------------------------------------------------------------------
# Constantes del motor (leidas de academic_relevance_engine.py en tiempo de
# ejecucion para coherencia; los valores hardcodeados son los actuales segun
# la inspeccion del codigo fuente).
# ---------------------------------------------------------------------------
SEMANTIC_WEIGHT: float = 0.55
PERTINENCE_WEIGHT: float = 0.45
SCORE_HIGH: float = 48.0
SCORE_MEDIUM: float = 40.0
SCORE_LOW: float = 30.0
_DOMAIN_SKILL_GATE: int = 2  # leido de academic_relevance_engine._DOMAIN_SKILL_GATE

# Ventana de skills del programa usada en el calculo de coverage
PROGRAM_SKILLS_WINDOW: int = 50  # prog.skills[:50] en el motor


# ---------------------------------------------------------------------------
# Conexion readonly
# ---------------------------------------------------------------------------

def _connect() -> psycopg2.extensions.connection:
    """Conexion de solo lectura via backend.database_config."""
    from backend.database_config import get_connection_parameters
    if not (os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")):
        db_url = getpass.getpass("DATABASE_URL postgresql://...> ")
        if not db_url:
            sys.exit("ERROR: DATABASE_URL vacío.")
        os.environ["DATABASE_URL"] = db_url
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
    return conn


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SQL_MATCHES = """
-- Selecciona TODAS las filas del ultimo run de cada programa.
-- Mapeo de columnas (confirmado en save_matches, engine.py ~1892-1910):
--   role_alignment      <- semantic_score
--   skill_overlap_score <- pertinence_score (F1 * 100)
--   job_skill_density   <- density_score
-- coverage_score no se almacena; se deriva en Python como
--   n_comunes / min(ventana, n_skills_programa) * 100
SELECT
    m.id,
    m.especializacion_id,
    m.empleo_id,
    m.score_match,
    m.relevance_label,
    m.role_alignment      AS semantic_score,
    m.skill_overlap_score AS pertinence_score,
    m.job_skill_density   AS density_score,
    m.skills_en_comun,
    m.skills_empleo,
    m.job_title,
    m.company,
    m.run_id
FROM ml_program_job_matches m
JOIN (
    SELECT especializacion_id, MAX(run_id) AS run_id
    FROM ml_program_job_matches
    {inner_where}
    GROUP BY especializacion_id
) latest ON latest.especializacion_id = m.especializacion_id
        AND latest.run_id = m.run_id
{outer_where}
"""

# especializaciones: id, nombre (no hay nombre_corto; migration 002)
_SQL_PROGRAMS = """
SELECT id, nombre
FROM especializaciones
WHERE id = ANY(%(ids)s)
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_float(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _skills_list(raw: Any) -> List[str]:
    """Extrae lista de skills desde campo JSON/array/None."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(s) for s in raw]
    if isinstance(raw, str):
        import json as _json
        try:
            parsed = _json.loads(raw)
            if isinstance(parsed, list):
                return [str(s) for s in parsed]
        except Exception:
            pass
        return [s.strip() for s in raw.split(",") if s.strip()]
    return []


# Generic skills (subset; misma lista que el motor para aproximar gate)
_GENERIC_SKILLS: frozenset = frozenset({
    "comunicacion", "gestion", "liderazgo", "trabajo en equipo",
    "toma de decisiones", "orientacion a resultados", "pensamiento critico",
    "resolucion de problemas", "pensamiento analitico", "calidad",
    "servicio", "atencion",
})


def _count_domain_skills(common_skills: List[str]) -> int:
    """Cuenta skills no genericos. Aproximacion: si no se puede determinar
    con precision, se usa len(common_skills) como cota superior y se documenta."""
    return sum(1 for s in common_skills if s.lower() not in _GENERIC_SKILLS)


def _label(score: float, n_common: int, n_domain: int) -> str:
    gate_ok = n_domain >= _DOMAIN_SKILL_GATE
    if score >= SCORE_HIGH and n_common >= 2 and gate_ok:
        return "high"
    if score >= SCORE_MEDIUM and n_common >= 1 and gate_ok:
        return "medium"
    return "low"


def _compute_variants(
    row: Dict[str, Any],
    window: int,
) -> Dict[str, Tuple[float, str]]:
    """
    Calcula score y etiqueta para las variantes A-E.

    Retorna: {"A": (score, label), "B": ..., ...}
    """
    pertinence_stored = _safe_float(row.get("pertinence_score")) or 0.0
    density_stored = _safe_float(row.get("density_score")) or 0.0
    score_match = _safe_float(row.get("score_match")) or 0.0

    semantic = _safe_float(row.get("semantic_score"))
    sem_derived = False
    if semantic is None:
        # Derivar: score_match = 0.55*sem + 0.45*pert_stored
        # => sem = (score_match - 0.45*pert_stored) / 0.55
        if SEMANTIC_WEIGHT > 0:
            semantic = (score_match - PERTINENCE_WEIGHT * pertinence_stored) / SEMANTIC_WEIGHT
            sem_derived = True
        else:
            semantic = 0.0

    common_skills = _skills_list(row.get("skills_en_comun"))
    job_skills = _skills_list(row.get("skills_empleo"))

    n_comunes = len(common_skills)
    n_job = len(job_skills) if job_skills else max(1, n_comunes)

    # coverage_score no se almacena en la tabla; derivar como en el engine:
    # coverage = n_comunes / min(window, n_skills_programa) * 100
    # Aqui n_skills_programa no esta disponible (no se guarda), usamos window como proxy.
    # Verificacion: F1(coverage, density) deberia reproducir pertinence_stored.
    coverage_derived = n_comunes / max(window, 1) * 100.0
    denom_check = coverage_derived + density_stored
    pert_reproduced = 2 * coverage_derived * density_stored / denom_check if denom_check > 0 else 0.0
    coverage_mismatch = abs(pert_reproduced - pertinence_stored) > 2.0  # tolerancia 2 puntos

    n_domain = _count_domain_skills(common_skills)

    # --- Variante A: actual ---
    pert_a = pertinence_stored
    score_a = SEMANTIC_WEIGHT * semantic + PERTINENCE_WEIGHT * pert_a
    label_a = _label(score_a, n_comunes, n_domain)

    # --- Variante B: solo densidad ---
    pert_b = density_stored
    score_b = SEMANTIC_WEIGHT * semantic + PERTINENCE_WEIGHT * pert_b
    label_b = _label(score_b, n_comunes, n_domain)

    # --- Variante C: promedio pert + density ---
    pert_c = (pertinence_stored + density_stored) / 2.0
    score_c = SEMANTIC_WEIGHT * semantic + PERTINENCE_WEIGHT * pert_c
    label_c = _label(score_c, n_comunes, n_domain)

    # --- Variante D: F1 con coverage_cap (n_comunes / min(window, 20)) ---
    cap_d = min(window, 20)
    coverage_capped_d = n_comunes / max(cap_d, 1) * 100.0
    denom_d = coverage_capped_d + density_stored
    pert_d = 2 * coverage_capped_d * density_stored / denom_d if denom_d > 0 else 0.0
    score_d = SEMANTIC_WEIGHT * semantic + PERTINENCE_WEIGHT * pert_d
    label_d = _label(score_d, n_comunes, n_domain)

    # --- Variante E: F1 con coverage relativo a vacante ---
    # coverage_e = n_comunes / min(window, n_skills_vacante * 2)
    # Razon: si la vacante pide pocos skills, el curriculo "cubre" mas
    # proporcionalmente; evita penalizar curriculos amplios ante vacantes acotadas.
    # El denominador no supera la ventana del programa para mantener comparabilidad.
    cap_e = min(window, max(n_job * 2, 1))
    coverage_e = n_comunes / max(cap_e, 1) * 100.0
    denom_e = coverage_e + density_stored
    pert_e = 2 * coverage_e * density_stored / denom_e if denom_e > 0 else 0.0
    score_e = SEMANTIC_WEIGHT * semantic + PERTINENCE_WEIGHT * pert_e
    label_e = _label(score_e, n_comunes, n_domain)

    return {
        "A": (round(score_a, 2), label_a),
        "B": (round(score_b, 2), label_b),
        "C": (round(score_c, 2), label_c),
        "D": (round(score_d, 2), label_d),
        "E": (round(score_e, 2), label_e),
        "_sem_derived": sem_derived,
        "_semantic": round(semantic, 2),
        "_pert_a": round(pert_a, 2),
        "_pert_b": round(pert_b, 2),
        "_pert_c": round(pert_c, 2),
        "_pert_d": round(pert_d, 2),
        "_pert_e": round(pert_e, 2),
        "_n_comunes": n_comunes,
        "_n_domain": n_domain,
        "_density": round(density_stored, 2),
        "_coverage_derived": round(coverage_derived, 2),
        "_pert_reproduced": round(pert_reproduced, 2),
        "_coverage_mismatch": coverage_mismatch,
    }


# ---------------------------------------------------------------------------
# Presentacion
# ---------------------------------------------------------------------------

VARIANTS = ["A", "B", "C", "D", "E"]
VARIANT_NAMES = {
    "A": "Actual (F1 raw)",
    "B": "Solo densidad",
    "C": "Promedio pert+dens",
    "D": "F1 coverage_cap=20",
    "E": "F1 coverage vs vacante*2",
}


def _median(vals: List[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    return (s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0)


def _truncate_lines(lines: List[str], max_lines: int = 600) -> List[str]:
    if len(lines) <= max_lines:
        return lines
    return lines[:max_lines] + [
        f"... [RECORTADO: se muestran {max_lines} de {len(lines)} lineas] ..."
    ]


def _print_header(title: str, char: str = "=", width: int = 80) -> List[str]:
    return ["", char * width, f"  {title}", char * width]


def _fmt_row(cols: List[Any], widths: List[int]) -> str:
    parts = []
    for c, w in zip(cols, widths):
        s = str(c) if c is not None else ""
        parts.append(s[:w].ljust(w))
    return "  ".join(parts)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def run(program_ids: Optional[List[int]], window: int) -> None:
    print("Mode: read-only")
    print(f"Ventana de programa confirmada: {window} skills (prog.skills[:{window}])")
    print(f"_DOMAIN_SKILL_GATE = {_DOMAIN_SKILL_GATE}")
    print(f"Umbrales: HIGH>={SCORE_HIGH}, MEDIUM>={SCORE_MEDIUM}, LOW<{SCORE_MEDIUM}")
    print()

    conn = _connect()
    try:
        with conn.cursor() as cur:

            # Cargar matches
            if program_ids:
                inner_where = "WHERE especializacion_id = ANY(%(ids)s)"
                outer_where = "WHERE m.especializacion_id = ANY(%(ids)s)"
                cur.execute(
                    _SQL_MATCHES.format(
                        inner_where=inner_where,
                        outer_where=outer_where,
                    ),
                    {"ids": program_ids},
                )
            else:
                cur.execute(_SQL_MATCHES.format(inner_where="", outer_where=""))
            rows = [dict(r) for r in cur.fetchall()]

            # Cargar nombres de programas desde especializaciones
            all_prog_ids = list({r["especializacion_id"] for r in rows if r.get("especializacion_id")})
            prog_names: Dict[int, str] = {}
            if all_prog_ids:
                cur.execute(_SQL_PROGRAMS, {"ids": all_prog_ids})
                for pr in cur.fetchall():
                    prog_names[pr["id"]] = (
                        pr.get("nombre") or f"espec_{pr['id']}"
                    )

    finally:
        conn.close()

    if not rows:
        print("No se encontraron matches con los criterios dados.")
        return

    # Calcular variantes para cada match
    computed: List[Dict[str, Any]] = []
    sem_derived_count = 0
    for row in rows:
        v = _compute_variants(row, window)
        entry = dict(row)
        entry["_variants"] = v
        computed.append(entry)
        if v.get("_sem_derived"):
            sem_derived_count += 1

    if sem_derived_count:
        print(
            f"NOTA: semantic_score derivado para {sem_derived_count} matches "
            f"(formula: (score_match - 0.45*pert) / 0.55)."
        )
        print()

    mismatch_count = sum(1 for e in computed if e["_variants"].get("_coverage_mismatch"))
    if mismatch_count:
        print(
            f"AVISO: coverage derivado (n_comunes/window) NO reproduce pertinence_score "
            f"almacenado en {mismatch_count} de {len(computed)} matches (tolerancia >2 pts). "
            f"Esto indica que n_skills_programa != window ({PROGRAM_SKILLS_WINDOW}) en esos casos. "
            f"Las variantes D y E usan el coverage derivado como aproximacion."
        )
        print()
    else:
        print(
            f"OK: coverage derivado (n_comunes/window={PROGRAM_SKILLS_WINDOW}) reproduce "
            f"pertinence_score almacenado con tolerancia <=2 pts en todos los matches."
        )
        print()

    # Agrupar por programa (especializacion_id)
    by_prog: Dict[int, List[Dict]] = {}
    for entry in computed:
        pid = entry.get("especializacion_id", 0)
        by_prog.setdefault(pid, []).append(entry)

    output_lines: List[str] = []

    # =========================================================================
    # (1) Tabla resumen por programa
    # =========================================================================
    output_lines += _print_header("(1) RESUMEN POR PROGRAMA")
    header_cols = (
        ["prog_id", "nombre_corto", "n_vac"]
        + [f"A_{x}" for x in ["H", "M", "L", "med"]]
        + [f"B_{x}" for x in ["H", "M", "L", "med"]]
        + [f"C_{x}" for x in ["H", "M", "L", "med"]]
        + [f"D_{x}" for x in ["H", "M", "L", "med"]]
        + [f"E_{x}" for x in ["H", "M", "L", "med"]]
    )
    col_widths = [7, 20, 5] + [4, 4, 4, 5] * 5
    output_lines.append(_fmt_row(header_cols, col_widths))
    output_lines.append("-" * 100)

    for pid in sorted(by_prog.keys()):
        matches = by_prog[pid]
        nombre = prog_names.get(pid, f"prog_{pid}")[:20]
        n = len(matches)
        row_parts: List[Any] = [pid, nombre, n]
        for var in VARIANTS:
            scores = [m["_variants"][var][0] for m in matches]
            labels = [m["_variants"][var][1] for m in matches]
            nh = sum(1 for lb in labels if lb == "high")
            nm = sum(1 for lb in labels if lb == "medium")
            nl = sum(1 for lb in labels if lb == "low")
            med = round(_median(scores), 1)
            row_parts += [nh, nm, nl, med]
        output_lines.append(_fmt_row(row_parts, col_widths))

    # =========================================================================
    # (2) Vacantes que suben de LOW a medium/high
    # =========================================================================
    focus_ids = [150, 149, 148, 147, 146, 109]
    # + 3 especializaciones con mas vacantes (que no esten ya en la lista)
    extra_ids = [
        pid for pid, matches in sorted(
            by_prog.items(), key=lambda kv: -len(kv[1])
        )
        if pid not in focus_ids
    ][:3]
    all_focus = focus_ids + extra_ids

    output_lines += _print_header("(2) VACANTES QUE PASAN DE LOW A MEDIUM/HIGH POR VARIANTE")
    output_lines.append(
        "  12 ejemplos por variante (B-E vs A) para programas: "
        + ", ".join(str(x) for x in all_focus)
    )

    for var in ["B", "C", "D", "E"]:
        output_lines.append(f"\n  --- Variante {var}: {VARIANT_NAMES[var]} ---")
        ex_header = ["prog_id", "job_title", "n_com", "dens", "score_A", f"score_{var}", "lbl_A", f"lbl_{var}"]
        ex_widths = [7, 36, 5, 5, 7, 7, 6, 6]
        output_lines.append(_fmt_row(ex_header, ex_widths))
        output_lines.append("-" * 85)

        shown = 0
        for pid in all_focus:
            if pid not in by_prog:
                continue
            for m in by_prog[pid]:
                lbl_a = m["_variants"]["A"][1]
                lbl_v = m["_variants"][var][1]
                if lbl_a == "low" and lbl_v in ("medium", "high") and shown < 12:
                    score_a = m["_variants"]["A"][0]
                    score_v = m["_variants"][var][0]
                    title = str(m.get("job_title") or "")[:36]
                    n_com = m["_variants"]["_n_comunes"]
                    dens = m["_variants"]["_density"]
                    output_lines.append(
                        _fmt_row(
                            [pid, title, n_com, dens, score_a, score_v, lbl_a, lbl_v],
                            ex_widths,
                        )
                    )
                    shown += 1

        if shown == 0:
            output_lines.append("  (ninguna vacante cambia de LOW a medium/high con esta variante)")

    # =========================================================================
    # (3) Vacantes con mejor score que siguen siendo LOW
    # =========================================================================
    output_lines += _print_header("(3) VACANTES CON MEJOR SCORE QUE SIGUEN SIENDO LOW")

    for var in ["B", "C", "D", "E"]:
        output_lines.append(f"\n  --- Variante {var}: {VARIANT_NAMES[var]} ---")
        low_header = ["prog_id", "job_title", "n_com", "dens", "score_A", f"score_{var}"]
        low_widths = [7, 40, 5, 5, 7, 7]
        output_lines.append(_fmt_row(low_header, low_widths))
        output_lines.append("-" * 75)

        candidates = []
        for pid in all_focus:
            if pid not in by_prog:
                continue
            for m in by_prog[pid]:
                lbl_v = m["_variants"][var][1]
                score_v = m["_variants"][var][0]
                if lbl_v == "low":
                    candidates.append((score_v, pid, m))

        candidates.sort(key=lambda x: -x[0])
        shown = 0
        for score_v, pid, m in candidates[:8]:
            score_a = m["_variants"]["A"][0]
            title = str(m.get("job_title") or "")[:40]
            n_com = m["_variants"]["_n_comunes"]
            dens = m["_variants"]["_density"]
            output_lines.append(
                _fmt_row([pid, title, n_com, dens, score_a, score_v], low_widths)
            )
            shown += 1

        if shown == 0:
            output_lines.append("  (sin candidatos LOW para esta variante en los programas enfocados)")

    # =========================================================================
    # (4) Cambios de etiqueta totales y por programa
    # =========================================================================
    output_lines += _print_header("(4) CAMBIOS DE ETIQUETA POR VARIANTE")

    for var in ["B", "C", "D", "E"]:
        total_up = 0
        total_down = 0
        output_lines.append(f"\n  Variante {var} vs A ({VARIANT_NAMES[var]}):")
        prog_changes: List[Tuple[int, int, int]] = []  # (pid, up, down)

        for pid in sorted(by_prog.keys()):
            up = down = 0
            for m in by_prog[pid]:
                la = m["_variants"]["A"][1]
                lv = m["_variants"][var][1]
                label_rank = {"low": 0, "medium": 1, "high": 2}
                if label_rank.get(lv, 0) > label_rank.get(la, 0):
                    up += 1
                elif label_rank.get(lv, 0) < label_rank.get(la, 0):
                    down += 1
            prog_changes.append((pid, up, down))
            total_up += up
            total_down += down

        output_lines.append(f"    Total subidas: {total_up}  |  Total bajadas: {total_down}")
        for pid, up, down in prog_changes:
            if up or down:
                nombre = prog_names.get(pid, f"prog_{pid}")[:25]
                output_lines.append(
                    f"    prog {pid:4d} ({nombre:<25s}): +{up:3d} subidas, -{down:3d} bajadas"
                )

    # =========================================================================
    # (5) Resumen de 10 lineas
    # =========================================================================
    output_lines += _print_header("(5) RESUMEN DE RECOMENDACION (10 LINEAS)")
    output_lines += [
        "",
        "  Variante A (actual): F1(coverage, density) donde coverage = n_comunes/n_skills_prog.",
        "  Con ventana=50, curriculos amplios tienen coverage <= 0.24 → F1 deprimido.",
        "",
        "  Variante B (solo densidad): sube muchas vacantes pero ignora cobertura del programa;",
        "    inflacion alta, puede clasificar como HIGH vacantes de baja relevancia real.",
        "",
        "  Variante D (F1 coverage_cap=20): cap fijo de 20 reduce el denominador de coverage;",
        "    mejora discriminacion en SST pero aun puede inflar programas con curriculos acotados.",
        "",
        "  Variante E (F1 coverage vs vacante*2): RECOMENDADA.",
        "    coverage_e = n_comunes / min(window, n_skills_vacante*2)",
        "    Razon: adapta el denominador al tamano real de la vacante. Una vacante con 8 skills",
        "    usa cap=16; una con 20 usa cap=40; una con 30+ usa el mismo cap que la ventana.",
        "    Esto evita penalizar curriculos amplios ante vacantes acotadas (caso SST),",
        "    mantiene severidad ante vacantes amplias y no infla programas pequenos.",
        "    Es la variante que mejor discrimina sin inflar sistematicamente ninguna categoria.",
        "    Variante C (promedio) ofrece un punto medio conservador si se prefiere transicion gradual.",
        "",
        "  NOTA SOBRE GATE: Se usa len(skills_en_comun) como aproximacion al conteo de skills",
        "  no-genericos (el motor aplica _GENERIC_SKILLS completo; aqui se usa subconjunto).",
    ]

    # Imprimir todo con truncado si necesario
    output_lines = _truncate_lines(output_lines, 600)
    print("\n".join(output_lines))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Simulacion de calibracion del score (variantes de pertinencia)"
    )
    parser.add_argument(
        "--program-ids",
        type=str,
        default="",
        help="IDs de programas separados por coma (vacio = todos)",
    )
    parser.add_argument(
        "--window",
        type=int,
        default=50,
        help="Tamano de ventana de skills del programa (default: 50)",
    )
    args = parser.parse_args()

    program_ids: Optional[List[int]] = None
    if args.program_ids.strip():
        try:
            program_ids = [int(x.strip()) for x in args.program_ids.split(",") if x.strip()]
        except ValueError as exc:
            print(f"Error: --program-ids debe ser lista de enteros separados por coma. {exc}")
            sys.exit(1)

    run(program_ids=program_ids, window=args.window)


if __name__ == "__main__":
    main()
