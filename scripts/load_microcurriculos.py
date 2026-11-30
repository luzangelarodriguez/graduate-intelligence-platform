#!/usr/bin/env python3
"""
scripts/load_microcurriculos.py

Parse all .docx microcurriculum files from storage/test_microcurriculos/,
extract structured academic data, and load into the DB.

Usage:
    python scripts/load_microcurriculos.py --preview   # show what would be inserted
    python scripts/load_microcurriculos.py --execute   # confirm & insert

DB connection: RAILWAY_DATABASE_URL from .env.local (root of repo).
NO data is written without --execute.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

# ── paths ─────────────────────────────────────────────────────────────────────

REPO_ROOT = Path(__file__).resolve().parent.parent
STORAGE_DIR = REPO_ROOT / "storage" / "test_microcurriculos"
OUTPUTS_DIR = REPO_ROOT / "outputs"
ENV_LOCAL = REPO_ROOT / ".env.local"

# ── domain mapping ─────────────────────────────────────────────────────────────

# programa name fragment  →  domain_key
DOMAIN_MAP: dict[str, str] = {
    "visual analytics": "data_analytics",
    "big data": "data_analytics",
    "inteligencia artificial": "artificial_intelligence",
    "machine learning": "artificial_intelligence",
    "criminolog": "criminology",
    "victimolog": "criminology",
    "gestion de proyectos": "project_management",
    "direccion y gestion": "project_management",
    "gerencia de proyectos": "project_management",
    "gerencia": "business",
    "administracion": "business",
    "direccion": "business",
    "marketing digital": "marketing_commercial",
    "marketing comercial": "marketing_commercial",
    "marketing y publicidad": "marketing_commercial",
    "mercadeo digital": "marketing_commercial",
    "mercadeo y publicidad": "marketing_commercial",
    "derecho": "law",
    "educacion infantil": "education",
    "licenciatura en educacion": "education",
    "primera infancia": "education",
    "preescolar": "education",
    "educacion": "education",
    "ambiental": "health",
    "salud": "health",
}


def infer_domain(programa: str) -> str:
    norm = _normalize_text(programa)
    for fragment, domain in DOMAIN_MAP.items():
        if fragment in norm:
            return domain
    return "general"


# ── skill extraction regexes ───────────────────────────────────────────────────

_RE_PLATFORMS = re.compile(
    r"\b(AWS|Azure|GCP|Google\s*Cloud|Databricks|Snowflake|BigQuery|"
    r"Power\s*Apps|Power\s*Automate|Power\s*Platform|MLflow|Airflow|"
    r"Cloudera|Hortonworks|Vertica|Redshift)\b",
    re.IGNORECASE,
)

_RE_TOOLS = re.compile(
    r"\b(Power\s*BI|Tableau|Looker|QlikSense|QlikView|Excel|KNIME|"
    r"RStudio|Jupyter|VS\s*Code|PyCharm|SPSS|SAS|Minitab|"
    r"Docker|Kubernetes|Git|GitHub|GitLab|Jenkins|dbt|"
    r"Pentaho|Talend|SSIS|Informatica|MicroStrategy|SAP)\b",
    re.IGNORECASE,
)

_RE_TECH = re.compile(
    r"\b(Python|R\b|SQL|NoSQL|Spark|Hadoop|Kafka|Flink|"
    r"TensorFlow|PyTorch|Keras|Scikit.?learn|XGBoost|LightGBM|"
    r"MongoDB|PostgreSQL|MySQL|SQLite|Cassandra|Redis|Elasticsearch|"
    r"OLAP|OLTP|ETL|ELT|Data\s*Warehouse|Data\s*Lake|Data\s*Mart|"
    r"Machine\s*Learning|Deep\s*Learning|NLP|Computer\s*Vision|"
    r"Inteligencia\s*Artificial|Aprendizaje\s*Autom[aá]tico|"
    r"Regresi[oó]n|Clasificaci[oó]n|Clustering|Random\s*Forest|"
    r"Dashboard|Reporting|API\s*REST|Microservicios|"
    r"Visualizaci[oó]n\s*de\s*datos|An[aá]lisis\s*de\s*datos)\b",
    re.IGNORECASE,
)

_RE_TRANSVERSAL = re.compile(
    r"\b(Liderazgo|Comunicaci[oó]n\s+efectiva|Comunicaci[oó]n|"
    r"Trabajo\s+en\s+equipo|Pensamiento\s+cr[ií]tico|"
    r"Resoluci[oó]n\s+de\s+problemas|Toma\s+de\s+decisiones|"
    r"Gesti[oó]n\s+del\s+cambio|Gesti[oó]n|Planeaci[oó]n|"
    r"Emprendimiento|Innovaci[oó]n|[EÉ]tica\s+profesional|[EÉ]tica|"
    r"Responsabilidad\s+social|Responsabilidad|Adaptabilidad|"
    r"Creatividad|Negociaci[oó]n|Presentaci[oó]n)\b",
    re.IGNORECASE,
)

_RE_METHODS = re.compile(
    r"\b(Scrum|Agile|CRISP.?DM|Design\s*Thinking|Lean|Six\s*Sigma|"
    r"PMBOK|PRINCE2|IPMA|PMI|PMP|ISO\s*21500|Kanban|DevOps|DataOps|MLOps|"
    r"Valor\s+Ganado|Gesti[oó]n\s+de\s+Riesgos|Gesti[oó]n\s+de\s+Proyectos|"
    r"Planificaci[oó]n\s+de\s+Proyectos|MS\s*Project|"
    r"Regresi[oó]n\s+lineal|Regresi[oó]n\s+log[ií]stica|"
    r"An[aá]lisis\s+factorial|Series\s+de\s+tiempo|"
    r"Validaci[oó]n\s+cruzada|Hiperpar[aá]metros|"
    r"An[aá]lisis\s+de\s+componentes\s+principales|PCA|"
    r"Balanceo\s+de\s+clases|Overfitting|Underfitting)\b",
    re.IGNORECASE,
)

# Skills específicos de Marketing y Publicidad (complementan los buckets genéricos)
# Regla de inclusión: términos inequívocamente ligados a marketing/publicidad digital.
# Excluidos deliberadamente: "Growth" (genérico), "Conversión" (genérico en español),
# "Funnel" (muy corto, aparece en contextos no-marketing), "X" (Twitter/X — colisiona
# con variables matemáticas).  Usar "Embudo de Conversión" o "Growth Hacking" en su lugar.
_RE_MARKETING = re.compile(
    r"\b(SEO|SEM|Google\s*Ads|Meta\s*Ads|Facebook\s*Ads|Google\s*Analytics|"
    r"CRM|Salesforce|HubSpot|Mailchimp|Branding|Rebranding|Copywriting|"
    r"Social\s*Media|Community\s*Manager|Content\s*Marketing|Inbound\s*Marketing|"
    r"E.?commerce|Marketplace|Growth\s*Hacking|Email\s*Marketing|"
    r"Analítica\s*Web|Analítica\s*Digital|Neuromarketing|Shopper\s*Marketing|"
    r"Trade\s*Marketing|Marketing\s*Mix|Publicidad\s*Digital|Paid\s*Media|"
    r"Display\s*Advertising|Programática|RTB|Influencer\s*Marketing|"
    r"Marketing\s*de\s*Contenidos|Marketing\s*de\s*Afiliados|"
    r"Embudo\s*de\s*Conversi[oó]n|Customer\s*Journey|Customer\s*Experience|"
    r"Buyer\s*Persona|UX\b|CX\b|"
    r"KPI\b|ROI\b|ROAS\b|CPM\b|CPC\b|CTR\b|Retargeting|Remarketing|"
    r"Posicionamiento\s*de\s*Marca|Brand\s*Equity|Brand\s*Awareness|"
    r"Investigaci[oó]n\s*de\s*Mercados|Comportamiento\s*del\s*Consumidor|"
    r"Segmentaci[oó]n\s*de\s*Mercados|Mezcla\s*de\s*Mercadeo|"
    r"Publicidad\s*ATL|Publicidad\s*BTL|Publicidad\s*TTL|"
    r"Producci[oó]n\s*Audiovisual|Dise[nñ]o\s*Gr[aá]fico|Identidad\s*Visual|"
    r"WordPress|Shopify|WooCommerce|PrestaShop|Magento|Meta\s*Business|"
    r"Plataformas?\s+de\s+E.?[Cc]ommerce|"
    r"Pasarelas?\s+de\s+Pago|Medios?\s+de\s+Pago|"
    r"Log[ií]stica|Fulfillment|Omnicanalidad|"
    r"Experiencia\s+de\s+Usuario|Cat[aá]logo\s+de\s+Productos|"
    r"Gesti[oó]n\s+de\s+Inventarios|Seguridad\s+en\s+E.?[Cc]ommerce|"
    r"Instagram|TikTok|LinkedIn|YouTube|Pinterest|Twitter)\b",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip()


# Canonical forms that must override .title() — acronyms stay uppercase,
# variant spellings of the same concept collapse to one form.
_CANONICAL_SKILLS: dict[str, str] = {
    # Acronyms
    "seo": "SEO", "sem": "SEM", "roi": "ROI", "kpi": "KPI", "ctr": "CTR",
    "crm": "CRM", "roas": "ROAS", "cpm": "CPM", "cpc": "CPC", "rtb": "RTB",
    "nlp": "NLP", "olap": "OLAP", "oltp": "OLTP", "etl": "ETL", "elt": "ELT",
    "pca": "PCA", "aws": "AWS", "gcp": "GCP",
    # Tools with proper casing that .title() breaks
    "power bi": "Power BI",
    "hubspot": "HubSpot", "mailchimp": "Mailchimp",
    "linkedin": "LinkedIn", "youtube": "YouTube", "tiktok": "TikTok",
    "wordpress": "WordPress", "shopify": "Shopify", "woocommerce": "WooCommerce",
    # E-Commerce variants all collapse to one form
    "e-commerce": "E-Commerce", "ecommerce": "E-Commerce", "e commerce": "E-Commerce",
    # Spanish marketing terms where .title() wrongly capitalises prepositions
    "marketing de contenidos": "Marketing de Contenidos",
    "marketing de afiliados": "Marketing de Afiliados",
    "embudo de conversion": "Embudo de Conversión",
    "embudo de conversión": "Embudo de Conversión",
    "posicionamiento de marca": "Posicionamiento de Marca",
    "investigacion de mercados": "Investigación de Mercados",
    "investigación de mercados": "Investigación de Mercados",
    "comportamiento del consumidor": "Comportamiento del Consumidor",
    "segmentacion de mercados": "Segmentación de Mercados",
    "segmentación de mercados": "Segmentación de Mercados",
    "mezcla de mercadeo": "Mezcla de Mercadeo",
    "analítica web": "Analítica Web",
    "analitica web": "Analítica Web",
    "analítica digital": "Analítica Digital",
    "analitica digital": "Analítica Digital",
    "produccion audiovisual": "Producción Audiovisual",
    "producción audiovisual": "Producción Audiovisual",
    "diseno grafico": "Diseño Gráfico",
    "diseño gráfico": "Diseño Gráfico",
    "identidad visual": "Identidad Visual",
    # E-commerce vocabulary
    "prestashop": "PrestaShop",
    "magento": "Magento",
    "ux": "UX",
    "cx": "CX",
    "customer experience": "Customer Experience",
    "pasarelas de pago": "Pasarelas de Pago",
    "pasarela de pago": "Pasarelas de Pago",
    "medios de pago": "Medios de Pago",
    "medio de pago": "Medios de Pago",
    "logistica": "Logística",
    "logística": "Logística",
    "fulfillment": "Fulfillment",
    "omnicanalidad": "Omnicanalidad",
    "experiencia de usuario": "Experiencia de Usuario",
    "catalogo de productos": "Catálogo de Productos",
    "catálogo de productos": "Catálogo de Productos",
    "gestion de inventarios": "Gestión de Inventarios",
    "gestión de inventarios": "Gestión de Inventarios",
    "seguridad en e-commerce": "Seguridad en E-Commerce",
    "seguridad en ecommerce": "Seguridad en E-Commerce",
    "plataformas de e-commerce": "Plataformas de E-Commerce",
    "plataforma de e-commerce": "Plataformas de E-Commerce",
    "plataformas de ecommerce": "Plataformas de E-Commerce",
}

# Terms to strip from marketing-program skill results only.
# These are legitimate skills in other programs (R in data/CS, Gestión in PM,
# Lean in operations) but are noisy/misleading in a marketing context.
_MARKETING_SKILL_NOISE: set[str] = {
    _n for _n in [
        "r",            # single-letter programming language — too ambiguous
        "gestion",      # bare Gestión — always appears, never specific
        "gestión",
        "presentacion", # bare Presentación
        "presentación",
        "lean",         # bare Lean without Six Sigma
        "responsabilidad",  # bare (keep "responsabilidad social")
    ]
}


def _filter_marketing_skills(skills: dict[str, list[str]]) -> dict[str, list[str]]:
    """Remove noisy generic terms from Marketing y Publicidad skill results."""
    filtered: dict[str, list[str]] = {}
    for tipo, skill_list in skills.items():
        kept = [s for s in skill_list if _normalize_text(s) not in _MARKETING_SKILL_NOISE]
        if kept:
            filtered[tipo] = kept
    return filtered


def _title(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip())
    norm = s.lower()
    if norm in _CANONICAL_SKILLS:
        return _CANONICAL_SKILLS[norm]
    return s.title()


def extract_skills(text: str, include_marketing: bool = False) -> dict[str, list[str]]:
    buckets: dict[str, list[str]] = {
        "tecnologia": [],
        "skill_tecnica": [],
        "herramienta": [],
        "plataforma": [],
        "skill_transversal": [],
        "metodologia": [],
    }
    if include_marketing:
        buckets["marketing"] = []
    seen: set[str] = set()

    def _add(bucket: str, raw: str) -> None:
        # Dedup by CANONICAL form so variant spellings of the same term
        # (e.g. "ecommerce" and "E-Commerce") count as one hit.
        canonical = _title(raw)
        key = _normalize_text(canonical)
        if key not in seen:
            seen.add(key)
            buckets[bucket].append(canonical)

    for m in _RE_PLATFORMS.finditer(text):
        _add("plataforma", m.group(0))
    for m in _RE_TOOLS.finditer(text):
        _add("herramienta", m.group(0))
    for m in _RE_TECH.finditer(text):
        _add("tecnologia", m.group(0))
    for m in _RE_TRANSVERSAL.finditer(text):
        _add("skill_transversal", m.group(0))
    for m in _RE_METHODS.finditer(text):
        _add("metodologia", m.group(0))
    if include_marketing:
        for m in _RE_MARKETING.finditer(text):
            _add("marketing", m.group(0))

    return {k: v for k, v in buckets.items() if v}


# ── docx helpers ───────────────────────────────────────────────────────────────

def _cell(table, row: int, col: int = 0) -> str:
    try:
        return table.rows[row].cells[col].text.strip()
    except IndexError:
        return ""


def _table_for(tables, keyword: str):
    for t in tables:
        if _cell(t, 0) and keyword.upper() in _cell(t, 0).upper():
            return t
    return None


def _table_all_text(table) -> str:
    parts: list[str] = []
    for row in table.rows[1:]:
        for cell in row.cells:
            txt = cell.text.strip()
            if txt:
                parts.append(txt)
    return "\n".join(parts)


def _doc_full_text(doc) -> str:
    """Extract all readable text from a Word document: paragraphs + all table cells.

    Some docx files store content exclusively in tables (no paragraph text).
    This function is the safe union of both sources.
    """
    parts: list[str] = []
    # Paragraphs (may be empty for table-only docs)
    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            parts.append(t)
    # All tables — iterate every row and cell
    for table in doc.tables:
        for row in table.rows:
            seen_in_row: set[str] = set()
            for cell in row.cells:
                txt = cell.text.strip()
                if txt and txt not in seen_in_row:
                    seen_in_row.add(txt)
                    parts.append(txt)
    return "\n".join(parts)


# ── parse a standard 10-table microcurriculum docx ────────────────────────────

def parse_standard_docx(path: Path) -> dict[str, Any] | None:
    from docx import Document  # type: ignore

    doc = Document(str(path))
    tables = doc.tables
    if len(tables) < 6:
        return None

    programa = _cell(_table_for(tables, "PROGRAMA ACADÉMICO") or tables[0], 1)
    asignatura = _cell(_table_for(tables, "DENOMINACIÓN") or tables[1], 1)
    if not programa or not asignatura:
        return None

    desc_table = _table_for(tables, "DESCRIPCIÓN")
    ra_table = _table_for(tables, "RESULTADOS DE APRENDIZAJE")
    media_table = _table_for(tables, "MEDIOS EDUCATIVOS")

    descripcion = _table_all_text(desc_table) if desc_table else ""

    # Split RA table: first body cell = learning outcomes, second = thematic content
    # Some docx use a column layout (headers side-by-side in row 0, content in row 1)
    # while others use a row layout (each label is its own row, content follows below).
    # Both structures can produce section labels as body_cells entries — filter them out.
    _RA_SECTION_LABELS = {
        "RESULTADOS DE APRENDIZAJE",
        "CONTENIDO TEMÁTICO",
        "CONTENIDO TEMATICO",
        "MEDIOS EDUCATIVOS",
        "MEDIOS Y AYUDAS EDUCATIVAS",
    }
    resultados_text = ""
    contenido_tematico = ""
    if ra_table:
        # Deduplicate within each row (handles merged cells that repeat text)
        body_cells: list[str] = []
        for row in ra_table.rows[1:]:
            seen_in_row: set[str] = set()
            for cell in row.cells:
                txt = cell.text.strip()
                if txt and txt not in seen_in_row:
                    seen_in_row.add(txt)
                    body_cells.append(txt)
        # Drop section label cells so positional assignment is content-only
        content_cells = [c for c in body_cells if c.upper().strip() not in _RA_SECTION_LABELS]
        if len(content_cells) >= 1:
            resultados_text = content_cells[0]
        if len(content_cells) >= 2:
            contenido_tematico = content_cells[1]

    medios_text = _table_all_text(media_table) if media_table else ""

    # Learning outcomes: lines that start with a verb or "RA"
    resultados: list[str] = []
    for line in resultados_text.splitlines():
        line = line.strip().rstrip('"')
        if len(line) > 20 and re.match(r"^[A-ZÁÉÍÓÚÑ]", line):
            if not re.match(r"^(Tema|Contenido|Nota|Bibliograf|\*)", line, re.I):
                resultados.append(line)

    # Thematic content: extract topics
    temas: list[str] = []
    for line in contenido_tematico.splitlines():
        line = line.strip()
        if re.match(r"^Tema\s+\d", line, re.I):
            temas.append(line)

    full_text = "\n".join([descripcion, resultados_text, contenido_tematico, medios_text, _doc_full_text(doc)])
    skills = extract_skills(full_text)

    doc_hash = hashlib.md5(path.read_bytes()).hexdigest()

    return {
        "programa": programa,
        "asignatura": asignatura,
        "descripcion": descripcion[:2000],
        "resultados_aprendizaje": resultados[:15],
        "contenido_tematico": temas or [contenido_tematico[:500]],
        "resultados_text_raw": resultados_text,
        "herramientas_recursos": medios_text[:1000],
        "skills": skills,
        "source_document": path.name,
        "source_path": str(path.relative_to(REPO_ROOT)),
        "document_hash": doc_hash,
        "domain_key": infer_domain(programa),
    }


# ── parse criminología program docx (paragraph format) ───────────────────────

def parse_criminologia_docx(path: Path) -> list[dict[str, Any]]:
    from docx import Document  # type: ignore

    doc = Document(str(path))
    programa = "Especialización en Criminología y Victimología"

    # Find RA table (first table with "Resultado" in header)
    ra_table = None
    for t in doc.tables:
        if "RESULTADO" in _cell(t, 0).upper():
            ra_table = t
            break
    if ra_table is None:
        return []

    # Parse asignaturas and their RAs from merged-cell table
    # Pattern: alternating RA rows and asignatura name rows
    asig_ras: dict[str, list[str]] = {}
    current = ""
    for row in ra_table.rows[1:]:
        unique = list(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip()))
        if not unique:
            continue
        # Asignatura name: appears in rightmost unique cell, doesn't start with "RA"
        last = unique[-1]
        if (last and not last.startswith("RA") and not last.startswith("•")
                and len(last) > 5 and len(last) < 120 and last != current):
            # Only accept if it's clearly an asignatura (not a RA statement)
            if not re.match(r"^(Analizar|Examinar|Explicar|Desarrollar|Aplicar|Identificar)", last):
                current = last
                if current not in asig_ras:
                    asig_ras[current] = []
        first = unique[0]
        if first.startswith("RA") and current:
            asig_ras[current].append(first[:300])

    # Program-level skills (from all paragraph text)
    full_text = _doc_full_text(doc)
    skills = extract_skills(full_text)
    doc_hash = hashlib.md5(path.read_bytes()).hexdigest()

    results: list[dict[str, Any]] = []
    for asig, ras in asig_ras.items():
        if not asig or asig.lower() in ("resultados de aprendizaje", "asignatura"):
            continue
        results.append({
            "programa": programa,
            "asignatura": asig,
            "descripcion": "",
            "resultados_aprendizaje": ras[:10],
            "contenido_tematico": [],
            "herramientas_recursos": "",
            "skills": skills,
            "source_document": path.name,
            "source_path": str(path.relative_to(REPO_ROOT)),
            "document_hash": doc_hash + f":{asig[:20]}",
            "domain_key": "criminology",
        })
    return results


# ── parse a PDF microcurriculum (one record per asignatura detected) ──────────

def _extract_pdf_text(path: Path) -> str:
    """Return full text from all PDF pages using pdfplumber."""
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        raise ImportError(
            "pdfplumber is required for PDF support: pip install pdfplumber"
        )
    pages: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages.append(text)
    return "\n".join(pages)


def parse_pdf_microcurriculum(path: Path) -> list[dict[str, Any]]:
    """Parse a UNIR-style microcurriculum PDF.

    Document structure (repeating block per asignatura):
        DENOMINACIÓN DE LA ASIGNATURA
            <nombre real>
        SEMESTRE CRÉDITOS/HORAS
            <valores>
        COMPONENTE FORMATIVO DE LA ASIGNATURA
            ...
        DESCRIPCIÓN DE LA ASIGNATURA
            <descripción>
        ACTIVIDADES FORMATIVAS
            ...
        EVALUACIÓN Y CALIFICACIÓN
            ...
        Bibliografía
            ...

    Strategy: split on occurrences of "DENOMINACIÓN DE LA ASIGNATURA"
    (case-insensitive). Everything between one occurrence and the next is
    one asignatura block. The course name is the first non-empty,
    non-template line inside the block.
    """
    full_text = _extract_pdf_text(path)
    doc_hash = hashlib.md5(path.read_bytes()).hexdigest()

    # ── detect program name ────────────────────────────────────────────────────
    # Template labels that must NOT be treated as the program name
    _GENERIC_PROG_LABELS = re.compile(
        r"^(PROGRAMA\s+ACAD[EÉ]MICO|NOMBRE\s+DEL\s+PROGRAMA|"
        r"PROGRAMA|ASIGNATURA|MICROCURR[IÍ]CULO)",
        re.IGNORECASE,
    )
    programa = ""
    for line in full_text.splitlines()[:40]:
        line = line.strip()
        if (
            re.search(r"especializaci[oó]n|maestr[ií]a", line, re.I)
            and 15 < len(line) < 150
            and not _GENERIC_PROG_LABELS.match(line)
        ):
            programa = line
            break

    # Use folder name as primary source when PDF header is generic or missing.
    # The folder name (e.g. "Dirección y Gestión de Proyectos") is explicitly
    # mapped in _EXPLICIT_ESP_MAP and DOMAIN_MAP, so prefer it over a generic label.
    folder_name = path.parent.name
    if not programa or _GENERIC_PROG_LABELS.match(programa):
        programa = f"Especialización en {folder_name}" if folder_name != "test_microcurriculos" else programa

    domain_key = infer_domain(programa)

    # ── split on "DENOMINACIÓN DE LA ASIGNATURA" ─────────────────────────────
    # Use a regex that matches this label regardless of accents/caps/whitespace
    _DENOM_RE = re.compile(
        r"DENOMINACI[OÓ]N\s+DE\s+LA\s+ASIGNATURA",
        re.IGNORECASE,
    )

    # Template section labels — these lines are structural, not content
    _TEMPLATE_LABELS = re.compile(
        r"^("
        r"SEMESTRE|CR[EÉ]DITOS?|HORAS?|COMPONENTE\s+FORMATIVO|"
        r"DESCRIPCI[OÓ]N\s+DE\s+LA\s+ASIGNATURA|ACTIVIDADES?\s+FORMATIVAS?|"
        r"EVALUACI[OÓ]N\s+Y?\s+CALIFICACI[OÓ]N|BIBLIOGRAF[IÍ]A|"
        r"CONTENIDO(S)?\s+TEM[AÁ]TICO|RESULTADO(S)?\s+DE\s+APRENDIZAJE|"
        r"METODOLOG[IÍ]A|RECURSOS?\s+EDUCATIVOS?|PERFIL\s+DE\s+EGRESO|"
        r"COMPETENCIA|PRERREQUISITO|ACTIVIDAD\s+\d|TEST\s+\d|CARACTERÍSTICA"
        r")",
        re.IGNORECASE,
    )

    blocks = _DENOM_RE.split(full_text)
    # blocks[0] is the preamble (program header), blocks[1:] are asignatura blocks

    if len(blocks) <= 1:
        # Fallback: no template detected — one record for the whole document
        skills = extract_skills(full_text)
        return [{
            "programa": programa,
            "asignatura": programa,
            "descripcion": full_text[:2000],
            "resultados_aprendizaje": [],
            "contenido_tematico": [],
            "herramientas_recursos": "",
            "skills": skills,
            "source_document": path.name,
            "source_path": str(path.relative_to(REPO_ROOT)),
            "document_hash": doc_hash,
            "domain_key": domain_key,
        }]

    results: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for i, block in enumerate(blocks[1:], start=1):
        lines = [ln.strip() for ln in block.splitlines()]

        # Course name: first non-empty line that is not a template label
        asig_name = ""
        for ln in lines:
            if not ln:
                continue
            if _TEMPLATE_LABELS.match(ln):
                continue
            # Skip very short lines (page numbers, %, single chars)
            if len(ln) < 4:
                continue
            # Skip lines that look like "Actividad 1 / ... 10%"
            if re.search(r"\d+\s*%", ln):
                continue
            asig_name = ln
            break

        if not asig_name:
            continue  # empty block, skip

        # Deduplicate: same course name can appear on multiple pages
        name_key = _normalize_text(asig_name)
        if name_key in seen_names:
            # Merge content into existing record
            for rec in results:
                if _normalize_text(rec["asignatura"]) == name_key:
                    rec["descripcion"] = (rec["descripcion"] + "\n" + block)[:2000]
                    new_skills = extract_skills(block)
                    for tipo, skill_list in new_skills.items():
                        rec["skills"].setdefault(tipo, [])
                        for s in skill_list:
                            if s not in rec["skills"][tipo]:
                                rec["skills"][tipo].append(s)
                    break
            continue

        seen_names.add(name_key)

        # Semestre / créditos
        semestre = ""
        creditos = ""
        sem_match = re.search(
            r"semestre\s*[:\-]?\s*(\d+)",
            block, re.IGNORECASE,
        )
        if sem_match:
            semestre = sem_match.group(1)
        cred_match = re.search(
            r"cr[eé]ditos?\s*[:\-]?\s*(\d+)",
            block, re.IGNORECASE,
        )
        if cred_match:
            creditos = cred_match.group(1)

        # Descripción: text after "DESCRIPCIÓN DE LA ASIGNATURA" label
        desc = ""
        desc_match = re.search(
            r"DESCRIPCI[OÓ]N\s+DE\s+LA\s+ASIGNATURA\s*([\s\S]*?)(?="
            r"ACTIVIDADES?\s+FORMATIVAS?|EVALUACI[OÓ]N|BIBLIOGRAF|$)",
            block, re.IGNORECASE,
        )
        if desc_match:
            desc = re.sub(r"\s+", " ", desc_match.group(1)).strip()[:2000]

        # Resultados de aprendizaje: text after "RESULTADO(S) DE APRENDIZAJE" label
        resultados: list[str] = []
        ra_match = re.search(
            r"RESULTADO[S]?\s+DE\s+APRENDIZAJE\s*([\s\S]*?)(?="
            r"CONTENIDO[S]?\s+TEM[AÁ]TICO|ACTIVIDADES?\s+FORMATIVAS?|"
            r"EVALUACI[OÓ]N|BIBLIOGRAF|METODOLOG|RECURSOS?|$)",
            block, re.IGNORECASE,
        )
        if ra_match:
            for line in ra_match.group(1).splitlines():
                line = line.strip().lstrip("-•·▪*").strip().rstrip('"')
                if len(line) > 20 and re.match(r"^[A-ZÁÉÍÓÚÑ]", line):
                    if not re.match(r"^(Tema|Contenido|Nota|Bibliograf|\*)", line, re.I):
                        resultados.append(line)

        skills = extract_skills(block)

        results.append({
            "programa": programa,
            "asignatura": asig_name,
            "descripcion": desc or block[:500],
            "resultados_aprendizaje": resultados[:15],
            "contenido_tematico": [f"Semestre {semestre}" if semestre else ""],
            "herramientas_recursos": "",
            "skills": skills,
            "semestre_num": semestre,
            "creditos_num": creditos,
            "source_document": path.name,
            "source_path": str(path.relative_to(REPO_ROOT)),
            "document_hash": f"{doc_hash}:{i}:{name_key[:20]}",
            "domain_key": domain_key,
        })

    return results


# ── parse Marketing y Publicidad consolidated PDF ─────────────────────────────

# Lines that are page headers / footers in this specific PDF — must be stripped
# before splitting into blocks so they don't corrupt the asignatura name detection.
# Also catches lines produced when pdfplumber splits a header across two lines.
_MYP_HEADER_RE = re.compile(
    r"(MICROCURR[IÍ]CULOS?\s+DEL\s+PROGRAMA|"
    r"DEL\s+PROGRAMA\s+ACAD[EÉ]MICO|"
    r"DE\s+MARKETING\s+Y\s+PUBLICIDAD|"
    r"P[aá]gina\s+\d+\s+de|"           # "Página 265 de" (may omit the total)
    r"PROGRAMA\s+ACAD[EÉ]MICO\s*/?\s*Pregrado)",
    re.IGNORECASE,
)

# Section header labels that must NOT be treated as asignatura names or RA content
_MYP_SECTION_LABELS = re.compile(
    r"^(DENOMINACI[OÓ]N\s+DE\s+LA\s+ASIGNATURA|"
    r"COMPONENTE\s+FORMATIVO|"
    r"DESCRIPCI[OÓ]N\s+DE\s+LA\s+ASIGNATURA|"
    r"RESULTADO[S]?\s+DE\s+APRENDIZAJE\s+DE\s+LA\s+ASIGNATURA|"
    r"RESULTADO[S]?\s+DE\s+APRENDIZAJE|"
    r"CONTENIDO[S]?\s+TEM[AÁ]TICO|"
    r"CUATRIMESTRE|CUATRIMESTRES?|"
    r"N[OÚ]MERO\s+DE\s+CR[EÉ]DITOS|CR[EÉ]DITOS?|HORAS?|"
    r"COMPONENTE|L[IÍ]NEA|"
    r"PROGRAMA\s+ACAD[EÉ]MICO|PREGRADO|"
    r"Marketing\s+y\s+Publicidad$)$",  # bare program name as a header cell
    re.IGNORECASE,
)

# Noise lines that are clearly not RA content.
# These are SKIPPED (the RA section continues past them) rather than acting as
# stop conditions — this lets page-break headers inside the RA section be
# transparent, so RAs that start on the next page are still captured.
_MYP_NOISE_RA = re.compile(
    r"^(Resultado[s]?\s+de\s+Aprendizaje(\s+de\s+la\s+Asignatura)?[:\s]*$|"
    r"RA\s*\d*\s*[-:]?\s*$|"
    r"Componente\s+formativo|"
    r"L[ií]nea\s+de\s+formaci[oó]n|"
    r"Pregrado\s+en\s+Marketing|"
    r"DE\s+MARKETING\s+Y\s+PUBLICIDAD|"
    r"MICROCURR[IÍ]CULO|"
    r"DEL\s+PROGRAMA\s+ACAD[EÉ]MICO|"
    r"PROGRAMA\s+ACAD[EÉ]MICO|"
    r"No\s+aplica\.?$|"              # "CONTENIDO TEMÁTICO No aplica"
    r"P[aá]gina\s+\d+|"
    r"^\d{3}$)",                     # bare page-count number e.g. "307"
    re.IGNORECASE,
)


def parse_marketing_publicidad_pdf(path: Path) -> list[dict[str, Any]]:
    """
    Parse the consolidated 307-page PDF for 'Pregrado en Marketing y Publicidad'.

    Document structure per asignatura block (after splitting on
    "DENOMINACIÓN DE LA ASIGNATURA"):
        <name line>
        CUATRIMESTRE / CRÉDITOS / HORAS table rows
        COMPONENTE FORMATIVO DE LA ASIGNATURA
        <componente> / <línea>
        DESCRIPCIÓN DE LA ASIGNATURA
        <texto libre>
        RESULTADOS DE APRENDIZAJE DE LA ASIGNATURA
        <RA list — numbered or bulleted>
        CONTENIDO TEMÁTICO
        1. <tema>
          1.1 <subtema>

    Duplicates by name (e.g. "Práctica Profesional", "Inglés Básico") are kept
    as separate records; they get a sequential suffix in document_hash to avoid
    ON CONFLICT collisions while still being distinct rows.
    """
    full_text = _extract_pdf_text(path)
    doc_hash = hashlib.md5(path.read_bytes()).hexdigest()
    programa = "Pregrado en Marketing y Publicidad"
    domain_key = "marketing_commercial"

    # Strip page-header/footer lines before processing
    cleaned_lines: list[str] = []
    for line in full_text.splitlines():
        if _MYP_HEADER_RE.search(line.strip()):
            continue
        cleaned_lines.append(line)
    cleaned_text = "\n".join(cleaned_lines)

    # Split on DENOMINACIÓN DE LA ASIGNATURA
    _DENOM_RE = re.compile(r"DENOMINACI[OÓ]N\s+DE\s+LA\s+ASIGNATURA", re.IGNORECASE)
    blocks = _DENOM_RE.split(cleaned_text)
    # blocks[0] = preamble, blocks[1:] = one per asignatura

    results: list[dict[str, Any]] = []
    # Track name occurrences to generate unique hashes for legitimate duplicates
    name_occurrence: dict[str, int] = {}

    for i, block in enumerate(blocks[1:], start=1):
        lines = [ln.strip() for ln in block.splitlines()]

        # ── Asignatura name: first non-empty, non-label, non-noise line ──────
        asig_name = ""
        for ln in lines:
            if not ln:
                continue
            if _MYP_SECTION_LABELS.match(ln):
                continue
            if len(ln) < 3:
                continue
            # Skip pure numeric lines (page numbers, credit counts)
            if re.fullmatch(r"[\d\s/]+", ln):
                continue
            # Skip lines that are only punctuation/symbols
            if re.fullmatch(r"[^a-záéíóúñA-ZÁÉÍÓÚÑ]+", ln):
                continue
            asig_name = ln
            break

        if not asig_name:
            continue

        # ── Cuatrimestre / créditos ───────────────────────────────────────────
        cuatrimestre = ""
        creditos = ""
        cuatri_match = re.search(r"cuatrimestre\s*[:\-]?\s*(\d+)", block, re.IGNORECASE)
        if cuatri_match:
            cuatrimestre = cuatri_match.group(1)
        # Also accept bare "X" after CUATRIMESTRE header in table
        if not cuatrimestre:
            cuatri_table = re.search(
                r"CUATRIMESTRE[^\n]*\n\s*(\d+)", block, re.IGNORECASE
            )
            if cuatri_table:
                cuatrimestre = cuatri_table.group(1)
        cred_match = re.search(r"cr[eé]ditos?\s*[:\-]?\s*(\d+)", block, re.IGNORECASE)
        if cred_match:
            creditos = cred_match.group(1)

        # ── Descripción ───────────────────────────────────────────────────────
        desc = ""
        desc_match = re.search(
            r"DESCRIPCI[OÓ]N\s+DE\s+LA\s+ASIGNATURA\s*([\s\S]*?)"
            r"(?=RESULTADO[S]?\s+DE\s+APRENDIZAJE|CONTENIDO[S]?\s+TEM[AÁ]TICO|$)",
            block, re.IGNORECASE,
        )
        if desc_match:
            desc = re.sub(r"\s+", " ", desc_match.group(1)).strip()[:2000]

        # ── Resultados de Aprendizaje ─────────────────────────────────────────
        # Stop the RA section only at real section boundaries:
        # CONTENIDO TEMÁTICO, BLOQUE N. (Comercio Electrónico), Tema N.,
        # next block header (DENOMINACIÓN). Page-break headers/footers
        # (Página N de, MICROCURRÍCULOS…) are NOT stop conditions — they are
        # skipped inline so that RAs starting on the next PDF page are captured.
        resultados: list[str] = []
        ra_match = re.search(
            r"RESULTADO[S]?\s+DE\s+APRENDIZAJE(?:\s+DE\s+LA\s+ASIGNATURA)?\s*"
            r"([\s\S]*?)"
            r"(?=CONTENIDO[S]?\s+TEM[AÁ]TICO|BLOQUE\s+\d|Tema\s+\d\.|DENOMINACI[OÓ]N|$)",
            block, re.IGNORECASE,
        )
        if ra_match:
            ra_text = ra_match.group(1)
            # Build RAs with line-continuation joining.
            # Numbered prefixes ("1. ", "2. ", "1.1 ") are stripped — they mark
            # numbered RAs (e.g. Plan de Marketing Digital), NOT topic lines
            # (topic lines are now excluded by the tighter stop pattern above).
            current_ra: str | None = None

            def _flush_ra(buf: str | None, out: list[str]) -> None:
                if buf and len(buf) >= 15:
                    out.append(buf)

            for line in ra_text.splitlines():
                original = line.strip()
                if not original:
                    _flush_ra(current_ra, resultados)
                    current_ra = None
                    continue
                if _MYP_NOISE_RA.match(original) or _MYP_SECTION_LABELS.match(original):
                    _flush_ra(current_ra, resultados)
                    current_ra = None
                    continue
                # Strip leading number prefix ("1. ", "2. ", "1.1 ")
                cleaned = re.sub(r"^\d+[\.\d]*[\.\)]\s+", "", original)
                cleaned = cleaned.lstrip("•·▪*-–—").strip().rstrip('"')
                if not cleaned:
                    continue
                # Starts with uppercase → new RA
                if re.match(r"^[A-ZÁÉÍÓÚÑ]", cleaned):
                    _flush_ra(current_ra, resultados)
                    current_ra = cleaned
                elif current_ra:
                    # Continuation of previous RA
                    current_ra = current_ra + " " + cleaned
            _flush_ra(current_ra, resultados)

        # ── Contenido temático ────────────────────────────────────────────────
        # Support both "CONTENIDO TEMÁTICO" (most asignaturas) and the
        # "BLOQUE N. / Tema N." layout used by some (e.g. Comercio Electrónico).
        temas: list[str] = []
        ct_text = ""
        ct_match = re.search(
            r"CONTENIDO[S]?\s+TEM[AÁ]TICO\s*([\s\S]*?)$",
            block, re.IGNORECASE,
        )
        if ct_match:
            ct_text = ct_match.group(1)
        else:
            # Fallback: capture everything from the first BLOQUE line to end
            bloque_match = re.search(
                r"(BLOQUE\s+\d[\s\S]*?)$",
                block, re.IGNORECASE,
            )
            if bloque_match:
                ct_text = bloque_match.group(1)

        # "CONTENIDO TEMÁTICO No aplica" — treat as no thematic content
        ct_text_stripped = re.sub(r"\s+", " ", ct_text).strip().lower()
        if ct_text_stripped in ("no aplica", "no aplica.", "n/a", "no aplica\n"):
            ct_text = ""

        for line in ct_text.splitlines():
            line = line.strip()
            # Skip page-break markers that may appear inside the thematic block
            if _MYP_NOISE_RA.match(line):
                continue
            if re.match(r"^\d+[\.\d]*\s+\S", line) and len(line) > 5:
                temas.append(line[:200])
            elif re.match(r"^BLOQUE\s+\d", line, re.IGNORECASE) and len(line) > 5:
                temas.append(line[:200])

        # ── Skills ────────────────────────────────────────────────────────────
        skill_text = " ".join(filter(None, [asig_name, desc, ra_match.group(1) if ra_match else "", ct_text]))
        skills = _filter_marketing_skills(extract_skills(skill_text, include_marketing=True))

        # ── Unique hash — keep duplicates as separate rows ────────────────────
        name_key = _normalize_text(asig_name)
        occ = name_occurrence.get(name_key, 0) + 1
        name_occurrence[name_key] = occ
        # Suffix only on 2nd+ occurrence (Práctica Profesional I vs II)
        hash_suffix = f":{occ}" if occ > 1 else ""

        results.append({
            "programa": programa,
            "asignatura": asig_name,
            "descripcion": desc or block[:500],
            "resultados_aprendizaje": resultados[:15],
            "contenido_tematico": temas[:20] or ([f"Cuatrimestre {cuatrimestre}"] if cuatrimestre else []),
            "resultados_text_raw": ra_match.group(1) if ra_match else "",
            "herramientas_recursos": "",
            "skills": skills,
            "semestre_num": cuatrimestre,
            "creditos_num": creditos,
            "source_document": path.name,
            "source_path": str(path.relative_to(REPO_ROOT)),
            "document_hash": f"{doc_hash}:{i}:{name_key[:20]}{hash_suffix}",
            "domain_key": domain_key,
        })

    return results


# ── discover all docx + pdf ───────────────────────────────────────────────────

def discover_all() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted(STORAGE_DIR.rglob("*")):
        if path.suffix.lower() == ".docx":
            folder = path.relative_to(STORAGE_DIR).parts[0]
            if "Criminolog" in folder or "criminolog" in folder:
                records.extend(parse_criminologia_docx(path))
            else:
                parsed = parse_standard_docx(path)
                if parsed:
                    records.append(parsed)
        elif path.suffix.lower() == ".pdf":
            try:
                # Route the Marketing y Publicidad consolidated PDF to its
                # dedicated parser; all other PDFs use the generic UNIR parser.
                name_lower = path.name.lower()
                if "marketing" in name_lower and "publicidad" in name_lower:
                    records.extend(parse_marketing_publicidad_pdf(path))
                else:
                    records.extend(parse_pdf_microcurriculum(path))
            except ImportError as exc:
                print(f"  WARNING: skipping {path.name} — {exc}")
            except Exception as exc:
                print(f"  WARNING: could not parse {path.name} — {exc}")
    return records


# ── DB helpers ────────────────────────────────────────────────────────────────

def _load_env() -> None:
    if ENV_LOCAL.exists():
        try:
            from dotenv import load_dotenv  # type: ignore
            load_dotenv(ENV_LOCAL, override=True)
        except ImportError:
            # manual parse
            for line in ENV_LOCAL.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_conn():
    _load_env()
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from backend.database_config import get_connection_parameters  # type: ignore
        cfg = get_connection_parameters()
        import psycopg2  # type: ignore
        return psycopg2.connect(
            host=str(cfg["host"]),
            port=int(cfg["port"]),
            dbname=str(cfg["database"]),
            user=str(cfg["user"]),
            password=str(cfg["password"]),
            sslmode=str(cfg["sslmode"]),
            connect_timeout=int(cfg["connect_timeout"]),
        )
    except Exception:
        # Fallback: direct URL (kept for environments without the backend package)
        import psycopg2  # type: ignore
        url = os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError(
                "RAILWAY_DATABASE_URL not set.\n"
                "Create .env.local in the repo root with:\n"
                "  RAILWAY_DATABASE_URL=postgresql://user:pass@host:port/db"
            )
        return psycopg2.connect(url)


def fetch_especializaciones(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("SELECT id, nombre FROM especializaciones ORDER BY id")
        return [{"id": r[0], "nombre": r[1]} for r in cur.fetchall()]


# Explicit overrides: normalized program name fragment → especializacion_id
_EXPLICIT_ESP_MAP: dict[str, int] = {
    # Criminología / Psicología Criminal / Victimología → id=108
    "psicologia criminal": 108,
    "criminologia": 108,
    "victimologia": 108,
    "criminolog": 108,
    "victimolog": 108,
    # Dirección y Gestión de Proyectos (UNIR) → id=9
    "direccion y gestion de proyectos": 9,
    "gestion de proyectos": 9,
    # Administración de Empresas → id=82 (Alta Gerencia)
    "administracion de empresas": 82,
    "alta gerencia": 82,
    # Ingeniería Informática (Pregrado) → id=109.
    # Also catches "Especialización en Pregrado" (the UI label for that program)
    # without colliding with "Pregrado en Marketing y Publicidad" because the
    # fragment "especializacion en pregrado" is NOT a substring of "pregrado en
    # marketing y publicidad".
    "ingenieria informatica": 109,
    "especializacion en pregrado": 109,
    # Licenciatura en Educación Infantil (UNIR) → id=148
    "licenciatura en educacion infantil": 148,
    "educacion infantil unir": 148,
    # Pregrado en Marketing y Publicidad — ID assigned after --execute; leave as None
    # so fuzzy matching finds the real row in especializaciones.
    # "marketing y publicidad": <ID_REAL>,  ← fill after insert
}


def match_esp_id(programa: str, esps: list[dict]) -> int | None:
    prog_n = _normalize_text(programa)

    # 1. Explicit map takes priority
    for fragment, eid in _EXPLICIT_ESP_MAP.items():
        if fragment in prog_n:
            return eid

    # 2. Fuzzy match — collect all candidates, prefer highest id
    candidates: list[int] = []
    for e in esps:
        e_n = _normalize_text(e["nombre"])
        if e_n in prog_n or prog_n in e_n:
            candidates.append(e["id"])

    return max(candidates) if candidates else None


def fetch_existing_microcurriculos(conn) -> set[str]:
    """Return set of 'programa|asignatura' already in DB (normalized)."""
    with conn.cursor() as cur:
        cur.execute("SELECT programa, asignatura FROM microcurriculos WHERE programa IS NOT NULL")
        return {
            _normalize_text(f"{r[0]}|{r[1]}")
            for r in cur.fetchall()
            if r[0] and r[1]
        }


def fetch_existing_hashes(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT document_hash FROM microcurriculos WHERE document_hash IS NOT NULL")
        return {r[0] for r in cur.fetchall()}


def _has_column(conn, table: str, column: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1 FROM information_schema.columns
            WHERE table_schema='public' AND table_name=%s AND column_name=%s
            """,
            (table, column),
        )
        return cur.fetchone() is not None


def insert_record(conn, rec: dict, esp_id: int | None, esp_nombre: str | None = None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO microcurriculos
                (programa, asignatura, semestre, source_document,
                 document_hash, clean_text, detected_domain, lineage,
                 specialization_id, specialization_name)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (document_hash) DO NOTHING
            RETURNING id
            """,
            (
                rec["programa"],
                rec["asignatura"],
                "",
                rec["source_document"],
                rec["document_hash"],
                "\n\n".join([
                    rec["descripcion"],
                    rec.get("resultados_text_raw", ""),
                    "\n".join(rec["contenido_tematico"]),
                ]).strip(),
                rec["domain_key"],
                json.dumps({
                    "source_path": rec["source_path"],
                    "domain_key": rec["domain_key"],
                }),
                esp_id,
                esp_nombre if esp_id else None,
            ),
        )
        row = cur.fetchone()
        if row is None:
            # conflict — fetch existing id
            cur.execute(
                "SELECT id FROM microcurriculos WHERE document_hash = %s",
                (rec["document_hash"],),
            )
            return cur.fetchone()[0]
        return row[0]


def insert_skills(conn, micro_id: int, rec: dict) -> int:
    # Dedup key uses casefold + strip accents (same as _normalize_text) only to
    # decide which rows to skip — the value stored in skill_normalized stays as
    # the original cased string (matching the convention of existing programs:
    # 'Toma De Decisiones', 'Ética Profesional', etc.).
    seen: set[tuple[str, str]] = set()
    rows_to_insert: list[tuple] = []
    for tipo, skills in rec["skills"].items():
        for skill in skills:
            dedup_key = (_normalize_text(skill), tipo)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            rows_to_insert.append((
                micro_id,
                skill,          # skill_original
                skill,          # skill_normalized — same convention as existing rows
                rec["domain_key"],
                tipo,
                0.70,
                rec["source_document"],
            ))

    rows_inserted = 0
    skipped = 0
    with conn.cursor() as cur:
        for row in rows_to_insert:
            cur.execute(
                """
                INSERT INTO microcurriculo_skills
                    (microcurriculo_id, skill_original, skill_normalized,
                     skill_domain, tipo_skill, confidence_score, source_document)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (microcurriculo_id, skill_normalized, tipo_skill) DO NOTHING
                """,
                row,
            )
            if cur.rowcount:
                rows_inserted += 1
            else:
                skipped += 1
    return rows_inserted


_CAMPO_LABORAL_ESP: dict[str, str] = {
    "pregrado en marketing y publicidad": (
        "Asesor de Estrategias de Marketing y Publicidad, "
        "Coordinador de Marketing Digital y E-Commerce, "
        "Especialista en Analítica y Métricas Digitales, "
        "Community Manager y Estratega de Social Media, "
        "Consultor en Branding, "
        "Gerente de Comercio Electrónico"
    ),
}

_NIVEL_DISPLAY_MAP: dict[str, str] = {
    "pregrado": "Pregrado",
    "especializacion": "Especialización",
    "maestria": "Maestría",
    "doctorado": "Doctorado",
}


def _validate_esp_columns(conn) -> None:
    """Raise RuntimeError if required columns are missing in especializaciones."""
    required = {"nombre", "nivel", "estado", "modalidad", "campo_laboral"}
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'especializaciones'
            """,
        )
        present = {r[0] for r in cur.fetchall()}
    missing = required - present
    if missing:
        raise RuntimeError(
            f"especializaciones is missing columns: {missing}. "
            f"Present columns: {sorted(present)}"
        )


def upsert_especializacion(conn, programa: str, domain_key: str) -> int:
    """
    Idempotent: find or create a row in especializaciones for 'programa'.
    Returns the id of the existing or newly created row.
    Only called when match_esp_id returns None (program not in DB yet).
    """
    # Validate schema before attempting INSERT
    _validate_esp_columns(conn)

    # Infer nivel from program name
    prog_lower = programa.lower()
    if "pregrado" in prog_lower or "licenciatura" in prog_lower or "tecnología" in prog_lower:
        nivel_key = "pregrado"
    elif "maestría" in prog_lower or "maestria" in prog_lower:
        nivel_key = "maestria"
    elif "doctorado" in prog_lower:
        nivel_key = "doctorado"
    else:
        nivel_key = "especializacion"

    nivel_display = _NIVEL_DISPLAY_MAP.get(nivel_key, "Especialización")
    campo = _CAMPO_LABORAL_ESP.get(_normalize_text(programa))

    with conn.cursor() as cur:
        # Return existing row without touching it
        cur.execute(
            "SELECT id FROM especializaciones WHERE nombre = %s LIMIT 1",
            (programa,),
        )
        row = cur.fetchone()
        if row:
            return row[0]

        cur.execute(
            """
            INSERT INTO especializaciones (nombre, nivel, estado, modalidad, campo_laboral)
            VALUES (%s, %s, 'Activo', 'Virtual', %s)
            ON CONFLICT (nombre) DO UPDATE SET nombre = EXCLUDED.nombre
            RETURNING id
            """,
            (programa, nivel_display, campo),
        )
        return cur.fetchone()[0]


def dry_run_upsert_especializacion(conn, programa: str, domain_key: str) -> None:
    """
    Runs upsert_especializacion inside a SAVEPOINT/ROLLBACK TO SAVEPOINT so
    the INSERT is validated against the live schema without persisting data.
    Call this before --execute to confirm the SQL is correct.
    """
    with conn.cursor() as cur:
        cur.execute("SAVEPOINT dry_run_upsert")
    try:
        esp_id = upsert_especializacion(conn, programa, domain_key)
        print(f"[DRY-RUN OK] upsert_especializacion('{programa}') → id={esp_id}  (rolling back)")
    except Exception as exc:
        print(f"[DRY-RUN FAIL] {exc}")
    finally:
        with conn.cursor() as cur:
            cur.execute("ROLLBACK TO SAVEPOINT dry_run_upsert")


def dry_run_insert_all(conn, records: list[dict], esps: list[dict]) -> None:
    """
    Runs the full insert loop (upsert_especializacion + insert_record + insert_skills)
    inside a single SAVEPOINT, then rolls back — nothing is persisted.
    Reports per-asignatura skill counts and collisions for pre-flight validation.
    """
    with conn.cursor() as _c:
        _c.execute("SAVEPOINT dry_run_all")
    esp_id_cache: dict[str, int | None] = {}
    esps_copy = list(esps)
    ok: list[str] = []
    skipped: list[str] = []
    print("\n[DRY-RUN] Insert simulation (will rollback):")
    try:
        for sp_idx, rec in enumerate(records, 1):
            prog = rec["programa"]
            if prog not in esp_id_cache:
                eid = match_esp_id(prog, esps_copy)
                if eid is None:
                    eid = upsert_especializacion(conn, prog, rec["domain_key"])
                    esps_copy.append({"id": eid, "nombre": prog})
                esp_id_cache[prog] = eid
            esp_id = esp_id_cache[prog]
            esp_nombre = next((e["nombre"] for e in esps_copy if e["id"] == esp_id), None)

            sp = f"sp_dry_{sp_idx}"
            with conn.cursor() as _c:
                _c.execute(f"SAVEPOINT {sp}")
            try:
                micro_id = insert_record(conn, rec, esp_id, esp_nombre)
                n_skills = insert_skills(conn, micro_id, rec)
                # Count Python-level deduplication collisions
                seen_py: set[tuple[str, str]] = set()
                collisions = 0
                for tipo, skills in rec["skills"].items():
                    for skill in skills:
                        key = (_normalize_text(skill), tipo)
                        if key in seen_py:
                            collisions += 1
                        seen_py.add(key)
                ok.append(rec["asignatura"])
                print(
                    f"  ✓ [{sp_idx:02d}] '{rec['asignatura']}'  skills={n_skills}  py_dupes={collisions}"
                )
                with conn.cursor() as _c:
                    _c.execute(f"RELEASE SAVEPOINT {sp}")
            except Exception as exc:
                with conn.cursor() as _c:
                    _c.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                skipped.append(rec["asignatura"])
                print(f"  ✗ [{sp_idx:02d}] '{rec['asignatura']}' — {type(exc).__name__}: {exc}")
    finally:
        with conn.cursor() as _c:
            _c.execute("ROLLBACK TO SAVEPOINT dry_run_all")
    print(f"\n[DRY-RUN] {len(ok)} would insert, {len(skipped)} would fail.")


def upsert_domain_mapping(conn, esp_id: int, programa: str, domain_key: str) -> None:
    """Update detected_domain on especializaciones if column exists."""
    if not _has_column(conn, "especializaciones", "detected_domain"):
        return
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE especializaciones
               SET detected_domain = %s, updated_at = now()
             WHERE id = %s AND (detected_domain IS NULL OR detected_domain = '')
            """,
            (domain_key, esp_id),
        )


# ── preview renderer ──────────────────────────────────────────────────────────

def print_preview(records: list[dict], existing_keys: set[str], esps: list[dict]) -> None:
    by_prog: dict[str, list[dict]] = {}
    for r in records:
        by_prog.setdefault(r["programa"], []).append(r)

    total_skills = sum(sum(len(v) for v in r["skills"].values()) for r in records)
    new_records = [
        r for r in records
        if _normalize_text(f"{r['programa']}|{r['asignatura']}") not in existing_keys
    ]
    dup_count = len(records) - len(new_records)

    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║           PREVIEW — microcurriculos a insertar           ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print(f"  Programas encontrados   : {len(by_prog)}")
    print(f"  Asignaturas totales     : {len(records)}")
    print(f"  Skills extraídos        : {total_skills}")
    print(f"  Ya en DB (duplicados)   : {dup_count}")
    print(f"  A insertar              : {len(new_records)}")
    print()

    # Asignaturas whose skills will be printed in full for validation
    _VERBOSE_SKILLS = {
        _normalize_text(n) for n in (
            "Métricas y analíticas Digitales",
            "Metricas y analiticas Digitales",
            "Creatividad e Innovación",
            "Creatividad e Innovacion",
            "Social Media Marketing",
            "Comercio Electrónico",
            "Comercio Electronico",
        )
    }

    for prog, recs in sorted(by_prog.items()):
        esp_id = match_esp_id(prog, esps)
        domain = recs[0]["domain_key"]
        esp_note = ""
        if esp_id is None:
            esp_note = "  ⚠️  NUEVO — se creará en especializaciones al ejecutar --execute"
        print(f"  📚 {prog}")
        print(f"     especializacion_id = {esp_id}   domain_key = {domain}{esp_note}")
        for r in recs:
            key = _normalize_text(f"{r['programa']}|{r['asignatura']}")
            status = "✓ ya existe" if key in existing_keys else "+ NUEVO"
            n_skills = sum(len(v) for v in r["skills"].values())
            n_ra = len(r["resultados_aprendizaje"])
            print(f"     [{status}]  {r['asignatura']}")
            print(f"              RA={n_ra}  skills={n_skills}  cuatrimestre={r.get('semestre_num','')}  src={r['source_document'][:50]}")
            # Detailed skills dump for validation asignaturas
            if _normalize_text(r["asignatura"]) in _VERBOSE_SKILLS:
                for tipo, skill_list in sorted(r["skills"].items()):
                    print(f"              skills[{tipo}]: {skill_list}")
        print()


# ── report writer ─────────────────────────────────────────────────────────────

def write_report(
    records: list[dict],
    existing_keys: set[str],
    esps: list[dict],
    db_available: bool,
    inserted: list[dict] | None,
) -> None:
    OUTPUTS_DIR.mkdir(exist_ok=True)
    report_path = OUTPUTS_DIR / "microcurriculos_load_report.md"

    new_records = [
        r for r in records
        if _normalize_text(f"{r['programa']}|{r['asignatura']}") not in existing_keys
    ]

    lines: list[str] = []
    lines.append("# Reporte: Carga de Microcurrículos")
    lines.append(f"**Fecha:** 2026-06-08  ")
    lines.append(f"**Script:** `scripts/load_microcurriculos.py`  ")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Resumen")
    lines.append("")
    lines.append(f"| Métrica | Valor |")
    lines.append(f"|---------|-------|")
    lines.append(f"| Archivos .docx encontrados | {len(set(r['source_document'] for r in records))} |")
    lines.append(f"| Asignaturas extraídas | {len(records)} |")
    lines.append(f"| Skills extraídos | {sum(sum(len(v) for v in r['skills'].values()) for r in records)} |")
    lines.append(f"| DB disponible | {'✅ Sí' if db_available else '❌ No (sin .env.local)'} |")
    lines.append(f"| Ya en DB (duplicados) | {len(records) - len(new_records)} |")
    lines.append(f"| A insertar (nuevos) | {len(new_records)} |")
    if inserted is not None:
        lines.append(f"| Insertados en esta ejecución | {len(inserted)} |")
    lines.append("")

    lines.append("## Archivos encontrados")
    lines.append("")
    lines.append("| # | Archivo | Programa | Asignaturas |")
    lines.append("|---|---------|----------|------------|")
    seen_docs: dict[str, int] = {}
    for r in records:
        seen_docs[r["source_document"]] = seen_docs.get(r["source_document"], 0) + 1
    for i, (doc, count) in enumerate(sorted(seen_docs.items()), 1):
        prog = next((r["programa"] for r in records if r["source_document"] == doc), "")
        lines.append(f"| {i} | `{doc[:60]}` | {prog[:50]} | {count} |")
    lines.append("")

    lines.append("## Detalle por programa")
    lines.append("")
    by_prog: dict[str, list[dict]] = {}
    for r in records:
        by_prog.setdefault(r["programa"], []).append(r)

    for prog, recs in sorted(by_prog.items()):
        esp_id = match_esp_id(prog, esps) if esps else None
        domain = recs[0]["domain_key"]
        lines.append(f"### {prog}")
        lines.append(f"- `especializacion_id` = {esp_id}  ")
        lines.append(f"- `domain_key` = `{domain}`  ")
        lines.append(f"- Asignaturas: {len(recs)}")
        lines.append("")
        lines.append("| Asignatura | RA | Skills | Estado |")
        lines.append("|------------|-----|--------|--------|")
        for r in recs:
            key = _normalize_text(f"{r['programa']}|{r['asignatura']}")
            status = "Ya en DB" if key in existing_keys else "Nuevo"
            n_skills = sum(len(v) for v in r["skills"].values())
            lines.append(f"| {r['asignatura'][:60]} | {len(r['resultados_aprendizaje'])} | {n_skills} | {status} |")
        lines.append("")

    lines.append("## Mapeo de domain_key")
    lines.append("")
    lines.append("| Programa (fragmento) | domain_key |")
    lines.append("|----------------------|------------|")
    for frag, dk in DOMAIN_MAP.items():
        lines.append(f"| `{frag}` | `{dk}` |")
    lines.append("")

    lines.append("## Estructura de tablas usadas")
    lines.append("")
    lines.append("### microcurriculos")
    lines.append("```")
    lines.append("programa, asignatura, semestre, source_document, document_hash,")
    lines.append("clean_text, detected_domain, specialization_id, specialization_name, lineage")
    lines.append("```")
    lines.append("")
    lines.append("### microcurriculo_skills")
    lines.append("```")
    lines.append("microcurriculo_id, skill_original, skill_normalized,")
    lines.append("skill_domain, tipo_skill (tecnologia|skill_tecnica|herramienta|")
    lines.append("plataforma|skill_transversal|metodologia), confidence_score=0.70, source_document")
    lines.append("```")
    lines.append("")
    lines.append("### especializaciones (UPDATE detected_domain si columna existe)")
    lines.append("```")
    lines.append("UPDATE especializaciones SET detected_domain = <domain_key> WHERE id = <esp_id>")
    lines.append("```")
    lines.append("")

    lines.append("## Instrucciones de ejecución")
    lines.append("")
    lines.append("```bash")
    lines.append("# 1. Crear .env.local con la URL de producción")
    lines.append("echo 'RAILWAY_DATABASE_URL=postgresql://...' > .env.local")
    lines.append("")
    lines.append("# 2. Preview (sin tocar la DB)")
    lines.append("python scripts/load_microcurriculos.py --preview")
    lines.append("")
    lines.append("# 3. Ejecutar inserts (pide confirmación)")
    lines.append("python scripts/load_microcurriculos.py --execute")
    lines.append("```")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("*Reporte generado: 2026-06-08*")

    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n  Reporte escrito en: {report_path.relative_to(REPO_ROOT)}")


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="Show preview without inserting")
    parser.add_argument("--execute", action="store_true", help="Insert after preview confirmation")
    args = parser.parse_args()

    if not args.preview and not args.execute:
        parser.print_help()
        print("\nHint: use --preview to see what would be inserted.")
        sys.exit(0)

    # 1. Parse docx
    print("[1/4] Parsing docx files from storage/test_microcurriculos/ …")
    records = discover_all()
    print(f"  {len(records)} microcurriculum records parsed from docx")

    # 2. Connect to DB (best effort)
    conn = None
    esps: list[dict] = []
    existing_keys: set[str] = set()
    db_available = False
    print("[2/4] Connecting to DB …")
    try:
        conn = get_conn()
        esps = fetch_especializaciones(conn)
        existing_keys = fetch_existing_microcurriculos(conn)
        db_available = True
        print(f"  DB reachable — {len(esps)} especializaciones, {len(existing_keys)} microcurriculos existing")
    except Exception as exc:
        print(f"  WARNING: DB not reachable — {exc}")
        print("  Continuing in offline mode (no duplicate detection).")

    # 3. Preview
    print("[3/4] Building preview …")
    print_preview(records, existing_keys, esps)

    new_records = [
        r for r in records
        if _normalize_text(f"{r['programa']}|{r['asignatura']}") not in existing_keys
    ]

    # 4. Execute
    inserted: list[dict] | None = None
    if args.execute:
        if not db_available:
            print("ERROR: Cannot execute — DB not reachable. Set RAILWAY_DATABASE_URL in .env.local")
            _write_report_only(records, existing_keys, esps, db_available)
            sys.exit(1)

        print(f"[4/4] Ready to insert {len(new_records)} records.")
        answer = input("  Confirm? [yes/no]: ").strip().lower()
        if answer not in ("yes", "y"):
            print("  Aborted.")
            sys.exit(0)

        inserted = []
        # Keep a local cache of program → esp_id resolved this run so that
        # upsert_especializacion is called only once per new program, not once
        # per asignatura.
        esp_id_cache: dict[str, int | None] = {}
        failed = []
        try:
            for sp_idx, rec in enumerate(new_records, 1):
                prog = rec["programa"]
                if prog not in esp_id_cache:
                    eid = match_esp_id(prog, esps)
                    if eid is None:
                        eid = upsert_especializacion(conn, prog, rec["domain_key"])
                        print(f"  ✚ Created especializacion: '{prog}' → id={eid}")
                        esps.append({"id": eid, "nombre": prog})
                    esp_id_cache[prog] = eid
                esp_id = esp_id_cache[prog]
                esp_nombre = next((e["nombre"] for e in esps if e["id"] == esp_id), None)

                sp = f"sp_{sp_idx}"
                with conn.cursor() as _c:
                    _c.execute(f"SAVEPOINT {sp}")
                try:
                    micro_id = insert_record(conn, rec, esp_id, esp_nombre)
                    n_skills = insert_skills(conn, micro_id, rec)
                    if esp_id:
                        upsert_domain_mapping(conn, esp_id, rec["programa"], rec["domain_key"])
                    inserted.append({"asignatura": rec["asignatura"], "id": micro_id, "skills": n_skills})
                    print(f"  ✓ id={micro_id}  {rec['asignatura']}  ({n_skills} skills)")
                    with conn.cursor() as _c:
                        _c.execute(f"RELEASE SAVEPOINT {sp}")
                except Exception as exc:
                    with conn.cursor() as _c:
                        _c.execute(f"ROLLBACK TO SAVEPOINT {sp}")
                    failed.append(rec["asignatura"])
                    print(
                        f"  ✗ SKIP '{rec['asignatura']}' — {type(exc).__name__}: {exc}"
                    )

            conn.commit()
            print(f"\n  Committed. {len(inserted)} ok, {len(failed)} skipped.")
            if failed:
                print("  Skipped asignaturas:")
                for a in failed:
                    print(f"    - {a}")
        except Exception as exc:
            conn.rollback()
            print(f"\n  ERROR — rolled back: {exc}")
            sys.exit(1)
        finally:
            conn.close()
    else:
        print("[4/4] Dry-run complete. Run with --execute to insert.")

    write_report(records, existing_keys, esps, db_available, inserted)


def _write_report_only(records, existing_keys, esps, db_available):
    write_report(records, existing_keys, esps, db_available, None)


if __name__ == "__main__":
    main()
