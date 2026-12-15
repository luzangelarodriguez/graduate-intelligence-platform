"""
Agrega skills a microcurriculo_skills de un programa leyendo un archivo
scripts/ingesta/agregar_skills_<program_id>.txt (una skill por línea,
formato  skill|origen  donde origen es 'curriculo' o 'perfil_egreso').

La skill se asocia a una asignatura existente del programa determinada por
el mapa _ASIGNATURA_MAP definido en este script.  Si la asignatura destino
no existe en la BD para ese programa el script aborta.

Modos:
  Ensayo  (sin --apply): imprime qué se insertaría, no escribe nada.
  Live    (--apply)    : escribe respaldo JSON → INSERT en transacción →
                         verifica conteo ANTES del commit → commit o rollback.

Protecciones:
  - Idempotente: omite skills cuya skill_normalized ya existe en el
    microcurrículo destino con cualquier tipo_skill (evita duplicar una
    skill presente con otro tipo).  El INSERT usa siempre tipo_skill='dominio'
    y respeta la restricción única (microcurriculo_id, skill_normalized, tipo_skill).
  - Aborta si program_id no existe en especializaciones.
  - Aborta si la asignatura mapeada no existe en microcurriculos para ese programa.
  - Aborta si no se encuentra el archivo de skills.
  - Respaldo escrito ANTES del insert.
  - Verificación del conteo dentro de la misma transacción, ANTES del commit;
    si no coincide → rollback + exit 1.
  - Sin confirmación interactiva (la protección es el workflow y el respaldo).

Uso:
    python scripts/ingesta/agregar_skills_programa.py --program-id 148
    python scripts/ingesta/agregar_skills_programa.py --program-id 148 --apply
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

from ml.academic_relevance_engine import connect  # noqa: E402

# ---------------------------------------------------------------------------
# Mapa skill → asignatura destino
# La clave es el nombre de skill normalizado (sin tildes, minúsculas).
# El valor es el nombre exacto de la asignatura tal como aparece en la BD.
# ---------------------------------------------------------------------------

_ASIGNATURA_MAP_BY_PROGRAM: dict[int, dict[str, str]] = {
    148: {
        "pedagogia":               "Didáctica General",
        "pedagogia infantil":      "Didáctica General",
        "docencia":                "Didáctica General",
        "ensenanza":               "Didáctica General",
        "primera infancia":        "Educación Temprana",
        "educacion preescolar":    "Educación Temprana",
        "educacion inicial":       "Educación Temprana",
        "jardin infantil":         "Educación Temprana",
        "desarrollo infantil":     "Educación Temprana",
    },
    149: {
        "contabilidad":            "Contabilidad Financiera",
        "niif":                    "Contabilidad Financiera II",
        "costos":                  "Contabilidad de Costos I",
        "presupuesto":             "Presupuestos",
        "impuestos":               "Tributaria I",
        "tributario":              "Tributaria I",
        "impuesto de renta":       "Tributaria II",
        "auditoria":               "Revisoría Fiscal",
        "revisor fiscal":          "Revisoría Fiscal",
        "siigo":                   "Contabilidad Financiera",
        "nomina":                  "Contabilidad Financiera III",
        "excel":                   "Dirección Financiera",
        "contador publico":        "Práctica Profesional",
        "ifrs":                    "Práctica Profesional",
        "conciliacion bancaria":   "Práctica Profesional",
        "tesoreria":               "Práctica Profesional",
        "helisa":                  "Práctica Profesional",
        "alegra":                  "Práctica Profesional",
        "world office":            "Práctica Profesional",
    },
    150: {
        "seguridad industrial":                                "Seguridad Industrial I (Peligros de Seguridad)",
        "inspeccion de seguridad":                            "Seguridad Industrial I (Peligros de Seguridad)",
        "higiene":                                            "Higiene Industrial I (Peligros Físicos)",
        "trabajo en alturas":                                 "Seguridad Industrial II (Tareas de Alto Riesgo)",
        "matriz de riesgos":                                  "Identificación de peligros y valoración de riesgos",
        "valoracion de riesgos":                              "Identificación de peligros y valoración de riesgos",
        "analisis de riesgo":                                 "Identificación de peligros y valoración de riesgos",
        "riesgo laboral":                                     "Identificación de peligros y valoración de riesgos",
        "medicina del trabajo":                               "Medicina Preventiva en el Trabajo",
        "medicina laboral":                                   "Medicina Preventiva en el Trabajo",
        "promocion de la salud":                              "Medicina Preventiva en el Trabajo",
        "accidente de trabajo":                               "Legislación de la Seguridad y Salud en el Trabajo",
        "copasst":                                            "Gestión de la Seguridad y Salud en el Trabajo",
        "sg-sst":                                             "Gestión de la Seguridad y Salud en el Trabajo",
        "sgsst":                                             "Gestión de la Seguridad y Salud en el Trabajo",
        "sistema de gestion de seguridad y salud en el trabajo": "Gestión de la Seguridad y Salud en el Trabajo",
        "auditoria sst":                                      "Gestión de la Seguridad y Salud en el Trabajo",
        "gestion del riesgo":                                 "Gestión del Riesgo en Emergencias y Desastres",
        "brigada de emergencia":                              "Gestión del Riesgo en Emergencias y Desastres",
        "hse":                                                "Práctica Profesional",
        "arl":                                                "Práctica Profesional",
        "indicadores sst":                                    "Práctica Profesional",
        "examenes medicos ocupacionales":                     "Práctica Profesional",
        "inspeccion de puestos de trabajo":                   "Práctica Profesional",
    },
    151: {
        # Estrategia y dirección
        "planeacion estrategica":          "Gerencia Estratégica de la Empresa I",
        "direccion estrategica":           "Gerencia Estratégica de la Empresa I",
        "cuadro de mando integral":        "Gerencia Estratégica de la Empresa I",
        "estrategia empresarial":          "Gerencia Estratégica de la Empresa I",
        # Finanzas
        "gerencia financiera":             "Gerencia Financiera",
        "analisis financiero":             "Gerencia Financiera",
        "matematica financiera":           "Matemática Financiera",
        "estados financieros":             "Contabilidad Financiera",
        "mercado de valores":              "Análisis de mercados y valores financieros",
        "inversiones":                     "Análisis de mercados y valores financieros",
        # Contabilidad e impuestos
        "contabilidad":                    "Contabilidad Financiera",
        "niif":                            "Contabilidad Financiera",
        "costos":                          "Contabilidad de Costos",
        "costeo":                          "Contabilidad de Costos",
        "impuestos":                       "Régimen tributario empresarial",
        "tributario":                      "Régimen tributario empresarial",
        "declaracion de renta":            "Régimen tributario empresarial",
        # Talento humano
        "gestion del talento humano":      "Gerencia del Talento Humano I",
        "seleccion de personal":           "Gestión del Talento Humano II",
        "legislacion laboral":             "Legislación Laboral Colombiana",
        "comportamiento organizacional":   "Teoría y Comportamiento Organizacional",
        # Operaciones y procesos
        "gestion de operaciones":          "Gerencia de Operaciones",
        "cadena de suministro":            "Gerencia de Operaciones",
        "logistica":                       "Gerencia de Operaciones",
        "inventarios":                     "Gerencia de Operaciones",
        "mejora continua":                 "Gerencia de Operaciones",
        # Calidad y SST
        "sistema de gestion de calidad":   "Electiva de Profundización I: Sistema de Gestión de la Calidad ISO 9001",
        "iso 9001":                        "Electiva de Profundización I: Sistema de Gestión de la Calidad ISO 9001",
        "gestion ambiental":               "Electiva de Profundización II: Sistema de Gestión Ambiental ISO 14001",
        "iso 14001":                       "Electiva de Profundización II: Sistema de Gestión Ambiental ISO 14001",
        "sg-sst":                          "Gestión de la calidad en Seguridad y Salud en el Trabajo",
        # Comercial y ventas
        "gestion comercial":               "Gerencia Comercial",
        "ventas":                          "Gerencia Comercial",
        # Marketing digital
        "marketing digital":               "Estrategias de Marketing Digital",
        "plan de marketing digital":       "Electiva de Profundización, Optativa I. Plan de Marketing Digital",
        "redes sociales":                  "Estrategias de Marketing Digital",
        "community manager":               "Electiva de Profundización IV: Community Management y Social Media",
        "seo":                             "Estrategias de Marketing Digital",
        "google ads":                      "Estrategias de Marketing Digital",
        "email marketing":                 "Estrategias de Marketing Digital",
        "comercio electronico":            "COMERCIO ELECTRÓNICO Y MODELOS DE NEGOCIO EN INTERNET",
        "investigacion de mercados":       "Estrategias de Marketing Digital",
        # Habilidades directivas
        "liderazgo":                       "Electiva I: Coaching y Liderazgo",
        "coaching":                        "Electiva I: Coaching y Liderazgo",
        "trabajo en equipo":               "Habilidades Directivas",
        "toma de decisiones":              "Habilidades Directivas",
        "negociacion":                     "CONFLICTO Y NEGOCIACIÓN",
        "resolucion de conflictos":        "CONFLICTO Y NEGOCIACIÓN",
        # Innovación y emprendimiento
        "innovacion":                      "Electiva II: Innovación",
        "design thinking":                 "Electiva II: Innovación",
        "emprendimiento":                  "Creación y gestión de empresas en el entorno digital",
        "plan de negocios":                "Creación y gestión de empresas en el entorno digital",
        "modelo de negocio":               "COMERCIO ELECTRÓNICO Y MODELOS DE NEGOCIO EN INTERNET",
        # Cuantitativo y datos
        "estadistica":                     "Estadística",
        "analisis de datos":               "Tecnología e Información en la Empresa Digital",
        "excel":                           "Tecnología e Información en la Empresa Digital",
        "transformacion digital":          "Tecnología e Información en la Empresa Digital",
        "power bi":                        "Práctica Empresarial",
        # Derecho
        "derecho comercial":               "Fundamentos de Derecho Mercantil y Sociedades",
        # RSE
        "responsabilidad social empresarial": "Gestión Pública y de Responsabilidad Social",
        # Perfil de egreso → Práctica Empresarial
        "kpi":                             "Práctica Empresarial",
        "indicadores de gestion":          "Práctica Empresarial",
        "presupuestos":                    "Práctica Empresarial",
        "gestion de procesos":             "Práctica Empresarial",
        "gestion administrativa":          "Práctica Empresarial",
        "control de gestion":              "Práctica Empresarial",
        "gestion de proyectos":            "Práctica Empresarial",
    },
}

# ---------------------------------------------------------------------------
# Normalización
# ---------------------------------------------------------------------------

def _norm(text: Any) -> str:
    """Lowercase, strip combining diacritics, collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", str(text).lower())
    return re.sub(
        r"\s+", " ", "".join(c for c in nfkd if not unicodedata.combining(c))
    ).strip()


def _norm_asig(name: str) -> str:
    """Lowercase, strip accents and Unicode format chars (Cf, e.g. \\u202c) — for asignatura matching."""
    # Strip Unicode Cf characters (e.g. ‬ RIGHT-TO-LEFT POP, invisible in .docx names)
    s = "".join(c for c in name if unicodedata.category(c) != "Cf")
    s = unicodedata.normalize("NFD", s.lower().strip())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.rstrip(".,;")
    return " ".join(s.split())


# ---------------------------------------------------------------------------
# Lectura del archivo de skills
# ---------------------------------------------------------------------------

def load_skills_file(program_id: int, skills_file: Path | None) -> list[tuple[str, str]]:
    """Return list of (skill_name, origen) from the skills file."""
    if skills_file is None:
        skills_file = ROOT_DIR / "scripts" / "ingesta" / f"agregar_skills_{program_id}.txt"
    if not skills_file.exists():
        raise FileNotFoundError(f"Archivo de skills no encontrado: {skills_file}")
    result: list[tuple[str, str]] = []
    for i, raw in enumerate(skills_file.read_text(encoding="utf-8").splitlines(), 1):
        raw = raw.strip()
        if not raw:
            continue
        if "|" not in raw:
            raise ValueError(
                f"Línea {i} sin separador '|': {raw!r}  "
                "(formato esperado: skill|origen)"
            )
        skill_raw, origen_raw = raw.split("|", 1)
        skill = skill_raw.strip()
        origen = origen_raw.strip()
        if not skill:
            raise ValueError(f"Línea {i}: skill vacía: {raw!r}")
        if origen not in {"curriculo", "perfil_egreso"}:
            raise ValueError(
                f"Línea {i}: origen inválido {origen!r}; "
                "usa 'curriculo' o 'perfil_egreso'"
            )
        result.append((skill, origen))
    if not result:
        raise ValueError(f"Archivo de skills vacío: {skills_file}")
    return result


# ---------------------------------------------------------------------------
# Helpers de BD — compatible con RealDictCursor y cursor estándar
# ---------------------------------------------------------------------------

def _fetchone_as_dict(cur) -> dict | None:
    row = cur.fetchone()
    if row is None:
        return None
    if hasattr(row, "keys"):
        return dict(row)
    cols = [d[0] for d in cur.description]
    return dict(zip(cols, row))


def _scalar(row, default: int = 0) -> int:
    """Extract a single scalar value from a fetchone() row (dict or tuple)."""
    if row is None:
        return default
    if isinstance(row, dict):
        return list(row.values())[0]
    return row[0]


def _fetchall_as_dicts(cur) -> list[dict]:
    rows = cur.fetchall()
    if not rows:
        return []
    if hasattr(rows[0], "keys"):
        return [dict(r) for r in rows]
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in rows]


# ---------------------------------------------------------------------------
# Verificación de existencia
# ---------------------------------------------------------------------------

def _check_program_exists(cur, program_id: int) -> str:
    """Return program name or raise SystemExit."""
    cur.execute(
        "SELECT nombre FROM especializaciones WHERE id = %s",
        (program_id,),
    )
    row = _fetchone_as_dict(cur)
    if not row:
        print(
            f"ERROR: program_id={program_id} no existe en especializaciones.",
            file=sys.stderr,
        )
        sys.exit(1)
    return row["nombre"]


def _resolve_microcurriculo_id(cur, program_id: int, asignatura_name: str) -> int:
    """Return microcurriculo.id for the given program+asignatura or raise SystemExit."""
    cur.execute(
        "SELECT id, asignatura FROM microcurriculos WHERE specialization_id = %s",
        (program_id,),
    )
    rows = _fetchall_as_dicts(cur)
    target_norm = _norm_asig(asignatura_name)
    matches = [r for r in rows if _norm_asig(r.get("asignatura") or "") == target_norm]
    if not matches:
        cur.execute(
            "SELECT DISTINCT asignatura FROM microcurriculos "
            "WHERE specialization_id = %s ORDER BY asignatura",
            (program_id,),
        )
        existing = [r[0] if not hasattr(r, "keys") else r["asignatura"]
                    for r in cur.fetchall()]
        print(
            f"ERROR: Asignatura {asignatura_name!r} no encontrada "
            f"en program_id={program_id}.\n"
            f"  Asignaturas disponibles: {existing}",
            file=sys.stderr,
        )
        sys.exit(1)
    # Pick the most recently inserted (highest id) if multiple exist
    return max(r["id"] for r in matches)


def _already_exists(cur, microcurriculo_id: int, skill_norm: str) -> bool:
    """True if skill_norm exists in this microcurriculo with ANY tipo_skill."""
    cur.execute(
        """
        SELECT 1 FROM microcurriculo_skills
        WHERE microcurriculo_id = %s
          AND skill_normalized   = %s
        """,
        (microcurriculo_id, skill_norm),
    )
    return cur.fetchone() is not None


# ---------------------------------------------------------------------------
# Respaldo
# ---------------------------------------------------------------------------

def write_backup(
    to_insert: list[dict],
    to_skip: list[dict],
    backup_dir: Path,
    program_id: int,
) -> Path:
    ts = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    path = backup_dir / f"agregar_skills_{program_id}_{ts}.json"
    backup_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp": ts,
        "program_id": program_id,
        "to_insert": to_insert,
        "already_present": to_skip,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
    return path


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------

def run(
    *,
    program_id: int,
    skills_file: Path | None,
    apply: bool,
    backup_dir: Path,
) -> int:
    skills = load_skills_file(program_id, skills_file)
    mode = "live" if apply else "dry-run"

    asig_map = _ASIGNATURA_MAP_BY_PROGRAM.get(program_id)
    if asig_map is None:
        print(
            f"ERROR: program_id={program_id} no tiene mapa de asignaturas en "
            f"_ASIGNATURA_MAP_BY_PROGRAM — agrégalo al script antes de continuar.",
            file=sys.stderr,
        )
        sys.exit(1)

    conn = connect()
    if not apply:
        conn.set_session(readonly=True)

    try:
        with conn.cursor() as cur:
            prog_name = _check_program_exists(cur, program_id)

            # Resolve microcurriculo_id for each distinct mapped asignatura
            needed_asigs = {asig_map[_norm(sk)] for sk, _ in skills
                            if _norm(sk) in asig_map}
            # Also check skills not in the map — will abort below
            unknown = [(sk, orig) for sk, orig in skills if _norm(sk) not in asig_map]

            asig_to_mc_id: dict[str, int] = {}
            for asig_name in needed_asigs:
                asig_to_mc_id[asig_name] = _resolve_microcurriculo_id(
                    cur, program_id, asig_name
                )

        # Plan: classify each skill
        to_insert: list[dict] = []
        to_skip: list[dict] = []
        errors: list[str] = []

        with conn.cursor() as cur:
            for skill_raw, origen in skills:
                skill_norm = _norm(skill_raw)
                if skill_norm not in asig_map:
                    errors.append(
                        f"  Skill {skill_raw!r} no tiene asignatura mapeada en "
                        f"_ASIGNATURA_MAP_BY_PROGRAM[{program_id}] — agrégala al mapa del script."
                    )
                    continue
                asig_name = asig_map[skill_norm]
                mc_id = asig_to_mc_id[asig_name]

                if _already_exists(cur, mc_id, skill_norm):
                    to_skip.append({
                        "skill": skill_raw,
                        "skill_normalized": skill_norm,
                        "tipo_skill": "dominio",
                        "asignatura": asig_name,
                        "microcurriculo_id": mc_id,
                        "lineage": {"origen": origen},
                        "estado": "ya_existe",
                    })
                else:
                    to_insert.append({
                        "skill": skill_raw,
                        "skill_normalized": skill_norm,
                        "tipo_skill": "dominio",
                        "asignatura": asig_name,
                        "microcurriculo_id": mc_id,
                        "lineage": {"origen": origen},
                        "estado": "a_insertar",
                    })

    finally:
        if not apply:
            conn.rollback()
            conn.close()
            conn = None  # type: ignore[assignment]

    # Print report header
    print(f"Mode: {mode}")
    print("=" * 70)
    print(f"Agregar skills — program_id={program_id}  ({prog_name})")
    print("=" * 70)
    print(f"  Archivo leído : {skills_file or ROOT_DIR / 'scripts/ingesta' / f'agregar_skills_{program_id}.txt'}")
    print(f"  Skills en archivo : {len(skills)}")
    print(f"  A insertar    : {len(to_insert)}")
    print(f"  Ya presentes  : {len(to_skip)}")
    print(f"  Sin mapeo     : {len(errors)}")

    if errors:
        print("\n  ERRORES de mapeo (skills sin asignatura destino):")
        for e in errors:
            print(e)

    print("\n  Detalle:")
    for row in to_insert:
        origen = row["lineage"]["origen"]
        print(f"    [+] {row['skill']!r:<40}  origen={origen!r:<15}"
              f"  → asignatura={row['asignatura']!r}  mc_id={row['microcurriculo_id']}")
    for row in to_skip:
        origen = row["lineage"]["origen"]
        print(f"    [=] {row['skill']!r:<40}  ya existe  origen={origen!r}")

    if errors:
        if apply:
            print("\nERROR: hay skills sin mapeo — abortando.", file=sys.stderr)
            if conn is not None:
                conn.rollback()
                conn.close()
            return 1
        else:
            print("\n  (modo ensayo — no se escribe nada)")
            return 0

    if not to_insert:
        print("\n  Nada nuevo que insertar.")
        if apply and conn is not None:
            conn.rollback()
            conn.close()
        return 0

    if not apply:
        print("\n  (modo ensayo — no se escribe nada)")
        return 0

    # ----- LIVE MODE -----
    # 1. Respaldo ANTES del insert
    backup_path = write_backup(to_insert, to_skip, backup_dir, program_id)
    print(f"\n  Respaldo escrito: {backup_path}")

    # 2. INSERT en transacción
    try:
        n_inserted = 0
        with conn.cursor() as cur:
            count_before_sql = (
                "SELECT COUNT(*) FROM microcurriculo_skills ms "
                "JOIN microcurriculos mc ON ms.microcurriculo_id = mc.id "
                "WHERE mc.specialization_id = %s"
            )
            cur.execute(count_before_sql, (program_id,))
            count_before = _scalar(cur.fetchone())

            for row in to_insert:
                cur.execute(
                    """
                    INSERT INTO microcurriculo_skills
                        (microcurriculo_id, skill_original, skill_normalized,
                         skill_domain, tipo_skill, confidence_score,
                         source_document, lineage)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        row["microcurriculo_id"],
                        row["skill"],
                        row["skill_normalized"],
                        "education",
                        "dominio",
                        0.9,
                        f"agregar_skills_{program_id}.txt",
                        json.dumps(row["lineage"]),
                    ),
                )
                n_inserted += 1

            # 3. Verificar conteo DENTRO de la transacción, ANTES del commit
            cur.execute(count_before_sql, (program_id,))
            count_after = _scalar(cur.fetchone())

            expected = count_before + len(to_insert)
            if count_after != expected:
                conn.rollback()
                print(
                    f"ERROR: verificación falló — esperado {expected}, "
                    f"encontrado {count_after}. Rollback.",
                    file=sys.stderr,
                )
                return 1

        conn.commit()
        print(f"\n  {n_inserted} skills insertadas. Conteo verificado: {count_after}.")
        print("\n" + "=" * 70)
        print("Completado. Cambios aplicados.")
        return 0

    except Exception as exc:
        conn.rollback()
        print(f"ERROR: excepción durante el insert: {exc}. Rollback.", file=sys.stderr)
        return 1

    finally:
        conn.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _resolve_skills_file(program_id: int, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else ROOT_DIR / p
    return None  # run() will auto-detect


def main() -> None:
    p = argparse.ArgumentParser(
        description="Agrega skills a microcurriculo_skills de un programa.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--program-id", required=True, type=int,
                   help="especializacion_id del programa")
    p.add_argument("--skills-file", default=None,
                   help="Ruta al archivo de skills "
                        "(default: scripts/ingesta/agregar_skills_<program_id>.txt)")
    p.add_argument("--backup-dir", default="outputs/",
                   help="Directorio para el respaldo JSON (default: outputs/)")
    p.add_argument("--apply", action="store_true",
                   help="Aplicar inserts reales (default: ensayo)")
    args = p.parse_args()

    skills_file = _resolve_skills_file(args.program_id, args.skills_file)
    rc = run(
        program_id=args.program_id,
        skills_file=skills_file,
        apply=args.apply,
        backup_dir=ROOT_DIR / args.backup_dir,
    )
    sys.exit(rc)


if __name__ == "__main__":
    main()
