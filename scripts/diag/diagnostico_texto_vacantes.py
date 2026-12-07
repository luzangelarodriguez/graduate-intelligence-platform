#!/usr/bin/env python3
"""
Diagnóstico de SOLO LECTURA — texto de vacantes y cobertura de skills.

Secciones:
  A. Resumen del programa (n vacantes, labels, histograma scores, densidad skills)
  B. Tabla por vacante (score desc): job_id, fuente, título, n_skills, n_comunes,
     n_dominio, score, label
  C. N-gramas (1-3 palabras) del título+descripción no cubiertos por SKILLS_LOOKUP/
     ALIASES; top 80 (mín. 3 vacantes); marcados con * si están en microcurrículo;
     excluye n-gramas con doc-freq >40% (boilerplate plataforma)
  D. Boilerplate por fuente (oraciones en >=25% de vacantes); análisis "protección
     de datos": disparadores, cuántas vacantes, cuántas solo vía boilerplate,
     10 ejemplos con 200 chars contexto
  E. Muestras crudas: 5 descripciones por fuente, 1800 chars, PII enmascarado
  F. Verificación de límites: vacantes >3000 chars; skills de dominio solo
     después del char 3000
  G. Descomposición del score: top 15 y últimos 5 (F1, coverage, density,
     F1 máximo teórico con 169 skills); score semántico no almacenado en BD
  H. Efecto del boilerplate en memoria: skills perdidas, vacantes afectadas,
     F1 recalculado con texto limpio, 3 ejemplos antes/después por fuente
  I. Análisis skill 'protección de datos': cómo la cuenta el API, stored vs
     re-extracción, alias disparador, efecto boilerplate en taxonomía completa
  I7. Origen real de 'proteccion de datos' en job_skills (programas 148/149/150):
      job_skills vs text_extract, alias por columna, vacantes sin subcadena

Uso:
    python scripts/diag/diagnostico_texto_vacantes.py --program-id 150

Variables de entorno:
    RAILWAY_DATABASE_URL   Conexión BD (obligatorio)
    DIAG_PROGRAM_ID        Alternativa a --program-id
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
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

from ml.academic_relevance_engine import (  # noqa: E402
    SCORE_HIGH,
    SCORE_LOW,
    SCORE_MEDIUM,
    SKILL_ALIASES,
    SKILLS_LOOKUP,
    _GENERIC_SKILLS,
    _count_domain_skills,
    connect,
    extract_skills_by_lookup,
)


# ---------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------

_SQL_MATCHES = """
SELECT
    m.empleo_id,
    m.job_title,
    m.company,
    m.score_match,
    m.relevance_label,
    m.role_alignment,
    m.skill_overlap_score,
    m.job_skill_density,
    m.skills_en_comun,
    m.skills_faltantes,
    m.skills_programa,
    m.skills_empleo,
    m.run_id
FROM ml_program_job_matches m
WHERE m.especializacion_id = %(program_id)s
  AND m.run_id = (
      SELECT MAX(run_id) FROM ml_program_job_matches
      WHERE especializacion_id = %(program_id)s
  )
ORDER BY m.score_match DESC NULLS LAST
"""

_SQL_JOB_EMPLEOS = """
SELECT
    e.id::text AS job_id,
    COALESCE(e.fuente, 'empleos') AS source,
    COALESCE(e.titulo, '') AS title,
    TRIM(COALESCE(e.descripcion,'') || ' ' ||
         COALESCE(e.responsabilidades,'') || ' ' ||
         COALESCE(e.requisitos,'')) AS full_desc
FROM empleos e
WHERE e.id::text = ANY(%(ids)s)
"""

_SQL_JOB_JOBS = """
SELECT
    j.id::text AS job_id,
    COALESCE(j.source, 'jobs') AS source,
    COALESCE(j.title, '') AS title,
    COALESCE(j.description, '') AS full_desc
FROM jobs j
WHERE j.id::text = ANY(%(ids)s)
"""

_SQL_PROGRAM_SKILLS = """
SELECT DISTINCT ms.skill_normalized
FROM microcurriculo_skills ms
JOIN microcurriculos m ON m.id = ms.microcurriculo_id
WHERE m.specialization_id = %(program_id)s
  AND ms.skill_normalized IS NOT NULL
  AND TRIM(ms.skill_normalized) <> ''
"""

_SQL_TABLE_EXISTS = """
SELECT EXISTS (
    SELECT FROM information_schema.tables
    WHERE table_schema = 'public' AND table_name = %s
) AS ok
"""

# Reproduce el _MARKET_SAMPLE_CTE de api/market_sample.py (readonly)
_SQL_I_MARKET_SAMPLE = """
WITH
    latest_runs AS (
        SELECT especializacion_id, MAX(run_id) AS run_id
        FROM ml_program_job_matches
        GROUP BY especializacion_id
    ),
    ranked AS (
        SELECT
            m.id               AS match_id,
            m.especializacion_id,
            m.empleo_id,
            m.skills_empleo,
            m.relevance_label,
            m.role_alignment,
            m.score_match,
            RANK() OVER (
                PARTITION BY m.empleo_id
                ORDER BY m.role_alignment DESC
            ) AS rnk,
            COALESCE(j.description, '') AS job_text,
            COALESCE(j.title, '') AS title,
            COALESCE(j.source, 'jobs') AS source
        FROM ml_program_job_matches m
        JOIN latest_runs lr
          ON lr.especializacion_id = m.especializacion_id
         AND lr.run_id = m.run_id
        JOIN jobs j ON j.id::text = m.empleo_id
        WHERE m.role_alignment IS NOT NULL
          AND m.empleo_id IS NOT NULL
          AND COALESCE(j.activo, TRUE) = TRUE
    )
SELECT *
FROM ranked
WHERE especializacion_id = %(program_id)s
  AND rnk = 1
ORDER BY score_match DESC NULLS LAST
"""

_SQL_I7_JOB_TEXT = """
SELECT *
FROM jobs
WHERE id::text = ANY(%(job_ids)s)
"""

_SQL_I7_JOB_SKILLS_PRIV = """
SELECT *
FROM job_skills
WHERE job_id::text = ANY(%(job_ids)s)
ORDER BY job_id::text
"""


# ---------------------------------------------------------------------------
# PII masking (pure function)
# ---------------------------------------------------------------------------

_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_RE_PHONE = re.compile(
    r"(?<!\d)"
    r"(?:\+\d{1,3}[\s\-.]?)?"
    r"(?:\(?\d{1,4}\)?[\s\-.]?)?"
    r"\d{3,4}[\s\-.]?\d{3,4}[\s\-.]?\d{3,4}"
    r"(?!\d)"
)
_RE_URL_PARAM = re.compile(r"https?://[^\s\"'<>]+\?[^\s\"'<>]+")
_RE_LONG_NUM = re.compile(r"\b\d{7,}\b")


def mask_pii(text: str) -> str:
    """Enmascarar emails, teléfonos, URLs con parámetros y números largos."""
    text = _RE_EMAIL.sub("[EMAIL]", text)
    text = _RE_URL_PARAM.sub("[URL]", text)
    text = _RE_PHONE.sub("[TEL]", text)
    text = _RE_LONG_NUM.sub("[NUM]", text)
    return text


# ---------------------------------------------------------------------------
# Normalización y n-gramas (puras)
# ---------------------------------------------------------------------------

_STOPWORDS = frozenset({
    "de", "la", "el", "en", "y", "a", "del", "con", "para", "por",
    "los", "las", "un", "una", "que", "es", "se", "su", "al", "lo",
    "o", "si", "no", "le", "sus", "muy", "mas", "como", "pero", "ya",
    "e", "ni", "ante", "bajo", "desde", "durante", "entre", "hacia",
    "hasta", "mediante", "segun", "sin", "sobre", "tras", "nos",
    "les", "me", "te", "mi", "tu", "yo", "ella", "este", "esta",
    "ese", "esa", "ser", "estar", "tener", "hacer", "poder",
})


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _tokenize(text: str) -> list[str]:
    text = _strip_accents(text.lower())
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return [w for w in text.split() if len(w) > 1 and w not in _STOPWORDS]


def normalize_line(text: str) -> str:
    """Normalizar línea: sin acentos, minúsculas, espacios colapsados."""
    text = _strip_accents(text.lower().strip())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s.,;:\-]", " ", text)).strip()


def detect_boilerplate(
    jobs_lines: list[list[str]],
    min_pct: float = 0.25,
) -> list[tuple[str, int, float]]:
    """
    Dada una lista de trabajos (cada uno = lista de líneas normalizadas),
    retorna líneas que aparecen en >= min_pct de los trabajos.
    Returns [(line, count, pct)] ordenado por count desc.
    """
    if not jobs_lines:
        return []
    n_jobs = len(jobs_lines)
    line_count: dict[str, int] = {}
    for lines in jobs_lines:
        for line in set(lines):
            if line and len(line) >= 15:
                line_count[line] = line_count.get(line, 0) + 1
    result = [
        (line, count, count / n_jobs)
        for line, count in line_count.items()
        if count >= max(2, int(min_pct * n_jobs))
    ]
    result.sort(key=lambda t: (-t[1], t[0]))
    return result


def top_ngrams_uncovered(
    descriptions: list[str],
    covered_ngrams: frozenset[str],
    program_skills_norm: frozenset[str],
    min_count: int = 3,
    top_n: int = 80,
    max_doc_freq: float = 1.0,
) -> tuple[list[tuple[str, int, bool]], int]:
    """
    N-gramas (1-3 palabras) de las descripciones no cubiertos por SKILLS_LOOKUP.
    Returns ([(ngram, n_jobs, in_programa)], n_excluidos) ordenado por n_jobs desc.
    n_excluidos: grams con doc_freq > max_doc_freq excluidos como boilerplate plataforma.
    """
    n_total = len(descriptions)
    ngram_jobs: Counter[str] = Counter()
    for desc in descriptions:
        seen: set[str] = set()
        tokens = _tokenize(desc)
        for n in range(1, 4):
            for i in range(len(tokens) - n + 1):
                gram = " ".join(tokens[i : i + n])
                if gram not in covered_ngrams and gram not in seen:
                    seen.add(gram)
                    ngram_jobs[gram] += 1
    n_excluded = 0
    result = []
    for gram, count in ngram_jobs.most_common(top_n * 4):
        if count < min_count:
            break
        if max_doc_freq < 1.0 and n_total > 0 and count / n_total > max_doc_freq:
            n_excluded += 1
            continue
        result.append((gram, count, gram in program_skills_norm))
    return result[:top_n], n_excluded


def _build_covered_ngrams(
    skills_lookup: list[str],
    skill_aliases: dict[str, str],
) -> frozenset[str]:
    """Construye el conjunto de n-gramas cubiertos por el diccionario de skills."""
    covered: set[str] = set()
    for term in list(skills_lookup) + list(skill_aliases.keys()):
        tokens = _tokenize(term)
        for n in range(1, 4):
            for i in range(len(tokens) - n + 1):
                covered.add(" ".join(tokens[i : i + n]))
    return frozenset(covered)


# ---------------------------------------------------------------------------
# Pure helpers para sección I (testables sin BD)
# ---------------------------------------------------------------------------

def skill_in_stored_list(skills: list[str], target_norm: str) -> bool:
    """True si algún skill de la lista iguala target_norm al normalizarse."""
    return any(_strip_accents(sk.lower()) == target_norm for sk in skills)


def classify_privacy_presence(
    stored_norm: frozenset[str],
    reext_norm: frozenset[str],
    target_norm: str,
) -> str:
    """
    Clasifica si target_norm aparece en stored_norm y/o reext_norm.
    Returns "both" | "only_stored" | "only_reext" | "neither".
    """
    in_stored = target_norm in stored_norm
    in_reext = target_norm in reext_norm
    if in_stored and in_reext:
        return "both"
    if in_stored:
        return "only_stored"
    if in_reext:
        return "only_reext"
    return "neither"


def privacy_substrings_in_text(normalized_text: str, terms: frozenset) -> frozenset:
    """Returns subset of `terms` found as substrings in `normalized_text`."""
    return frozenset(t for t in terms if t in normalized_text)


def classify_skill_origin(in_job_skills: bool, in_text_extract: bool) -> str:
    """Returns 'job_skills' | 'text_extract' | 'both' | 'unknown'."""
    if in_job_skills and in_text_extract:
        return "both"
    if in_job_skills:
        return "job_skills"
    if in_text_extract:
        return "text_extract"
    return "unknown"


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _query(conn: Any, sql: str, params: Any = None) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    if not rows:
        return []
    if hasattr(rows[0], "keys"):
        return [dict(r) for r in rows]
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in rows]


def _table_exists(conn: Any, name: str) -> bool:
    rows = _query(conn, _SQL_TABLE_EXISTS, (name,))
    return bool(rows and rows[0].get("ok"))


def fetch_matches(conn: Any, program_id: int) -> tuple[int, list[dict]]:
    """Retorna (run_id, lista de matches) del último run del programa."""
    rows = _query(conn, _SQL_MATCHES, {"program_id": program_id})
    if not rows:
        return 0, []
    run_id = rows[0].get("run_id", 0)
    return run_id, rows


def fetch_job_details(
    conn: Any, job_ids: list[str]
) -> dict[str, dict]:
    """
    Retorna {job_id: {source, title, full_desc}} consultando empleos y jobs.
    Prioriza empleos sobre jobs cuando el id existe en ambas.
    """
    if not job_ids:
        return {}
    result: dict[str, dict] = {}

    if _table_exists(conn, "empleos"):
        for row in _query(conn, _SQL_JOB_EMPLEOS, {"ids": job_ids}):
            jid = str(row["job_id"])
            result[jid] = {
                "source": row.get("source") or "empleos",
                "title": row.get("title") or "",
                "full_desc": row.get("full_desc") or "",
            }

    if _table_exists(conn, "jobs"):
        for row in _query(conn, _SQL_JOB_JOBS, {"ids": job_ids}):
            jid = str(row["job_id"])
            if jid not in result:
                result[jid] = {
                    "source": row.get("source") or "jobs",
                    "title": row.get("title") or "",
                    "full_desc": row.get("full_desc") or "",
                }

    return result


def fetch_program_skills(conn: Any, program_id: int) -> set[str]:
    """Retorna las skills normalizadas del microcurrículo del programa."""
    rows = _query(conn, _SQL_PROGRAM_SKILLS, {"program_id": program_id})
    return {_strip_accents(r["skill_normalized"].lower().strip()) for r in rows if r.get("skill_normalized")}


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

def _section_a(matches: list[dict], job_details: dict[str, dict]) -> None:
    print("\n[A] RESUMEN DEL PROGRAMA")
    print("-" * 60)
    n = len(matches)
    print(f"  Vacantes en el último run : {n}")

    label_dist = Counter(m.get("relevance_label") or "none" for m in matches)
    for label, cnt in sorted(label_dist.items(), key=lambda x: -x[1]):
        print(f"  {label:20s}: {cnt:4d}  ({100*cnt/n:.0f}%)")

    # Score histogram (bandas de 5 puntos, con marcas de umbral)
    print(f"  Histograma scores (umbrales: LOW={SCORE_LOW:.0f} MEDIUM={SCORE_MEDIUM:.0f} HIGH={SCORE_HIGH:.0f}):")
    bands: Counter[str] = Counter()
    for m in matches:
        sc = float(m.get("score_match") or 0.0)
        band_start = int(sc / 5) * 5
        band = f"{band_start:3d}-{band_start + 5:3d}"
        bands[band] += 1
    for band in sorted(bands):
        band_low = int(band.split("-")[0])
        mark = ""
        if band_low <= SCORE_LOW < band_low + 5:
            mark = " <- LOW"
        elif band_low <= SCORE_MEDIUM < band_low + 5:
            mark = " <- MEDIUM"
        elif band_low <= SCORE_HIGH < band_low + 5:
            mark = " <- HIGH"
        print(f"    {band}: {'█' * bands[band]} {bands[band]}{mark}")

    # Densidad de skills
    n0 = n1 = n2 = n3p = 0
    n_dom0 = n_dom1 = n_dom2p = 0
    for m in matches:
        se = m.get("skills_empleo") or []
        if isinstance(se, str):
            import json; se = json.loads(se)
        ns = len(se) if se else 0
        if ns == 0: n0 += 1
        elif ns == 1: n1 += 1
        elif ns == 2: n2 += 1
        else: n3p += 1

        sc2 = m.get("skills_en_comun") or []
        if isinstance(sc2, str):
            import json; sc2 = json.loads(sc2)
        nd = _count_domain_skills(sc2 if sc2 else [])
        if nd == 0: n_dom0 += 1
        elif nd == 1: n_dom1 += 1
        else: n_dom2p += 1

    print(f"  Skills extraídas por vacante: 0={n0}  1={n1}  2={n2}  3+={n3p}")
    print(f"  Skills comunes de dominio   : 0={n_dom0}  1={n_dom1}  2+={n_dom2p}")


def _section_b(matches: list[dict], job_details: dict[str, dict]) -> None:
    import json
    print("\n[B] TABLA POR VACANTE (score desc)")
    print("-" * 100)
    hdr = f"{'job_id':>12} {'fuente':12} {'título':60} {'n_sk':5} {'n_co':5} {'n_do':5} {'score':6} {'label'}"
    print(hdr)
    print("-" * 100)
    shown = 0
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        source = det.get("source") or "?"
        title = (det.get("title") or m.get("job_title") or "")[:60]

        se = m.get("skills_empleo") or []
        if isinstance(se, str):
            se = json.loads(se)
        n_sk = len(se) if se else 0

        sc2 = m.get("skills_en_comun") or []
        if isinstance(sc2, str):
            sc2 = json.loads(sc2)
        n_co = len(sc2) if sc2 else 0
        n_do = _count_domain_skills(sc2 if sc2 else [])

        score = m.get("score_match") or 0.0
        label = m.get("relevance_label") or ""
        print(f"{jid:>12} {source:12.12} {title:60.60} {n_sk:5d} {n_co:5d} {n_do:5d} {score:6.3f} {label}")
        shown += 1
        if shown >= 150:
            remaining = len(matches) - shown
            if remaining > 0:
                print(f"  ... ({remaining} más no mostradas)")
            break


def _section_c(
    matches: list[dict],
    job_details: dict[str, dict],
    program_skills: set[str],
) -> None:
    print("\n[C] COBERTURA DEL DICCIONARIO — n-gramas no cubiertos")
    print("-" * 60)
    covered = _build_covered_ngrams(SKILLS_LOOKUP, SKILL_ALIASES)
    prog_norm = frozenset(
        _strip_accents(s.lower()) for s in program_skills
    )

    descs: list[str] = []
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        title = det.get("title") or m.get("job_title") or ""
        full = det.get("full_desc") or ""
        descs.append(title + " " + full)

    results, n_excluded = top_ngrams_uncovered(descs, covered, prog_norm, max_doc_freq=0.40)
    if n_excluded:
        print(f"  N-gramas excluidos por doc-freq >40% (boilerplate plataforma): {n_excluded}")
    print(f"  {'n-grama':40} {'jobs':>5}  {'*microcurrículo'}")
    for gram, count, in_prog in results:
        marker = " *" if in_prog else ""
        print(f"  {gram:40.40} {count:5d}{marker}")
    if not results:
        print("  (ningún n-grama sin cobertura con ≥3 vacantes)")


def _section_d(
    matches: list[dict],
    job_details: dict[str, dict],
) -> None:
    import json
    print("\n[D] BOILERPLATE POR FUENTE")
    print("-" * 60)

    # Group jobs by source
    source_jobs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        source = det.get("source") or "desconocida"
        full = det.get("full_desc") or ""
        source_jobs[source].append((jid, full))

    for source, jobs in sorted(source_jobs.items()):
        print(f"\n  Fuente: {source} ({len(jobs)} vacantes)")
        # Split each job description into lines
        jobs_lines = [
            [normalize_line(ln) for ln in re.split(r"[.!?\n]", full) if ln.strip()]
            for _, full in jobs
        ]
        boilerplate = detect_boilerplate(jobs_lines, min_pct=0.25)
        if boilerplate:
            print(f"  Oraciones boilerplate (>=25% de vacantes de esta fuente):")
            for line, count, pct in boilerplate[:20]:
                print(f"    {pct:.0%} ({count:3d}/{len(jobs):3d})  {line[:80]}")
        else:
            print("  (ninguna línea boilerplate detectada)")

    # Protección de datos
    print("\n  --- Análisis skill 'protección de datos' ---")
    # Find privacy-related terms in SKILLS_LOOKUP
    privacy_norm_terms = {
        t for t in [_strip_accents(s.lower()) for s in SKILLS_LOOKUP]
        if any(kw in t for kw in ("datos", "privacidad", "habeas", "proteccion"))
    }
    # Also add aliases that map to privacy skills
    for variant, canonical in SKILL_ALIASES.items():
        cn = _strip_accents(canonical.lower())
        if any(kw in cn for kw in ("datos", "privacidad", "habeas", "proteccion")):
            privacy_norm_terms.add(_strip_accents(variant.lower()))

    if not privacy_norm_terms:
        print("  (ningún término de privacidad en SKILLS_LOOKUP)")
        return

    print(f"  Términos disparadores: {sorted(privacy_norm_terms)}")

    # Build boilerplate sets per source for trigger analysis
    boilerplate_lines_per_source: dict[str, set[str]] = {}
    for source, jobs in source_jobs.items():
        jobs_lines = [
            [normalize_line(ln) for ln in re.split(r"[.!?\n]", full) if ln.strip()]
            for _, full in jobs
        ]
        bl = detect_boilerplate(jobs_lines, min_pct=0.25)
        boilerplate_lines_per_source[source] = {line for line, _, _ in bl}

    n_with_privacy = 0
    n_only_boilerplate = 0
    examples: list[tuple[str, str, str]] = []  # (title, source, context)

    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        full = det.get("full_desc") or ""
        source = det.get("source") or "desconocida"
        title = det.get("title") or m.get("job_title") or ""
        truncated = full[:3000]

        # Check if any privacy term is extracted
        extracted = extract_skills_by_lookup(truncated)
        has_privacy = any(
            any(kw in _strip_accents(sk.lower()) for kw in ("datos", "privacidad", "habeas", "proteccion"))
            for sk in extracted
        )
        if not has_privacy:
            continue

        n_with_privacy += 1
        bl_set = boilerplate_lines_per_source.get(source, set())

        # Check if all triggers appear only in boilerplate lines
        trigger_lines = []
        all_boilerplate = True
        for term in privacy_norm_terms:
            norm_full = _strip_accents(full[:3000].lower())
            idx = norm_full.find(term)
            while idx >= 0:
                start = max(0, idx - 100)
                end = min(len(full), idx + len(term) + 100)
                context = full[start:end]
                trigger_lines.append(context)
                # Check if this context is boilerplate
                ctx_norm = normalize_line(context)
                in_boilerplate = any(ctx_norm.startswith(bl[:40]) or bl.startswith(ctx_norm[:40]) for bl in bl_set)
                if not in_boilerplate:
                    all_boilerplate = False
                idx = norm_full.find(term, idx + 1)

        if all_boilerplate and trigger_lines:
            n_only_boilerplate += 1

        if len(examples) < 10 and trigger_lines:
            examples.append((title[:50], source, trigger_lines[0][:200]))

    print(f"  Vacantes con skill privacidad : {n_with_privacy}")
    print(f"  Solo en boilerplate           : {n_only_boilerplate}")
    if examples:
        print("  Ejemplos de contexto:")
        for title, source, ctx in examples:
            print(f"    [{source}] {title}")
            print(f"    > ...{ctx}...")


def _section_e(matches: list[dict], job_details: dict[str, dict]) -> None:
    print("\n[E] MUESTRAS CRUDAS (5 por fuente, 1800 chars, PII enmascarado)")
    print("-" * 60)

    source_jobs: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        source = det.get("source") or "desconocida"
        title = det.get("title") or m.get("job_title") or ""
        full = det.get("full_desc") or ""
        source_jobs[source].append((jid, title, full))

    for source, jobs in sorted(source_jobs.items()):
        print(f"\n  === Fuente: {source} ===")
        for jid, title, full in jobs[:5]:
            masked = mask_pii(full)[:1800]
            print(f"\n  job_id={jid}  título: {title[:60]}")
            print(f"  {'─' * 56}")
            print(f"  {masked[:1800]}")


def _section_f(matches: list[dict], job_details: dict[str, dict]) -> None:
    print("\n[F] VERIFICACIÓN DE LÍMITES (descripciones >3000 chars)")
    print("-" * 60)

    over_3000 = 0
    domain_only_after_3k: list[tuple[str, str, list[str]]] = []

    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        full = det.get("full_desc") or ""
        title = det.get("title") or m.get("job_title") or ""

        if len(full) <= 3000:
            continue
        over_3000 += 1

        sk_truncated = set(extract_skills_by_lookup(full[:3000]))
        sk_full = set(extract_skills_by_lookup(full))
        new_domain = [
            s for s in (sk_full - sk_truncated)
            if _strip_accents(s.lower()) not in _GENERIC_SKILLS
        ]
        if new_domain:
            domain_only_after_3k.append((jid, title[:50], new_domain))

    print(f"  Vacantes con descripción >3000 chars : {over_3000}")
    print(f"  Con skills de dominio solo tras 3000 : {len(domain_only_after_3k)}")
    for jid, title, skills in domain_only_after_3k[:20]:
        print(f"    job_id={jid}  {title}")
        print(f"      skills extra: {', '.join(skills[:8])}")


def _section_g(
    matches: list[dict],
    job_details: dict[str, dict],
    program_skills: set[str],
) -> None:
    import json as _json
    print("\n[G] DESCOMPOSICIÓN DEL SCORE (top 15 y últimos 5)")
    print("-" * 60)
    n_prog = len(program_skills)
    print(f"  Skills en microcurrículo : {n_prog}")
    print("  Nota: score semántico no almacenado en BD; composite = score_match.")
    print("  Pesos referencia: 0.55*semantico + 0.45*pertinencia")
    print(f"  Umbrales: HIGH={SCORE_HIGH:.0f}  MEDIUM={SCORE_MEDIUM:.0f}  LOW={SCORE_LOW:.0f}")

    rows = []
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        title = (det.get("title") or m.get("job_title") or "")[:40]

        sc2 = m.get("skills_en_comun") or []
        if isinstance(sc2, str):
            sc2 = _json.loads(sc2)
        se = m.get("skills_empleo") or []
        if isinstance(se, str):
            se = _json.loads(se)
        sp = m.get("skills_programa") or []
        if isinstance(sp, str):
            sp = _json.loads(sp)

        n_common = len(sc2) if sc2 else 0
        n_job = len(se) if se else 0
        n_prog_local = len(sp) if sp else n_prog

        f1 = 2 * n_common / (n_prog_local + n_job) if (n_prog_local + n_job) > 0 else 0.0
        coverage = n_common / n_prog_local if n_prog_local > 0 else 0.0
        f1_max_169 = 2 * min(169, n_job) / (169 + n_job) if (169 + n_job) > 0 else 0.0
        score = float(m.get("score_match") or 0.0)
        density = float(m.get("job_skill_density") or 0.0)

        rows.append({
            "jid": jid, "title": title,
            "score": score, "f1": f1, "coverage": coverage,
            "f1_max_169": f1_max_169, "density": density,
            "n_common": n_common, "n_job": n_job, "n_prog": n_prog_local,
        })

    rows_sorted = sorted(rows, key=lambda r: -r["score"])
    top_rows = rows_sorted[:15]
    bot_rows = rows_sorted[-5:] if len(rows_sorted) > 15 else []

    hdr = (
        f"  {'jid':>10} {'titulo':40} "
        f"{'score':6} {'F1':6} {'cov':5} {'F1max169':8} "
        f"{'n_pr':5} {'n_job':5} {'n_co':5} {'dens':5}"
    )
    print(hdr)
    print("  " + "-" * 92)

    for label, section_rows in [("TOP 15", top_rows), ("ULTIMOS 5", bot_rows)]:
        if not section_rows:
            continue
        print(f"\n  === {label} ===")
        for r in section_rows:
            tag = (
                " [H]" if r["score"] >= SCORE_HIGH else
                " [M]" if r["score"] >= SCORE_MEDIUM else
                " [L]" if r["score"] >= SCORE_LOW else "    "
            )
            print(
                f"  {r['jid']:>10} {r['title']:40.40} "
                f"{r['score']:6.1f} {r['f1']:6.3f} {r['coverage']:5.3f} {r['f1_max_169']:8.3f} "
                f"{r['n_prog']:5d} {r['n_job']:5d} {r['n_common']:5d} {r['density']:5.1f}{tag}"
            )


def _section_h(
    matches: list[dict],
    job_details: dict[str, dict],
    program_skills: set[str],
) -> None:
    import json as _json
    print("\n[H] EFECTO DEL BOILERPLATE (solo en memoria)")
    print("-" * 60)
    print("  Nota: score semantico NO recalculado; F1 recalculado con texto limpio.")

    n_prog = len(program_skills)

    # Build boilerplate sets per source (reuse detect_boilerplate logic)
    source_jobs_map: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        source = det.get("source") or "desconocida"
        title = det.get("title") or m.get("job_title") or ""
        full = det.get("full_desc") or ""
        source_jobs_map[source].append((jid, title, full))

    boilerplate_per_source: dict[str, set[str]] = {}
    for source, s_jobs in source_jobs_map.items():
        jobs_lines = [
            [normalize_line(ln) for ln in re.split(r"[.!?\n]", full) if ln.strip()]
            for _, _, full in s_jobs
        ]
        bl = detect_boilerplate(jobs_lines, min_pct=0.25)
        boilerplate_per_source[source] = {line for line, _, _ in bl}

    skills_boilerplate_only: Counter[str] = Counter()
    n_lose_common = 0
    n_lose_privacy = 0
    n_gain_medium = 0
    n_gain_high = 0
    total_chars_orig = 0
    total_chars_clean = 0
    total_chars_bp = 0
    examples_per_source: dict[str, list[tuple]] = defaultdict(list)
    privacy_kws = ("datos", "privacidad", "habeas", "proteccion")

    for m in matches:
        jid = str(m.get("empleo_id") or "")
        det = job_details.get(jid, {})
        source = det.get("source") or "desconocida"
        full = det.get("full_desc") or ""
        title = det.get("title") or m.get("job_title") or ""
        truncated = full[:3000]
        bl_set = boilerplate_per_source.get(source, set())

        # Strip boilerplate sentences (preserve delimiters)
        parts = re.split(r"([.!?\n])", truncated)
        clean_parts: list[str] = []
        bp_chars = 0
        i = 0
        while i < len(parts):
            text_part = parts[i]
            delim = parts[i + 1] if i + 1 < len(parts) else ""
            full_sent = text_part + delim
            norm = normalize_line(text_part)
            if norm in bl_set and norm.strip():
                bp_chars += len(full_sent)
            else:
                clean_parts.append(full_sent)
            i += 2
        clean_text = "".join(clean_parts)

        total_chars_orig += len(truncated)
        total_chars_clean += len(clean_text)
        total_chars_bp += bp_chars

        # Re-extract skills
        sk_orig = set(extract_skills_by_lookup(truncated))
        sk_clean = set(extract_skills_by_lookup(clean_text))
        for sk in sk_orig - sk_clean:
            skills_boilerplate_only[sk] += 1

        # Skills en comun originally
        sc2 = m.get("skills_en_comun") or []
        if isinstance(sc2, str):
            sc2 = _json.loads(sc2)
        sc2_norm = {_strip_accents(sk.lower()) for sk in (sc2 or [])}
        sk_clean_norm = {_strip_accents(sk.lower()) for sk in sk_clean}
        if sc2_norm - sk_clean_norm:
            n_lose_common += 1

        # Privacy skill check
        had_privacy = any(
            any(kw in _strip_accents(sk.lower()) for kw in privacy_kws)
            for sk in sk_orig
        )
        has_privacy_clean = any(
            any(kw in _strip_accents(sk.lower()) for kw in privacy_kws)
            for sk in sk_clean
        )
        if had_privacy and not has_privacy_clean:
            n_lose_privacy += 1

        # F1 comparison (pertinencia; semantico no recalculado)
        n_orig_job = len(sk_orig)
        n_clean_job = len(sk_clean)
        n_orig_common = len(sc2_norm & program_skills)
        n_clean_common = len(sk_clean_norm & program_skills)
        f1_orig = 2 * n_orig_common / (n_prog + n_orig_job) if (n_prog + n_orig_job) > 0 else 0.0
        f1_clean = 2 * n_clean_common / (n_prog + n_clean_job) if (n_prog + n_clean_job) > 0 else 0.0
        if f1_clean > f1_orig:
            score = float(m.get("score_match") or 0.0)
            if score < SCORE_MEDIUM:
                n_gain_medium += 1
            elif score < SCORE_HIGH:
                n_gain_high += 1

        if len(examples_per_source[source]) < 3 and bp_chars > 0:
            orig_m = mask_pii(truncated[:600])
            clean_m = mask_pii(clean_text[:600])
            examples_per_source[source].append((title[:50], orig_m, clean_m, bp_chars))

    # Stats
    pct_bp = 100 * total_chars_bp / max(total_chars_orig, 1)
    print(f"  Chars originales (<=3000/vacante): {total_chars_orig:,}")
    print(f"  Chars tras eliminar boilerplate  : {total_chars_clean:,}")
    print(f"  Chars de boilerplate eliminados  : {total_chars_bp:,}  ({pct_bp:.1f}%)")
    print(f"  Vacantes que pierden skill comun : {n_lose_common}")
    print(f"  Vacantes que pierden skill privacidad: {n_lose_privacy}")
    print(f"  Vacantes que mejorarian a MEDIUM (F1): {n_gain_medium}")
    print(f"  Vacantes que mejorarian a HIGH (F1)  : {n_gain_high}")

    # Top 30 skills from boilerplate only
    print(f"\n  Top 30 skills existentes solo por boilerplate:")
    print(f"  {'skill':50} {'vacantes':8}  *prog")
    for sk, cnt in skills_boilerplate_only.most_common(30):
        sk_norm = _strip_accents(sk.lower())
        marker = " *" if sk_norm in program_skills else ""
        print(f"  {sk:50.50} {cnt:8d}{marker}")

    # Examples per source
    print("\n  --- Ejemplos antes/despues por fuente (600 chars, PII enmascarado) ---")
    for source, exs in sorted(examples_per_source.items()):
        print(f"\n  Fuente: {source}")
        for title, orig, clean, bp in exs[:3]:
            print(f"  [{title}]  ({bp} chars boilerplate en primeros 3000)")
            print(f"  ANTES :\n    {orig[:600]}")
            print(f"  DESPUES:\n    {clean[:600]}")


def _section_i(conn: Any, program_id: int, program_skills: set[str]) -> None:
    """
    Sección I: skill 'protección de datos' — taxonomía vs boilerplate.

    Fuente del market_sample: ml_program_job_matches JOIN jobs (solo tabla jobs).
    _MARKET_SAMPLE_CTE (api/market_sample.py):
      1. latest_runs: MAX(run_id) por programa.
      2. ranked: RANK() OVER (PARTITION BY empleo_id ORDER BY role_alignment DESC).
         Cada empleo solo cuenta para el programa con mayor role_alignment (dedup).
      3. rnk=1, role_alignment IS NOT NULL, COALESCE(activo, TRUE)=TRUE.
      n_matches en process_job_skill_rows = vacantes con skills_empleo no vacío.
    """
    import json as _json

    try:
        from scrapers.normalization.normalize_skills import extract_skills as _extract_skills
        from scrapers.taxonomy.domain_taxonomy import normalize_text as _norm_tax
    except ImportError:
        try:
            from normalization.normalize_skills import extract_skills as _extract_skills  # type: ignore
            from taxonomy.domain_taxonomy import normalize_text as _norm_tax  # type: ignore
        except ImportError:
            print("\n[I] SKIP: no se pudo importar scrapers.normalization.normalize_skills")
            return

    print("\n[I] ANÁLISIS SKILL 'PROTECCIÓN DE DATOS' — TAXONOMÍA vs BOILERPLATE")
    print("-" * 70)

    # --- I1 ---
    print("\n[I1] Cómo cuenta api/skills_analysis_logic.py")
    print(
        "  Fuente: ml_program_job_matches JOIN jobs (solo tabla jobs — no empleos).\n"
        "  CTE api/market_sample.py: RANK() OVER (PARTITION BY empleo_id\n"
        "    ORDER BY role_alignment DESC) — cada vacante cuenta para UN solo programa.\n"
        "  Filtros: rnk=1, role_alignment IS NOT NULL, COALESCE(activo, TRUE)=TRUE.\n"
        "  n_matches en process_job_skill_rows = vacantes con skills_empleo no vacio."
    )
    rows_i = _query(conn, _SQL_I_MARKET_SAMPLE, {"program_id": program_id})
    n_total_i = len(rows_i)
    n_with_sk = sum(
        1 for r in rows_i
        if r.get("skills_empleo") and r["skills_empleo"] not in ([], "[]")
    )
    print(f"  n_vacantes_muestra (rnk=1)             : {n_total_i}")
    print(f"  n_matches (con skills_empleo no vacio) : {n_with_sk}")
    if not rows_i:
        print("  (sin vacantes en el market_sample para este programa)")
        return

    # Build boilerplate sets per source (market_sample uses only jobs table)
    source_texts_i: dict[str, list[str]] = defaultdict(list)
    for r in rows_i:
        source_texts_i[r.get("source") or "jobs"].append(r.get("job_text") or "")

    bl_per_src_i: dict[str, set[str]] = {}
    for src_k, texts_k in source_texts_i.items():
        jl_k = [
            [normalize_line(ln) for ln in re.split(r"[.!?\n]", t) if ln.strip()]
            for t in texts_k
        ]
        bl_k = detect_boilerplate(jl_k, min_pct=0.25)
        bl_per_src_i[src_k] = {line for line, _, _ in bl_k}

    _PRIV_NORMS = frozenset({"proteccion de datos", "habeas data", "privacidad", "privacy"})
    _PRIV_KWS = ("datos", "privacidad", "habeas", "proteccion")

    # Single pass: collect stats for I2-I5
    src_total: Counter[str] = Counter()
    src_priv_stored: Counter[str] = Counter()
    n_both = n_only_stored = n_only_reext = n_neither = 0
    n_only_bp = 0
    examples_i4: list[tuple] = []
    skills_bp_only: Counter[str] = Counter()
    alias_for_sk: dict[str, Counter] = defaultdict(Counter)

    for r in rows_i:
        src = r.get("source") or "jobs"
        jid = str(r.get("empleo_id") or "")
        job_text = r.get("job_text") or ""
        bl_set = bl_per_src_i.get(src, set())

        se = r.get("skills_empleo")
        if isinstance(se, str):
            try:
                se = _json.loads(se)
            except Exception:
                se = []
        se = se or []
        sk_stored_norms = frozenset(_strip_accents(sk.lower()) for sk in se)

        # I2
        src_total[src] += 1
        if any(p in sk_stored_norms for p in _PRIV_NORMS):
            src_priv_stored[src] += 1

        # Strip boilerplate
        trunc = job_text[:3000]
        parts = re.split(r"([.!?\n])", trunc)
        clean_parts_i: list[str] = []
        ii = 0
        while ii < len(parts):
            tp = parts[ii]
            dl = parts[ii + 1] if ii + 1 < len(parts) else ""
            nm = normalize_line(tp)
            if nm in bl_set and nm.strip():
                pass
            else:
                clean_parts_i.append(tp + dl)
            ii += 2
        clean_text = "".join(clean_parts_i)

        # Re-extract from original and clean
        reext_full = _extract_skills(trunc)
        reext_clean = _extract_skills(clean_text)

        # I3
        reext_priv_norms = frozenset(
            _strip_accents(sm.skill_normalized.lower())
            for sm in reext_full
            if any(kw in _strip_accents(sm.skill_normalized.lower()) for kw in _PRIV_KWS)
        )
        cat = classify_privacy_presence(sk_stored_norms, reext_priv_norms, "proteccion de datos")
        if cat == "both":
            n_both += 1
        elif cat == "only_stored":
            n_only_stored += 1
        elif cat == "only_reext":
            n_only_reext += 1
        else:
            n_neither += 1

        # I4
        priv_matches = [
            sm for sm in reext_full
            if any(kw in _strip_accents(sm.skill_normalized.lower()) for kw in _PRIV_KWS)
        ]
        if priv_matches:
            norm_full = _norm_tax(trunc)
            triggers: list[tuple[str, str, bool]] = []
            for sm_p in priv_matches:
                alias_p = sm_p.skill_original
                idx_p = norm_full.find(alias_p)
                ctx_p = ""
                if idx_p >= 0:
                    ctx_p = mask_pii(norm_full[max(0, idx_p - 75): idx_p + len(alias_p) + 75])
                sent_norm_p = ""
                for sent_p in re.split(r"[.!?\n]", trunc):
                    if alias_p in _norm_tax(sent_p):
                        sent_norm_p = normalize_line(sent_p)
                        break
                in_bp_p = bool(sent_norm_p) and any(
                    sent_norm_p.startswith(bl[:40]) or bl.startswith(sent_norm_p[:40])
                    for bl in bl_set
                )
                triggers.append((alias_p, ctx_p, in_bp_p))
            all_bp = all(t[2] for t in triggers)
            if all_bp:
                n_only_bp += 1
            if len(examples_i4) < 10:
                examples_i4.append((jid, src, triggers, all_bp))

        # I5
        sk_full_map = {sm.skill_normalized: sm.skill_original for sm in reext_full}
        sk_clean_set = {sm.skill_normalized for sm in reext_clean}
        for sk_name, alias_sk in sk_full_map.items():
            if sk_name not in sk_clean_set:
                skills_bp_only[sk_name] += 1
                alias_for_sk[sk_name][alias_sk] += 1

    # --- Print I2 ---
    n_priv_stored = sum(src_priv_stored.values())
    print("\n[I2] Vacantes con skill privacidad en skills_empleo (BD)")
    print(f"  {'fuente':20} {'total':7} {'priv_BD':8}")
    for src_k in sorted(src_total):
        t_k = src_total[src_k]
        p_k = src_priv_stored.get(src_k, 0)
        print(f"  {src_k:20} {t_k:7d} {p_k:8d}  ({100*p_k/max(t_k,1):.0f}%)")
    print(f"  {'TOTAL':20} {n_total_i:7d} {n_priv_stored:8d}  ({100*n_priv_stored/max(n_total_i,1):.0f}%)")

    # --- Print I3 ---
    print("\n[I3] Stored (BD) vs re-extracción taxonomía actual (jobs.description)")
    print(f"  Ambos (BD y re-extraccion)        : {n_both}")
    print(f"  Solo en BD (texto pudo cambiar?)   : {n_only_stored}")
    print(f"  Solo en re-extraccion              : {n_only_reext}")
    print(f"  Ninguno                            : {n_neither}")
    if n_only_stored > 0:
        print("  AVISO: skill en BD no replicada — posible cambio de texto en jobs.description.")

    # --- Print I4 ---
    n_priv_reext = n_both + n_only_reext
    print("\n[I4] Alias disparador y boilerplate (vacantes con privacidad en re-extracción)")
    print(f"  Vacantes con privacidad en re-extraccion: {n_priv_reext}")
    print(f"  De esas, disparador SOLO en boilerplate : {n_only_bp}")
    for jid_e, src_e, triggers_e, all_bp_e in examples_i4[:10]:
        bp_mark = "[BP]" if all_bp_e else "    "
        for alias_e, ctx_e, _ in triggers_e[:2]:
            print(f"  {jid_e:>12} {src_e:12.12} {bp_mark} alias={alias_e:20.20}  ...{ctx_e[:75]}...")

    # --- Print I5 ---
    print("\n[I5] Skills que existen solo por boilerplate (taxonomia completa, top 30)")
    print(f"  {'skill':50} {'vacantes':8} {'alias':30} *prog")
    for sk_name, cnt_sk in skills_bp_only.most_common(30):
        sk_norm_i5 = _strip_accents(sk_name.lower())
        mark_sk = " *" if sk_norm_i5 in program_skills else ""
        top_a = alias_for_sk[sk_name].most_common(1)
        alias_str = top_a[0][0] if top_a else "?"
        print(f"  {sk_name:50.50} {cnt_sk:8d} {alias_str:30.30}{mark_sk}")

    # --- Print I6 ---
    pct_bp = 100 * n_only_bp / max(n_priv_reext, 1)
    top_aliases = [a for a, _ in alias_for_sk.get("proteccion de datos", Counter()).most_common(5)]
    print("\n[I6] Resumen (10 lineas)")
    print(f"  1. Causa: alias en pie de pagina Computrabajo -> skill 'proteccion de datos'.")
    print(f"  2. Market_sample (rnk=1, activo, role_align IS NOT NULL): {n_total_i} vacantes.")
    print(f"  3. Skill privacidad en BD: {n_priv_stored} ({100*n_priv_stored/max(n_total_i,1):.0f}% de muestra).")
    print(f"  4. Skill privacidad en re-extraccion: {n_priv_reext} ({100*n_priv_reext/max(n_total_i,1):.0f}% de muestra).")
    print(f"  5. De re-extraidas, disparador solo en boilerplate: {n_only_bp} ({pct_bp:.0f}%).")
    print(f"  6. Causa CONFIRMADA: {'SI' if pct_bp >= 50 else 'PARCIAL - ver I3/I4'}.")
    print(f"  7. Aliases sospechosos: {', '.join(top_aliases) if top_aliases else 'ver I4'}.")
    print(f"  8. Skills totales afectadas por boilerplate en muestra: {len(skills_bp_only)}.")
    print(f"  9. Recomendacion: filtrar oraciones boilerplate antes de llamar a extract_skills.")
    print(f" 10. Para fix: excluir vacantes con privacidad solo en boilerplate.")


# ---------------------------------------------------------------------------
# Section I7
# ---------------------------------------------------------------------------

def _section_i7(conn: Any) -> None:
    """
    Sección I7: origen real de 'proteccion de datos' en job_skills/skills_empleo.

    load_jobs (ml/academic_relevance_engine.py):
      text = title + (description+responsibilities+requirements)[:3000]
             + " ".join(db_skills)   (truncado a 3500)
      skills_empleo = sorted(set(job_skills.canonical) | set(extract_skills_by_lookup(text)))
    Analiza programas 148, 149, 150 independientemente del --program-id.
    """
    import json as _json
    import hashlib

    try:
        from scrapers.normalization.normalize_skills import extract_skills as _extract_skills
    except ImportError:
        try:
            from normalization.normalize_skills import extract_skills as _extract_skills  # type: ignore
        except ImportError:
            print("\n[I7] SKIP: no se pudo importar scrapers.normalization.normalize_skills")
            return

    print("\n[I7] ORIGEN REAL DE 'PROTECCION DE DATOS' — job_skills vs text_extract")
    print("-" * 70)
    print("  load_jobs: text=title+(desc+resp+req)[:3000]+db_skills[:3500];")
    print("  skills_empleo=sorted(set(job_skills.canonical)|set(extract_by_lookup(text)))")

    _PRIV_TERMS = frozenset({"privacidad", "privacy", "proteccion de datos",
                              "habeas data", "datos personales"})
    _PRIV_KWS = ("datos", "privacidad", "habeas", "proteccion")
    _PRIV_STORED = frozenset({"proteccion de datos", "habeas data", "privacidad", "privacy"})
    _TARGET_PROGRAMS = [150, 149, 148]

    i7e_summary: list[tuple] = []

    for pid in _TARGET_PROGRAMS:
        rows_ms = _query(conn, _SQL_I_MARKET_SAMPLE, {"program_id": pid})

        priv_rows = []
        for r in rows_ms:
            se = r.get("skills_empleo")
            if isinstance(se, str):
                try:
                    se = _json.loads(se)
                except Exception:
                    se = []
            se = se or []
            sk_norms = {_strip_accents(sk.lower()) for sk in se}
            if any(p in sk_norms for p in _PRIV_STORED):
                priv_rows.append(r)

        n_priv = len(priv_rows)
        print(f"\n  Programa {pid}: {n_priv}/{len(rows_ms)} vacantes con privacidad en skills_empleo")

        if not priv_rows:
            i7e_summary.append((pid, 0, 0, 0.0))
            continue

        job_ids_p = [str(r.get("empleo_id") or "") for r in priv_rows if r.get("empleo_id")]

        try:
            text_rows = {r["id"]: r for r in _query(conn, _SQL_I7_JOB_TEXT, {"job_ids": job_ids_p})}
            text_rows = {str(k): v for k, v in text_rows.items()}
        except Exception:
            text_rows = {}

        try:
            js_all = _query(conn, _SQL_I7_JOB_SKILLS_PRIV, {"job_ids": job_ids_p})
        except Exception:
            js_all = []

        js_by_job: dict[str, list] = defaultdict(list)
        for jsr in js_all:
            jsr_jid = str(jsr.get("job_id") or "")
            canon = _strip_accents(str(jsr.get("canonical_skill") or "").lower())
            if any(kw in canon for kw in _PRIV_KWS):
                js_by_job[jsr_jid].append(jsr)

        # --- I7a ---
        n_in_js = sum(1 for jid in job_ids_p if js_by_job.get(jid))
        n_not_in_js = n_priv - n_in_js
        print(f"  [I7a] En job_skills (privacidad): {n_in_js}  |  Solo texto: {n_not_in_js}")
        if n_in_js:
            canon_ctr: Counter = Counter()
            date_ctr: Counter = Counter()
            for jsr_list in js_by_job.values():
                for jsr in jsr_list:
                    canon_ctr[str(jsr.get("canonical_skill") or "?")] += 1
                    dt = str(jsr.get("created_at") or "")[:10]
                    if dt:
                        date_ctr[dt] += 1
            for c_key, c_cnt in canon_ctr.most_common(5):
                print(f"    canonical_skill='{c_key}': {c_cnt}")
            for d_key, d_cnt in sorted(date_ctr.items())[-5:]:
                print(f"    fecha_creacion={d_key}: {d_cnt}")
        if n_not_in_js:
            print(f"    -> {n_not_in_js} sin fila job_skills: origen via extract_skills_by_lookup(text)")

        # --- I7b ---
        print(f"  [I7b] Re-extraccion extract_skills (taxonomia) por variante")

        def _get_text(jid: str, variant: str) -> str:
            trow = text_rows.get(jid, {})
            desc = trow.get("description") or ""
            resp = trow.get("responsibilities") or ""
            reqs = trow.get("requirements") or ""
            title_t = trow.get("title") or ""
            concat = (desc + " " + resp + " " + reqs).strip()
            if variant == "description":
                return desc
            if variant == "responsibilities":
                return resp
            if variant == "requirements":
                return reqs
            if variant == "concat_full":
                return concat
            if variant == "concat_3000":
                return concat[:3000]
            js_names = [str(jsr.get("canonical_skill") or "") for jsr in js_all
                        if str(jsr.get("job_id") or "") == jid]
            return " ".join(filter(None, [title_t, concat[:3000], " ".join(js_names)]))[:3500]

        variants = [
            ("description",        "description"),
            ("responsibilities",   "responsibilities"),
            ("requirements",       "requirements"),
            ("desc+resp+req",      "concat_full"),
            ("desc+resp+req[:3k]", "concat_3000"),
            ("load_jobs_text",     "load_jobs"),
        ]
        variant_counts: dict[str, int] = {}
        variant_aliases: dict[str, list] = defaultdict(list)

        for v_label, v_key in variants:
            cnt_v = 0
            for r in priv_rows:
                jid = str(r.get("empleo_id") or "")
                v_text = _get_text(jid, v_key)
                reext_v = _extract_skills(v_text)
                if any(any(kw in _strip_accents(sm.skill_normalized.lower()) for kw in _PRIV_KWS)
                       for sm in reext_v):
                    cnt_v += 1
                    for sm in reext_v:
                        if any(kw in _strip_accents(sm.skill_normalized.lower()) for kw in _PRIV_KWS):
                            if sm.skill_original not in variant_aliases[v_label]:
                                variant_aliases[v_label].append(sm.skill_original)
            variant_counts[v_label] = cnt_v

        for v_label, _ in variants:
            cnt_v = variant_counts[v_label]
            aliases_str = ", ".join(variant_aliases[v_label][:3]) or "—"
            print(f"    {v_label:22.22}: {cnt_v:3d}/{n_priv}  alias={aliases_str}")

        n_explained = max(variant_counts.values()) if variant_counts else 0

        # --- I7c ---
        print(f"  [I7c] Subcadenas de privacidad por columna")
        jids_with_substr: set[str] = set()
        examples_c: list[tuple] = []
        col_hit_ctr: Counter = Counter()

        for r in priv_rows:
            jid = str(r.get("empleo_id") or "")
            trow = text_rows.get(jid, {})
            for col in ("title", "description", "responsibilities", "requirements"):
                raw = trow.get(col) or ""
                norm = _strip_accents(raw.lower())
                hits = privacy_substrings_in_text(norm, _PRIV_TERMS)
                if hits:
                    jids_with_substr.add(jid)
                    col_hit_ctr[col] += 1
                    if len(examples_c) < 10:
                        for h in list(hits)[:1]:
                            idx = norm.find(h)
                            if idx >= 0:
                                ctx = mask_pii(raw[max(0, idx - 75): idx + len(h) + 75])
                                examples_c.append((jid, col, h, ctx))

        n_with_substr = len(jids_with_substr)
        n_no_substr = n_priv - n_with_substr
        for col, cnt_col in col_hit_ctr.most_common():
            print(f"    {col:15}: {cnt_col} vacantes")
        print(f"    Con subcadena: {n_with_substr}/{n_priv}  |  Sin ninguna: {n_no_substr}/{n_priv}")
        for jid_c, col_c, h_c, ctx_c in examples_c[:10]:
            print(f"    {jid_c:>12} [{col_c:14}] '{h_c}'  ...{ctx_c[:90]}...")

        # --- I7d ---
        no_substr_jids = [jid for jid in job_ids_p if jid not in jids_with_substr]
        if no_substr_jids:
            print(f"  [I7d] Vacantes con skill en BD sin subcadenas ({len(no_substr_jids)})")
            for jid_d in no_substr_jids[:5]:
                trow_d = text_rows.get(jid_d, {})
                full_d = ((trow_d.get("description") or "") + " " +
                          (trow_d.get("responsibilities") or "") + " " +
                          (trow_d.get("requirements") or ""))
                md5_d = hashlib.md5(full_d.encode()).hexdigest()[:8]
                created_d = str(trow_d.get("created_at") or "?")[:10]
                updated_d = str(trow_d.get("updated_at") or "?")[:10]
                in_js_d = bool(js_by_job.get(jid_d))
                src_d = trow_d.get("source") or "?"
                print(f"    id={jid_d}  src={src_d}  created={created_d}  updated={updated_d}"
                      f"  js={in_js_d}  hash={md5_d}")
            print("    Hipotesis: (1) texto reescrito post-captura; (2) skill agregada por")
            print("    homologacion/migracion; (3) job_skills insertada con canonical != clave")
            print("    normalizada; (4) SKILL_ALIASES mapeo un alias que ya no esta en el texto.")

        pct_expl = 100.0 * n_explained / max(n_priv, 1)
        i7e_summary.append((pid, n_priv, n_explained, pct_expl))

    # --- I7e ---
    print("\n  [I7e] Correccion del resumen I6 (umbral >=80% para CONFIRMADA)")
    for pid_e, n_priv_e, n_expl_e, pct_e in i7e_summary:
        confirmed = pct_e >= 80.0
        status = "CONFIRMADA: SI" if confirmed else f"NO CONFIRMADA ({pct_e:.0f}% explicado)"
        print(f"    Programa {pid_e}: {n_expl_e}/{n_priv_e} explicadas -> Causa {status}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    p = argparse.ArgumentParser(
        description="Diagnóstico de SOLO LECTURA: texto de vacantes y cobertura de skills.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--program-id",
        type=int,
        default=int(os.environ["DIAG_PROGRAM_ID"]) if "DIAG_PROGRAM_ID" in os.environ else None,
        required="DIAG_PROGRAM_ID" not in os.environ,
        help="specialization_id del programa (obligatorio).",
    )
    args = p.parse_args()
    program_id: int = args.program_id

    print("Mode: read-only")
    print("=" * 70)
    print(f"Diagnóstico texto vacantes — specialization_id = {program_id}")
    print("=" * 70)

    conn = connect()
    conn.set_session(readonly=True)
    try:
        run_id, matches = fetch_matches(conn, program_id)
        if not matches:
            print(f"\nNo se encontraron matches para specialization_id={program_id}.")
            return
        print(f"\nrun_id = {run_id}  |  {len(matches)} vacantes")

        job_ids = [str(m.get("empleo_id") or "") for m in matches if m.get("empleo_id")]
        job_details = fetch_job_details(conn, job_ids)
        program_skills = fetch_program_skills(conn, program_id)
        print(f"Detalles cargados: {len(job_details)} vacantes  |  {len(program_skills)} skills en microcurrículo")

        _section_a(matches, job_details)
        _section_b(matches, job_details)
        _section_c(matches, job_details, program_skills)
        _section_d(matches, job_details)
        _section_e(matches, job_details)
        _section_f(matches, job_details)
        _section_g(matches, job_details, program_skills)
        _section_h(matches, job_details, program_skills)
        _section_i(conn, program_id, program_skills)
        _section_i7(conn)

    finally:
        conn.rollback()
        conn.close()

    print("\n" + "=" * 70)
    print("Diagnóstico completado. Sin escrituras realizadas.")


if __name__ == "__main__":
    main()
