#!/usr/bin/env python3
"""
scripts/ingesta/ingest_microcurriculos.py

AI-powered microcurriculum ingestion (GPT-4o-mini). Handles:
  a) Individual docx/PDF per subject (e.g. Negocios Internacionales: ~52 docx).
  b) Consolidated multi-subject files (e.g. Marketing: 1 PDF with ~52 subjects;
     Educación Infantil: 8 docx one per semester — skips duplicate PDF).

Usage (dry-run, default):
    python scripts/ingesta/ingest_microcurriculos.py \\
        --carpeta <path> \\
        --programa "Nombre del Programa" \\
        --nivel pregrado|especializacion|maestria

Apply (prompts for CARGAR):
    python scripts/ingesta/ingest_microcurriculos.py \\
        --carpeta <path> --programa "..." --nivel ... --apply

Requirements: openai>=1.0, pdfplumber, python-docx, psycopg2
OPENAI_API_KEY must be set in environment.
DATABASE_URL read from environment or via getpass (never printed).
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
# (checked at runtime against information_schema when DB is available)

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


def verify_schema(cur) -> list[str]:
    """Return list of 'table.column' strings that are missing from the DB."""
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


# ── OpenAI system prompt ──────────────────────────────────────────────────────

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

# ── Token/cost estimation ─────────────────────────────────────────────────────

_SYSTEM_TOKENS: int = 350   # approximate system prompt token count
_AVG_OUTPUT_TOKENS: int = 400
_INPUT_PRICE_PER_M: float = 0.15   # gpt-4o-mini $/1M input tokens
_OUTPUT_PRICE_PER_M: float = 0.60  # gpt-4o-mini $/1M output tokens


def estimate_cost(blocks: list[dict]) -> tuple[int, float]:
    """Return (total_input_tokens, estimated_usd)."""
    total_input = 0
    for b in blocks:
        text_tokens = len(b["block_text"]) // 4   # ~4 chars per token
        total_input += _SYSTEM_TOKENS + text_tokens
    total_output = len(blocks) * _AVG_OUTPUT_TOKENS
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


# ── Block splitting (consolidado detection) ───────────────────────────────────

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
    Split document text into one block per subject.
    Returns list of {block_text, block_index, is_consolidado}.
    """
    clean = _PAGE_HEADER_RE.sub("", text)
    prog_norm = _norm(programa)
    filtered = [
        line for line in clean.splitlines()
        if _norm(line) != prog_norm
    ]
    clean = "\n".join(filtered)

    parts = _DENOM_RE.split(clean)
    parts = [p.strip() for p in parts if p.strip()]

    if not parts:
        return [{"block_text": clean.strip(), "block_index": 0, "is_consolidado": False}]

    result: list[dict] = []
    start_idx = 0
    is_consolidado = len(parts) > 1  # >1 non-empty part means >1 DENOMINACIÓN found

    if parts and not re.match(r"DENOMINACI[OÓ]N", parts[0], re.IGNORECASE):
        start_idx = 0 if len(parts[0]) >= 200 else 1
        if start_idx == 0:
            result.append({"block_text": parts[0], "block_index": 0,
                           "is_consolidado": is_consolidado})
            start_idx = 1

    for i, part in enumerate(parts[start_idx:], len(result) + 1):
        result.append({"block_text": part, "block_index": i,
                       "is_consolidado": is_consolidado})

    return result or [{"block_text": clean.strip(), "block_index": 0,
                       "is_consolidado": False}]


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


# ── OpenAI call ───────────────────────────────────────────────────────────────

_EMPTY: dict = {
    "asignatura": "", "semestre": None, "creditos": None,
    "descripcion": "", "resultados_aprendizaje": [],
    "contenidos": [], "competencias": [], "skills": [],
}


def call_openai(block_text: str, programa: str, model: str = "gpt-4o-mini") -> dict:
    bh = _block_hash(block_text)
    cached = _load_cache().get(bh)
    if cached is not None:
        return cached

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        print("  WARN: OPENAI_API_KEY not set — returning empty record")
        return dict(_EMPTY)

    try:
        import openai  # type: ignore
        client = openai.OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user",
                 "content": f"Programa: {programa}\n\nBloque:\n{block_text[:5000]}"},
            ],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=900,
        )
        result = json.loads(resp.choices[0].message.content or "{}")
        _save_cache(bh, result)
        return result
    except Exception as exc:
        print(f"  WARN: OpenAI error — {exc}")
        return dict(_EMPTY)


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
        # Fallback: first non-blank line after DENOMINACIÓN
        for line in block_text.splitlines():
            line = line.strip()
            if line and not re.match(r"DENOMINACI[OÓ]N", line, re.IGNORECASE):
                asignatura = line
                break

    skills_raw = ai.get("skills") or []
    skills_valid, n_discarded = validate_skills(skills_raw, block_text)

    # Normalize tipo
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
        "clean_text": block_text,
        "source_document": source_doc_name,
        "document_hash": document_hash,
        "extraction_method": "ai_gpt4o_mini",
        "is_consolidado": block.get("is_consolidado", False),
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
        prefix = "  [consolidado]" if src in consolidados else "  [individual] "
        print(f"{prefix}  {src}  →  {len(asigs)} asignatura(s)")
        for a in asigs[:5]:
            print(f"             • {a}")
        if len(asigs) > 5:
            print(f"             … ({len(asigs) - 5} más)")

    if zero_skills:
        print()
        print("── Asignaturas con 0 skills ─────────────────────────────────────")
        for a in zero_skills:
            print(f"  ⚠  {a}")

    # Subjects starting with "PROGRAMA ACAD" (would be hidden by es_fila_de_prueba)
    prog_acad = [r["asignatura"] for r in records
                 if re.match(r"PROGRAMA\s+ACAD", r["asignatura"], re.IGNORECASE)]
    if prog_acad:
        print()
        print("── ATENCIÓN: asignaturas que empiezan por 'PROGRAMA ACAD' ───────")
        print("   Estas quedarán OCULTAS por es_fila_de_prueba si se insertan así:")
        for a in prog_acad:
            print(f"  ✗  {a!r}")

    # Possible duplicate subjects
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

    # Write JSON preview file
    safe = re.sub(r"[^a-z0-9]+", "_", (records[0]["programa"] if records else "sin_programa").lower()).strip("_")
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
            }
            for r in records
        ],
    }
    out_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  → Preview JSON: {out_path.relative_to(PROJECT_ROOT)}")


# ── DB helpers ────────────────────────────────────────────────────────────────

def _get_conn(db_url: str):
    import psycopg2  # type: ignore
    return psycopg2.connect(db_url)


def _find_especializacion(cur, programa: str) -> dict | None:
    """Find an existing especializacion with the same (or fuzzy) name."""
    cur.execute("SELECT id, nombre FROM especializaciones ORDER BY id")
    rows = cur.fetchall()
    prog_n = _norm(programa)
    for row in rows:
        if _norm(row[1]) == prog_n:
            return {"id": row[0], "nombre": row[1]}
    # Fuzzy: one is substring of the other
    for row in rows:
        rn = _norm(row[1])
        if prog_n in rn or rn in prog_n:
            return {"id": row[0], "nombre": row[1], "_fuzzy": True}
    return None


_NIVEL_MAP = {
    "pregrado": "Pregrado",
    "especializacion": "Especialización",
    "maestria": "Maestría",
    "doctorado": "Doctorado",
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
    """
    Insert one microcurriculo row. Returns inserted id or None on conflict
    (idempotent via ON CONFLICT DO NOTHING on document_hash).
    """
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
        description="Ingesta de microcurrículos con IA (GPT-4o-mini). "
                    "Dry-run por defecto; pasa --apply para insertar en BD."
    )
    parser.add_argument("--carpeta",  required=True,
                        help="Carpeta con archivos .docx / .pdf")
    parser.add_argument("--programa", required=True,
                        help="Nombre completo del programa académico")
    parser.add_argument("--nivel",    required=True,
                        choices=["pregrado", "especializacion", "maestria", "doctorado"])
    parser.add_argument("--apply",    action="store_true",
                        help="Insertar en BD (pide confirmación 'CARGAR')")
    parser.add_argument("--model",    default="gpt-4o-mini")
    args = parser.parse_args()

    carpeta = Path(args.carpeta)
    if not carpeta.exists():
        sys.exit(f"ERROR: carpeta no encontrada: {carpeta}")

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
        for b in blocks:
            b["source_file"] = f.name
            b["file_hash"] = fhash
        all_blocks.extend(blocks)
        consolidado_flag = "consolidado" if (len(blocks) > 1) else "individual"
        print(f"  {f.name}  →  {len(blocks)} bloque(s)  [{consolidado_flag}]")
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
        discarded_msg = (f"  ({rec['n_discarded_skills']} skills descartadas por evidencia)"
                         if rec["n_discarded_skills"] else "")
        print(f"  ✓ {rec['asignatura']}"
              f"  skills={len(rec['skills'])}{discarded_msg}")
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

    # Confirm
    confirm = input("  Escribe CARGAR para confirmar: ").strip()
    if confirm != "CARGAR":
        sys.exit("Cancelado (no se escribió CARGAR).")

    # Get DB URL
    db_url = os.environ.get("DATABASE_URL") or getpass.getpass(
        "  DATABASE_URL (postgres://user:pass@host/db): "
    )
    if not db_url:
        sys.exit("ERROR: DATABASE_URL vacío.")

    import psycopg2  # type: ignore
    conn = _get_conn(db_url)
    try:
        # Verify schema
        with conn.cursor() as cur:
            missing = verify_schema(cur)
        if missing:
            print(f"  ATENCIÓN: columnas faltantes en el esquema: {missing}")
            resp = input("  ¿Continuar de todas formas? [s/N]: ").strip().lower()
            if resp not in {"s", "si", "sí", "y", "yes"}:
                conn.close()
                sys.exit("Cancelado.")

        # Check for existing especializacion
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
            print(f"    INSERT INTO especializaciones")
            print(f"      (nombre, nivel, estado, modalidad)")
            print(f"    VALUES")
            print(f"      ({args.programa!r}, {nivel_display!r}, 'Activo', 'Virtual')")
            resp = input("  ¿Crear nuevo programa? [s/N]: ").strip().lower()
            if resp not in {"s", "si", "sí", "y", "yes"}:
                conn.close()
                sys.exit("Cancelado.")
            with conn.cursor() as cur:
                esp_id = _upsert_especializacion(cur, args.programa, args.nivel)
            conn.commit()
            print(f"  Programa creado: id={esp_id}")

        # Single transaction: insert all microcurriculos + skills
        from api.microcurriculo_filters import es_fila_de_prueba
        inserted: list[dict] = []
        skipped_idempotent = 0
        skipped_prueba = 0
        try:
            with conn.cursor() as cur:
                for rec in records:
                    # Check es_fila_de_prueba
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

        # Write JSON backup (never committed)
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

        # Summary
        print(f"\n  Insertadas: {len(inserted)} asignaturas")
        print(f"  Ya existían (idempotente): {skipped_idempotent}")
        if skipped_prueba:
            print(f"  Saltadas por es_fila_de_prueba: {skipped_prueba}")
        for r in inserted:
            print(f"    id={r['id']}  skills={r['n_skills']}  {r['asignatura']!r}")

        # Verify none are hidden by es_fila_de_prueba after insertion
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
