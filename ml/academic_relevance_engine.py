"""
Motor de pertinencia académica de 3 capas.

CAPA 1 — Embeddings semánticos
    Modelo preferido: sentence-transformers all-MiniLM-L6-v2 (CPU)
    Fallback automático: TF-IDF + cosine (sin dependencias pesadas)

CAPA 2 — BM25 léxico (rank-bm25)
    Corpus: skills normalizados de cada empleo
    Query: skills del microcurrículo del programa
    Fallback: BM25 puro Python si rank-bm25 no está instalado

CAPA 3 — Pertinencia académica
    coverage_score = skills_microcurriculo cubiertos / total_skills_microcurriculo
    density_score  = skills_comunes / total_skills_job
    pertinence_score = F1(coverage, density) × 100
    gap_skills = skills_microcurriculo NO encontrados en el job

Score final = semántico×0.55 + pertinencia×0.45
Filtro de dominio OBLIGATORIO antes del matching.
Umbral mínimo: 65 para considerar pertinente.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import sys
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT_DIR / ".env.local")
except ImportError:
    pass

import numpy as np
import psycopg2
import psycopg2.extras
from backend.database_config import get_connection_parameters

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SEMANTIC_WEIGHT: float = 0.55
PERTINENCE_WEIGHT: float = 0.45
PERTINENCE_THRESHOLD: float = 35.0

# Blending strategy for the pertinence component sent into the final score.
# "mean_f1_density" = average of F1(coverage, density) and density (variante C).
# Change to "f1_only" to revert to the original behaviour.
PERTINENCE_BLEND: str = "mean_f1_density"

SCORE_HIGH: float = 48.0
SCORE_MEDIUM: float = 40.0
SCORE_LOW: float = 30.0

EMBED_MODEL_NAME = "all-MiniLM-L6-v2"
EMBED_DIM = 384


# ---------------------------------------------------------------------------
# DB connection
# ---------------------------------------------------------------------------

def connect() -> psycopg2.extensions.connection:
    config = get_connection_parameters()
    return psycopg2.connect(
        host=str(config["host"]),
        port=int(config["port"]),
        dbname=str(config["database"]),
        user=str(config["user"]),
        password=str(config["password"]),
        sslmode=str(config["sslmode"]),
        connect_timeout=int(config["connect_timeout"]),
        cursor_factory=psycopg2.extras.RealDictCursor,
    )


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def _normalize(text: Any) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s.lower())).strip()


def _tokenize(text: str) -> List[str]:
    return [t for t in _normalize(text).split() if len(t) > 1]


# ---------------------------------------------------------------------------
# CAPA 1 — Embeddings con fallback a TF-IDF
# ---------------------------------------------------------------------------

class _TFIDFEmbedder:
    """Lightweight TF-IDF cosine embedder — no GPU, no large models."""

    def __init__(self) -> None:
        self._vocab: Dict[str, int] = {}
        self._idf: np.ndarray = np.zeros(0, dtype=np.float32)
        self._fitted = False

    def fit(self, texts: List[str]) -> None:
        tokenized = [_tokenize(t) for t in texts]
        vocab: Dict[str, int] = {}
        df: Dict[str, int] = defaultdict(int)
        for doc in tokenized:
            for term in set(doc):
                if term not in vocab:
                    vocab[term] = len(vocab)
                df[term] += 1
        n = max(len(tokenized), 1)
        idf = np.zeros(len(vocab), dtype=np.float32)
        for term, idx in vocab.items():
            idf[idx] = math.log((n + 1) / (df[term] + 1)) + 1.0
        self._vocab = vocab
        self._idf = idf
        self._fitted = True

    def encode(self, texts: List[str]) -> np.ndarray:
        if not self._fitted:
            self.fit(texts)
        dim = len(self._vocab)
        out = np.zeros((len(texts), dim), dtype=np.float32)
        for i, text in enumerate(texts):
            tf: Dict[str, int] = defaultdict(int)
            tokens = _tokenize(text)
            for t in tokens:
                tf[t] += 1
            n = max(len(tokens), 1)
            for term, count in tf.items():
                if term in self._vocab:
                    idx = self._vocab[term]
                    out[i, idx] = (count / n) * self._idf[idx]
        # L2 normalise
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return out / norms


_ST_MODEL: Any = None       # sentence-transformers model (lazy)
_TFIDF: Optional[_TFIDFEmbedder] = None   # TF-IDF fallback (lazy)
_USE_ST: Optional[bool] = None           # resolved once


def _resolve_embedder() -> str:
    """Returns 'st' or 'tfidf'."""
    global _USE_ST
    if _USE_ST is not None:
        return "st" if _USE_ST else "tfidf"
    try:
        from sentence_transformers import SentenceTransformer  # noqa: F401
        _USE_ST = True
        return "st"
    except Exception:
        logger.warning("sentence-transformers unavailable — usando TF-IDF como fallback.")
        _USE_ST = False
        return "tfidf"


def embed_texts(texts: List[str], *, fit_corpus: Optional[List[str]] = None) -> np.ndarray:
    """Encode texts to L2-normalised float32 vectors."""
    global _ST_MODEL, _TFIDF
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)

    mode = _resolve_embedder()

    if mode == "st":
        if _ST_MODEL is None:
            from sentence_transformers import SentenceTransformer
            _ST_MODEL = SentenceTransformer(EMBED_MODEL_NAME, device="cpu")
        vecs = _ST_MODEL.encode(
            texts, batch_size=64, show_progress_bar=False,
            convert_to_numpy=True, normalize_embeddings=True,
        )
        return vecs.astype(np.float32)

    # TF-IDF fallback
    if _TFIDF is None:
        _TFIDF = _TFIDFEmbedder()
        corpus = fit_corpus if fit_corpus is not None else texts
        _TFIDF.fit(corpus)
    vecs = _TFIDF.encode(texts)
    # Pad/truncate to EMBED_DIM for a consistent shape
    dim = vecs.shape[1]
    if dim < EMBED_DIM:
        vecs = np.pad(vecs, ((0, 0), (0, EMBED_DIM - dim)))
    elif dim > EMBED_DIM:
        vecs = vecs[:, :EMBED_DIM]
    return vecs.astype(np.float32)


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.clip(np.dot(a, b), 0.0, 1.0))


# ---------------------------------------------------------------------------
# CAPA 2 — BM25 con fallback puro Python
# ---------------------------------------------------------------------------

def _make_bm25(corpus: List[List[str]]) -> Any:
    """Returns a rank-bm25 BM25Okapi or our fallback."""
    try:
        from rank_bm25 import BM25Okapi
        return BM25Okapi(corpus)
    except ImportError:
        logger.warning("rank-bm25 no instalado — usando BM25 Python nativo.")
        return _PureBM25(corpus)


class _PureBM25:
    def __init__(self, corpus: List[List[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.corpus = corpus
        n = len(corpus)
        dl = [len(d) for d in corpus]
        self.avgdl = sum(dl) / max(n, 1)
        self.dl = dl
        df: Dict[str, int] = defaultdict(int)
        for doc in corpus:
            for t in set(doc):
                df[t] += 1
        self.idf: Dict[str, float] = {
            t: math.log((n - f + 0.5) / (f + 0.5) + 1) for t, f in df.items()
        }

    def get_scores(self, query: List[str]) -> np.ndarray:
        scores = np.zeros(len(self.corpus), dtype=np.float32)
        for i, doc in enumerate(self.corpus):
            tf: Dict[str, int] = defaultdict(int)
            for t in doc:
                tf[t] += 1
            for term in query:
                if term not in self.idf:
                    continue
                f = tf.get(term, 0)
                num = self.idf[term] * f * (self.k1 + 1)
                den = f + self.k1 * (1 - self.b + self.b * self.dl[i] / max(self.avgdl, 1))
                scores[i] += num / den
        return scores


def _bm25_normalised(index: Any, query_tokens: List[str]) -> np.ndarray:
    scores = index.get_scores(query_tokens).astype(np.float32)
    mx = scores.max()
    if mx > 0:
        scores /= mx
    return scores


# ---------------------------------------------------------------------------
# Domain filter
# ---------------------------------------------------------------------------

_DOMAIN_BUCKETS: Dict[str, List[str]] = {
    "datos": ["datos", "data", "analitica", "analytics", "sql", "python",
               "machine learning", "tableau", "power bi", "bigquery", "estadistica"],
    "software": ["software", "desarrollo", "developer", "programacion", "backend",
                 "frontend", "fullstack", "devops", "cloud", "api", "java", "javascript",
                 "react", "angular", "node"],
    "education": ["neuropsicolog", "psicolog", "educacion", "pedagogia", "docencia",
                   "aprendizaje", "inclusion educativa", "dificultades de aprendizaje",
                   "necesidades educativas", "terapeuta", "docente", "ensenanza",
                   "psicologia educativa", "psicologia forense"],
    "negocios_internacionales": [
        "comercio exterior", "comercio internacional", "negocios internacionales",
        "aduana", "aduanas", "importaciones", "exportaciones",
        "logistica internacional", "freight", "supply chain internacional",
    ],
    "gestion": ["gestion", "gerencia", "administracion", "pmo", "proyecto", "liderazgo",
                 "estrategia", "negocios"],
    "seguridad": ["seguridad", "ciberseguridad", "cybersecurity", "forense", "pentest",
                  "soc", "siem"],
    "redes": ["redes", "networking", "infraestructura", "cisco", "telecomunicaciones",
               "wifi", "firewall"],
    "criminologia": ["criminologia", "criminalistica", "policia", "fiscal", "penal",
                     "victimologia", "derecho penal", "investigacion criminal"],
    "finanzas": ["finanzas", "contabilidad", "financiero", "tesoreria", "presupuesto",
                 "auditoria", "tributario", "contaduria", "contador",
                 "revisor fiscal", "nomina", "costos", "niif", "ifrs"],
    "sst": ["seguridad y salud", "sst", "sg-sst", "hse", "higiene industrial",
            "salud ocupacional", "medicina del trabajo", "riesgo laboral",
            "accidente laboral", "enfermedad laboral", "copasst", "brigadista",
            "emergencia", "evacuacion", "arl", "eps", "sistema de gestion"],
    "project_management": ["proyecto", "project manager", "pmo", "scrum", "agile",
                            "kanban", "pmbok", "pmp", "planificacion", "gestion de proyectos",
                            "prince2", "ipma", "iso 21500", "valor ganado", "riesgo proyecto",
                            "presupuesto proyecto", "cronograma", "ms project"],
    "marketing_commercial": ["marketing", "seo", "sem", "google ads", "meta ads",
                              "google analytics", "crm", "embudo de conversion", "email marketing",
                              # "automatizacion" removed — bare term matches unrelated jobs like
                              # "Analista de Automatización de Procesos". Replaced with specific form.
                              "automatizacion de marketing",
                              "redes sociales", "branding", "content marketing",
                              "analitica web", "copywriting", "growth hacking", "community manager",
                              "e-commerce", "ecommerce", "digital marketing", "paid media",
                              "conversion rate", "campana digital", "estrategia digital",
                              "publicidad digital", "mercadeo", "hubspot", "shopify",
                              "lead generation", "inbound marketing"],
                              # "seo" is in _DOMAIN_BUCKET_BOUNDARY → uses word-boundary regex
                              # in _bucket_hit() to prevent "aseo" → marketing_commercial.
}


# Short (≤3 char or single-word ≤5 char) bucket keywords that must match at a
# word boundary in _infer_domain to avoid false positives like "seo" in "aseo".
_DOMAIN_BUCKET_BOUNDARY: Dict[str, re.Pattern] = {}


def _build_bucket_boundary_patterns() -> None:
    boundary_terms = {"seo", "sem", "sql", "crm", "api", "pmp", "soc", "siem"}
    for kw in boundary_terms:
        _DOMAIN_BUCKET_BOUNDARY[kw] = re.compile(
            r"(?<![a-z0-9])" + re.escape(_normalize(kw)) + r"(?![a-z0-9])"
        )


_build_bucket_boundary_patterns()


def _bucket_hit(kw: str, n: str) -> bool:
    """Return True if keyword `kw` appears in normalised text `n`.
    Uses word-boundary regex for terms known to cause false positives as substrings.
    """
    if kw in _DOMAIN_BUCKET_BOUNDARY:
        return bool(_DOMAIN_BUCKET_BOUNDARY[kw].search(n))
    return kw in n


def _infer_domain(text: str, program_name: str = "") -> str:
    # Check program name first (strongest signal, not diluted by description text)
    name_n = _normalize(program_name or text[:120])
    _EDUCATION_OVERRIDE = (
        "neuropsicolog", "psicolog educativ", "psicologia educativ",
        "inclusion educativ", "dificultades de aprendizaje",
        "necesidades educativ", "docente psicolog", "pedagogia",
        "neuropsicologia", "psicologia",
    )
    if any(kw in name_n for kw in _EDUCATION_OVERRIDE):
        return "education"
    _PM_OVERRIDE = ("proyecto", "project manager", "pmo", "scrum master", "agile coach")
    if any(kw in name_n for kw in _PM_OVERRIDE):
        return "project_management"
    _SST_OVERRIDE = ("seguridad y salud en el trabajo", "sg-sst", "sgsst",
                     "salud ocupacional", "higiene industrial",
                     "administracion sst", "administracion de la seguridad")
    if any(kw in name_n for kw in _SST_OVERRIDE):
        return "sst"
    _FINANZAS_OVERRIDE = ("contaduria publica", "contaduria p_blica",
                          "contador publico", "contabilidad publica")
    if any(kw in name_n for kw in _FINANZAS_OVERRIDE):
        return "finanzas"
    _MKT_OVERRIDE = ("marketing digital", "marketing comercial", "mercadeo digital",
                     "mercadeo y publicidad", "marketing y publicidad")
    if any(kw in name_n for kw in _MKT_OVERRIDE):
        return "marketing_commercial"
    n = _normalize(text)
    # Also check full text for override keywords
    if any(kw in n for kw in _EDUCATION_OVERRIDE):
        return "education"
    best = ("general", 0)
    for dom, kws in _DOMAIN_BUCKETS.items():
        hits = sum(1 for kw in kws if _bucket_hit(kw, n))
        if hits > best[1]:
            best = (dom, hits)
    return best[0]


# Domains that are considered compatible with each other even when not equal.
# E.g. "datos" programs are relevant for "software" jobs and vice-versa.
_COMPATIBLE_DOMAINS: Dict[str, set] = {
    # "general" is intentionally absent from every specific domain's set.
    # Unclassified jobs (domain="general") reach specific programs only through the
    # skill-evidence bypass in match_jobs_to_programs — not via this table.
    "datos":    {"datos", "software"},
    "software": {"software", "datos"},
    "gestion":  {"gestion", "negocios_internacionales"},
    "seguridad":{"seguridad", "redes"},
    "redes":    {"redes", "seguridad"},
    "criminologia": {"criminologia"},
    "education":    {"education"},
    "finanzas": {"finanzas"},
    "sst":      {"sst"},
    "project_management": {"project_management", "gestion", "negocios_internacionales"},
    "negocios_internacionales": {"negocios_internacionales", "gestion"},
    # "general" removed from marketing_commercial: unclassified jobs (B2B, BI,
    # docentes) must have real marketing keyword evidence to reach this program,
    # handled by the GENERAL_SKILL_BYPASS with _MKT_REQUIRED_SKILLS guard below.
    "marketing_commercial": {"marketing_commercial"},
    "general":  {"general"},   # no longer a wildcard
}


def _domains_compatible(d1: str, d2: str) -> bool:
    # Unknown domains default to only being compatible with themselves.
    return d2 in _COMPATIBLE_DOMAINS.get(d1, {d1})


# ---------------------------------------------------------------------------
# Skill extraction — lookup-based (more robust than regex for Spanish text)
# ---------------------------------------------------------------------------

# All terms are stored in their NORMALISED form (lowercase ASCII, no accents).
# _normalize() is applied to both the lookup terms and the input text, so
# accent/case differences between DB text and the lookup list are irrelevant.
SKILLS_LOOKUP: List[str] = [
    # --- Programming languages ---
    "python", "sql", "java", "javascript", "typescript",
    "scala", "golang", "rust", "php", "ruby", "c++", "c#", "kotlin", "swift",
    "lenguaje r", "rstudio", "r studio",  # 'r' alone causes false positives
    # --- BI / Visualisation tools ---
    "power bi", "tableau", "qlik", "qliksense", "qlixview",
    "looker", "metabase", "superset", "grafana",
    "google data studio", "datastudio", "data studio",
    # --- Data / ML libraries ---
    "pandas", "numpy", "scikit learn", "sklearn",
    "tensorflow", "pytorch", "keras", "hugging face",
    "xgboost", "lightgbm", "transformers",
    # --- Office / Productivity ---
    "excel", "word", "powerpoint", "google sheets",
    # --- Big Data / ETL / Orchestration ---
    "spark", "hadoop", "airflow", "kafka", "dbt",
    "flink", "hive", "presto", "databricks", "nifi",
    "etl", "elt", "data pipeline",
    # --- Cloud ---
    "aws", "azure", "gcp", "google cloud",
    # --- DevOps / Infra ---
    "docker", "kubernetes", "terraform", "ansible",
    "jenkins", "gitlab", "github", "devops", "ci cd",
    # --- Databases ---
    "postgresql", "mysql", "mariadb", "mongodb",
    "redis", "elasticsearch", "cassandra",
    "bigquery", "snowflake", "redshift", "oracle",
    "bases de datos", "base de datos",
    # --- Data warehouse / Lakehouse ---
    "data warehouse", "data lake", "lakehouse", "data mart",
    # --- ML / AI concepts ---
    "machine learning", "aprendizaje automatico",
    "deep learning", "redes neuronales",
    "nlp", "procesamiento de lenguaje",
    "inteligencia artificial",
    "mineria de datos", "data mining",
    "computer vision", "vision por computador",
    "modelos predictivos", "modelo predictivo",
    "algoritmos", "algoritmo",
    # --- Statistics / Math ---
    "estadistica", "estadisticas",
    "r studio", "rstudio", "spss", "sas", "stata",
    "regresion", "regresion lineal", "regresion logistica",
    "series de tiempo", "clustering", "clasificacion",
    "analisis estadistico", "inferencia estadistica",
    "probabilidad",
    # --- Analytics / Data Science ---
    "analisis de datos", "analitica de datos",
    "ciencia de datos", "data science",
    "ingenieria de datos", "data engineering",
    "analitica avanzada", "analitica descriptiva",
    "analitica predictiva", "analitica prescriptiva",
    "inteligencia de negocios", "business intelligence",
    "visualizacion", "visualizacion de datos",
    "dashboard", "dashboards", "reporte", "reportes",
    "kpi", "metricas", "indicadores",
    # --- APIs / Architecture ---
    "api rest", "restful", "api", "microservicios",
    "microservices", "arquitectura de datos",
    "arquitectura de software",
    # --- Project / Methodology ---
    "scrum", "agile", "kanban", "jira", "confluence", "trello",
    "gestion de proyectos", "project management",
    "metodologias agiles",
    # --- Project Management (PM domain) ---
    "project manager", "gerente de proyectos", "director de proyectos",
    "coordinador de proyectos", "lider de proyectos",
    "pmo", "oficina de proyectos", "scrum master", "agile coach",
    "pmbok", "pmp", "prince2", "ipma", "iso 21500",
    "ms project", "microsoft project",
    "valor ganado", "earned value",
    "gestion de riesgos", "riesgo proyecto",
    "cronograma", "planificacion de proyectos",
    "presupuesto de proyecto", "alcance del proyecto",
    "acta de constitucion", "caso de negocio",
    "interesados", "stakeholders",
    "control de cambios", "gestion de cambios",
    "ciclo de vida del proyecto", "entregables",
    "gestion de recursos", "recursos del proyecto",
    "bizagi", "bpms", "gestion por procesos",
    # --- Security ---
    "ciberseguridad", "cybersecurity",
    "siem", "soc", "pentest", "seguridad informatica",
    "forense digital", "analisis forense",
    # --- Networks ---
    "redes", "networking", "cisco", "telecomunicaciones",
    # --- Soft / transferable skills (measurable) ---
    "liderazgo", "trabajo en equipo", "comunicacion",
    "pensamiento analitico", "pensamiento critico",
    "resolucion de problemas", "toma de decisiones",
    "orientacion a resultados",
    # --- Criminology / Law / Social (for criminologia domain) ---
    "criminologia", "criminalistica", "victimologia",
    "investigacion criminal", "perfilacion criminal",
    "psicologia forense", "psicologia criminal",
    "derecho penal", "proceso penal", "sistema penal",
    "investigacion judicial", "policia judicial",
    "delitos informaticos", "evidencia digital",
    "cadena de custodia",
    # --- Psychology / Neuropsychology (for education domain) ---
    "neuropsicologia", "evaluacion neuropsicologica",
    "intervencion neuropsicologica", "funciones ejecutivas",
    "psicodiagnostico", "psicometria", "spss",
    "prueba psicologica", "bender", "wais", "wisc", "rorschach",
    "memoria de trabajo", "atencion sostenida", "tdah",
    "autismo", "discapacidad cognitiva",
    "psicologia educativa", "psicologia del aprendizaje",
    # --- Education / Pedagogy ---
    "inclusion educativa", "necesidades educativas especiales",
    "dificultades de aprendizaje", "trastorno del aprendizaje",
    "pedagogia", "didactica", "curriculo", "planeacion pedagogica",
    "ambientes de aprendizaje", "evaluacion formativa",
    "docencia", "ensenanza",
    # --- Short-form stems for neuropsicología microcurrículo matching ---
    # These catch skill_normalized values like 'neuropsicolog*', 'cognitiv*', etc.
    "neuropsicolog", "cognitiv", "intervencion", "evaluacion",
    "atencion", "funciones superiores", "aprendizaje", "diversidad",
    "orientacion", "pensamiento", "lenguaje", "memoria", "conducta",
    "percepcion", "rehabilitacion", "neurodesarrollo",
    # --- Finance / Accounting ---
    "finanzas", "contabilidad", "financiero",
    "tesoreria", "presupuesto", "auditoria", "tributario",
    "estados financieros", "niif", "ifrs",
    "revisor fiscal", "revisoría fiscal",
    "impuestos", "impuesto de renta", "nomina", "costos",
    "conciliacion bancaria", "control interno",
    "siigo", "world office", "helisa", "alegra",
    "contaduria", "contador publico",
    # --- Management / Strategy ---
    "gestion", "gerencia", "administracion",
    "estrategia", "planeacion estrategica",
    "transformacion digital",
    # --- Version control ---
    "git", "control de versiones",
    # --- Additional keywords for Elempleo job descriptions ---
    "r studio",                      # already present but repeated for clarity
    "tableau", "looker",             # already present
    "data lake", "data warehouse",   # already present
    "mlops", "feature engineering",
    "analisis forense", "victimologia",
    "perfilacion criminal", "compliance", "derecho penal",
    "gestión de proyectos", "gestion de proyectos",
    "estadistica descriptiva", "estadistica inferencial",
    "mineria de texto", "text mining",
    "series temporales", "forecasting", "pronostico",
    "redes sociales", "social media analytics",
    "inteligencia de negocios",
    "reporteria", "reportes gerenciales",
    "analisis de riesgo", "riesgo crediticio", "riesgo operacional",
    "microsegmentacion", "segmentacion de clientes",
    "modelos de clasificacion", "modelos de regresion",
    "arboles de decision", "random forest", "gradient boosting",
    "procesamiento de datos", "calidad de datos",
    "gobierno de datos", "data governance",
    "analista de datos", "cientifico de datos",
    "ingeniero de datos", "arquitecto de datos",
    "looker studio", "google analytics", "google tag manager",
    "meta ads", "google ads", "crm",
    # --- Marketing & Publicidad (es/en, normalized to ASCII lowercase) ---
    "seo", "sem", "community manager", "social media", "social media marketing",
    "branding", "copywriting", "marketing de contenidos", "content marketing",
    "email marketing", "e-commerce", "ecommerce", "investigacion de mercados",
    "estrategia de marca", "planeacion de medios", "publicidad digital",
    "performance marketing", "embudo de conversion", "hubspot",
    "shopify", "wordpress", "canva", "adobe creative", "adobe creative suite",
    "relaciones publicas", "comportamiento del consumidor", "posicionamiento",
    "posicionamiento de marca", "planeacion estrategica de medios",
    "marketing digital", "mercadeo", "publicidad",
    "google search console", "semrush", "ahrefs",
    "instagram", "tiktok", "linkedin", "youtube",
    "roi", "roas", "kpi marketing", "ctr", "cpc", "cpm",
    "inbound marketing", "outbound marketing", "growth hacking",
    "campana publicitaria", "campana digital", "estrategia digital",
    "marketing mix", "mezcla de mercadeo", "segmentacion de mercados",
    "analistica digital", "analitica digital", "analitica web",
    "paid media", "paid social", "influencer marketing",
    "diseno grafico", "identidad visual", "produccion audiovisual",
    "estrategia de contenidos", "calendario editorial",
    "comercio electronico", "tienda virtual", "pasarela de pago",
    "logistica comercial", "fulfillment",
    "neuromarketing", "marketing experiencial", "trade marketing",
    "investigacion cualitativa", "investigacion cuantitativa",
    "focus group", "encuesta de mercado",
    # -------------------------------------------------------------------
    "sap", "salesforce", "oracle",
    "numpy", "matplotlib", "seaborn",
    "jupyter", "colab",
    "excel avanzado", "tablas dinamicas", "pivot",
    "presentaciones ejecutivas", "storytelling con datos",
    "sql avanzado", "pl/sql", "t-sql",
    # --- Negocios Internacionales / Comercio Exterior ---
    # Solo nombres canónicos del programa. Las variantes ES/EN se resuelven
    # vía SKILL_ALIASES → siempre retornan el canónico, nunca la variante.
    "aduanas", "gestion aduanera",
    "regimen de importacion",
    "arancel",
    "incoterms",
    "comercio internacional",
    "compraventa internacional",
    "negociacion internacional",
    "gestion comercial internacional",
    "logistica",
    "documentacion de transporte",
    "modos de transporte",
    "cadena de abastecimiento",
    "estrategias de internacionalizacion",
    "tipo de cambio",
    "mercado de divisas",
    "ingles de negocios",
    "powerbi",
    "operaciones portuarias",
    "administracion portuaria",
    "estructura logistica",
    # --- Educación Inicial / Licenciatura en Educación Infantil ---
    "psicomotricidad",
    "desarrollo psicomotor",
    "estimulacion temprana",
    "estimulacion adecuada",
    "desarrollo infantil",
    "desarrollo del nino",
    "primera infancia",
    "educacion inicial",
    "educacion preescolar",
    "atencion a la primera infancia",
    "pedagogia infantil",
    "pedagogia montessori",
    "montessori",
    "reggio emilia",
    "waldorf",
    "planeacion curricular",
    "planeacion de clase",
    "planeacion pedagogica",
    "evaluacion formativa",
    "evaluacion del aprendizaje",
    "inclusion educativa",
    "necesidades educativas especiales",
    "educacion inclusiva",
    "diversidad en el aula",
    "ludica",
    "juego simbolico",
    "juego libre",
    "lectoescritura",
    "literacidad",
    "literacia",
    "aprendizaje basado en proyectos",
    "abp",
    "tic educativas",
    "tecnologia educativa",
    "herramientas digitales educativas",
    "convivencia escolar",
    "clima escolar",
    "familia y comunidad",
    "participacion de la familia",
    "vinculacion familia escuela",
    "docencia en preescolar",
    "docente de preescolar",
    "auxiliar pedagogica",
    "docente de primera infancia",
    "maestra jardin infantil",
    "jardin infantil",
    "docente de transicion",
    "grado transicion",
    "coordinadora de preescolar",
    "tutora de primera infancia",
    "cuidado y crianza",
    "desarrollo cognitivo infantil",
    "desarrollo socioemocional",
    "desarrollo del lenguaje",
    "adquisicion del lenguaje",
    "conciencia fonologica",
    "estimulacion cognitiva",
    "nutricion infantil",
    "salud infantil",
    "derechos de la ninez",
    "politica publica de infancia",
    "icbf",
    "hogares comunitarios",
    "hogares de bienestar",
    "centros de desarrollo infantil",
    "cdi",
    "programa de atencion a la infancia",
    "proyecto pedagogico",
    "proyecto de aula",
    "malla curricular",
    "plan de estudios",
    "competencias ciudadanas",
    "habilidades socioemocionales",
    "inteligencia emocional",
    "resiliencia",
    "juego dramatico",
    "expresion artistica",
    "arte en educacion",
    "musica en educacion",
    "educacion fisica infantil",
    "rondas infantiles",
    "material didactico",
    "recursos didacticos",
    "ambientes de aprendizaje",
    # --- Educación Infantil / keep_skills_148 — complemento canónico ---
    "educacion psicomotriz", "coordinacion motriz", "desarrollo cognitivo",
    "desarrollo integral de los ninos", "atencion temprana",
    "atencion integral a la primera infancia", "politica educativa",
    "educacion para la diversidad", "trastorno del espectro autista",
    "planeacion didactica", "planeacion de actividades pedagogicas",
    "estrategias didacticas", "informes pedagogicos", "diseno curricular",
    "resolucion de conflictos", "mediacion escolar", "relaciones familia-escuela",
    "escuela de padres", "orientacion familiar", "educacion emocional",
    "educacion en valores", "autonomia personal", "habitos y rutinas",
    "comprension lectora", "pensamiento logico matematico", "educacion ambiental",
    "juego en educacion", "juego motor", "gamificacion",
    "estrategias ludico pedagogicas", "aprendizaje cooperativo",
    "innovacion educativa", "investigacion educativa", "neuroeducacion",
    "competencias digitales", "tic en educacion infantil", "nutricion",
    "higiene", "habitos saludables", "promocion de la salud",
    # --- SST (programa 150) ---
    "seguridad y salud en el trabajo",
    "sistema de gestion de seguridad y salud en el trabajo",
    "sg-sst",
    "sgsst",
    "salud ocupacional",
    "higiene industrial",
    "seguridad industrial",
    "medicina del trabajo",
    "medicina laboral",
    "riesgo laboral",
    "gestion del riesgo",
    "identificacion de peligros",
    "valoracion de riesgos",
    "matriz de riesgos",
    "matriz ipvr",
    "copasst",
    "comite paritario",
    "brigadista",
    "brigada de emergencia",
    "plan de emergencia",
    "plan de evacuacion",
    "simulacro",
    "accidente de trabajo",
    "enfermedad laboral",
    "investigacion de accidentes",
    "indicadores sst",
    "arl",
    "eps",
    "reglamento de higiene",
    "reglamento de seguridad",
    "inspeccion de seguridad",
    "inspeccion de puestos de trabajo",
    "ergonomia",
    "pausas activas",
    "examenes medicos ocupacionales",
    "programa de vigilancia epidemiologica",
    "auditoria sst",
    "hse",
    "primeros auxilios",
    "trabajo en alturas",
]

# Single-character and noise tokens that must never be treated as skills.
SKILLS_EXCLUDE: frozenset = frozenset({
    "a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m",
    "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
    "go", "no", "de", "en", "el", "la", "un", "se",
})

# Alias map: variante en texto de vacante → nombre canónico del programa.
# Evita inflar el vector de skills con sub-términos y garantiza intersección
# exacta con las skills del programa. Las variantes nunca se devuelven:
# extract_skills_by_lookup agrega SOLO el canónico.
#
# Notas de falsos positivos:
#  · "importacion" puede aparecer en "reimportacion" (substring, 14 chars):
#    aceptable en contexto de vacantes de comercio exterior.
#  · fob/cif/exw/dap/bl/awb/comex (≤5 chars) están protegidos por
#    _SHORT_ALIAS_TERMS (límite de palabra), igual que _SHORT_TERMS.
SKILL_ALIASES: Dict[str, str] = {
    # aduanas
    "aduana":             "aduanas",
    "aduanero":           "aduanas",
    "agente de aduanas":  "aduanas",
    "dian aduanas":       "aduanas",
    # regimen de importacion
    "importacion":          "regimen de importacion",
    "importaciones":        "regimen de importacion",
    "nacionalizacion":      "regimen de importacion",
    # arancel
    "arancelaria":          "arancel",
    "partida arancelaria":  "arancel",
    "posicion arancelaria": "arancel",
    # incoterms — fob/cif/exw/dap son ≤5 chars → protegidos por límite de palabra
    "incoterm": "incoterms",
    "fob":      "incoterms",
    "cif":      "incoterms",
    "exw":      "incoterms",
    "dap":      "incoterms",
    # comercio internacional — comex es ≤5 chars → protegido
    "comercio exterior":   "comercio internacional",
    "comex":               "comercio internacional",
    "foreign trade":       "comercio internacional",
    "international trade": "comercio internacional",
    # logistica
    "logistica internacional": "logistica",
    "operacion logistica":     "logistica",
    # documentacion de transporte — bl/awb son ≤5 chars → protegidos
    "bl":                  "documentacion de transporte",
    "bill of lading":      "documentacion de transporte",
    "awb":                 "documentacion de transporte",
    "guia aerea":          "documentacion de transporte",
    "manifiesto de carga": "documentacion de transporte",
    # modos de transporte
    "carga maritima":        "modos de transporte",
    "carga aerea":           "modos de transporte",
    "transporte multimodal": "modos de transporte",
    # cadena de abastecimiento
    "supply chain":   "cadena de abastecimiento",
    "abastecimiento": "cadena de abastecimiento",
    # tipo de cambio
    "divisas":           "tipo de cambio",
    "control cambiario": "tipo de cambio",
    # ingles de negocios
    "business english": "ingles de negocios",
    "ingles intermedio": "ingles de negocios",
    "ingles avanzado":   "ingles de negocios",
    "ingles bilingue":   "ingles de negocios",
    # psicomotricidad
    "psicomotriz":               "psicomotricidad",
    "motricidad fina":           "psicomotricidad",
    "motricidad gruesa":         "psicomotricidad",
    "desarrollo motor":          "desarrollo psicomotor",
    # estimulacion temprana
    "estimulacion":              "estimulacion temprana",
    "early stimulation":         "estimulacion temprana",
    "early childhood stimulation": "estimulacion temprana",
    # desarrollo infantil
    "child development":         "desarrollo infantil",
    "desarrollo del menor":      "desarrollo infantil",
    # primera infancia
    "early childhood":           "primera infancia",
    "primera edad":              "primera infancia",
    "infancia temprana":         "primera infancia",
    # educacion inicial / preescolar
    "early childhood education": "educacion inicial",
    "educacion parvularia":      "educacion inicial",
    "preescolar":                "educacion preescolar",
    "parvularia":                "educacion preescolar",
    # pedagogia montessori
    "metodo montessori":         "pedagogia montessori",
    "enfoque montessori":        "pedagogia montessori",
    # reggio emilia
    "enfoque reggio":            "reggio emilia",
    "metodo reggio":             "reggio emilia",
    # lectoescritura
    "lectura y escritura":       "lectoescritura",
    "lecto escritura":           "lectoescritura",
    "literacy":                  "literacidad",
    # aprendizaje basado en proyectos — 'abp' es <=5 chars -> protegido por word-boundary
    "project based learning":    "aprendizaje basado en proyectos",
    "pbl":                       "aprendizaje basado en proyectos",
    # tic educativas
    "tic en educacion":          "tic educativas",
    "tecnologias educativas":    "tecnologia educativa",
    "edtech":                    "tecnologia educativa",
    # inclusion educativa
    "inclusion":                 "inclusion educativa",
    "aula inclusiva":            "inclusion educativa",
    "special education":         "necesidades educativas especiales",
    "educacion especial":        "necesidades educativas especiales",
    # nee / necesidades educativas — <=5 chars -> protegido por word-boundary
    "nee":                       "necesidades educativas especiales",
    # convivencia
    "convivencia":               "convivencia escolar",
    # ludica
    "ludico":                    "ludica",
    "ludicas":                   "ludica",
    # familia
    "familia":                   "familia y comunidad",
    "community engagement":      "familia y comunidad",
    # icbf / cdi — 'cdi' es <=5 chars -> protegido por word-boundary
    "centro de desarrollo infantil": "cdi",
    # habilidades socioemocionales
    "habilidades sociales":      "habilidades socioemocionales",
    "sel":                       "habilidades socioemocionales",
    "social emotional learning": "habilidades socioemocionales",
    # inteligencia emocional — 'ie' es <=2 chars -> protegido por word-boundary
    "emotional intelligence":    "inteligencia emocional",
    "ie":                        "inteligencia emocional",
    # resiliencia
    "resilience":                "resiliencia",
    "resiliency":                "resiliencia",
    # atencion temprana
    "intervencion temprana":          "atencion temprana",
    "early intervention":             "atencion temprana",
    # atencion integral a la primera infancia
    "early childhood care":           "atencion integral a la primera infancia",
    # planeacion didactica
    "planificacion didactica":        "planeacion didactica",
    "planeacion de clases":           "planeacion didactica",
    "planificacion de clases":        "planeacion didactica",
    "lesson planning":                "planeacion didactica",
    # diseno curricular
    "curriculum design":              "diseno curricular",
    # trastorno del espectro autista
    "autism spectrum disorder":       "trastorno del espectro autista",
    "asd":                            "trastorno del espectro autista",
    # resolucion de conflictos
    "conflict resolution":            "resolucion de conflictos",
    # relaciones familia-escuela
    "relacion familia escuela":       "relaciones familia-escuela",
    "trabajo con familias":           "relaciones familia-escuela",
    "family engagement":              "relaciones familia-escuela",
    # educacion emocional
    "emotional education":            "educacion emocional",
    # educacion en valores
    "values education":               "educacion en valores",
    # autonomia personal
    "autonomy":                       "autonomia personal",
    # habitos y rutinas
    "routines":                       "habitos y rutinas",
    # comprension lectora
    "reading comprehension":          "comprension lectora",
    # pensamiento logico matematico
    "logico matematico":              "pensamiento logico matematico",
    "pensamiento matematico":         "pensamiento logico matematico",
    "mathematical thinking":          "pensamiento logico matematico",
    # educacion ambiental
    "environmental education":        "educacion ambiental",
    # juego en educacion
    "play-based learning":            "juego en educacion",
    "play based learning":            "juego en educacion",
    # juego motor
    "gross motor skills":             "juego motor",
    # gamificacion
    "gamification":                   "gamificacion",
    "game based learning":            "gamificacion",
    # aprendizaje cooperativo
    "cooperative learning":           "aprendizaje cooperativo",
    # innovacion educativa
    "educational innovation":         "innovacion educativa",
    # investigacion educativa
    "educational research":           "investigacion educativa",
    # neuroeducacion
    "neuroeducation":                 "neuroeducacion",
    "brain based learning":           "neuroeducacion",
    # competencias digitales
    "digital literacy":               "competencias digitales",
    # tic en educacion infantil
    "ict in education":               "tic en educacion infantil",
    # higiene
    "habitos de higiene":             "higiene",
    "sanidad e higiene":              "higiene",
    # nutricion
    "nutrition":                      "nutricion",
    # habitos saludables
    "healthy habits":                 "habitos saludables",
    # promocion de la salud
    "health promotion":               "promocion de la salud",
    # desarrollo cognitivo
    "cognitive development":          "desarrollo cognitivo",
    # coordinacion motriz
    "motor skills":                   "coordinacion motriz",
    # desarrollo socioemocional
    "socio-emotional development":    "desarrollo socioemocional",
    "socioemotional development":     "desarrollo socioemocional",
    # desarrollo del lenguaje
    "language development":           "desarrollo del lenguaje",
    # dificultades de aprendizaje
    "special education needs":        "dificultades de aprendizaje",
    "learning difficulties":          "dificultades de aprendizaje",
    # evaluacion formativa
    "formative assessment":           "evaluacion formativa",
    # educacion inclusiva
    "inclusive education":            "educacion inclusiva",
    # --- SST ---
    "sst":                                   "sistema de gestion de seguridad y salud en el trabajo",
    "seguridad y salud":                     "seguridad y salud en el trabajo",
    "salud y seguridad":                     "seguridad y salud en el trabajo",
    "hseq":                                  "hse",
    "higiene ocupacional":                   "higiene industrial",
    "medicina ocupacional":                  "medicina del trabajo",
    "riesgo":                                "riesgo laboral",
    "peligro":                               "identificacion de peligros",
    "iper":                                  "matriz ipvr",
    "ipvr":                                  "matriz ipvr",
    "comite pariterio":                      "copasst",
    "brigada":                               "brigada de emergencia",
    "emergencias":                           "plan de emergencia",
    "at":                                    "accidente de trabajo",
    "incidente":                             "accidente de trabajo",
    "investigacion de incidentes":           "investigacion de accidentes",
    "auditoria hse":                         "auditoria sst",
    "primeros auxilios basicos":             "primeros auxilios",
    "trabajo altura":                        "trabajo en alturas",
    "alturas":                               "trabajo en alturas",
    # --- Finanzas / Contaduría ---
    "international financial reporting standards": "ifrs",
    "normas internacionales de informacion financiera": "niif",
    "revisoría":                             "revisoría fiscal",
    "conciliacion":                          "conciliacion bancaria",
    "conciliaciones":                        "conciliacion bancaria",
    "siif":                                  "control interno",
    "software contable":                     "siigo",
    "impuesto sobre la renta":               "impuesto de renta",
    "declaracion de renta":                  "impuesto de renta",
    "nomina electronica":                    "nomina",
    "liquidacion de nomina":                 "nomina",
    "costos y gastos":                       "costos",
    "contabilidad de costos":                "costos",
    "estados de resultados":                 "estados financieros",
    "balance general":                       "estados financieros",
    "estado de situacion financiera":        "estados financieros",
    "dian":                                  "impuestos",
    "tributacion":                           "tributario",
    "impuesto al valor agregado":            "impuestos",
    "iva":                                   "impuestos",
    "retencion en la fuente":                "impuestos",
}

# Pre-normalise the lookup list once at import time; skip excluded tokens.
_SKILLS_LOOKUP_NORM: List[str] = [
    n for s in SKILLS_LOOKUP
    if (n := _normalize(s)) and n not in SKILLS_EXCLUDE and len(n) >= 2
]

# Compile per-term word-boundary patterns for short terms (≤ 5 chars) to
# avoid "r" matching "errors", "sql" matching "psql", "scala" matching
# "escalabilidad" / "escalas", etc.
_SHORT_TERMS: Dict[str, re.Pattern] = {
    term: re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
    for term in _SKILLS_LOOKUP_NORM
    if len(term) <= 5
}

# Pre-normalise SKILL_ALIASES once at import time.
_SKILL_ALIASES_NORM: Dict[str, str] = {
    _normalize(v): _normalize(c)
    for v, c in SKILL_ALIASES.items()
    if _normalize(v) and _normalize(c)
}

# Word-boundary patterns for short alias variants (≤5 chars after normalization).
_SHORT_ALIAS_TERMS: Dict[str, re.Pattern] = {
    term: re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
    for term in _SKILL_ALIASES_NORM
    if len(term) <= 5
}


def extract_skills_by_lookup(text: str) -> List[str]:
    """
    Lookup of SKILLS_LOOKUP terms in normalised text.
    - Long terms (>5 chars): plain substring match (fast, low false-positive risk).
    - Short terms (≤5 chars): word-boundary regex to avoid partial matches
      ('sql' should not match 'psql', 'r' should not match 'errors').
    Alias terms (SKILL_ALIASES) map variants → canonical; the canonical is added,
    never the variant itself. Short aliases also use word-boundary patterns.
    """
    n = _normalize(text)
    found: set = set()
    for term in _SKILLS_LOOKUP_NORM:
        if term in _SHORT_TERMS:
            if _SHORT_TERMS[term].search(n):
                found.add(term)
        else:
            if term in n:
                found.add(term)
    for variant, canonical in _SKILL_ALIASES_NORM.items():
        if variant in _SHORT_ALIAS_TERMS:
            if _SHORT_ALIAS_TERMS[variant].search(n):
                found.add(canonical)
        else:
            if variant in n:
                found.add(canonical)
    return sorted(found)


def extract_skills_from_text(text: str) -> List[str]:
    """
    Extract skills from free text (job description, title, etc.) using keyword lookup.
    Case-insensitive; accent-insensitive via _normalize().
    Used inline during matching when empleo_skills table is empty or mismatched.
    """
    return extract_skills_by_lookup(text)


def _skills_from_text(text: str) -> List[str]:
    """Alias kept for backward compatibility — delegates to lookup."""
    return extract_skills_by_lookup(text)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ProgramProfile:
    especializacion_id: int
    program_name: str
    skills: List[str]          # normalised skill tokens
    domain: str
    text: str                  # full text for embedding
    embedding: Optional[np.ndarray] = None
    skill_tokens: List[str] = field(default_factory=list)  # tokenized skills for BM25 query


@dataclass
class JobProfile:
    job_id: str
    title: str
    company: str
    skills: List[str]          # normalised
    domain: str
    text: str
    embedding: Optional[np.ndarray] = None
    skill_tokens: List[str] = field(default_factory=list)  # tokenized skills for BM25 corpus


@dataclass
class MatchResult:
    especializacion_id: int
    job_id: str
    program_name: str
    job_title: str
    company: str
    # Layer scores (0-100)
    semantic_score: float
    bm25_score: float
    coverage_score: float
    density_score: float
    pertinence_score: float    # blended pertinence used in final score
    pertinence_f1: float       # raw F1(coverage, density) before blending; audit only
    gap_score: float           # % micro skills NOT found in job
    final_score: float         # sem×0.55 + pertinence×0.45
    relevance_label: str       # high / medium / low / no_match
    # Skill sets
    common_skills: List[str]
    gap_skills: List[str]      # micro skills missing from job
    program_skills: List[str]
    job_skills: List[str]
    explanation: str
    content_hash: str


# ---------------------------------------------------------------------------
# Load data from DB
# ---------------------------------------------------------------------------

def load_programs(conn) -> List[ProgramProfile]:
    # Join strategy:
    # 1. PRIMARY:  microcurriculos.specialization_id = especializaciones.id
    #    (set by load_microcurriculos.py via migration 009)
    # 2. FALLBACK: microcurriculos.programa ILIKE especializaciones.nombre
    #    (for rows where specialization_id is still NULL)
    # Both arms are UNION-ed so no skills are lost.
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                e.id                                AS especializacion_id,
                e.nombre                            AS program_name,
                COALESCE(e.descripcion, '')         AS descripcion,
                COALESCE(e.rol, '')                 AS rol,
                COALESCE(e.campo_laboral, '')       AS campo_laboral,
                COALESCE(e.plan_estudios, '')       AS plan_estudios,
                COALESCE(e.general_text, '')        AS general_text,
                array_agg(
                    DISTINCT COALESCE(
                        NULLIF(ms.skill_normalized, ''),
                        NULLIF(ms.skill_original, '')
                    )
                ) FILTER (WHERE ms.id IS NOT NULL) AS micro_skills
            FROM especializaciones e
            LEFT JOIN microcurriculos mc ON (
                mc.specialization_id = e.id
                OR (
                    mc.specialization_id IS NULL
                    AND mc.programa IS NOT NULL
                    AND lower(mc.programa) = lower(e.nombre)
                )
            )
            LEFT JOIN microcurriculo_skills ms ON ms.microcurriculo_id = mc.id
            GROUP BY e.id, e.nombre, e.descripcion, e.rol,
                     e.campo_laboral, e.plan_estudios, e.general_text
        """)
        rows = cur.fetchall()

    profiles: List[ProgramProfile] = []
    for row in rows:
        raw_skills: List[str] = [s for s in (row["micro_skills"] or []) if s]
        skills = [_normalize(s) for s in raw_skills if _normalize(s)]
        # Rich embedding text: name + description + role + academic fields + skills
        # Truncated to 1000 chars so the embedding model sees the most relevant content.
        text = " ".join(filter(None, [
            row["program_name"],
            row["descripcion"],
            row["rol"],
            row["campo_laboral"],
            row["plan_estudios"],
            row["general_text"],
            " ".join(raw_skills),
        ]))[:1000]
        skill_tokens = _tokenize(" ".join(skills))
        _domain_result = _infer_domain(text, program_name=row["program_name"] or "")
        profiles.append(ProgramProfile(
            especializacion_id=row["especializacion_id"],
            program_name=row["program_name"] or "",
            skills=skills,
            domain=_domain_result,
            text=text,
            skill_tokens=skill_tokens,
        ))

    # Debug: show skill counts per program so zero-skill cases are visible
    for p in profiles:
        logger.info("  programa %-45s  skills=%d  %s",
                    p.program_name[:45], len(p.skills),
                    str(p.skills[:3]) if p.skills else "(sin skills — pertinencia=0)")

    return profiles


def load_jobs(conn) -> List[JobProfile]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name IN ('empleos', 'jobs')
        """)
        existing = {r["table_name"] for r in cur.fetchall()}

    # empleos: skill columns are skill_normalized / skill_original (no skill_nombre)
    # jobs:    skill column is canonical_skill in job_skills (job_id BIGINT FK)
    parts: List[str] = []
    if "empleos" in existing:
        parts.append("""
            SELECT
                e.id::text                                          AS job_id,
                COALESCE(e.titulo, '')                              AS title,
                COALESCE(e.empresa, '')                             AS company,
                TRIM(
                    COALESCE(e.descripcion, '') || ' ' ||
                    COALESCE(e.responsabilidades, '') || ' ' ||
                    COALESCE(e.requisitos, '')
                )                                                   AS description,
                COALESCE(
                    NULLIF(es.skill_normalized, ''),
                    NULLIF(es.skill_original, '')
                )                                                   AS skill_name
            FROM empleos e
            LEFT JOIN empleo_skills es ON es.empleo_id = e.id
            -- Only active (non-expired) vacancies; COALESCE handles pre-migration rows
            WHERE COALESCE(e.activo, TRUE) = TRUE
        """)
    if "jobs" in existing:
        parts.append("""
            SELECT
                j.id::text                              AS job_id,
                COALESCE(j.title, '')                   AS title,
                COALESCE(j.company, '')                 AS company,
                TRIM(
                    COALESCE(j.description, '') || ' ' ||
                    COALESCE(j.responsibilities, '') || ' ' ||
                    COALESCE(j.requirements, '')
                )                                       AS description,
                COALESCE(js.canonical_skill, '')        AS skill_name
            FROM jobs j
            LEFT JOIN job_skills js ON js.job_id = j.id
            WHERE COALESCE(j.activo, TRUE) = TRUE
        """)

    if not parts:
        logger.warning("No se encontraron tablas de empleos (empleos / jobs).")
        return []

    union_sql = " UNION ALL ".join(parts)
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT
                job_id, title, company, description,
                array_agg(DISTINCT skill_name)
                    FILTER (WHERE skill_name IS NOT NULL AND skill_name <> '') AS db_skills
            FROM ({union_sql}) sub
            GROUP BY job_id, title, company, description
        """)
        rows = cur.fetchall()

    # Patterns that indicate a UI element / platform notice, not a real vacancy.
    _NON_JOB_TITLE_RE = re.compile(
        r"ten\s+cuidado|fraude|aviso\s+de\s+seguridad|alerta\s+de\s+fraude"
        r"|phishing|estafa|no\s+pagues|nunca\s+pagues"
        r"|politica\s+de\s+privacidad|terminos\s+y\s+condiciones"
        r"|boletin|newsletter|suscribete",
        re.IGNORECASE,
    )

    profiles: List[JobProfile] = []
    n_from_db = 0
    n_from_text = 0
    n_filtered = 0
    for row in rows:
        title_raw = row["title"] or ""
        if _NON_JOB_TITLE_RE.search(title_raw):
            n_filtered += 1
            continue
        db_skills = [_normalize(s) for s in (row["db_skills"] or []) if s]
        # Use full description (up to 3000 chars) so inline keyword extraction
        # covers complete job postings from Elempleo, even when empleo_skills
        # is empty or has ID-mismatch issues.
        raw_desc = (row["description"] or "")[:3000]
        text = " ".join(filter(None, [
            title_raw,
            raw_desc,
            " ".join(db_skills),
        ]))[:3500]
        # Always extract from text AND merge with DB skills so jobs inserted
        # by run_acquisition.py (which may have empty job_skills rows) still
        # get meaningful skill coverage for pertinence scoring.
        text_skills = extract_skills_from_text(text)
        skills = sorted(set(db_skills) | set(text_skills))
        # Debug: log extraction results for jobs whose title contains "big data"
        if "big data" in title_raw.lower():
            logger.info(
                "[SKILLS-TEST] titulo=%r  text_len=%d  db_skills=%s  extracted=%s",
                title_raw, len(raw_desc), db_skills, text_skills,
            )
        if db_skills:
            n_from_db += 1
        elif text_skills:
            n_from_text += 1
        skill_tokens = _tokenize(" ".join(skills))
        profiles.append(JobProfile(
            job_id=row["job_id"],
            title=row["title"],
            company=row["company"],
            skills=skills,
            domain=_infer_domain(text, program_name=row["title"] or ""),
            text=text,
            skill_tokens=skill_tokens,
        ))

    if n_filtered:
        logger.info("load_jobs: %d registros descartados como avisos/disclaimers (título no corresponde a vacante real)", n_filtered)
    logger.info(
        "load_jobs: %d empleos cargados  "
        "(con skills en DB: %d  |  solo extracción de texto: %d  |  sin skills: %d)",
        len(profiles), n_from_db, n_from_text,
        len(profiles) - n_from_db - n_from_text,
    )
    # Debug: show first 3 jobs with their skill counts
    for j in profiles[:3]:
        logger.info("  empleo %-45s  skills=%d  %s",
                    j.title[:45], len(j.skills),
                    str(j.skills[:5]) if j.skills else "(sin skills)")
    return profiles


# ---------------------------------------------------------------------------
# CAPA 3 — pertinence calculation
# ---------------------------------------------------------------------------

def _pertinence_scores(
    program_skills: List[str],
    job_skills: List[str],
) -> Tuple[float, float, float, float, List[str], List[str]]:
    """
    Returns: coverage, density, pertinence_f1, gap_pct, common_list, gap_list.
    All percentages in 0-100 range.

    common_list  = skills the program covers that the job demands (skills_en_comun)
    gap_list     = skills the job demands that the program does NOT cover (skills_faltantes)
                   Empty if job_skills is empty — avoids showing program skills as "missing".
    """
    ps = set(program_skills)
    js = set(job_skills)
    common = sorted(ps & js)
    # skills_faltantes = what the job asks for that the program doesn't have
    # If js is empty we return [] — no job skills known → no gap can be computed
    gap = sorted(js - ps) if js else []

    coverage = len(common) / max(len(ps), 1) * 100   # recall: how much of program maps to job
    density  = len(common) / max(len(js), 1) * 100   # precision: how much of job is covered

    if coverage + density > 0:
        pertinence = 2 * coverage * density / (coverage + density)
    else:
        pertinence = 0.0

    # gap_pct relative to job demands (not program size)
    gap_pct = len(gap) / max(len(js), 1) * 100 if js else 0.0

    return coverage, density, pertinence, gap_pct, common, gap


# ---------------------------------------------------------------------------
# Relevance label
# ---------------------------------------------------------------------------

# Generic / transversal skills that appear across virtually every job posting
# and therefore provide no domain-specific evidence of curriculum alignment.
# A match whose common skills consist entirely of these terms is driven by
# generic semantic similarity, not by real program–job overlap.
_GENERIC_SKILLS: frozenset = frozenset({
    "comunicacion",
    "gestion",
    "liderazgo",
    "trabajo en equipo",
    "toma de decisiones",
    "orientacion a resultados",
    "pensamiento critico",
    "resolucion de problemas",
    "pensamiento analitico",
    "calidad",
    "servicio",
    "atencion",
    "experiencia",
    "manejo",
    "office",
})

# Minimum number of domain-specific (non-generic) common skills required to
# award 'medium' or 'high' relevance_label.  Matches below this threshold are
# capped at 'low' even if their composite score is high enough for medium/high.
_DOMAIN_SKILL_GATE = 2


def _count_domain_skills(common_skills: List[str]) -> int:
    """Return the number of common skills that are NOT generic/transversal."""
    return sum(
        1 for s in common_skills
        if s.lower() not in _GENERIC_SKILLS
    )


def _label(score: float, n_common: int, *, skills_match: bool = True,
           common_skills: Optional[List[str]] = None) -> str:
    """
    skills_match=True  → standard F1-based labels (high/medium/low/no_match)
    skills_match=False → semantic-only fallback labels (high_semantic/…)

    Gate (Option B): 'medium' and 'high' require at least _DOMAIN_SKILL_GATE
    domain-specific (non-generic) skills in common.  Matches that only share
    generic transversal skills (comunicacion, liderazgo, etc.) are capped at
    'low' regardless of the composite score.
    """
    if not skills_match:
        # Semantic-only path: no skill overlap available
        if score >= 75.0:
            return "high_semantic"
        if score >= 60.0:
            return "medium_semantic"
        if score >= 45.0:
            return "low_semantic"
        return "no_match"
    # Domain-skill gate: count non-generic skills in the common set.
    n_domain = _count_domain_skills(common_skills or [])
    gate_ok = n_domain >= _DOMAIN_SKILL_GATE
    if score >= SCORE_HIGH and n_common >= 2 and gate_ok:
        return "high"
    if score >= SCORE_MEDIUM and n_common >= 1 and gate_ok:
        return "medium"
    if score >= SCORE_LOW and n_common >= 1:
        return "low"
    return "no_match"


# ---------------------------------------------------------------------------
# Explanation builder
# ---------------------------------------------------------------------------

def _explanation(r: "MatchResult") -> str:
    lines = [
        f"Programa: {r.program_name}",
        f"Empleo: {r.job_title} @ {r.company}",
        f"",
        f"CAPA 1 (semántico):  {r.semantic_score:.1f}/100",
        f"CAPA 2 (BM25):       {r.bm25_score:.1f}/100",
        f"CAPA 3 cobertura:    {r.coverage_score:.1f}%  "
        f"(densidad {r.density_score:.1f}%  →  pertinencia F1 {r.pertinence_score:.1f}%)",
        f"Gap microcurrículo:  {r.gap_score:.1f}%  ({len(r.gap_skills)} skills no cubiertos)",
        f"Score final:         {r.final_score:.1f}  [{r.relevance_label}]",
    ]
    if r.common_skills:
        lines.append(f"Skills comunes: {', '.join(r.common_skills[:12])}")
    if r.gap_skills:
        lines.append(f"Gap crítico:    {', '.join(r.gap_skills[:12])}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main matching pipeline
# ---------------------------------------------------------------------------

def run_matching(
    programs: Optional[List[ProgramProfile]] = None,
    jobs: Optional[List[JobProfile]] = None,
    *,
    min_score: float = PERTINENCE_THRESHOLD,
    domain_filter: bool = True,
    batch_size: int = 512,
) -> List[MatchResult]:
    """
    Full 3-layer matching.
    Loads from DB when programs/jobs are None.
    Returns results sorted by final_score descending.
    """
    conn = connect()
    try:
        if programs is None:
            logger.info("Cargando programas desde DB...")
            programs = load_programs(conn)
        if jobs is None:
            logger.info("Cargando empleos desde DB...")
            jobs = load_jobs(conn)
    finally:
        conn.close()

    if not programs or not jobs:
        logger.warning("Sin programas o empleos — nada que procesar.")
        return []

    logger.info("Generando embeddings para %d programas...", len(programs))
    all_texts = [p.text for p in programs] + [j.text for j in jobs]
    prog_vecs = embed_texts([p.text for p in programs], fit_corpus=all_texts)
    for i, p in enumerate(programs):
        p.embedding = prog_vecs[i]

    logger.info("Generando embeddings para %d empleos...", len(jobs))
    for start in range(0, len(jobs), batch_size):
        batch = jobs[start: start + batch_size]
        vecs = embed_texts([j.text for j in batch], fit_corpus=all_texts)
        for i, j in enumerate(batch):
            j.embedding = vecs[i]

    # BM25 corpus: one list of skill tokens per job
    logger.info("Construyendo índice BM25 sobre %d empleos...", len(jobs))
    bm25_corpus = [j.skill_tokens or _tokenize(j.text) for j in jobs]
    bm25_index = _make_bm25(bm25_corpus)

    results: List[MatchResult] = []
    _debug_done = False  # one-shot debug for first program-with-skills × first job
    for prog in programs:
        if prog.embedding is None:
            continue

        # BM25 query = skill tokens of the program's microcurrículo
        bm25_query = prog.skill_tokens or _tokenize(prog.text)
        bm25_scores = _bm25_normalised(bm25_index, bm25_query)

        for j_idx, job in enumerate(jobs):
            # --- Domain filter (OBLIGATORIO) ---
            domain_ok = _domains_compatible(prog.domain, job.domain)
            # Bypass for domain="general" jobs: admit them when they share at least
            # GENERAL_SKILL_BYPASS_MIN skills with the program curriculum.
            # This avoids noise (unrelated jobs whose domain the classifier couldn't
            # determine) while preserving genuinely cross-domain roles that have real
            # skill overlap with the program (e.g. "Director de área" with PM skills).
            # N=2 requires two independent skill signals → strong evidence of relevance
            # without being so strict that thin microcurriculums never get bypass matches.
            _GENERAL_SKILL_BYPASS_MIN = 2
            # Marketing programs require at least one marketing-specific skill
            # in the job before a "general" job is allowed through. This blocks
            # B2B/BI/docente jobs whose only overlap is generic terms like
            # "comunicacion" or "excel".
            _MKT_REQUIRED_SKILLS: frozenset = frozenset({
                "seo", "sem", "community manager", "social media", "branding",
                "copywriting", "marketing de contenidos", "content marketing",
                "email marketing", "e-commerce", "ecommerce", "hubspot", "shopify",
                "wordpress", "publicidad digital", "performance marketing",
                "embudo de conversion", "marketing digital", "mercadeo",
                "google ads", "meta ads", "google analytics", "paid media",
                "paid social", "campana digital", "estrategia digital",
                "inbound marketing", "growth hacking", "analistica digital",
                "analitica digital", "analitica web", "social media marketing",
            })
            if domain_filter and not domain_ok and job.domain == "general" and prog.skills and job.skills:
                n_common_quick = len(set(prog.skills) & set(job.skills))
                # For marketing programs, also require at least one marketing keyword
                mkt_gate_ok = True
                if prog.domain == "marketing_commercial":
                    mkt_gate_ok = bool(set(job.skills) & _MKT_REQUIRED_SKILLS)
                if n_common_quick >= _GENERAL_SKILL_BYPASS_MIN and mkt_gate_ok:
                    domain_ok = True
                    logger.debug(
                        "[DOMAIN-BYPASS] prog='%s' ← job='%s' (general, %d skills comunes)",
                        prog.program_name[:40], job.title[:40], n_common_quick,
                    )
            if domain_filter and not domain_ok:
                if not _debug_done and prog.skills:
                    logger.info(
                        "[DEBUG-DOMAIN-BLOCK] prog='%s' domain=%s  job='%s' domain=%s  → BLOQUEADO",
                        prog.program_name[:40], prog.domain, job.title[:40], job.domain,
                    )
                    _debug_done = True
                continue
            if job.embedding is None:
                continue

            # CAPA 1 — semantic
            sem = cosine_sim(prog.embedding, job.embedding) * 100

            # CAPA 2 — BM25
            bm25_norm = float(bm25_scores[j_idx]) * 100

            # CAPA 3 — pertinence (skill overlap F1 blended with density per PERTINENCE_BLEND)
            has_skills = bool(prog.skills) and bool(job.skills)
            if has_skills:
                coverage, density, pertinence_f1, gap_pct, common, gap = _pertinence_scores(
                    prog.skills, job.skills
                )
                if PERTINENCE_BLEND == "mean_f1_density":
                    pertinence = (pertinence_f1 + density) / 2.0
                else:
                    pertinence = pertinence_f1
            else:
                # No skill data on one or both sides — pertinence=0, caps score at SEMANTIC_WEIGHT×100
                coverage = density = pertinence_f1 = pertinence = gap_pct = 0.0
                common: List[str] = []
                gap: List[str] = list(prog.skills)
            # Always apply the same weighted formula: a job with no verified skills
            # tops out at SEMANTIC_WEIGHT×100 (~55) and cannot outscore a job with
            # real skill overlap that adds PERTINENCE_WEIGHT×pertinence on top.
            final = sem * SEMANTIC_WEIGHT + pertinence * PERTINENCE_WEIGHT

            # One-shot debug for first valid pair
            if not _debug_done and prog.skills and j_idx == 0:
                logger.info(
                    "[DEBUG] prog='%s' domain=%s | job='%s' domain=%s",
                    prog.program_name[:40], prog.domain, job.title[:40], job.domain,
                )
                logger.info("[DEBUG] prog.skills[:5] = %s", prog.skills[:5])
                logger.info("[DEBUG] job.skills[:5]  = %s", job.skills[:5])
                logger.info("[DEBUG] common_skills   = %s", common[:5])
                logger.info("[DEBUG] has_skills=%s  coverage=%.1f  density=%.1f  "
                            "pertinence_f1=%.1f  pertinence=%.1f  sem=%.1f  final=%.1f",
                            has_skills, coverage, density, pertinence_f1, pertinence, sem, final)
                _debug_done = True

            label = _label(final, len(common), skills_match=has_skills, common_skills=common)
            if final < min_score and label == "no_match":
                continue

            content_hash = hashlib.md5(
                f"{prog.especializacion_id}|{job.job_id}".encode()
            ).hexdigest()

            r = MatchResult(
                especializacion_id=prog.especializacion_id,
                job_id=job.job_id,
                program_name=prog.program_name,
                job_title=job.title,
                company=job.company,
                semantic_score=round(sem, 2),
                bm25_score=round(bm25_norm, 2),
                coverage_score=round(coverage, 2),
                density_score=round(density, 2),
                pertinence_score=round(pertinence, 2),
                pertinence_f1=round(pertinence_f1, 2),
                gap_score=round(gap_pct, 2),
                final_score=round(final, 2),
                relevance_label=label,
                common_skills=common,
                gap_skills=gap[:20],
                program_skills=prog.skills[:50],
                job_skills=job.skills[:50],
                explanation="",
                content_hash=content_hash,
            )
            r.explanation = _explanation(r)
            results.append(r)

    results.sort(key=lambda r: r.final_score, reverse=True)
    logger.info("Matches generados: %d", len(results))
    return results


# ---------------------------------------------------------------------------
# Persist embeddings (optional cache — uses the production table schema)
# ---------------------------------------------------------------------------

def persist_embeddings(
    programs: List[ProgramProfile],
    jobs: List[JobProfile],
    conn,
    batch_size: int = 100,
) -> None:
    """Cache embeddings to DB using the production microcurriculo_embeddings schema.

    Schema (from 003_enterprise_labor_intelligence_schema.sql):
        microcurriculo_id BIGINT FK → microcurriculos(id)
        entity_type TEXT
        model_name TEXT
        embedding JSONB   ← float list, NOT bytea
        dimensions INTEGER

    Non-critical — errors are logged and swallowed.

    Jobs are committed in batches of `batch_size` so progress is visible in the
    DB during the run and a mid-run failure only loses the current batch.
    """
    model = EMBED_MODEL_NAME
    n_prog = n_job = 0
    try:
        with conn.cursor() as cur:
            for p in programs:
                if p.embedding is None:
                    continue
                # Resolve microcurriculo_id from especializacion_id
                cur.execute(
                    "SELECT id FROM microcurriculos WHERE specialization_id = %s "
                    "ORDER BY id DESC LIMIT 1",
                    (p.especializacion_id,),
                )
                mc_row = cur.fetchone()
                if not mc_row:
                    continue
                mc_id = mc_row["id"]
                vec = p.embedding.astype(np.float32).tolist()
                cur.execute("""
                    INSERT INTO microcurriculo_embeddings
                        (microcurriculo_id, entity_type, entity_id,
                         model_name, embedding, dimensions,
                         source_document, confidence_score)
                    VALUES (%s, 'programa', %s, %s, %s::jsonb, %s, 'academic_relevance_engine', 0.9)
                    ON CONFLICT DO NOTHING
                """, (mc_id, str(p.especializacion_id), model,
                      json.dumps(vec), len(vec)))
                n_prog += 1

        conn.commit()
        logger.info("Embeddings persistidos: %d programas.", n_prog)

        # job_embeddings: incremental commits every batch_size rows so progress is
        # visible externally and a crash only loses the in-flight batch.
        # job_id is str in JobProfile but BIGINT in the table — cast explicitly.
        jobs_with_embed = [j for j in jobs if j.embedding is not None]
        total = len(jobs_with_embed)
        n_job_errors = 0

        for batch_start in range(0, total, batch_size):
            batch = jobs_with_embed[batch_start: batch_start + batch_size]
            batch_ok = 0
            with conn.cursor() as cur:
                for j in batch:
                    cur.execute("SAVEPOINT sp_job_embed")
                    try:
                        cur.execute("""
                            INSERT INTO job_embeddings
                                (job_id, embedding_scope, model_version, embedding_vector)
                            VALUES (%s::bigint, %s, %s, %s::jsonb)
                            ON CONFLICT (job_id, embedding_scope, model_version) DO UPDATE
                                SET embedding_vector     = EXCLUDED.embedding_vector,
                                    embedding_created_at = now()
                        """, (j.job_id, "jobs", model,
                              json.dumps(j.embedding.astype(np.float32).tolist())))
                        cur.execute("RELEASE SAVEPOINT sp_job_embed")
                        batch_ok += 1
                    except Exception as exc:
                        cur.execute("ROLLBACK TO SAVEPOINT sp_job_embed")
                        cur.execute("RELEASE SAVEPOINT sp_job_embed")
                        logger.debug("persist_embeddings: job %s error: %s", j.job_id, exc)
                        n_job_errors += 1

            conn.commit()
            n_job += batch_ok
            logger.info(
                "Progreso: %d/%d empleos (%d insertados, %d errores acumulados)",
                min(batch_start + len(batch), total), total, n_job, n_job_errors,
            )

        if n_job_errors:
            logger.warning("persist_embeddings: %d empleos fallaron al persistir", n_job_errors)
        logger.info("Embeddings persistidos: %d programas, %d empleos.", n_prog, n_job)
    except Exception as exc:
        logger.warning("persist_embeddings: error (no crítico): %s", exc)
        conn.rollback()


# ---------------------------------------------------------------------------
# Persist matches
# ---------------------------------------------------------------------------

def _ensure_run(conn, dataset_version: str = "hybrid_v2") -> int:
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO ml_training_runs
                (run_name, task_name, dataset_version, notes)
            VALUES (
                'academic_relevance_engine',
                'program_job_match',
                %s,
                'Motor 3 capas: all-MiniLM-L6-v2 + BM25 + pertinencia F1'
            )
            ON CONFLICT (task_name, dataset_version) DO UPDATE
                SET run_name = EXCLUDED.run_name
            RETURNING id
        """, (dataset_version,))
        conn.commit()
        return cur.fetchone()["id"]


_LABEL_TO_DB: Dict[str, str] = {
    "high":             "high",
    "medium":           "medium",
    "low":              "low",
    "no_match":         "no_match",
    "high_semantic":    "high",
    "medium_semantic":  "medium",
    "low_semantic":     "low",
}


def _db_label(label: str) -> str:
    """Map internal relevance labels to the values accepted by the DB check constraint."""
    return _LABEL_TO_DB.get(label, "low")


def _upsert_program_doc(cur, run_id: int, r: "MatchResult") -> int:
    """Get or create a minimal ml_program_documents row, return its id."""
    ext_id = str(r.especializacion_id)
    cur.execute(
        "SELECT id FROM ml_program_documents WHERE run_id = %s AND external_program_id = %s",
        (run_id, ext_id),
    )
    row = cur.fetchone()
    if row:
        return row["id"]
    norm = _normalize(r.program_name)
    chash = hashlib.md5(f"{run_id}:{ext_id}".encode()).hexdigest()
    cur.execute("""
        INSERT INTO ml_program_documents
            (run_id, external_program_id, program_name, normalized_text, content_hash)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (run_id, external_program_id) DO UPDATE SET program_name = EXCLUDED.program_name
        RETURNING id
    """, (run_id, ext_id, r.program_name, norm, chash))
    return cur.fetchone()["id"]


def _upsert_job_doc(cur, run_id: int, r: "MatchResult") -> int:
    """Get or create a minimal ml_job_documents row, return its id."""
    ext_id = str(r.job_id)
    cur.execute(
        "SELECT id FROM ml_job_documents WHERE run_id = %s AND external_job_id = %s",
        (run_id, ext_id),
    )
    row = cur.fetchone()
    if row:
        return row["id"]
    norm = _normalize(r.job_title)
    chash = hashlib.md5(f"{run_id}:{ext_id}".encode()).hexdigest()
    cur.execute("""
        INSERT INTO ml_job_documents
            (run_id, external_job_id, title, company, normalized_text, content_hash)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (run_id, external_job_id) DO UPDATE SET title = EXCLUDED.title
        RETURNING id
    """, (run_id, ext_id, r.job_title, r.company, norm, chash))
    return cur.fetchone()["id"]


def save_matches(results: List[MatchResult], run_id: int, conn) -> int:
    """Persist matches to ml_program_job_matches.

    Creates minimal stub rows in ml_program_documents / ml_job_documents when
    they don't exist yet (required by FK constraints).
    Errors are raised so the caller can decide whether to rollback.
    """
    saved = 0
    with conn.cursor() as cur:
        for r in results:
            prog_doc_id = _upsert_program_doc(cur, run_id, r)
            job_doc_id = _upsert_job_doc(cur, run_id, r)
            raw_features = {
                "semantic_score": r.semantic_score,
                "bm25_score": r.bm25_score,
                "coverage_score": r.coverage_score,
                "density_score": r.density_score,
                "pertinence_score": r.pertinence_score,
                "gap_score": r.gap_score,
                # pertinence_f1: F1(coverage, density) before blending; audit only
                "pertinence_f1": r.pertinence_f1,
            }
            cur.execute("""
                INSERT INTO ml_program_job_matches (
                    run_id, program_document_id, job_document_id,
                    especializacion_id, empleo_id,
                    program_name, job_title, company,
                    match_method, model_name,
                    score_match, relevance_label,
                    role_alignment, skill_overlap_score, job_skill_density,
                    skills_en_comun, skills_faltantes, skills_programa, skills_empleo,
                    explanation, content_hash, raw_features
                ) VALUES (
                    %(run_id)s, %(prog_doc_id)s, %(job_doc_id)s,
                    %(especializacion_id)s, %(job_id)s,
                    %(program_name)s, %(job_title)s, %(company)s,
                    'hybrid_v2', %(model_name)s,
                    %(final_score)s, %(relevance_label)s,
                    %(semantic_score)s, %(pertinence_score)s, %(density_score)s,
                    %(skills_en_comun)s::jsonb, %(skills_faltantes)s::jsonb,
                    %(skills_programa)s::jsonb, %(skills_empleo)s::jsonb,
                    %(explanation)s, %(content_hash)s, %(raw_features)s::jsonb
                )
                ON CONFLICT (especializacion_id, empleo_id, match_method)
                DO UPDATE SET
                    -- audit columns: track which run produced the latest score
                    run_id              = EXCLUDED.run_id,
                    program_document_id = EXCLUDED.program_document_id,
                    job_document_id     = EXCLUDED.job_document_id,
                    -- always refresh everything from the current run
                    program_name        = EXCLUDED.program_name,
                    job_title           = EXCLUDED.job_title,
                    company             = EXCLUDED.company,
                    model_name          = EXCLUDED.model_name,
                    score_match         = EXCLUDED.score_match,
                    relevance_label     = EXCLUDED.relevance_label,
                    role_alignment      = EXCLUDED.role_alignment,
                    skill_overlap_score = EXCLUDED.skill_overlap_score,
                    job_skill_density   = EXCLUDED.job_skill_density,
                    skills_en_comun     = EXCLUDED.skills_en_comun,
                    skills_faltantes    = EXCLUDED.skills_faltantes,
                    skills_programa     = EXCLUDED.skills_programa,
                    skills_empleo       = EXCLUDED.skills_empleo,
                    explanation         = EXCLUDED.explanation,
                    content_hash        = EXCLUDED.content_hash,
                    raw_features        = EXCLUDED.raw_features,
                    updated_at          = now()
            """, {
                "run_id": run_id,
                "prog_doc_id": prog_doc_id,
                "job_doc_id": job_doc_id,
                "especializacion_id": r.especializacion_id,
                "job_id": r.job_id,
                "program_name": r.program_name,
                "job_title": r.job_title,
                "company": r.company,
                "model_name": f"{EMBED_MODEL_NAME}+BM25",
                "final_score": r.final_score,
                "relevance_label": _db_label(r.relevance_label),
                "semantic_score": r.semantic_score,
                "pertinence_score": r.pertinence_score,
                "density_score": r.density_score,
                "skills_en_comun": json.dumps(r.common_skills),
                "skills_faltantes": json.dumps(r.gap_skills),
                "skills_programa": json.dumps(r.program_skills),
                "skills_empleo": json.dumps(r.job_skills),
                "explanation": r.explanation,
                "content_hash": r.content_hash,
                "raw_features": json.dumps(raw_features),
            })
            saved += 1
    conn.commit()
    logger.info("save_matches: %d filas guardadas en ml_program_job_matches (run_id=%d).", saved, run_id)
    return saved


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> None:
    import argparse
    from datetime import date

    parser = argparse.ArgumentParser(
        description="Motor de pertinencia académica — 3 capas (sem + BM25 + F1)",
    )
    parser.add_argument("--min-score", type=float, default=PERTINENCE_THRESHOLD,
                        help="Score mínimo para guardar un match (default 65)")
    parser.add_argument("--no-domain-filter", action="store_true",
                        help="Desactivar filtro de dominio obligatorio")
    parser.add_argument("--persist-embeddings", action="store_true",
                        help="Guardar embeddings en tablas microcurriculo_embeddings / job_embeddings")
    parser.add_argument("--dry-run", action="store_true",
                        help="No escribir nada en DB")
    parser.add_argument("--limit-jobs", type=int, default=0,
                        help="Limitar número de empleos procesados (0 = todos)")
    parser.add_argument("--limit-programs", type=int, default=0,
                        help="Limitar número de programas (0 = todos)")
    parser.add_argument("--program-id", type=int, default=0,
                        help="Correr solo para este especializacion_id (0 = todos)")
    parser.add_argument("--batch-size", type=int, default=100,
                        help="Empleos por commit parcial en persist-embeddings (default 100)")
    parser.add_argument("--dataset-version", default="hybrid_v2",
                        help="Versión del dataset para ml_training_runs")
    parser.add_argument("--report", default="outputs/academic_relevance_report.md",
                        help="Ruta del reporte de salida")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    conn = connect()
    try:
        programs = load_programs(conn)
        jobs = load_jobs(conn)
    finally:
        conn.close()

    if args.program_id:
        programs = [p for p in programs if p.especializacion_id == args.program_id]
        if not programs:
            logger.error("No se encontró programa con especializacion_id=%d", args.program_id)
            return 1
    if args.limit_programs:
        programs = programs[: args.limit_programs]
    if args.limit_jobs:
        jobs = jobs[: args.limit_jobs]

    logger.info("Programas: %d  |  Empleos: %d", len(programs), len(jobs))

    results = run_matching(
        programs=programs,
        jobs=jobs,
        min_score=args.min_score,
        domain_filter=not args.no_domain_filter,
    )

    if not args.dry_run and results:
        conn2 = connect()
        try:
            if args.persist_embeddings:
                persist_embeddings(programs, jobs, conn2, batch_size=args.batch_size)
            run_id = _ensure_run(conn2, args.dataset_version)
            saved = save_matches(results, run_id, conn2)
            logger.info("Guardados %d matches en run_id=%d", saved, run_id)
        finally:
            conn2.close()

    # Summary report
    report_path = ROOT_DIR / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {lbl: sum(1 for r in results if r.relevance_label == lbl)
              for lbl in ("high", "medium", "low", "no_match")}
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"# Reporte Motor de Pertinencia Académica\n")
        f.write(f"**Fecha:** {date.today()}  |  **Versión:** {args.dataset_version}\n\n")
        f.write(f"## Configuración\n")
        f.write(f"- Modelo semántico: `{EMBED_MODEL_NAME}` (CPU, fallback TF-IDF)\n")
        f.write(f"- BM25: `rank-bm25` (fallback Python nativo)\n")
        f.write(f"- Pesos: semántico×{SEMANTIC_WEIGHT} + pertinencia×{PERTINENCE_WEIGHT}\n")
        f.write(f"- Umbral mínimo: {args.min_score}%\n")
        f.write(f"- Filtro de dominio: {'sí' if not args.no_domain_filter else 'no'}\n\n")
        f.write(f"## Resumen\n")
        f.write(f"- Programas: {len(programs)}\n")
        f.write(f"- Empleos: {len(jobs)}\n")
        f.write(f"- Matches totales: {len(results)}\n")
        for lbl, cnt in counts.items():
            f.write(f"  - `{lbl}`: {cnt}\n")
        f.write(f"\n## Top 20 matches\n")
        f.write(f"| # | Programa | Empleo | Empresa | Score | Semántico | Pertinencia | Skills comunes | Label |\n")
        f.write(f"|---|---|---|---|---|---|---|---|---|\n")
        for i, r in enumerate(results[:20], 1):
            f.write(
                f"| {i} | {r.program_name[:35]} | {r.job_title[:35]} | {r.company[:20]} "
                f"| {r.final_score:.1f} | {r.semantic_score:.1f} | {r.pertinence_score:.1f} "
                f"| {', '.join(r.common_skills[:4]) or '—'} "
                f"| {r.relevance_label} |\n"
            )
        if results:
            f.write(f"\n## Detalles primer match\n```\n{results[0].explanation}\n```\n")

        # Show ALL low-label matches so quality can be assessed
        low_matches = [r for r in results if r.relevance_label == "low"]
        if low_matches:
            f.write(f"\n## Matches de categoría 'low' ({len(low_matches)} total)\n")
            f.write(f"| Programa | Empleo | Score | Sem | Pert | Skills comunes |\n")
            f.write(f"|---|---|---|---|---|---|\n")
            for r in low_matches:
                f.write(
                    f"| {r.program_name[:35]} | {r.job_title[:35]} "
                    f"| {r.final_score:.1f} | {r.semantic_score:.1f} | {r.pertinence_score:.1f} "
                    f"| {', '.join(r.common_skills[:5]) or '—'} |\n"
                )
            # Also log them to console
            logger.info("=== Matches 'low' (%d) ===", len(low_matches))
            for r in low_matches:
                logger.info("  [low] %.1f  %-40s  ←→  %-40s  comunes=%s",
                            r.final_score, r.program_name[:40], r.job_title[:40],
                            r.common_skills[:3])
    logger.info("Reporte guardado en: %s", report_path)


if __name__ == "__main__":
    main()
