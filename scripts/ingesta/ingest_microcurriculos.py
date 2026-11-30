#!/usr/bin/env python3
"""
scripts/ingesta/ingest_microcurriculos.py

AI-powered microcurriculum ingestion (GPT-4o-mini). Handles:
  a) Individual docx/PDF per subject (e.g. Negocios Internacionales: ~52 docx).
  b) Consolidated multi-subject files (e.g. Marketing: 1 PDF with ~52 subjects).
  c) Files without "DENOMINACIÓN" header — AI-based block splitting for long files.

Usage (Windows — dry-run, default):

    python scripts\\ingesta\\ingest_microcurriculos.py ^
        --carpeta "C:\\Users\\SoporteTI\\Desktop\\SOFTWARE\\storage\\test_microcurriculos\\Pregrado\\Negocios Internacionales" ^
        --programa "Negocios Internacionales" --nivel pregrado

    python scripts\\ingesta\\ingest_microcurriculos.py ^
        --carpeta "C:\\Users\\SoporteTI\\Desktop\\SOFTWARE\\storage\\test_microcurriculos\\Pregrado\\Licenciatura en Educacion Infantil" ^
        --programa "Licenciatura en Educación Infantil" --nivel pregrado

    python scripts\\ingesta\\ingest_microcurriculos.py ^
        --carpeta "C:\\Users\\SoporteTI\\Desktop\\SOFTWARE\\storage\\test_microcurriculos\\Pregrado\\marketing" ^
        --programa "Marketing y Publicidad" --nivel pregrado

Ver solo cómo se dividen los archivos (sin OpenAI ni DB):
    python scripts\\ingesta\\ingest_microcurriculos.py --carpeta ... --programa ... --nivel pregrado --solo-dividir

Verificar esquema DB (solo lectura):
    python scripts\\ingesta\\ingest_microcurriculos.py --carpeta . --programa . --nivel pregrado --verificar-esquema

Apply (escribe en BD, pide "CARGAR"):
    python scripts\\ingesta\\ingest_microcurriculos.py --carpeta ... --programa ... --nivel ... --apply

Muestra y comparación de modelos:
    python scripts\\ingesta\\ingest_microcurriculos.py --carpeta ... --programa ... --nivel pregrado ^
        --muestra 5 --comparar-modelos gpt-4o-mini,gpt-4o

Requirements: openai>=1.0, pdfplumber, python-docx, psycopg2
OPENAI_API_KEY en entorno. DATABASE_URL por getpass (nunca impreso ni en archivos).
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import hashlib
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

OUTPUTS_DIR = PROJECT_ROOT / "outputs"

# ── Schema verification ───────────────────────────────────────────────────────

_REQUIRED_COLUMNS: list[tuple[str, str]] = [
    ("especializaciones",    "id"),
    ("especializaciones",    "nombre"),
    ("especializaciones",    "nivel"),
    ("especializaciones",    "estado"),
    ("especializaciones",    "modalidad"),
    ("microcurriculos",      "id"),
    ("microcurriculos",      "specialization_id"),
    ("microcurriculos",      "programa"),
    ("microcurriculos",      "asignatura"),
    ("microcurriculos",      "semestre"),
    ("microcurriculos",      "creditos"),
    ("microcurriculos",      "source_document"),
    ("microcurriculos",      "document_hash"),
    ("microcurriculos",      "extraction_method"),
    ("microcurriculos",      "clean_text"),
    ("microcurriculos",      "metadata"),
    ("microcurriculo_skills","id"),
    ("microcurriculo_skills","microcurriculo_id"),
    ("microcurriculo_skills","skill_original"),
    ("microcurriculo_skills","skill_normalized"),
    ("microcurriculo_skills","skill_domain"),
    ("microcurriculo_skills","tipo_skill"),
    ("microcurriculo_skills","confidence_score"),
    ("microcurriculo_skills","source_document"),
    ("microcurriculo_skills","lineage"),
]

# (table, [columns]) UNIQUE constraints checked by verify_constraints
_REQUIRED_UNIQUE: list[tuple[str, list[str]]] = [
    ("especializaciones",    ["nombre"]),
    ("microcurriculos",      ["document_hash"]),
    ("microcurriculo_skills", ["microcurriculo_id", "skill_normalized", "tipo_skill"]),
]


def verify_schema(cur) -> list[str]:
    """Return list of 'table.column' strings missing from the DB."""
    expected_keys = [f"{t}.{c}" for t, c in _REQUIRED_COLUMNS]
    cur.execute(
        """
        SELECT table_name || '.' || column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name || '.' || column_name = ANY(%s)
        """,
        (expected_keys,),
    )
    present = {row[0] for row in cur.fetchall()}
    return [k for k in expected_keys if k not in present]


def verify_constraints(cur) -> list[dict]:
    """
    Check that the UNIQUE constraints/indexes required exist.
    Returns list of dicts with keys: table, cols, status, msg.
    status is one of: 'constraint', 'índice único', 'faltante'.
    """
    # 1. Formal UNIQUE constraints via information_schema
    cur.execute(
        """
        SELECT tc.table_name,
               array_agg(kcu.column_name
                         ORDER BY kcu.ordinal_position) AS cols
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema    = kcu.table_schema
        WHERE tc.constraint_type = 'UNIQUE'
          AND tc.table_schema    = 'public'
          AND tc.table_name IN ('especializaciones','microcurriculos','microcurriculo_skills')
        GROUP BY tc.table_name, tc.constraint_name
        """,
    )
    constraint_found: dict[str, list[list[str]]] = {}
    for table, cols in cur.fetchall():
        constraint_found.setdefault(table, []).append(list(cols))

    # 2. Unique indexes via pg_index (covers CREATE UNIQUE INDEX without constraint)
    cur.execute(
        """
        SELECT t.relname AS table_name,
               array_agg(a.attname ORDER BY k.ordinality) AS cols
        FROM pg_index ix
        JOIN pg_class t  ON t.oid = ix.indrelid
        JOIN pg_class i  ON i.oid = ix.indexrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN LATERAL unnest(ix.indkey) WITH ORDINALITY AS k(attnum, ordinality) ON true
        JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
        WHERE ix.indisunique = true
          AND ix.indisprimary = false
          AND n.nspname = 'public'
          AND t.relname IN ('especializaciones','microcurriculos','microcurriculo_skills')
        GROUP BY t.relname, ix.indexrelid
        """,
    )
    index_found: dict[str, list[list[str]]] = {}
    for table, cols in cur.fetchall():
        index_found.setdefault(table, []).append(list(cols))

    result = []
    for table, required_cols in _REQUIRED_UNIQUE:
        required_sorted = sorted(required_cols)
        msg = f"UNIQUE({', '.join(required_cols)}) en tabla {table!r}"
        if required_sorted in [sorted(c) for c in constraint_found.get(table, [])]:
            status = "constraint"
        elif required_sorted in [sorted(c) for c in index_found.get(table, [])]:
            status = "índice único"
        else:
            status = "faltante"
        result.append({"table": table, "cols": required_cols, "status": status, "msg": msg})
    return result


# ── Text normalization ────────────────────────────────────────────────────────

def _norm(text: str) -> str:
    """Lowercase, strip combining diacritics, collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return re.sub(r"\s+", " ",
                  "".join(c for c in nfkd
                          if not unicodedata.combining(c))).strip()


def _norm_evidence(text: str) -> str:
    """Same as _norm but also collapses punctuation runs for fuzzy substring match."""
    base = _norm(text)
    return re.sub(r"[^\w\s]", " ", base)


# Proper nouns / branded names that must keep their canonical casing.
# Key: lowercase form; value: canonical display form.
_PROPER_NOUN_TOKENS: dict[str, str] = {
    # Lenguajes / técnica
    "python": "Python", "r": "R", "sql": "SQL", "nosql": "NoSQL",
    "tensorflow": "TensorFlow", "keras": "Keras", "pytorch": "PyTorch",
    "javascript": "JavaScript", "typescript": "TypeScript",
    "java": "Java", "php": "PHP", "ruby": "Ruby", "scala": "Scala",
    "kotlin": "Kotlin", "swift": "Swift", "rust": "Rust", "go": "Go",
    "django": "Django", "flask": "Flask", "fastapi": "FastAPI",
    "react": "React", "angular": "Angular", "vue": "Vue",
    "mysql": "MySQL", "postgresql": "PostgreSQL", "mongodb": "MongoDB",
    "oracle": "Oracle", "hadoop": "Hadoop", "spark": "Spark",
    "databricks": "Databricks",
    # Herramientas
    "excel": "Excel", "word": "Word", "powerpoint": "PowerPoint",
    "access": "Access", "tableau": "Tableau", "canva": "Canva",
    "shopify": "Shopify", "woocommerce": "WooCommerce",
    "salesforce": "Salesforce", "jira": "Jira",
    "github": "GitHub", "gitlab": "GitLab", "wordpress": "WordPress",
    "chatgpt": "ChatGPT", "looker": "Looker",
    "power": "Power",   # preserves "Power BI", "Power Apps"
    # Metodologías
    "scrum": "Scrum", "kanban": "Kanban", "lean": "Lean", "agile": "Agile",
}


def normalize_skill_text(text: str) -> str:
    """
    Normalize a skill display name word-by-word:
    - Collapse all whitespace variants (\\xa0, \\u00ad, \\u200b)
    - ALL-CAPS tokens with ≤5 alpha chars → keep as-is (siglas: IA, SEO, SPSS…)
    - Known proper nouns / branded tools → restore canonical casing (Python, Scrum…)
    - Everything else → lowercase (toma de decisiones, liderazgo…)
    """
    text = re.sub(r'[\s\xa0\xad\u200b]+', ' ', text).strip()
    result: list[str] = []
    for word in text.split(' '):
        alpha_chars = [c for c in word if c.isalpha()]
        if not alpha_chars:
            result.append(word)
            continue
        is_all_caps_acronym = (
            all(c.isupper() for c in alpha_chars) and len(alpha_chars) <= 5
        )
        if is_all_caps_acronym:
            result.append(word)                               # sigla: preserve
        else:
            w_lower = word.lower()
            result.append(_PROPER_NOUN_TOKENS.get(w_lower, w_lower))
    return ' '.join(result)


def _resolve_canonical_spellings(records: list[dict]) -> None:
    """
    For each normalized skill key, pick the most frequent spelling across the
    whole program and replace all occurrences in-place.
    """
    spelling_counts: dict[tuple[str, str], Counter] = {}
    for rec in records:
        for s in rec["skills"]:
            key = (_norm(s["texto"]), s["tipo"])
            spelling_counts.setdefault(key, Counter())[s["texto"]] += 1

    best: dict[tuple[str, str], str] = {}
    for key, counts in spelling_counts.items():
        best[key] = counts.most_common(1)[0][0]

    for rec in records:
        for s in rec["skills"]:
            key = (_norm(s["texto"]), s["tipo"])
            s["texto"] = best.get(key, s["texto"])


# ── Duplicate subject detection ───────────────────────────────────────────────

_SUBJECT_STOPWORDS = frozenset({"y", "e", "de", "la", "el", "del", "los", "las", "un", "una", "o"})


def _normalize_subject_key(name: str) -> frozenset[str]:
    tokens = _norm(name).split()
    return frozenset(t for t in tokens if t not in _SUBJECT_STOPWORDS)


def _text_shingles(text: str, k: int = 5) -> set[tuple]:
    words = _norm(text).split()
    if len(words) < k:
        return {tuple(words)}
    return {tuple(words[i:i+k]) for i in range(len(words) - k + 1)}


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    u = len(a | b)
    return len(a & b) / u if u else 0.0


def _find_duplicate_subjects(records: list[dict]) -> list[tuple[int, int, float]]:
    """Return (i, j, jaccard_shingles) for near-duplicate pairs."""
    import difflib
    n = len(records)
    names = [r["asignatura"] for r in records]
    keys = [_normalize_subject_key(nm) for nm in names]
    shingles = [_text_shingles(r.get("clean_text", r["asignatura"])) for r in records]
    pairs: list[tuple[int, int, float]] = []
    seen: set[tuple[int, int]] = set()
    for i in range(n):
        for j in range(i + 1, n):
            if (i, j) in seen:
                continue
            match = False
            if keys[i] and keys[i] == keys[j]:
                match = True
            elif difflib.SequenceMatcher(None, _norm(names[i]), _norm(names[j])).ratio() >= 0.85:
                match = True
            if match:
                seen.add((i, j))
                jac = _jaccard(shingles[i], shingles[j])
                pairs.append((i, j, jac))
    return pairs


# ── OpenAI system prompts ─────────────────────────────────────────────────────

_SYSTEM_PROMPT = """\
Eres un parseador de microcurrículos universitarios colombianos.
Extrae información estructurada del bloque de texto dado.

Devuelve ÚNICAMENTE un objeto JSON válido con este esquema exacto:
{
  "asignatura": "nombre exacto de la asignatura tal como aparece en el texto",
  "semestre": "número o texto del semestre/cuatrimestre, null si no aparece",
  "creditos": "número de créditos, null si no aparece",
  "descripcion": "resumen de 1-3 oraciones en español",
  "resultados_aprendizaje": ["enunciado completo 1", "enunciado completo 2"],
  "contenidos": ["tema 1", "tema 2"],
  "competencias": ["competencia 1"],
  "skills": [
    {
      "texto": "frase nominal de 1-4 palabras en español (salvo nombres propios de herramientas)",
      "tipo": "tecnica|herramienta|metodologia|transversal|dominio",
      "evidencia": "cita literal ≤200 caracteres copiada textualmente del bloque"
    }
  ]
}

Tipos válidos:
  tecnica    — lenguaje, tecnología, plataforma de software (Python, SQL, R, TensorFlow…)
  herramienta— herramienta, app, suite (Excel, Power BI, Shopify, Canva…)
  metodologia— método, marco de trabajo (Scrum, CRISP-DM, Lean Six Sigma…)
  transversal— habilidad blanda/gerencial (Liderazgo, Comunicación…)
  dominio    — área de conocimiento, no-técnica (Comercio Exterior, Gestión Pedagógica…)

Fuentes — extrae ÚNICAMENTE de estas secciones:
  1. Resultados de aprendizaje
  2. Contenidos / temario
  3. Competencias
  4. Actividades de aprendizaje de la asignatura

Ignora completamente (no extraigas skills de):
  - Perfil, formación o experiencia del profesorado/docente
  - Bibliografía, referencias y recursos de apoyo
  - Criterios, instrumentos y sistemas de evaluación (a menos que describan una habilidad del estudiante)
  - Cronogramas, tablas administrativas, datos de contacto

Formato de las skills:
  - Frase nominal de 1-4 palabras en español, salvo nombres propios de herramientas
    (técnicos: Python, Power BI, Shopify; no técnicos: Comercio Exterior,
     Negociación Internacional, Didáctica Activa, Planeación Curricular)
  - Máximo 15 skills por asignatura; objetivo 6-12 cuando el texto lo permita; menos si el bloque es breve
  - NUNCA inventes información que no esté en el texto

Reglas estrictas:
  - La "evidencia" DEBE ser UNA cita literal contigua (≤200 chars) copiada textualmente del bloque, SIN usar "..." para unir fragmentos separados
  - NO dupliques skills (deduplica por nombre normalizado)
  - Excluye palabras puramente administrativas: evaluación, bibliografía,
    metodología docente, horas, créditos, semestre, modalidad
  - Si una sección dice "No aplica" o está vacía, devuelve lista []
  - El nombre de la asignatura viene del contenido, NUNCA del nombre del archivo
  - Devuelve SOLO el JSON, sin prosa adicional

Sesgo a corregir — dominio vs herramientas:
  - Los CONCEPTOS DEL ÁREA son skills válidas igual que las herramientas:
    comercio electrónico, dirección comercial, plan de exportación,
    mercados de capitales, negociación internacional, gestión pedagógica, etc.
  - NO priorices herramientas nombradas sobre conceptos de dominio.
  - Extrae AL MENOS UNA skill por cada resultado de aprendizaje y por cada
    tema del temario cuando el texto lo respalde con evidencia literal.\
"""

_SPLIT_SYSTEM_PROMPT = """\
Eres un analizador de microcurrículos universitarios consolidados.
El texto contiene MÚLTIPLES asignaturas pero NO trae el encabezado "DENOMINACIÓN DE LA ASIGNATURA".
Tu tarea es SOLO identificar dónde empieza cada asignatura.

Devuelve ÚNICAMENTE un array JSON con este esquema:
[
  {
    "nombre": "nombre exacto de la asignatura tal como aparece en el texto",
    "inicio_literal": "primeros 80 a 120 caracteres del bloque de esa asignatura — copia textual"
  }
]

Reglas:
- Una entrada por asignatura, en orden de aparición.
- "inicio_literal" DEBE ser una copia textual del inicio del bloque para localizarlo.
- Si solo hay una asignatura en el texto, devuelve un array con un solo elemento.
- Devuelve SOLO el array JSON, sin prosa adicional.\
"""

# Prompt version hashes — changes here invalidate all existing cache entries
_SYSTEM_PROMPT_HASH: str = hashlib.sha256(_SYSTEM_PROMPT.encode()).hexdigest()[:12]
_SPLIT_PROMPT_HASH:  str = hashlib.sha256(_SPLIT_SYSTEM_PROMPT.encode()).hexdigest()[:12]

# ── Token/cost estimation ─────────────────────────────────────────────────────

_SYSTEM_TOKENS: int = 350
_AVG_OUTPUT_TOKENS: int = 500
_MODEL_PRICES: dict[str, tuple[float, float]] = {
    "gpt-4o-mini":  (0.15,   0.60),
    "gpt-4o":       (5.00,  15.00),
    "gpt-4-turbo": (10.00,  30.00),
    "gpt-4":       (30.00,  60.00),
}
# Keep for backward compat within estimate_cost default
_INPUT_PRICE_PER_M:  float = _MODEL_PRICES["gpt-4o-mini"][0]
_OUTPUT_PRICE_PER_M: float = _MODEL_PRICES["gpt-4o-mini"][1]
_MAX_BLOCK_CHARS: int = 20_000     # ~5000 input tokens — above this, sub-chunk
_OVERLAP_CHARS: int = 500
_AI_SPLIT_MIN_CHARS: int = 6_000   # files shorter than this are single-subject


def estimate_cost(
    blocks: list[dict],
    model: str = "gpt-4o-mini",
    precio_input: float | None = None,
    precio_output: float | None = None,
) -> tuple[int, float]:
    """Return (total_input_tokens, estimated_usd)."""
    if precio_input is None or precio_output is None:
        prices = _MODEL_PRICES.get(model)
        if prices is None:
            raise ValueError(
                f"Modelo {model!r} no está en _MODEL_PRICES. "
                f"Pasa --precio-input y --precio-output."
            )
        precio_input, precio_output = prices

    total_input = 0
    for b in blocks:
        text_tokens = len(b["block_text"]) // 4
        n_sub = max(1, (len(b["block_text"]) + _MAX_BLOCK_CHARS - 1) // _MAX_BLOCK_CHARS)
        total_input += (_SYSTEM_TOKENS + text_tokens) * n_sub
    total_output = sum(
        max(1, (len(b["block_text"]) + _MAX_BLOCK_CHARS - 1) // _MAX_BLOCK_CHARS)
        for b in blocks
    ) * _AVG_OUTPUT_TOKENS
    usd = (total_input / 1_000_000 * precio_input
           + total_output / 1_000_000 * precio_output)
    return total_input, usd


def _select_sample(blocks: list[dict], n: int) -> list[dict]:
    """Select N equispaced blocks (by index) from the list."""
    if n <= 0 or not blocks:
        return []
    if n >= len(blocks):
        return list(blocks)
    if n == 1:
        return [blocks[0]]
    indices = {round(i * (len(blocks) - 1) / (n - 1)) for i in range(n)}
    return [blocks[idx] for idx in sorted(indices)]


def _compare_models_on_sample(
    sample_blocks: list[dict],
    programa: str,
    models: list[str],
    prices: dict[str, tuple[float, float]],
    custom_prices: dict[str, tuple[float, float]] | None = None,
) -> None:
    """Run each model on the sample blocks and print a side-by-side comparison."""
    import time
    all_prices = dict(prices)
    if custom_prices:
        all_prices.update(custom_prices)

    results_by_model: dict[str, list[dict]] = {}
    costs_by_model: dict[str, float] = {}
    for model in models:
        results_by_model[model] = []
        costs_by_model[model] = 0.0

    for b in sample_blocks:
        print(f"\n  Bloque [{b['block_index']}] {b.get('source_file','?')!r}"
              f"  ({len(b['block_text']):,} chars)")
        for model in models:
            t0 = time.time()
            ai = call_openai(b["block_text"], programa, model=model)
            elapsed = time.time() - t0
            rec = build_record(b, ai, programa, b.get("source_file", "?"), b.get("file_hash", ""))
            results_by_model[model].append(rec)
            inp_p, out_p = all_prices.get(model, (0.0, 0.0))
            n_sub = max(1, (len(b["block_text"]) + _MAX_BLOCK_CHARS - 1) // _MAX_BLOCK_CHARS)
            toks = (_SYSTEM_TOKENS + len(b["block_text"]) // 4) * n_sub
            cost = toks / 1_000_000 * inp_p + _AVG_OUTPUT_TOKENS * n_sub / 1_000_000 * out_p
            costs_by_model[model] += cost

            skills_txt = ", ".join(s["texto"] for s in rec["skills"]) or "(ninguna)"
            disc = rec["n_discarded_skills"]
            print(f"    {model} ({elapsed:.1f}s, ~${cost:.5f}):")
            print(f"      asig={rec['asignatura']!r}  skills={len(rec['skills'])}"
                  f"  descartadas={disc}")
            print(f"      {skills_txt}")

    print("\n── Resumen --comparar-modelos ────────────────────────────────────")
    for model in models:
        recs = results_by_model[model]
        total_sk = sum(len(r["skills"]) for r in recs)
        total_disc = sum(r["n_discarded_skills"] for r in recs)
        print(f"  {model}: {total_sk} skills totales  "
              f"{total_disc} descartadas  costo_est=${costs_by_model[model]:.4f}")


# ── File extraction ───────────────────────────────────────────────────────────

def extract_text_from_file(path: Path) -> str:
    """Extract plain text from docx or pdf."""
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _extract_docx(path)
    elif suffix == ".pdf":
        return _extract_pdf(path)
    return ""


def _extract_docx(path: Path) -> str:
    from docx import Document  # type: ignore
    doc = Document(str(path))
    parts: list[str] = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            parts.append(t)
    for table in doc.tables:
        for row in table.rows:
            seen: set[str] = set()
            for cell in row.cells:
                txt = cell.text.strip()
                if txt and txt not in seen:
                    seen.add(txt)
                    parts.append(txt)
    return "\n".join(parts)


def _extract_pdf(path: Path) -> str:
    try:
        import pdfplumber  # type: ignore
        pages: list[str] = []
        with pdfplumber.open(str(path)) as pdf:
            for page in pdf.pages:
                txt = page.extract_text() or ""
                if txt:
                    pages.append(txt)
        return "\n".join(pages)
    except BaseException:  # pyo3 PanicException extends BaseException, not Exception
        pass
    try:
        import subprocess
        result = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, text=True, timeout=60,
        )
        return result.stdout
    except BaseException:
        return ""


# Markers that indicate a Microsoft Information Protection (MIP) notice
# instead of real document content.
_MIP_MARKERS: frozenset[str] = frozenset({
    "microsoft information protection",
    "usa cifrado",
    "sensitivity label",
    "etiqueta de confidencialidad",
})
_PROTECTED_ERR = (
    "documento cifrado/protegido (etiqueta de confidencialidad): "
    "pedir versión sin protección"
)
_MIN_USEFUL_CHARS: int = 500   # non-whitespace chars below which text is rejected


def _is_protected_or_empty(text: str) -> str | None:
    """
    Return an error reason string if the extracted text looks invalid:
    - MIP/encryption notice → _PROTECTED_ERR
    - Fewer than _MIN_USEFUL_CHARS non-whitespace chars → _PROTECTED_ERR with count
    - Empty / blank → "sin texto extraíble"
    Returns None if the text looks like valid content.
    """
    if not text or not text.strip():
        return "sin texto extraíble"
    # Only scan the first 1500 chars: a legitimate cybersecurity microcurriculum
    # may mention encryption concepts in its body, but a MIP notice always
    # appears at the very top of the extracted text.
    lower = text[:1500].lower()
    if any(marker in lower for marker in _MIP_MARKERS):
        return _PROTECTED_ERR
    useful = len(re.sub(r'\s+', '', text))
    if useful < _MIN_USEFUL_CHARS:
        return f"{_PROTECTED_ERR} — solo {useful} chars útiles extraídos"
    return None


def _classify_docx_error(path: Path, exc: BaseException) -> str:
    """Human-readable label for a failed .docx open.
    OLE2 magic bytes (D0 CF 11 E0) → identifies as encrypted or old .doc format.
    """
    try:
        header = path.read_bytes()[:4]
        if header == b'\xd0\xcf\x11\xe0':
            return "archivo cifrado o .doc antiguo (formato OLE2 con extensión .docx)"
    except OSError:
        pass
    return str(exc)[:300]


def _safe_extract(
    path: Path,
    carpeta: Path,
) -> tuple[str | None, str | None, str | None]:
    """
    Extract text with PDF fallback for unreadable .docx files.
    Returns (text, fallback_pdf_name, error_message).
    text=None means total failure.
    Also fails if extracted text looks like a protection/encryption notice
    or is too short to be a real microcurriculum.
    """
    try:
        text = extract_text_from_file(path)
        reason = _is_protected_or_empty(text)
        if reason:
            return None, None, reason
        return text, None, None
    except BaseException as exc:  # pyo3 PanicException extends BaseException, not Exception
        err_msg = (
            _classify_docx_error(path, exc)
            if path.suffix.lower() == ".docx"
            else str(exc)[:300]
        )
        if path.suffix.lower() == ".docx":
            candidates = sorted(
                p for p in carpeta.rglob("*.pdf")
                if p.stem.lower() == path.stem.lower()
            )
            if candidates:
                pdf_path = candidates[0]
                try:
                    text = extract_text_from_file(pdf_path)
                    reason = _is_protected_or_empty(text)
                    if reason:
                        return None, None, (
                            f"docx: {err_msg}; pdf {pdf_path.name}: {reason}"
                        )
                    return text, pdf_path.name, err_msg
                except BaseException as exc2:
                    return None, None, f"docx: {err_msg}; pdf: {str(exc2)[:200]}"
        return None, None, err_msg


# ── File discovery (docx preferred over same-stem PDF) ───────────────────────

def discover_files(carpeta: Path) -> list[Path]:
    """
    Return list of files to process.
    For every stem that has BOTH a .docx and .pdf, skip the PDF (unless the
    docx is unreadable — in that case _safe_extract falls back to the PDF).
    Never uses the filename as subject name.
    """
    all_files = [p for p in sorted(carpeta.rglob("*"))
                 if p.suffix.lower() in {".docx", ".pdf"}]
    docx_stems: set[str] = {
        p.stem.lower() for p in all_files if p.suffix.lower() == ".docx"
    }
    result: list[Path] = []
    for p in all_files:
        if p.suffix.lower() == ".pdf" and p.stem.lower() in docx_stems:
            print(f"  [skip] {p.name}  — docx con mismo nombre ya existe")
            continue
        result.append(p)
    return result


# ── Block splitting ───────────────────────────────────────────────────────────

_DENOM_RE = re.compile(
    r"(?:^|\n)(?=DENOMINACI[OÓ]N\s+DE\s+LA\s+ASIGNATURA)",
    re.IGNORECASE,
)

_PAGE_HEADER_RE = re.compile(
    r"(MICROCURR[IÍ]CULO[S]?\s+DEL\s+PROGRAMA|DEL\s+PROGRAMA\s+ACAD[EÉ]MICO|"
    r"P[aá]gina\s+\d+\s+de\s+\d+)",
    re.IGNORECASE,
)


def split_into_blocks(text: str, programa: str) -> list[dict]:
    """
    Split document text into one block per subject using DENOMINACIÓN header.
    Returns list of {block_text, block_index, is_consolidado, split_method}.
    For long files without the header, split_method='needs_ai' signals the caller
    to run _split_blocks_ai as a second pass.
    """
    clean = _PAGE_HEADER_RE.sub("", text)
    prog_norm = _norm(programa)
    filtered = [
        line for line in clean.splitlines()
        if _norm(line) != prog_norm
    ]
    clean = "\n".join(filtered)

    has_denom = bool(_DENOM_RE.search(clean))

    parts = _DENOM_RE.split(clean)
    parts = [p.strip() for p in parts if p.strip()]

    if not parts:
        needs_ai = not has_denom and len(text) > _AI_SPLIT_MIN_CHARS
        return [{"block_text": clean.strip(), "block_index": 0,
                 "is_consolidado": False,
                 "split_method": "needs_ai" if needs_ai else "single"}]

    result: list[dict] = []
    start_idx = 0
    is_consolidado = len(parts) > 1  # >1 non-empty part → >1 DENOMINACIÓN found

    # Determine split method from whether a DENOMINACIÓN header was found at all
    if not has_denom and len(text) > _AI_SPLIT_MIN_CHARS:
        split_method = "needs_ai"
    elif not has_denom:
        split_method = "single"
    elif is_consolidado:
        split_method = "denominacion"
    else:
        split_method = "denominacion_single"

    if parts and not re.match(r"DENOMINACI[OÓ]N", parts[0], re.IGNORECASE):
        start_idx = 0 if len(parts[0]) >= 200 else 1
        if start_idx == 0:
            result.append({"block_text": parts[0], "block_index": 0,
                           "is_consolidado": is_consolidado,
                           "split_method": split_method})
            start_idx = 1

    for i, part in enumerate(parts[start_idx:], len(result) + 1):
        result.append({"block_text": part, "block_index": i,
                       "is_consolidado": is_consolidado,
                       "split_method": split_method})

    if not result:
        needs_ai = not has_denom and len(text) > _AI_SPLIT_MIN_CHARS
        return [{"block_text": clean.strip(), "block_index": 0,
                 "is_consolidado": False,
                 "split_method": "needs_ai" if needs_ai else "single"}]
    return result


def _split_blocks_ai(
    text: str,
    programa: str,
    model: str = "gpt-4o-mini",
) -> list[dict] | None:
    """
    When a file is long (>_AI_SPLIT_MIN_CHARS) and has no DENOMINACIÓN headers,
    ask OpenAI to identify subject boundaries.
    Returns list of {block_text, block_index, is_consolidado, split_method}
    or None on failure (caller falls back to single-block).
    """
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return None

    # Send first 30000 chars to find boundaries (longer than any real subject block)
    sample = text[:30_000]
    cache_key = _split_cache_key(sample, model)
    cached = _load_cache().get(cache_key)

    if cached is None:
        try:
            import openai  # type: ignore
            client = openai.OpenAI(api_key=api_key)
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": _SPLIT_SYSTEM_PROMPT},
                    {"role": "user",
                     "content": f"Programa: {programa}\n\nTexto:\n{sample}"},
                ],
                response_format={"type": "json_object"},
                temperature=0,
                max_tokens=1000,
            )
            raw = resp.choices[0].message.content or "{}"
            # OpenAI json_object wraps arrays; handle both {"items":[...]} and [...]
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                boundaries = parsed
            else:
                # find the first list value
                boundaries = next(
                    (v for v in parsed.values() if isinstance(v, list)), []
                )
            _save_cache(cache_key, {"boundaries": boundaries})
        except Exception as exc:
            print(f"  WARN: AI split falló — {exc}")
            return None
    else:
        boundaries = cached.get("boundaries", [])

    if not boundaries:
        return None

    # Locate each boundary in the text via its inicio_literal
    split_positions: list[int] = []
    for entry in boundaries:
        literal = str(entry.get("inicio_literal") or "").strip()
        if not literal:
            continue
        # Normalize-search to tolerate minor OCR/whitespace differences
        pos = text.find(literal[:60])
        if pos == -1:
            # Fallback: search normalized
            norm_literal = _norm(literal[:60])
            norm_text = _norm(text)
            npos = norm_text.find(norm_literal)
            if npos != -1:
                # Map back to approximate raw position (rough heuristic)
                pos = int(npos * len(text) / max(len(norm_text), 1))
        if pos != -1:
            split_positions.append(pos)

    if len(split_positions) < 2:
        # Only found 0 or 1 boundary — no meaningful split
        return None

    split_positions = sorted(set(split_positions))
    # Build blocks from split positions
    blocks: list[dict] = []
    for i, start in enumerate(split_positions):
        end = split_positions[i + 1] if i + 1 < len(split_positions) else len(text)
        block_text = text[start:end].strip()
        if block_text:
            blocks.append({
                "block_text": block_text,
                "block_index": i,
                "is_consolidado": True,
                "split_method": "ai",
            })

    return blocks if len(blocks) > 1 else None


# ── Cache (by block content hash) ────────────────────────────────────────────

OUTPUTS_DIR.mkdir(exist_ok=True)
_CACHE_FILE = OUTPUTS_DIR / "ingesta_cache.json"


def _extraction_cache_key(text: str, model: str) -> str:
    """Cache key for extraction calls: includes prompt version and model name."""
    return f"{_CACHE_VERSION}:{_SYSTEM_PROMPT_HASH}:{model}:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _split_cache_key(text_sample: str, model: str) -> str:
    """Cache key for AI block-splitting: includes prompt version and model name."""
    return (
        f"SPLIT:{_SPLIT_PROMPT_HASH}:{model}:"
        + hashlib.sha256(text_sample.encode()).hexdigest()
    )


def _load_cache() -> dict:
    if _CACHE_FILE.exists():
        try:
            return json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(block_hash: str, response: dict) -> None:
    cache = _load_cache()
    cache[block_hash] = response
    _CACHE_FILE.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ── OpenAI call (with sub-block chunking for long blocks) ────────────────────

_EMPTY: dict = {
    "asignatura": "", "semestre": None, "creditos": None,
    "descripcion": "", "resultados_aprendizaje": [],
    "contenidos": [], "competencias": [], "skills": [],
}

_CACHE_VERSION = "v2"


def _empty_result() -> dict:
    """Return a fresh deep copy of _EMPTY — never mutate the template."""
    import copy as _copy
    return _copy.deepcopy(_EMPTY)


def _chunk_text(text: str) -> list[str]:
    """Split long text into overlapping chunks for multi-call extraction."""
    if len(text) <= _MAX_BLOCK_CHARS:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + _MAX_BLOCK_CHARS, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - _OVERLAP_CHARS
    return chunks


def _merge_openai_results(sub_results: list[dict]) -> dict:
    """Merge multiple sub-block extraction results into one record."""
    merged = _empty_result()
    # First sub-block provides header metadata
    if sub_results:
        first = sub_results[0]
        merged["asignatura"] = first.get("asignatura") or ""
        merged["semestre"]   = first.get("semestre")
        merged["creditos"]   = first.get("creditos")
        merged["descripcion"] = first.get("descripcion") or ""

    seen_ra: set[str] = set()
    seen_cont: set[str] = set()
    seen_comp: set[str] = set()
    seen_skills: set[str] = set()

    for sr in sub_results:
        for ra in sr.get("resultados_aprendizaje") or []:
            k = _norm(ra)
            if k not in seen_ra:
                seen_ra.add(k)
                merged["resultados_aprendizaje"].append(ra)
        for c in sr.get("contenidos") or []:
            k = _norm(c)
            if k not in seen_cont:
                seen_cont.add(k)
                merged["contenidos"].append(c)
        for cp in sr.get("competencias") or []:
            k = _norm(cp)
            if k not in seen_comp:
                seen_comp.add(k)
                merged["competencias"].append(cp)
        for sk in sr.get("skills") or []:
            k = _norm(sk.get("texto") or "")
            if k and k not in seen_skills:
                seen_skills.add(k)
                merged["skills"].append(sk)

    return merged


def _call_openai_single(
    block_text: str,
    programa: str,
    model: str,
) -> dict:
    """Single OpenAI call, no caching (caching is at the top-level call_openai)."""
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return _empty_result()
    try:
        import openai  # type: ignore
        client = openai.OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",
                 "content": f"Programa: {programa}\n\nBloque:\n{block_text}"},
            ],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=2000,
        )
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception as exc:
        print(f"  WARN: OpenAI error — {exc}")
        return _empty_result()


def call_openai(block_text: str, programa: str, model: str = "gpt-4o-mini") -> dict:
    """
    Extract structured data from one subject block.
    Automatically sub-chunks blocks longer than _MAX_BLOCK_CHARS and merges results.
    Results are cached by SHA-256 of the full block text.
    """
    bh = _extraction_cache_key(block_text, model)
    cached = _load_cache().get(bh)
    if cached is not None:
        return cached

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        print("  WARN: OPENAI_API_KEY no configurada — devolviendo registro vacío")
        return _empty_result()

    chunks = _chunk_text(block_text)
    if len(chunks) == 1:
        result = _call_openai_single(block_text, programa, model)
    else:
        sub_results: list[dict] = []
        for i, chunk in enumerate(chunks, 1):
            print(f"      sub-bloque {i}/{len(chunks)}  ({len(chunk):,} chars)")
            sub_results.append(_call_openai_single(chunk, programa, model))
        result = _merge_openai_results(sub_results)
        result["_n_sub_blocks"] = len(chunks)

    _save_cache(bh, result)
    return result


# ── Evidence validation ───────────────────────────────────────────────────────

def evidence_in_text(evidencia: str, block_text: str) -> bool:
    """
    Return True if the evidence string appears in block_text.
    Handles ellipsis-joined fragments ("..." or "…"):
    - Split by "..." / "…", keep only fragments ≥15 chars.
    - Accept if ALL valid fragments are found (normalized).
    - Must have ≥1 valid fragment; short-only fragments → reject.
    Without ellipsis, falls back to substring check on the full evidencia.
    """
    if not evidencia or not evidencia.strip():
        return False
    tx = _norm_evidence(block_text)
    if re.search(r'[.]{2,}|\u2026', evidencia):
        parts = re.split(r'[.]{2,}|\u2026', evidencia)
        valid_parts = [p.strip() for p in parts if len(p.strip()) >= 15]
        if not valid_parts:
            return False
        return all(_norm_evidence(p) in tx for p in valid_parts)
    ev = _norm_evidence(evidencia.strip())
    if not ev:
        return False
    return ev in tx


def validate_skills(
    skills_raw: list[dict],
    block_text: str,
) -> tuple[list[dict], list[dict]]:
    """
    Filter skills whose 'evidencia' cannot be found in block_text.
    Returns (valid_skills, discarded_skills).
    """
    valid: list[dict] = []
    discarded: list[dict] = []
    for s in skills_raw:
        ev = s.get("evidencia", "")
        if evidence_in_text(ev, block_text):
            valid.append(s)
        else:
            discarded.append(s)
    return valid, discarded


# ── Record builder ────────────────────────────────────────────────────────────

_TIPO_VALID = {"tecnica", "herramienta", "metodologia", "transversal", "dominio"}

_TIPO_SKILL_MAP: dict[str, str] = {
    "transversal": "skill_transversal",
    "tecnica":     "tecnica",
    "dominio":     "tecnica",
    "herramienta": "herramienta",
    "metodologia": "metodologia",
}

_ROMAN_NUMERALS: frozenset[str] = frozenset({
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV",
})

# Spanish ordinals normalized (no accents) → Roman numeral
_ORDINAL_ES_TO_ROMAN: dict[str, str] = {
    "primero": "I",   "primera": "I",   "primer": "I",
    "segundo": "II",  "segunda": "II",
    "tercero": "III", "tercera": "III", "tercer": "III",
    "cuarto":  "IV",  "cuarta":  "IV",
    "quinto":  "V",   "quinta":  "V",
    "sexto":   "VI",  "sexta":   "VI",
    "septimo": "VII", "septima": "VII",
    "octavo":  "VIII","octava":  "VIII",
    "noveno":  "IX",  "novena":  "IX",
    "decimo":  "X",   "decima":  "X",
}


def _normalize_semestre(value: str | None) -> str | None:
    """Return canonical Roman numeral (I–XV) for a semestre value, or None.

    Accepts: Roman numerals, 'IV CUATRIMESTRE' (strips suffix), Spanish ordinals
    ('Octavo', 'Quinto Semestre').  Rejects cuatrimestre/cuatrimes/empty.
    """
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    # strip accents for uniform comparison
    nfd = unicodedata.normalize("NFD", raw)
    s_no_accent = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    tokens_upper = s_no_accent.upper().split()
    # first token that is a Roman numeral wins
    for token in tokens_upper:
        if token in _ROMAN_NUMERALS:
            return token
    # check ordinal (whole value or first token)
    lower = s_no_accent.lower()
    first_word = lower.split()[0] if lower.split() else ""
    if lower in _ORDINAL_ES_TO_ROMAN:
        return _ORDINAL_ES_TO_ROMAN[lower]
    if first_word in _ORDINAL_ES_TO_ROMAN:
        return _ORDINAL_ES_TO_ROMAN[first_word]
    return None


_ASIG_STOPWORDS: frozenset[str] = frozenset({
    "a", "al", "con", "de", "del", "e", "el", "en", "la", "las",
    "lo", "los", "o", "para", "por", "un", "una", "y",
})


def _title_case_asignatura(name: str) -> str:
    alpha = [c for c in name if c.isalpha()]
    if not alpha or not all(c.isupper() for c in alpha):
        return name
    words = name.split()
    result: list[str] = []
    for i, word in enumerate(words):
        alpha_chars = [c for c in word if c.isalpha()]
        if not alpha_chars:
            result.append(word)
        elif word in _ROMAN_NUMERALS:
            result.append(word)
        elif word.lower() in _ASIG_STOPWORDS and i > 0:
            result.append(word.lower())
        elif word.lower() in _ASIG_STOPWORDS:
            result.append(word[0].upper() + word[1:].lower())
        elif all(c.isupper() for c in alpha_chars) and len(alpha_chars) <= 5:
            result.append(word)
        else:
            result.append(word[0].upper() + word[1:].lower())
    return " ".join(result)


def build_record(
    block: dict,
    ai: dict,
    programa: str,
    source_doc_name: str,
    file_hash: str,
) -> dict:
    block_text = block["block_text"]
    asignatura = _title_case_asignatura((ai.get("asignatura") or "").strip())
    asignatura = asignatura.rstrip(".,;")
    if not asignatura:
        for line in block_text.splitlines():
            line = line.strip()
            if line and not re.match(r"DENOMINACI[OÓ]N", line, re.IGNORECASE):
                asignatura = line
                break

    skills_raw = ai.get("skills") or []
    skills_valid, discarded_items = validate_skills(skills_raw, block_text)

    skills_normalized: list[dict] = []
    seen_norm: set[str] = set()
    for s in skills_valid:
        texto = str(s.get("texto") or "").strip()
        tipo = str(s.get("tipo") or "dominio").lower().strip()
        evidencia = str(s.get("evidencia") or "").strip()
        if not texto:
            continue
        tipo = tipo if tipo in _TIPO_VALID else "dominio"
        tipo = _TIPO_SKILL_MAP.get(tipo, tipo)
        texto = normalize_skill_text(texto)
        norm_key = _norm(texto)
        if norm_key in seen_norm:
            continue
        seen_norm.add(norm_key)
        skills_normalized.append({
            "texto": texto,
            "tipo": tipo,
            "evidencia": evidencia,
        })

    document_hash = hashlib.sha256(
        f"{file_hash}:{block['block_index']}".encode()
    ).hexdigest()

    return {
        "asignatura": asignatura,
        "programa": programa,
        "semestre": _normalize_semestre(str(ai.get("semestre") or "").strip()),
        "creditos": str(ai.get("creditos") or "").strip() or None,
        "descripcion": str(ai.get("descripcion") or "").strip(),
        "resultados_aprendizaje": (ai.get("resultados_aprendizaje") or [])[:15],
        "contenidos": (ai.get("contenidos") or [])[:25],
        "competencias": (ai.get("competencias") or [])[:15],
        "skills": skills_normalized,
        "n_discarded_skills": len(discarded_items),
        "_diag": {
            "block_len": len(block_text),
            "block_snippet": block_text[:300],
            "n_skills_raw": len(skills_raw),
            "n_discarded": len(discarded_items),
            "discarded_samples": [
                {"texto": d.get("texto", ""), "evidencia": d.get("evidencia", "")}
                for d in discarded_items
            ],
            "n_resultados": len(ai.get("resultados_aprendizaje") or []),
            "n_contenidos": len(ai.get("contenidos") or []),
            "n_competencias": len(ai.get("competencias") or []),
        },
        "n_sub_blocks": int(ai.get("_n_sub_blocks") or 1),
        "clean_text": block_text,
        "source_document": Path(source_doc_name).name,
        "document_hash": document_hash,
        "extraction_method": "ai_gpt4o_mini",
        "is_consolidado": block.get("is_consolidado", False),
        "split_method": block.get("split_method", "single"),
        "block_index": block["block_index"],
    }


# ── Preview stats ─────────────────────────────────────────────────────────────

def print_preview(
    records: list[dict],
    file_origins: dict[str, list[str]],
    excluded_files: list[str] = (),
) -> None:
    n = len(records)
    all_skills = [s["texto"] for r in records for s in r["skills"]]
    total_discarded = sum(r["n_discarded_skills"] for r in records)
    total_raw = sum(r.get("_diag", {}).get("n_skills_raw", 0) for r in records)
    per_asig = [len(r["skills"]) for r in records]
    min_sk = min(per_asig) if per_asig else 0
    max_sk = max(per_asig) if per_asig else 0
    avg_sk = round(sum(per_asig) / n, 1) if n else 0
    zero_skills_records = [r for r in records if not r["skills"]]
    top25 = Counter(all_skills).most_common(25)
    consolidados = {r["source_document"] for r in records if r["is_consolidado"]}
    ai_split = {r["source_document"] for r in records if r.get("split_method") == "ai"}
    sub_blocked = [(r["asignatura"], r["n_sub_blocks"])
                   for r in records if r.get("n_sub_blocks", 1) > 1]

    print()
    print("┌" + "─" * 68 + "┐")
    print("│  DRY-RUN — scripts/ingesta/ingest_microcurriculos.py" + " " * 15 + "│")
    print("└" + "─" * 68 + "┘")
    print(f"  Programa      : {records[0]['programa'] if records else '?'}")
    if excluded_files:
        print(f"  Excluidos (--excluir): {', '.join(excluded_files)}")
    print(f"  Asignaturas   : {n}")
    print(f"  Skills totales: {len(all_skills)}")
    print(f"  Skills antes de validar: {total_raw}  → válidas: {len(all_skills)}")
    print(f"  Skills/asig   : min={min_sk}  prom={avg_sk}  máx={max_sk}")
    print(f"  Descartadas por evidencia: {total_discarded}")

    print()
    print("── Asignaturas por archivo ──────────────────────────────────────")
    for src, asigs in file_origins.items():
        if src in ai_split:
            prefix = "  [ai-split]    "
        elif src in consolidados:
            prefix = "  [consolidado] "
        else:
            prefix = "  [individual]  "
        print(f"{prefix}  {src}  →  {len(asigs)} asignatura(s)")
        for a in asigs[:5]:
            print(f"             • {a}")
        if len(asigs) > 5:
            print(f"             … ({len(asigs) - 5} más)")

    if sub_blocked:
        print()
        print("── Bloques partidos por tamaño (sub-chunking) ───────────────────")
        for asig, n_sub in sub_blocked:
            print(f"  {n_sub} sub-bloques  {asig!r}")

    if zero_skills_records:
        print()
        print("── Asignaturas con 0 skills ─────────────────────────────────────")
        for r in zero_skills_records:
            d = r.get("_diag", {})
            print(f"  ⚠  {r['asignatura']}")
            print(f"     bloque={d.get('block_len', 0):,} chars  "
                  f"RA={d.get('n_resultados', 0)}  "
                  f"contenidos={d.get('n_contenidos', 0)}  "
                  f"competencias={d.get('n_competencias', 0)}")
            print(f"     skills devueltas por modelo: {d.get('n_skills_raw', 0)}  "
                  f"descartadas por evidencia: {d.get('n_discarded', 0)}")
            for samp in d.get("discarded_samples", []):
                print(f"     ✗ {samp['texto']!r}  ev={samp['evidencia']!r}")
            snippet = d.get("block_snippet", "")
            if snippet:
                print(f"     [bloque] {snippet.replace(chr(10), ' ')[:300]!r}")

    high_discard_records = [r for r in records if r["n_discarded_skills"] > 10]
    if high_discard_records:
        print()
        print("── Asignaturas con >10 skills descartadas por evidencia ─────────")
        for r in high_discard_records:
            d = r.get("_diag", {})
            print(f"  ⚠  {r['asignatura']}  ({r['n_discarded_skills']} descartadas, "
                  f"{len(r['skills'])} válidas)")
            print(f"     bloque={d.get('block_len', 0):,} chars  "
                  f"sub-chunks={r.get('n_sub_blocks', 1)}  "
                  f"skills del modelo: {d.get('n_skills_raw', 0)}")
            for samp in d.get("discarded_samples", [])[:10]:
                ev_short = samp["evidencia"][:80].replace("\n", " ")
                print(f"     ✗ {samp['texto']!r}  ev={ev_short!r}")

    prog_acad = [r["asignatura"] for r in records
                 if re.match(r"PROGRAMA\s+ACAD", r["asignatura"], re.IGNORECASE)]
    if prog_acad:
        print()
        print("── ATENCIÓN: asignaturas que empiezan por 'PROGRAMA ACAD' ───────")
        print("   Estas quedarán OCULTAS por es_fila_de_prueba si se insertan así:")
        for a in prog_acad:
            print(f"  ✗  {a!r}")

    dup_pairs = _find_duplicate_subjects(records)
    if dup_pairs:
        print()
        print("── Posibles duplicados de asignatura (solo listado — no se descartan) ─")
        for i, j, jac in dup_pairs[:10]:
            print(f"  [{i}] {records[i]['asignatura']!r}")
            print(f"  [{j}] {records[j]['asignatura']!r}")
            print(f"       solapamiento de texto (Jaccard 5-gramas): {jac:.2f}")

    if top25:
        print()
        print("── Top 25 skills más frecuentes ─────────────────────────────────")
        for skill, cnt in top25:
            print(f"  {cnt:>4}×  {skill}")

    print()
    safe = re.sub(r"[^a-z0-9]+", "_",
                  (records[0]["programa"] if records else "sin_programa").lower()
                  ).strip("_")
    out_path = OUTPUTS_DIR / f"ingesta_{safe}.json"
    OUTPUTS_DIR.mkdir(exist_ok=True)
    out_data = {
        "_generated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "programa": records[0]["programa"] if records else "",
        "excluded_files": list(excluded_files),
        "stats": {
            "n_asignaturas": n,
            "n_skills_total": len(all_skills),
            "n_skills_raw": total_raw,
            "n_discarded_evidence": total_discarded,
            "skills_per_asig": {"min": min_sk, "avg": avg_sk, "max": max_sk},
        },
        "asignaturas": [
            {
                "asignatura": r["asignatura"],
                "source_document": r["source_document"],
                "semestre": r["semestre"],
                "creditos": r["creditos"],
                "n_skills": len(r["skills"]),
                "n_skills_raw": r.get("_diag", {}).get("n_skills_raw", 0),
                "skills": [s["texto"] for s in r["skills"]],
                "n_discarded": r["n_discarded_skills"],
                "split_method": r.get("split_method", "single"),
            }
            for r in records
        ],
    }
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    print(f"  → Preview JSON: {out_path.relative_to(PROJECT_ROOT)}")


# ── DB helpers ────────────────────────────────────────────────────────────────

def _get_conn(db_url: str):
    import psycopg2  # type: ignore
    return psycopg2.connect(db_url)


def _lookup_especializacion(cur, programa: str) -> list[dict]:
    """Return all especializaciones whose normalized name matches programa."""
    prog_norm = _norm(programa)
    cur.execute("SELECT id, nombre FROM especializaciones ORDER BY id")
    result = []
    for row in cur.fetchall():
        if _norm(row[1]) == prog_norm:
            result.append({"id": row[0], "nombre": row[1]})
    return result


_NIVEL_MAP = {
    "pregrado":       "Pregrado",
    "especializacion":"Especialización",
    "maestria":       "Maestría",
    "doctorado":      "Doctorado",
}


def _insert_especializacion(cur, programa: str, nivel: str) -> int:
    """INSERT without ON CONFLICT — caller must have confirmed 0 matches."""
    nivel_display = _NIVEL_MAP.get(nivel.lower(), "Especialización")
    cur.execute(
        """
        INSERT INTO especializaciones (nombre, nivel, estado, modalidad)
        VALUES (%s, %s, 'Activo', 'Virtual')
        RETURNING id
        """,
        (programa, nivel_display),
    )
    return cur.fetchone()[0]


def _resolve_esp_id(cur, esp_id: int, programa_nombre: str, nivel: str) -> int:
    """Resolve or create an especializacion with an explicit id.

    - id exists and normalized name matches → return esp_id (no INSERT)
    - id exists with different name → sys.exit(1)
    - id not found → INSERT with explicit id; if esp_id > last_value, setval(seq, MAX(id))

    Must be called inside an open transaction; caller commits.
    """
    cur.execute(
        "SELECT id, nombre FROM especializaciones WHERE id = %s",
        (esp_id,),
    )
    row = cur.fetchone()
    if row:
        found_id, found_nombre = row
        if _norm(found_nombre) == _norm(programa_nombre):
            return found_id
        sys.exit(
            f"ERROR --esp-id: id={esp_id} ya existe con nombre={found_nombre!r}, "
            f"no coincide con --programa={programa_nombre!r}. Abortado."
        )

    nivel_display = _NIVEL_MAP.get(nivel.lower(), "Especialización")
    cur.execute(
        """
        INSERT INTO especializaciones (id, nombre, nivel, estado, modalidad)
        VALUES (%s, %s, %s, 'Activo', 'Virtual')
        """,
        (esp_id, programa_nombre, nivel_display),
    )

    cur.execute("SELECT pg_get_serial_sequence('especializaciones', 'id')")
    seq_row = cur.fetchone()
    if seq_row and seq_row[0]:
        seq_name = seq_row[0]
        cur.execute(f"SELECT last_value FROM {seq_name}")
        lv_row = cur.fetchone()
        if lv_row and esp_id > lv_row[0]:
            cur.execute("SELECT MAX(id) FROM especializaciones")
            max_id = (cur.fetchone() or [esp_id])[0] or esp_id
            cur.execute("SELECT setval(%s, %s)", (seq_name, max_id))

    return esp_id


def _insert_microcurriculo(cur, record: dict, esp_id: int) -> int | None:
    """Idempotent: SELECT by document_hash first; INSERT only if absent."""
    cur.execute(
        "SELECT id FROM microcurriculos WHERE document_hash = %s",
        (record["document_hash"],),
    )
    row = cur.fetchone()
    if row:
        return None  # already loaded
    cur.execute(
        """
        INSERT INTO microcurriculos
            (specialization_id, programa, asignatura, semestre, creditos,
             source_document, document_hash, extraction_method, clean_text,
             metadata)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            esp_id,
            record["programa"],
            record["asignatura"],
            record["semestre"],
            record["creditos"],
            record["source_document"],
            record["document_hash"],
            record["extraction_method"],
            record["clean_text"],
            json.dumps({
                "resultados_aprendizaje": record["resultados_aprendizaje"],
                "contenidos": record["contenidos"],
                "competencias": record["competencias"],
                "descripcion": record["descripcion"],
                "split_method": record.get("split_method", "single"),
            }),
        ),
    )
    row = cur.fetchone()
    return row[0] if row else None


def _insert_skills(cur, micro_id: int, record: dict) -> int:
    """Insert skills, skipping already-present (microcurriculo_id, skill_normalized, tipo_skill) tuples."""
    n = 0
    for s in record["skills"]:
        cur.execute(
            """
            SELECT id FROM microcurriculo_skills
            WHERE microcurriculo_id = %s
              AND skill_normalized   = %s
              AND tipo_skill         = %s
            """,
            (micro_id, s["texto"], s["tipo"]),
        )
        if cur.fetchone():
            continue  # already present
        cur.execute(
            """
            INSERT INTO microcurriculo_skills
                (microcurriculo_id, skill_original, skill_normalized,
                 skill_domain, tipo_skill, confidence_score,
                 source_document, lineage)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                micro_id,
                s["texto"],
                s["texto"],
                None,
                s["tipo"],
                0.9,
                record["source_document"],
                json.dumps({"evidencia": s["evidencia"]}),
            ),
        )
        n += 1
    return n


# ── Reemplazar-skills helpers ─────────────────────────────────────────────────

def _norm_asig(name: str) -> str:
    """Lowercase, strip accents, collapse spaces — for asignatura matching only."""
    s = unicodedata.normalize("NFD", name.lower().strip())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.rstrip(".,;")
    return " ".join(s.split())


def _fetch_micros_for_esp(cur, esp_id: int) -> list[dict]:
    cur.execute(
        """
        SELECT *
        FROM microcurriculos
        WHERE specialization_id = %s
        ORDER BY id
        """,
        (esp_id,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _fetch_skills_for_micro(cur, micro_id: int) -> list[dict]:
    cur.execute(
        """
        SELECT *
        FROM microcurriculo_skills
        WHERE microcurriculo_id = %s
        ORDER BY skill_normalized
        """,
        (micro_id,),
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _match_records(
    new_records: list[dict],
    existing_micros: list[dict],
) -> tuple[list[tuple[dict, dict]], list[dict], list[dict]]:
    """
    Match new records to existing microcurriculos by normalized asignatura name.
    Duplicates resolved by order of appearance (sorted by id on the existing side).
    Returns (matched, unmatched_new, conserved_existing).
    conserved_existing: existing rows that no new record matched — their skills are untouched.
    """
    from collections import defaultdict as _dd
    existing_by_norm: dict[str, list[dict]] = _dd(list)
    for m in existing_micros:
        existing_by_norm[_norm_asig(m["asignatura"])].append(m)
    usage: dict[str, int] = _dd(int)
    matched: list[tuple[dict, dict]] = []
    unmatched: list[dict] = []
    for rec in new_records:
        key = _norm_asig(rec["asignatura"])
        candidates = existing_by_norm.get(key, [])
        idx = usage[key]
        if idx < len(candidates):
            matched.append((rec, candidates[idx]))
            usage[key] += 1
        else:
            unmatched.append(rec)
    matched_micro_ids = {micro["id"] for _, micro in matched}
    conserved = [m for m in existing_micros if m["id"] not in matched_micro_ids]
    return matched, unmatched, conserved


def _print_replace_preview(
    matched: list[tuple[dict, dict]],
    unmatched: list[dict],
    old_skills_by_id: dict[int, list[dict]],
    conserved: list[dict] | None = None,
) -> None:
    print("\n── Reemplazo de skills — vista previa ──────────────────────────────")
    print(f"  Emparejadas: {len(matched)}  |  Sin emparejar: {len(unmatched)}")
    for new_rec, micro in matched:
        old_skills = old_skills_by_id.get(micro["id"], [])
        new_skills = new_rec["skills"]
        old_set = {s["skill_normalized"] for s in old_skills}
        new_set = {s["texto"] for s in new_skills}
        lost = sorted(old_set - new_set)
        gained = sorted(new_set - old_set)
        print(f"\n  {new_rec['asignatura']}  (micro_id={micro['id']})")
        for field, old_val, new_val in [
            ("semestre",          micro.get("semestre"),          new_rec.get("semestre")),
            ("creditos",          micro.get("creditos"),          new_rec.get("creditos")),
            ("extraction_method", micro.get("extraction_method"), new_rec.get("extraction_method")),
        ]:
            if new_val is None:
                pass  # COALESCE will keep existing — no change
            elif old_val != new_val:
                print(f"    {field}: {old_val!r} → {new_val!r}")
        if not (micro.get("clean_text") or "").strip():
            print(f"    clean_text: vacío → se llenaría ({len(new_rec.get('clean_text', ''))} chars)")
        print(
            f"    skills: {len(old_skills)} viejas → {len(new_skills)} nuevas  "
            f"(pierden {len(lost)}, ganan {len(gained)})"
        )
        if lost:
            print(f"    se perderían: {', '.join(lost[:8])}" + (" …" if len(lost) > 8 else ""))
        if gained:
            print(f"    se ganarían:  {', '.join(gained[:8])}" + (" …" if len(gained) > 8 else ""))
    if unmatched:
        print("\n  ── Sin emparejar (NO se insertarán) ─────────────────────────────")
        for rec in unmatched:
            print(f"    ✗ {rec['asignatura']}")
    if conserved:
        print("\n  ── Existentes NO tocados (conservan sus skills) ──────────────")
        for m in conserved:
            print(f"    = {m['asignatura']}  (micro_id={m['id']})")


def _apply_replace(
    cur,
    matched: list[tuple[dict, dict]],
    old_skills_by_id: dict[int, list[dict]],
    backup_path: str,
) -> tuple[int, int, int]:
    """Write backup JSON then UPDATE + DELETE + INSERT in a single cursor transaction."""
    backup = {
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "matches": [
            {
                "microcurriculo_id": micro["id"],
                "asignatura": micro["asignatura"],
                "old_microcurriculo": {k: v for k, v in micro.items() if k != "clean_text"},
                "old_skills": old_skills_by_id.get(micro["id"], []),
            }
            for _, micro in matched
        ],
    }
    print(f"  Respaldo: {backup_path}")
    with open(backup_path, "w", encoding="utf-8") as f:
        json.dump(backup, f, ensure_ascii=False, indent=2, default=str)
    print(f"  Respaldo escrito.")

    n_updated = 0
    n_deleted = 0
    n_inserted = 0
    for new_rec, micro in matched:
        cur.execute(
            """
            UPDATE microcurriculos SET
                semestre          = COALESCE(%s, semestre),
                creditos          = COALESCE(%s, creditos),
                extraction_method = COALESCE(%s, extraction_method),
                clean_text        = CASE
                    WHEN (clean_text IS NULL OR clean_text = '') THEN %s
                    ELSE clean_text
                END
            WHERE id = %s
            """,
            (
                new_rec.get("semestre"),
                new_rec.get("creditos"),
                new_rec.get("extraction_method"),
                new_rec.get("clean_text", ""),
                micro["id"],
            ),
        )
        n_updated += 1
        cur.execute(
            "DELETE FROM microcurriculo_skills WHERE microcurriculo_id = %s",
            (micro["id"],),
        )
        n_deleted += cur.rowcount if hasattr(cur, "rowcount") and cur.rowcount >= 0 else len(
            old_skills_by_id.get(micro["id"], [])
        )
        n_inserted += _insert_skills(cur, micro["id"], new_rec)
    return n_updated, n_deleted, n_inserted


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    os.environ.setdefault("PYTHONUTF8", "1")
    parser = argparse.ArgumentParser(
        description="Ingesta de microcurrículos con IA. Dry-run por defecto."
    )
    parser.add_argument("--carpeta",  required=True,
                        help="Carpeta con archivos .docx / .pdf")
    parser.add_argument("--programa", required=True,
                        help="Nombre completo del programa académico")
    parser.add_argument("--nivel",    required=True,
                        choices=["pregrado", "especializacion", "maestria", "doctorado"])
    parser.add_argument("--apply",    action="store_true",
                        help="Insertar en BD (pide confirmación 'CARGAR')")
    parser.add_argument("--solo-dividir", dest="solo_dividir", action="store_true",
                        help="Solo mostrar cómo se dividen los archivos; sin OpenAI ni DB")
    parser.add_argument("--verificar-esquema", dest="verificar_esquema",
                        action="store_true",
                        help="Verificar columnas y restricciones UNIQUE en DB (solo lectura)")
    parser.add_argument("--model",    default="gpt-4o-mini")
    parser.add_argument("--muestra", type=int, default=0, metavar="N",
                        help="Usar N bloques equiespaciados en lugar de todos")
    parser.add_argument(
        "--excluir", default="",
        metavar="ARCHIVO1,ARCHIVO2",
        help="Nombres de archivo exactos (sin ruta) a omitir, separados por coma"
    )
    parser.add_argument(
        "--especializacion-id", dest="especializacion_id", type=int, default=None,
        metavar="ID",
        help="Usar este id de especializaciones sin búsqueda (para nombres ambiguos)",
    )
    parser.add_argument(
        "--esp-id", dest="esp_id", type=int, default=None,
        metavar="N",
        help=(
            "Usar exactamente id=N en especializaciones. "
            "Si la fila existe y el nombre normalizado coincide, se usa sin INSERT. "
            "Si existe con otro nombre, aborta. "
            "Si no existe, inserta con id=N explícito y actualiza la secuencia si N > last_value."
        ),
    )
    parser.add_argument(
        "--reemplazar-skills", dest="reemplazar_skills", action="store_true",
        help=(
            "Reemplazar skills de microcurriculos existentes en lugar de insertar nuevos. "
            "Requiere --especializacion-id. Dry-run por defecto; pasa --apply y escribe "
            "CARGAR para confirmar. Nunca borra filas de microcurriculos ni toca embeddings."
        ),
    )
    parser.add_argument("--comparar-modelos", dest="comparar_modelos", default="",
                        metavar="A,B",
                        help="Comparar dos modelos sobre la muestra (requiere --muestra)")
    parser.add_argument("--precio-input",  dest="precio_input",  type=float, default=None,
                        metavar="USD_PER_M",
                        help="Precio input $/1M tokens (requerido si --model no está en _MODEL_PRICES)")
    parser.add_argument("--precio-output", dest="precio_output", type=float, default=None,
                        metavar="USD_PER_M",
                        help="Precio output $/1M tokens (requerido si --model no está en _MODEL_PRICES)")
    args = parser.parse_args()

    carpeta = Path(args.carpeta)
    if not carpeta.exists() and not args.verificar_esquema:
        sys.exit(f"ERROR: carpeta no encontrada: {carpeta}")

    # ── --verificar-esquema (read-only) ───────────────────────────────────────
    if args.verificar_esquema:
        db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
            "  DATABASE_URL (postgres://user:pass@host/db): "
        )
        if not db_url:
            sys.exit("ERROR: DATABASE_URL vacío.")
        conn = _get_conn(db_url)
        try:
            with conn.cursor() as cur:
                missing_cols = verify_schema(cur)
                constr_items = verify_constraints(cur)

                # (a) Matching especializaciones for --programa
                prog_norm = _norm(args.programa)
                cur.execute("SELECT id, nombre FROM especializaciones ORDER BY id")
                prog_rows = cur.fetchall()
                exact_matches = [(r[0], r[1]) for r in prog_rows if r[1] == args.programa]
                norm_matches  = [(r[0], r[1]) for r in prog_rows
                                 if _norm(r[1]) == prog_norm and r[1] != args.programa]

                # similar names: keyword overlap (≥5-letter word) or token similarity ≥0.6
                prog_keywords = {t for t in prog_norm.split() if len(t) >= 5}
                _exact_norm_ids = {r[0] for r in exact_matches} | {r[0] for r in norm_matches}

                def _token_sim(a: str, b: str) -> float:
                    ta = set(a.split()); tb = set(b.split())
                    if not ta and not tb:
                        return 1.0
                    u = len(ta | tb)
                    return len(ta & tb) / u if u else 0.0

                similar_matches = [
                    (r[0], r[1]) for r in prog_rows
                    if r[0] not in _exact_norm_ids
                    and (
                        bool(prog_keywords & set(_norm(r[1]).split()))
                        or _token_sim(prog_norm, _norm(r[1])) >= 0.6
                    )
                ]

                # (b) Duplicate nombre pairs in especializaciones
                cur.execute("""
                    SELECT count(*) FROM (
                        SELECT nombre, count(*) FROM especializaciones
                        GROUP BY nombre HAVING count(*) > 1
                    ) sub
                """)
                dup_nombres = cur.fetchone()[0]

                # (c) Repeated document_hash in microcurriculos
                cur.execute("""
                    SELECT count(*) FROM (
                        SELECT document_hash, count(*) FROM microcurriculos
                        GROUP BY document_hash HAVING count(*) > 1
                    ) sub
                """)
                dup_hashes = cur.fetchone()[0]

                # (d) Repeated skill tuples
                cur.execute("""
                    SELECT count(*) FROM (
                        SELECT microcurriculo_id, skill_normalized, tipo_skill, count(*)
                        FROM microcurriculo_skills
                        GROUP BY microcurriculo_id, skill_normalized, tipo_skill
                        HAVING count(*) > 1
                    ) sub
                """)
                dup_skills = cur.fetchone()[0]
        finally:
            conn.close()

        if missing_cols:
            print(f"\nColumnas faltantes ({len(missing_cols)}):")
            for c in missing_cols:
                print(f"  ✗  {c}")
        else:
            print("\nColumnas: OK — todas presentes.")

        print(f"\nRestricciones UNIQUE ({len(constr_items)}):")
        for item in constr_items:
            if item["status"] == "constraint":
                print(f"  constraint    {item['msg']}")
            elif item["status"] == "índice único":
                print(f"  índice único  {item['msg']}")
            else:
                print(f"  ✗ faltante    {item['msg']}")
        faltantes = [c for c in constr_items if c["status"] == "faltante"]
        if faltantes:
            print("\nMigración sugerida (NO ejecutada):")
            for item in faltantes:
                cols = ", ".join(item["cols"])
                print(f"  ALTER TABLE {item['table']} ADD UNIQUE ({cols});")
        else:
            print("Restricciones UNIQUE: OK — todas presentes o cubiertas por índice.")

        print(f"\nEspecializaciones que coinciden con --programa={args.programa!r}:")
        if exact_matches:
            for rid, rname in exact_matches:
                print(f"  id={rid}  exacto: {rname!r}")
        if norm_matches:
            for rid, rname in norm_matches:
                print(f"  id={rid}  normalizado: {rname!r}")
        if similar_matches:
            print(f"  Similares (posible duplicado: revisa antes de crear):")
            for rid, rname in similar_matches:
                print(f"    id={rid}  similar: {rname!r}")
        if not exact_matches and not norm_matches and not similar_matches:
            print("  (ninguna — se crearía nueva)")

        print(f"\nPares de nombre duplicado en especializaciones: {dup_nombres}")
        print(f"document_hash repetidos en microcurriculos: {dup_hashes}")
        print(f"Tuplas (microcurriculo_id, skill_normalized, tipo_skill) repetidas: {dup_skills}")
        return

    # 1. Discover files
    print(f"\n[1/5] Buscando archivos en {carpeta} …")
    files = discover_files(carpeta)
    if not files:
        sys.exit("ERROR: No se encontraron archivos .docx/.pdf")
    print(f"  {len(files)} archivo(s): {[f.name for f in files]}")

    excluded_names: list[str] = []
    if args.excluir:
        excluded_names = [n.strip() for n in args.excluir.split(",") if n.strip()]
        discovered_names = {f.name for f in files}
        not_found = [n for n in excluded_names if n not in discovered_names]
        if not_found:
            sys.exit(
                f"ERROR --excluir: los siguientes archivos no existen en la carpeta:\n"
                + "\n".join(f"  ✗  {n}" for n in not_found)
            )
        before = len(files)
        files = [f for f in files if f.name not in set(excluded_names)]
        for name in excluded_names:
            print(f"  [excluido por --excluir]  {name}")
        print(f"  {before} → {len(files)} archivo(s) tras exclusión")

    # 2. Extract text and split into blocks
    print("\n[2/5] Extrayendo texto y dividiendo en bloques …")
    all_blocks: list[dict] = []
    file_hash_map: dict[str, str] = {}
    _file_report: list[dict] = []
    for f in files:
        raw, fallback_name, err_msg = _safe_extract(f, carpeta)
        if raw is None:
            print(f"  ✗ {f.name}  FALLIDO: {err_msg}")
            _file_report.append({"name": f.name, "status": "failed", "error": err_msg})
            continue
        if fallback_name:
            print(f"  ⚠ {f.name}  → PDF de respaldo: {fallback_name}  ({err_msg[:80]})")
            _file_report.append({
                "name": f.name, "status": "pdf_fallback",
                "fallback": fallback_name, "reason": err_msg,
            })
        else:
            _file_report.append({"name": f.name, "status": "ok"})
        fhash = hashlib.sha256(f.read_bytes()).hexdigest()
        file_hash_map[f.name] = fhash
        blocks = split_into_blocks(raw, args.programa)

        # AI fallback for long files without DENOMINACIÓN header
        if (
            not args.solo_dividir
            and len(blocks) == 1
            and blocks[0].get("split_method") == "needs_ai"
        ):
            print(f"  {f.name}  → sin encabezado DENOMINACIÓN ({len(raw):,} chars)"
                  f" — intentando separación por IA …")
            ai_blocks = _split_blocks_ai(raw, args.programa, model=args.model)
            if ai_blocks:
                blocks = ai_blocks
                print(f"       separación por IA: {len(blocks)} bloque(s)")
            else:
                print(f"       separación por IA no fue posible — 1 bloque")

        for b in blocks:
            b["source_file"] = f.name
            b["file_hash"] = fhash
        all_blocks.extend(blocks)

        # -- --solo-dividir output --
        if args.solo_dividir:
            needs_ai_flag = (len(blocks) == 1
                             and blocks[0].get("split_method") == "needs_ai")
            tag = ""
            if needs_ai_flag:
                tag = "  [⚠ AI requerida para dividir — texto largo sin DENOMINACIÓN]"
            print(f"\n  {f.name}  →  {len(blocks)} bloque(s){tag}")
            for b in blocks:
                snippet = b["block_text"][:80].replace("\n", " ").strip()
                print(f"    [{b['block_index']}] {snippet!r}")
        else:
            sm = blocks[0].get("split_method", "single")
            if sm == "ai":
                consolidado_flag = "ai-split"
            elif sm == "denominacion":
                consolidado_flag = "consolidado"
            else:
                consolidado_flag = "individual"
            print(f"  {f.name}  →  {len(blocks)} bloque(s)  [{consolidado_flag}]")

    # Print file processing summary
    ok_n = sum(1 for r in _file_report if r["status"] == "ok")
    fallback_n = sum(1 for r in _file_report if r["status"] == "pdf_fallback")
    failed_n = sum(1 for r in _file_report if r["status"] == "failed")
    if fallback_n or failed_n:
        print(f"\n── Resumen de extracción: {ok_n} OK  {fallback_n} PDF-respaldo  {failed_n} fallidos ─")
        for r in _file_report:
            if r["status"] == "pdf_fallback":
                print(f"  ⚠  {r['name']}  → {r['fallback']}  motivo: {r['reason'][:100]}")
            elif r["status"] == "failed":
                print(f"  ✗  {r['name']}  {r['error'][:120]}")

    if args.solo_dividir:
        print(f"\n  Total bloques: {len(all_blocks)}")
        print("  → Modo --solo-dividir. Sin llamadas a OpenAI ni DB.")
        return

    print(f"  Total bloques: {len(all_blocks)}")

    # Apply --muestra
    if args.muestra > 0:
        original_n = len(all_blocks)
        all_blocks = _select_sample(all_blocks, args.muestra)
        print(f"  --muestra {args.muestra}: usando {len(all_blocks)}/{original_n} bloques")

    # --comparar-modelos: short-circuit, compare and exit
    if args.comparar_modelos:
        compare_models = [m.strip() for m in args.comparar_modelos.split(",") if m.strip()]
        if len(compare_models) < 2:
            sys.exit("ERROR: --comparar-modelos requiere al menos dos modelos, ej: gpt-4o-mini,gpt-4o")
        custom_prices: dict[str, tuple[float, float]] = {}
        if args.precio_input is not None and args.precio_output is not None:
            for m in compare_models:
                custom_prices[m] = (args.precio_input, args.precio_output)
        for m in compare_models:
            if m not in _MODEL_PRICES and m not in custom_prices:
                sys.exit(
                    f"ERROR: modelo {m!r} no está en _MODEL_PRICES. "
                    f"Pasa --precio-input y --precio-output."
                )
        print(f"\n[comparar-modelos] {compare_models}  sobre {len(all_blocks)} bloques …")
        _compare_models_on_sample(all_blocks, args.programa, compare_models,
                                  _MODEL_PRICES, custom_prices or None)
        return

    # 3. Confirm OpenAI cost
    total_input_tokens, est_usd = estimate_cost(
        all_blocks, model=args.model,
        precio_input=args.precio_input,
        precio_output=args.precio_output,
    )
    uncached = [b for b in all_blocks
                if _load_cache().get(_extraction_cache_key(b["block_text"], args.model)) is None]
    cached_n = len(all_blocks) - len(uncached)
    print(f"\n[3/5] Estimación de costo OpenAI:")
    print(f"  Bloques totales:    {len(all_blocks)}")
    print(f"  En caché (gratis):  {cached_n}")
    print(f"  A llamar:           {len(uncached)}")
    print(f"  Input tokens est.:  {total_input_tokens:,}")
    print(f"  Costo estimado:     ${est_usd:.4f} USD ({args.model})")
    if uncached:
        resp = input("  ¿Continuar? [s/N]: ").strip().lower()
        if resp not in {"s", "si", "sí", "y", "yes"}:
            print("Cancelado.")
            sys.exit(0)

    # 4. Call OpenAI per block
    print(f"\n[4/5] Llamando a {args.model} …")
    records: list[dict] = []
    file_origins: dict[str, list[str]] = {}
    n_from_cache = 0
    for b in all_blocks:
        bh = _extraction_cache_key(b["block_text"], args.model)
        from_cache = _load_cache().get(bh) is not None
        ai = call_openai(b["block_text"], args.programa, model=args.model)
        if from_cache:
            n_from_cache += 1
        rec = build_record(b, ai, args.programa, b["source_file"], b["file_hash"])
        if not rec["asignatura"]:
            print(f"  [skip] bloque {b['block_index']} de {b['source_file']}: sin asignatura")
            continue
        records.append(rec)
        file_origins.setdefault(b["source_file"], []).append(rec["asignatura"])
        sub_msg = (f"  [sub-bloques:{rec['n_sub_blocks']}]"
                   if rec["n_sub_blocks"] > 1 else "")
        disc_msg = (f"  ({rec['n_discarded_skills']} descartadas por evidencia)"
                    if rec["n_discarded_skills"] else "")
        print(f"  ✓ {rec['asignatura']}"
              f"  skills={len(rec['skills'])}{sub_msg}{disc_msg}")
    print(f"  {len(records)} asignatura(s) extraídas  ({n_from_cache} desde caché)")

    # Resolve canonical spellings across all records before preview
    _resolve_canonical_spellings(records)

    # ── --reemplazar-skills branch ────────────────────────────────────────────
    if args.reemplazar_skills:
        if not args.especializacion_id:
            sys.exit("ERROR: --reemplazar-skills requiere --especializacion-id")
        db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
            "  DATABASE_URL (postgres://user:pass@host/db): "
        )
        if not db_url:
            sys.exit("ERROR: DATABASE_URL vacío.")
        conn = _get_conn(db_url)
        try:
            with conn.cursor() as cur:
                existing = _fetch_micros_for_esp(cur, args.especializacion_id)
                matched, unmatched, conserved = _match_records(records, existing)
                old_skills_by_id = {
                    m["id"]: _fetch_skills_for_micro(cur, m["id"])
                    for _, m in matched
                }
                _print_replace_preview(matched, unmatched, old_skills_by_id, conserved)
                if args.apply:
                    confirm = input("\nEscribe CARGAR para confirmar: ").strip()
                    if confirm != "CARGAR":
                        sys.exit("Abortado (no se escribió CARGAR).")
                    import pathlib as _pathlib
                    backup_path = str(
                        _pathlib.Path("outputs")
                        / f"replace_backup_{args.especializacion_id}_{datetime.date.today()}.json"
                    )
                    _pathlib.Path("outputs").mkdir(exist_ok=True)
                    n_u, n_d, n_i = _apply_replace(cur, matched, old_skills_by_id, backup_path)
                    conn.commit()
                    print(
                        f"\n  ✓ {n_u} microcurriculos actualizados, "
                        f"{n_d} skills eliminadas, {n_i} skills insertadas"
                    )
                else:
                    print("\n(dry-run — pasa --apply y escribe CARGAR para aplicar)")
        except Exception as exc:
            conn.rollback()
            conn.close()
            sys.exit(f"\n  ERROR — rolled back: {exc}")
        finally:
            conn.close()
        return

    # 5. Dry-run preview
    print("\n[5/5] Generando vista previa …")
    if records:
        print_preview(records, file_origins, excluded_files=excluded_names)
    else:
        print("  No hay asignaturas para mostrar.")
        return

    if not args.apply:
        print("  → Modo dry-run. Pasa --apply para insertar en BD.")
        return

    # ── APPLY ─────────────────────────────────────────────────────────────────
    print()
    print("┌" + "─" * 68 + "┐")
    print("│  MODO APPLY — insertará datos en la base de datos" + " " * 18 + "│")
    print("└" + "─" * 68 + "┘")

    confirm = input("  Escribe CARGAR para confirmar: ").strip()
    if confirm != "CARGAR":
        sys.exit("Cancelado (no se escribió CARGAR).")

    failed_files = [r for r in _file_report if r["status"] == "failed"]
    if failed_files:
        print(f"\n  ⚠  {len(failed_files)} archivo(s) fallaron durante la extracción y se omitirán:")
        for r in failed_files:
            print(f"    ✗  {r['name']}: {r['error'][:100]}")
        resp_failed = input("  ¿Continuar apply omitiendo estos archivos? [s/N]: ").strip().lower()
        if resp_failed not in {"s", "si", "sí", "y", "yes"}:
            sys.exit("Cancelado.")

    db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
        "  DATABASE_URL (postgres://user:pass@host/db): "
    )
    if not db_url:
        sys.exit("ERROR: DATABASE_URL vacío.")

    conn = _get_conn(db_url)
    try:
        # Verify schema (informational, not aborting on constraints)
        with conn.cursor() as cur:
            missing_cols = verify_schema(cur)
            constr_items = verify_constraints(cur)

        if missing_cols:
            print(f"  ATENCIÓN: columnas faltantes: {missing_cols}")
            resp = input("  ¿Continuar de todas formas? [s/N]: ").strip().lower()
            if resp not in {"s", "si", "sí", "y", "yes"}:
                conn.close()
                sys.exit("Cancelado.")

        faltantes = [c for c in constr_items if c["status"] == "faltante"]
        if faltantes:
            print("  AVISO: las siguientes restricciones no existen como constraint ni índice único:")
            for c in faltantes:
                print(f"    ⚠  {c['msg']}")
            print("  (El script usa SELECT-before-INSERT — no depende de ON CONFLICT.)")

        # Resolve especializacion
        _esp_id_create_in_txn = False  # True when --esp-id needs INSERT inside the main txn
        if args.esp_id is not None:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, nombre FROM especializaciones WHERE id = %s",
                    (args.esp_id,),
                )
                _pre_row = cur.fetchone()
            if _pre_row:
                if _norm(_pre_row[1]) != _norm(args.programa):
                    conn.close()
                    sys.exit(
                        f"ERROR --esp-id: id={args.esp_id} existe con nombre={_pre_row[1]!r}, "
                        f"no coincide con --programa={args.programa!r}. Abortado."
                    )
                esp_id = _pre_row[0]
                print(f"  Programa (--esp-id, existente): id={esp_id}  {_pre_row[1]!r}")
            else:
                nivel_display = _NIVEL_MAP.get(args.nivel.lower(), "Especialización")
                print(f"\n  INSERT propuesto (con id explícito):")
                print(f"    INSERT INTO especializaciones (id, nombre, nivel, estado, modalidad)")
                print(f"    VALUES ({args.esp_id}, {args.programa!r}, {nivel_display!r}, 'Activo', 'Virtual')")
                resp = input(f"  ¿Crear nuevo programa id={args.esp_id}? [s/N]: ").strip().lower()
                if resp not in {"s", "si", "sí", "y", "yes"}:
                    conn.close()
                    sys.exit("Cancelado.")
                esp_id = args.esp_id
                _esp_id_create_in_txn = True
        elif args.especializacion_id is not None:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, nombre FROM especializaciones WHERE id = %s",
                    (args.especializacion_id,),
                )
                row = cur.fetchone()
            if not row:
                conn.close()
                sys.exit(f"ERROR: no existe especializacion con id={args.especializacion_id}")
            esp_id = row[0]
            print(f"  Programa (--especializacion-id): id={esp_id}  {row[1]!r}")
        else:
            with conn.cursor() as cur:
                matches = _lookup_especializacion(cur, args.programa)

            if len(matches) == 0:
                nivel_display = _NIVEL_MAP.get(args.nivel.lower(), "Especialización")
                print(f"\n  INSERT propuesto:")
                print(f"    INSERT INTO especializaciones (nombre, nivel, estado, modalidad)")
                print(f"    VALUES ({args.programa!r}, {nivel_display!r}, 'Activo', 'Virtual')")
                resp = input("  ¿Crear nuevo programa? [s/N]: ").strip().lower()
                if resp not in {"s", "si", "sí", "y", "yes"}:
                    conn.close()
                    sys.exit("Cancelado.")
                with conn.cursor() as cur:
                    esp_id = _insert_especializacion(cur, args.programa, args.nivel)
                conn.commit()
                print(f"  Programa creado: id={esp_id}")

            elif len(matches) == 1:
                esp_id = matches[0]["id"]
                print(f"  Programa existente: id={esp_id}  {matches[0]['nombre']!r}")

            else:
                # ≥ 2 matches — ambiguous, require --especializacion-id
                print(f"\n  ERROR: {len(matches)} filas en especializaciones coinciden con {args.programa!r}:")
                for m in matches:
                    print(f"    id={m['id']}  {m['nombre']!r}")
                conn.close()
                sys.exit(
                    "Abortado: nombre ambiguo. Pasa --especializacion-id <ID> para elegir explícitamente."
                )

        # Single transaction: all microcurriculos + skills
        # (when --esp-id creates a new row, that INSERT is also inside this transaction)
        from api.microcurriculo_filters import es_fila_de_prueba
        inserted: list[dict] = []
        skipped_idempotent = 0
        skipped_prueba = 0
        try:
            with conn.cursor() as cur:
                if _esp_id_create_in_txn:
                    _resolve_esp_id(cur, esp_id, args.programa, args.nivel)
                    print(f"  Programa creado en transacción: id={esp_id}")
                for rec in records:
                    if es_fila_de_prueba(rec["source_document"], rec["asignatura"]):
                        print(f"  [es_fila_de_prueba] SKIP  {rec['asignatura']!r}")
                        skipped_prueba += 1
                        continue
                    mid = _insert_microcurriculo(cur, rec, esp_id)
                    if mid is None:
                        skipped_idempotent += 1
                        continue
                    n_sk = _insert_skills(cur, mid, rec)
                    inserted.append({
                        "id": mid,
                        "asignatura": rec["asignatura"],
                        "n_skills": n_sk,
                        "source_document": rec["source_document"],
                    })
            conn.commit()
        except Exception as exc:
            conn.rollback()
            conn.close()
            sys.exit(f"\n  ERROR — rolled back: {exc}")

        # JSON backup (never committed)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
        safe = re.sub(r"[^a-z0-9]+", "_", args.programa.lower()).strip("_")
        backup_path = OUTPUTS_DIR / f"backup_ingesta_{safe}_{ts}.json"
        OUTPUTS_DIR.mkdir(exist_ok=True)
        backup_path.write_text(
            json.dumps(
                {"esp_id": esp_id, "programa": args.programa, "records": inserted},
                ensure_ascii=False, indent=2,
            ),
            encoding="utf-8",
        )

        print(f"\n  Insertadas: {len(inserted)} asignaturas")
        print(f"  Ya existían (idempotente): {skipped_idempotent}")
        if skipped_prueba:
            print(f"  Saltadas por es_fila_de_prueba: {skipped_prueba}")
        for r in inserted:
            print(f"    id={r['id']}  skills={r['n_skills']}  {r['asignatura']!r}")

        # Post-insert verification
        print("\n  Verificando es_fila_de_prueba para las asignaturas insertadas …")
        ocultas = [
            r for r in inserted
            if es_fila_de_prueba(r["source_document"], r["asignatura"])
        ]
        if ocultas:
            print(f"  ⚠  {len(ocultas)} asignaturas quedarían ocultas por el filtro!")
            for o in ocultas:
                print(f"     {o['asignatura']!r}  source={o['source_document']!r}")
        else:
            print("  OK — ninguna asignatura insertada será ocultada por el filtro.")

        print(f"\n  Respaldo JSON: {backup_path.relative_to(PROJECT_ROOT)}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
