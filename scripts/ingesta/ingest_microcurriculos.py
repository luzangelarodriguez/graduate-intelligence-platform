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

# (table, [columns]) UNIQUE constraints required by ON CONFLICT clauses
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


def verify_constraints(cur) -> list[str]:
    """
    Check that the UNIQUE constraints required by ON CONFLICT clauses exist.
    Returns list of human-readable strings describing missing constraints.
    """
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
    found: dict[str, list[list[str]]] = {}
    for table, cols in cur.fetchall():
        found.setdefault(table, []).append(list(cols))

    missing = []
    for table, required_cols in _REQUIRED_UNIQUE:
        required_sorted = sorted(required_cols)
        existing = [sorted(c) for c in found.get(table, [])]
        if required_sorted not in existing:
            missing.append(
                f"UNIQUE({', '.join(required_cols)}) en tabla {table!r}"
            )
    return missing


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
      "texto": "nombre canónico de la skill (mayúsculas correctas: Python, SEO, Power BI)",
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
  dominio    — área de conocimiento, no-técnica (Marketing Digital, Comercio Exterior…)

Reglas estrictas:
- NUNCA inventes información que no esté en el texto.
- La "evidencia" DEBE ser una cita literal (≤200 chars) copiada del bloque.
- Extrae skills de CUALQUIER dominio (pedagogía, comercio, marketing, tecnología…).
- NO dupliques skills (deduplica por nombre normalizado).
- Si una sección dice "No aplica" o está vacía, devuelve lista [].
- El nombre de la asignatura viene del contenido, NUNCA del nombre del archivo.
- Devuelve SOLO el JSON, sin prosa adicional.\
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

# ── Token/cost estimation ─────────────────────────────────────────────────────

_SYSTEM_TOKENS: int = 350
_AVG_OUTPUT_TOKENS: int = 500
_INPUT_PRICE_PER_M: float = 0.15   # gpt-4o-mini $/1M input tokens
_OUTPUT_PRICE_PER_M: float = 0.60  # gpt-4o-mini $/1M output tokens
_MAX_BLOCK_CHARS: int = 20_000     # ~5000 input tokens — above this, sub-chunk
_OVERLAP_CHARS: int = 500
_AI_SPLIT_MIN_CHARS: int = 6_000   # files shorter than this are single-subject


def estimate_cost(blocks: list[dict]) -> tuple[int, float]:
    """Return (total_input_tokens, estimated_usd)."""
    total_input = 0
    for b in blocks:
        text_tokens = len(b["block_text"]) // 4
        n_sub = max(1, (len(b["block_text"]) + _MAX_BLOCK_CHARS - 1) // _MAX_BLOCK_CHARS)
        total_input += (_SYSTEM_TOKENS + text_tokens) * n_sub
    total_output = sum(
        max(1, (len(b["block_text"]) + _MAX_BLOCK_CHARS - 1) // _MAX_BLOCK_CHARS)
        for b in blocks
    ) * _AVG_OUTPUT_TOKENS
    usd = (total_input / 1_000_000 * _INPUT_PRICE_PER_M
           + total_output / 1_000_000 * _OUTPUT_PRICE_PER_M)
    return total_input, usd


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
    except Exception:
        pass
    try:
        import subprocess
        result = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True, text=True, timeout=60,
        )
        return result.stdout
    except Exception:
        return ""


# ── File discovery (docx preferred over same-stem PDF) ───────────────────────

def discover_files(carpeta: Path) -> list[Path]:
    """
    Return list of files to process.
    For every stem that has BOTH a .docx and .pdf, skip the PDF.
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
    cache_key = "SPLIT:" + hashlib.sha256(sample.encode()).hexdigest()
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


def _block_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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
    merged = dict(_EMPTY)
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
        return dict(_EMPTY)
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
        return dict(_EMPTY)


def call_openai(block_text: str, programa: str, model: str = "gpt-4o-mini") -> dict:
    """
    Extract structured data from one subject block.
    Automatically sub-chunks blocks longer than _MAX_BLOCK_CHARS and merges results.
    Results are cached by SHA-256 of the full block text.
    """
    bh = _block_hash(block_text)
    cached = _load_cache().get(bh)
    if cached is not None:
        return cached

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        print("  WARN: OPENAI_API_KEY no configurada — devolviendo registro vacío")
        return dict(_EMPTY)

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
    Return True if the evidence string (normalized) is a substring of
    the block text (normalized). Tolerates accent and whitespace variation.
    """
    if not evidencia or not evidencia.strip():
        return False
    ev = _norm_evidence(evidencia.strip())
    tx = _norm_evidence(block_text)
    if not ev:
        return False
    return ev in tx


def validate_skills(
    skills_raw: list[dict],
    block_text: str,
) -> tuple[list[dict], int]:
    """
    Filter skills whose 'evidencia' cannot be found in block_text.
    Returns (valid_skills, n_discarded).
    """
    valid: list[dict] = []
    discarded = 0
    for s in skills_raw:
        ev = s.get("evidencia", "")
        if evidence_in_text(ev, block_text):
            valid.append(s)
        else:
            discarded += 1
    return valid, discarded


# ── Record builder ────────────────────────────────────────────────────────────

_TIPO_VALID = {"tecnica", "herramienta", "metodologia", "transversal", "dominio"}


def build_record(
    block: dict,
    ai: dict,
    programa: str,
    source_doc_name: str,
    file_hash: str,
) -> dict:
    block_text = block["block_text"]
    asignatura = (ai.get("asignatura") or "").strip()
    if not asignatura:
        for line in block_text.splitlines():
            line = line.strip()
            if line and not re.match(r"DENOMINACI[OÓ]N", line, re.IGNORECASE):
                asignatura = line
                break

    skills_raw = ai.get("skills") or []
    skills_valid, n_discarded = validate_skills(skills_raw, block_text)

    skills_normalized: list[dict] = []
    seen_norm: set[str] = set()
    for s in skills_valid:
        texto = str(s.get("texto") or "").strip()
        tipo = str(s.get("tipo") or "dominio").lower().strip()
        evidencia = str(s.get("evidencia") or "").strip()
        if not texto:
            continue
        tipo = tipo if tipo in _TIPO_VALID else "dominio"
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
        "semestre": str(ai.get("semestre") or "").strip() or None,
        "creditos": str(ai.get("creditos") or "").strip() or None,
        "descripcion": str(ai.get("descripcion") or "").strip(),
        "resultados_aprendizaje": (ai.get("resultados_aprendizaje") or [])[:15],
        "contenidos": (ai.get("contenidos") or [])[:25],
        "competencias": (ai.get("competencias") or [])[:15],
        "skills": skills_normalized,
        "n_discarded_skills": n_discarded,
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

def print_preview(records: list[dict], file_origins: dict[str, list[str]]) -> None:
    n = len(records)
    all_skills = [s["texto"] for r in records for s in r["skills"]]
    total_discarded = sum(r["n_discarded_skills"] for r in records)
    per_asig = [len(r["skills"]) for r in records]
    min_sk = min(per_asig) if per_asig else 0
    max_sk = max(per_asig) if per_asig else 0
    avg_sk = round(sum(per_asig) / n, 1) if n else 0
    zero_skills = [r["asignatura"] for r in records if not r["skills"]]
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
    print(f"  Asignaturas   : {n}")
    print(f"  Skills totales: {len(all_skills)}")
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

    if zero_skills:
        print()
        print("── Asignaturas con 0 skills ─────────────────────────────────────")
        for a in zero_skills:
            print(f"  ⚠  {a}")

    prog_acad = [r["asignatura"] for r in records
                 if re.match(r"PROGRAMA\s+ACAD", r["asignatura"], re.IGNORECASE)]
    if prog_acad:
        print()
        print("── ATENCIÓN: asignaturas que empiezan por 'PROGRAMA ACAD' ───────")
        print("   Estas quedarán OCULTAS por es_fila_de_prueba si se insertan así:")
        for a in prog_acad:
            print(f"  ✗  {a!r}")

    norm_names: dict[str, list[str]] = {}
    for r in records:
        k = _norm(r["asignatura"])
        norm_names.setdefault(k, []).append(r["asignatura"])
    dups = {k: v for k, v in norm_names.items() if len(v) > 1}
    if dups:
        print()
        print("── Posibles duplicados de asignatura ────────────────────────────")
        for k, names in list(dups.items())[:10]:
            print(f"  canonical={k!r}: {names}")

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
        "stats": {
            "n_asignaturas": n,
            "n_skills_total": len(all_skills),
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


def _find_especializacion(cur, programa: str) -> dict | None:
    cur.execute("SELECT id, nombre FROM especializaciones ORDER BY id")
    rows = cur.fetchall()
    prog_n = _norm(programa)
    for row in rows:
        if _norm(row[1]) == prog_n:
            return {"id": row[0], "nombre": row[1]}
    for row in rows:
        rn = _norm(row[1])
        if prog_n in rn or rn in prog_n:
            return {"id": row[0], "nombre": row[1], "_fuzzy": True}
    return None


_NIVEL_MAP = {
    "pregrado":       "Pregrado",
    "especializacion":"Especialización",
    "maestria":       "Maestría",
    "doctorado":      "Doctorado",
}


def _upsert_especializacion(cur, programa: str, nivel: str) -> int:
    nivel_display = _NIVEL_MAP.get(nivel.lower(), "Especialización")
    cur.execute(
        """
        INSERT INTO especializaciones (nombre, nivel, estado, modalidad)
        VALUES (%s, %s, 'Activo', 'Virtual')
        ON CONFLICT (nombre) DO UPDATE SET nombre = EXCLUDED.nombre
        RETURNING id
        """,
        (programa, nivel_display),
    )
    row = cur.fetchone()
    return row[0]


def _insert_microcurriculo(cur, record: dict, esp_id: int) -> int | None:
    """Idempotent via ON CONFLICT (document_hash) DO NOTHING."""
    cur.execute(
        """
        INSERT INTO microcurriculos
            (specialization_id, programa, asignatura, semestre, creditos,
             source_document, document_hash, extraction_method, clean_text,
             metadata)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (document_hash) DO NOTHING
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
    """Insert skills for one microcurriculo. Returns count inserted."""
    n = 0
    for s in record["skills"]:
        cur.execute(
            """
            INSERT INTO microcurriculo_skills
                (microcurriculo_id, skill_original, skill_normalized,
                 skill_domain, tipo_skill, confidence_score,
                 source_document, lineage)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (microcurriculo_id, skill_normalized, tipo_skill)
            DO NOTHING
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
        if cur.rowcount:
            n += 1
    return n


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
                missing_constr = verify_constraints(cur)
        finally:
            conn.close()

        if missing_cols:
            print(f"\nColumnas faltantes ({len(missing_cols)}):")
            for c in missing_cols:
                print(f"  ✗  {c}")
        else:
            print("\nColumnas: OK — todas presentes.")
        if missing_constr:
            print(f"\nRestricciones UNIQUE faltantes ({len(missing_constr)}):")
            for c in missing_constr:
                print(f"  ✗  {c}")
            print("\nMigración sugerida (NO ejecutada):")
            for item in missing_constr:
                # Extract table and cols from the string we built
                m = re.match(
                    r"UNIQUE\((.+?)\) en tabla '(.+?)'", item
                )
                if m:
                    cols = m.group(1)
                    tbl  = m.group(2)
                    print(f"  ALTER TABLE {tbl} ADD UNIQUE ({cols});")
        else:
            print("Restricciones UNIQUE: OK — todas presentes.")
        return

    # 1. Discover files
    print(f"\n[1/5] Buscando archivos en {carpeta} …")
    files = discover_files(carpeta)
    if not files:
        sys.exit("ERROR: No se encontraron archivos .docx/.pdf")
    print(f"  {len(files)} archivo(s): {[f.name for f in files]}")

    # 2. Extract text and split into blocks
    print("\n[2/5] Extrayendo texto y dividiendo en bloques …")
    all_blocks: list[dict] = []
    file_hash_map: dict[str, str] = {}
    for f in files:
        raw = extract_text_from_file(f)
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
            consolidado_flag = (
                "ai-split" if blocks[0].get("split_method") == "ai"
                else ("consolidado" if len(blocks) > 1 else "individual")
            )
            print(f"  {f.name}  →  {len(blocks)} bloque(s)  [{consolidado_flag}]")

    if args.solo_dividir:
        print(f"\n  Total bloques: {len(all_blocks)}")
        print("  → Modo --solo-dividir. Sin llamadas a OpenAI ni DB.")
        return

    print(f"  Total bloques: {len(all_blocks)}")

    # 3. Confirm OpenAI cost
    total_input_tokens, est_usd = estimate_cost(all_blocks)
    uncached = [b for b in all_blocks
                if _load_cache().get(_block_hash(b["block_text"])) is None]
    cached_n = len(all_blocks) - len(uncached)
    print(f"\n[3/5] Estimación de costo OpenAI:")
    print(f"  Bloques totales:    {len(all_blocks)}")
    print(f"  En caché (gratis):  {cached_n}")
    print(f"  A llamar:           {len(uncached)}")
    print(f"  Input tokens est.:  {total_input_tokens:,}")
    print(f"  Costo estimado:     ${est_usd:.4f} USD (gpt-4o-mini)")
    if uncached:
        resp = input("  ¿Continuar? [s/N]: ").strip().lower()
        if resp not in {"s", "si", "sí", "y", "yes"}:
            print("Cancelado.")
            sys.exit(0)

    # 4. Call OpenAI per block
    print(f"\n[4/5] Llamando a {args.model} …")
    records: list[dict] = []
    file_origins: dict[str, list[str]] = {}
    for b in all_blocks:
        ai = call_openai(b["block_text"], args.programa, model=args.model)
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
    print(f"  {len(records)} asignatura(s) extraídas")

    # 5. Dry-run preview
    print("\n[5/5] Generando vista previa …")
    if records:
        print_preview(records, file_origins)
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

    db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
        "  DATABASE_URL (postgres://user:pass@host/db): "
    )
    if not db_url:
        sys.exit("ERROR: DATABASE_URL vacío.")

    conn = _get_conn(db_url)
    try:
        # Verify schema + UNIQUE constraints before writing anything
        with conn.cursor() as cur:
            missing_cols = verify_schema(cur)
            missing_constr = verify_constraints(cur)

        if missing_cols:
            print(f"  ATENCIÓN: columnas faltantes: {missing_cols}")
            resp = input("  ¿Continuar de todas formas? [s/N]: ").strip().lower()
            if resp not in {"s", "si", "sí", "y", "yes"}:
                conn.close()
                sys.exit("Cancelado.")

        if missing_constr:
            print("\n  ERROR: Restricciones UNIQUE faltantes — los ON CONFLICT fallarán:")
            for c in missing_constr:
                print(f"    ✗  {c}")
            print("\n  Migración necesaria (NO ejecutada — aplica tú primero):")
            for item in missing_constr:
                m = re.match(r"UNIQUE\((.+?)\) en tabla '(.+?)'", item)
                if m:
                    cols, tbl = m.group(1), m.group(2)
                    print(f"    ALTER TABLE {tbl} ADD UNIQUE ({cols});")
            conn.close()
            sys.exit("Abortado: restricciones UNIQUE faltantes.")

        # Find or create especializacion
        with conn.cursor() as cur:
            existing = _find_especializacion(cur, args.programa)

        if existing:
            if existing.get("_fuzzy"):
                print(f"\n  ⚠  Programa similar ya existe:")
                print(f"     id={existing['id']}  nombre={existing['nombre']!r}")
                resp = input("  ¿Usar este programa? [s/N]: ").strip().lower()
                if resp not in {"s", "si", "sí", "y", "yes"}:
                    conn.close()
                    sys.exit("Cancelado.")
            esp_id = existing["id"]
            print(f"  Programa existente: id={esp_id}  {existing['nombre']!r}")
        else:
            nivel_display = _NIVEL_MAP.get(args.nivel.lower(), "Especialización")
            print(f"\n  INSERT propuesto:")
            print(f"    INSERT INTO especializaciones (nombre, nivel, estado, modalidad)")
            print(f"    VALUES ({args.programa!r}, {nivel_display!r}, 'Activo', 'Virtual')")
            resp = input("  ¿Crear nuevo programa? [s/N]: ").strip().lower()
            if resp not in {"s", "si", "sí", "y", "yes"}:
                conn.close()
                sys.exit("Cancelado.")
            with conn.cursor() as cur:
                esp_id = _upsert_especializacion(cur, args.programa, args.nivel)
            conn.commit()
            print(f"  Programa creado: id={esp_id}")

        # Single transaction: all microcurriculos + skills
        from api.microcurriculo_filters import es_fila_de_prueba
        inserted: list[dict] = []
        skipped_idempotent = 0
        skipped_prueba = 0
        try:
            with conn.cursor() as cur:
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
