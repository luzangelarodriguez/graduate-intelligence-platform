"""
scripts/run_acquisition.py
--------------------------
Run Playwright scrapers and persist results to PostgreSQL.

Usage:
    python scripts/run_acquisition.py --dry-run
    python scripts/run_acquisition.py --domain data_analytics --limit 5
    python scripts/run_acquisition.py --source elempleo --limit 10

    # All queries, four sources — negocios_internacionales full run:
    python scripts/run_acquisition.py --domain negocios_internacionales \\
        --source elempleo,magneto,computrabajo,indeed_co --all-queries --limit 20

Flags (new):
    --all-queries           Use every available query for each domain instead of the
                            default first 3.  Equivalent to --max-queries <total>.
    --max-queries N         Run up to N queries per domain (default: 3, minimum: 1).
                            --all-queries takes precedence when both are given.
    --source SOURCE[,...]   Comma-separated list of scrapers (default: elempleo).
                            Sources run in sequence; one that fails is logged and
                            skipped — it does not abort the remaining sources.
                            All sources are validated against the known list before
                            any scraping starts.  --dry-run suppresses DB writes
                            for every source.

Known sources:
    elempleo, magneto, magneto_api, computrabajo, indeed_co, occ, torre,
    ticjob, hirelatam, getonbrd, tecnoempleo, spe, remoterocketship, bebee,
    simo_cnsc
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Path bootstrap — allow imports from repo root
# ---------------------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

# ---------------------------------------------------------------------------
# Load .env.local before any backend imports that read env vars
# ---------------------------------------------------------------------------
_env_file = ROOT_DIR / ".env.local"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        if "=" in _line and not _line.startswith("#"):
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Known sources — validated before any scraping starts
# ---------------------------------------------------------------------------
KNOWN_SOURCES: frozenset[str] = frozenset({
    "elempleo", "magneto", "magneto_api", "computrabajo", "indeed_co",
    "occ", "torre", "ticjob", "hirelatam", "getonbrd", "tecnoempleo",
    "spe", "remoterocketship", "bebee", "simo_cnsc",
})

# ---------------------------------------------------------------------------
# Hardcoded fallback queries (used when get_academic_search_intelligence() fails)
# ---------------------------------------------------------------------------
FALLBACK_QUERIES: dict[str, list[str]] = {
    "data_analytics": ["analista de datos", "business intelligence", "power bi"],
    "artificial_intelligence": ["inteligencia artificial", "machine learning", "data scientist"],
    "criminology": [
        "perito judicial",
        "analista forense",
        "psicólogo forense",
        "investigador judicial",
        "oficial cumplimiento",
        "analista inteligencia criminal",
    ],
    "cybersecurity": [
        "analista ciberseguridad",
        "investigador digital",
        "analista riesgo",
    ],
    "technology": ["desarrollador software", "ingeniero de sistemas", "programador"],
    "business": ["analista financiero", "gerente de proyectos", "consultor empresarial"],
    "education": [
        "docente de preescolar",
        "auxiliar pedagógica",
        "docente de primera infancia",
        "maestra jardín infantil",
        "docente de transición",
        "coordinadora de preescolar",
        "tutora de primera infancia",
        "docente educación inicial",
        "licenciada en educación infantil",
        "promotora de desarrollo infantil",
        "agente educativa primera infancia",
        "docente de estimulación temprana",
    ],
    "project_management": [
        "gerente de proyectos",
        "director de proyectos",
        "project manager",
        "coordinador de proyectos",
        "PMO",
        "oficina de proyectos",
        "scrum master",
        "agile coach",
    ],
    "software": [
        "desarrollador de software",
        "desarrollador web",
        "ingeniero de software",
        "programador de aplicaciones",
        "administrador de bases de datos",
        "administrador de sistemas",
        "profesional en redes",
        "ingeniero de telecomunicaciones",
    ],
    "software_engineering": [
        "desarrollador de software",
        "desarrollador web",
        "ingeniero de software",
        "programador de aplicaciones",
        "administrador de bases de datos",
        "administrador de sistemas",
        "profesional en redes",
        "ingeniero de telecomunicaciones",
    ],
    "marketing_commercial": [
        "community manager",
        "especialista SEO",
        "marketing digital",
        "analista de marketing",
        "gerente de marca",
        "e-commerce",
        "paid media",
        "analista de redes sociales",
        "gestor de contenidos digitales",
    ],
    "negocios_internacionales": [
        "analista de comercio exterior",
        "profesional de comercio exterior",
        "auxiliar de comercio exterior",
        "analista de operaciones de comercio exterior",
        "agente de aduanas",
        "analista de importaciones y exportaciones",
        "coordinador de logistica internacional",
        "freight forwarder",
        "trader internacional",
        "ejecutivo de cuenta internacional",
        "analista de negocios internacionales",
        "business development internacional",
        "analista de supply chain",
    ],
    "sst": [
        "coordinador sst",
        "profesional sst",
        "analista sst",
        "inspector de seguridad",
        "tecnico sst",
        "gestor hse",
        "asesor sst",
        "director hse",
        "medico del trabajo",
    ],
    "finanzas": [
        "contador publico",
        "auxiliar contable",
        "analista contable",
        "revisor fiscal",
        "auditor",
        "analista de impuestos",
        "analista de costos",
        "coordinador contable",
        "jefe de contabilidad",
    ],
    "administracion": [
        "administrador de empresas",
        "analista administrativo",
        "coordinador administrativo",
        "jefe administrativo",
        "gerente de operaciones",
        "analista de planeacion",
        "analista de talento humano",
        "coordinador de talento humano",
        "jefe comercial",
        "analista de procesos",
        "gerente de sucursal",
        "asistente de gerencia",
        "emprendimiento",
        "gestión empresarial",
    ],
}

DEFAULT_DOMAINS = ["data_analytics", "artificial_intelligence", "criminology", "cybersecurity", "education", "project_management", "software", "software_engineering", "marketing_commercial", "negocios_internacionales", "sst", "finanzas", "administracion"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def content_hash(job: dict[str, Any]) -> str:
    title = str(job.get("titulo") or job.get("title") or "")
    company = str(job.get("empresa") or job.get("company") or "")
    desc = str(job.get("descripcion") or job.get("description") or "")[:100]
    return hashlib.md5(f"{title}|{company}|{desc}".encode()).hexdigest()


def _get_search_terms_for_domain(domain: str, crawler_plans: dict[str, Any] | None) -> list[str]:
    """Extract Spanish search terms from the intelligence plans, falling back to hardcoded list."""
    # Always use hardcoded terms for domains not covered by the AI planner
    if domain in ("education", "cybersecurity", "marketing_commercial", "administracion"):
        return FALLBACK_QUERIES.get(domain, [])
    if crawler_plans:
        # Try elempleo plan first (Colombian portal with search_terms)
        for source_key in ("elempleo", "computrabajo", "magneto", "occ", "ticjob", "indeed_co"):
            plan = crawler_plans.get(source_key, {})
            if plan:
                terms = plan.get("search_terms") or plan.get("keywords") or []
                if terms:
                    return [str(t) for t in terms if t]
    return FALLBACK_QUERIES.get(domain, ["analista de datos", "business intelligence", "data analyst"])


def validate_sources(source_names: list[str]) -> None:
    """Raise ValueError listing all unknown sources before any scraping starts."""
    unknown = [s for s in source_names if s not in KNOWN_SOURCES]
    if unknown:
        raise ValueError(
            f"Unknown source(s): {unknown!r}. "
            f"Known sources: {sorted(KNOWN_SOURCES)}"
        )


def _introspect_columns(conn) -> tuple[set[str], bool]:
    """Return (jobs_columns, job_skills_exists)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'jobs' AND table_schema = 'public'"
        )
        rows = cur.fetchall()
        jobs_cols: set[str] = set()
        for row in rows:
            if isinstance(row, dict):
                jobs_cols.add(row["column_name"])
            else:
                jobs_cols.add(row[0])

        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_name = 'job_skills' AND table_schema = 'public'"
        )
        row = cur.fetchone()
        count = row["count"] if isinstance(row, dict) else row[0]
        job_skills_exists = int(count) > 0

    return jobs_cols, job_skills_exists


def _existing_hashes(conn) -> set[str]:
    """Load all content_hash values already in the jobs table."""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT content_hash FROM public.jobs WHERE content_hash IS NOT NULL")
            rows = cur.fetchall()
        result: set[str] = set()
        for row in rows:
            h = row["content_hash"] if isinstance(row, dict) else row[0]
            if h:
                result.add(str(h))
        return result
    except Exception as exc:
        logger.warning("Could not load existing hashes: %s", exc)
        return set()


def _build_insert_payload(
    job: dict[str, Any],
    *,
    domain: str,
    query: str,
    cols: set[str],
    job_hash: str,
) -> dict[str, Any]:
    """Build a dict of column→value for inserting into public.jobs."""
    # Field mapping: scraper field → DB column (checks which exists)
    def pick(db_col: str, *scraper_keys: str) -> Any:
        if db_col not in cols:
            return None
        for k in scraper_keys:
            v = job.get(k)
            if v is not None and str(v).strip():
                return str(v).strip()
        return None

    payload: dict[str, Any] = {}

    # Required NOT NULL fields
    title_val = pick("title", "titulo", "title") or pick("titulo", "titulo", "title") or "(sin título)"
    company_val = pick("company", "empresa", "company") or pick("empresa", "empresa", "company") or "(sin empresa)"
    description_val = (
        pick("description", "descripcion", "description")
        or pick("descripcion", "descripcion", "description")
        or ""
    )
    source_val = (
        pick("source", "source", "portal")
        or pick("portal", "portal", "source")
        or "elempleo"
    )
    url_val = pick("source_url", "url", "source_url") or pick("url", "url") or ""

    # Ensure required NOT NULL columns are always set if they exist
    if "title" in cols:
        payload["title"] = title_val
    if "titulo" in cols:
        payload["titulo"] = title_val
    if "company" in cols:
        payload["company"] = company_val
    if "empresa" in cols:
        payload["empresa"] = company_val
    if "description" in cols:
        payload["description"] = description_val
    if "descripcion" in cols:
        payload["descripcion"] = description_val
    if "source" in cols:
        payload["source"] = source_val
    if "portal" in cols:
        payload["portal"] = source_val
    if "source_url" in cols:
        payload["source_url"] = url_val
    if "url" in cols:
        payload["url"] = url_val

    # Optional columns
    location_val = pick("location", "ciudad", "city", "location")
    if "location" in cols and location_val:
        payload["location"] = location_val
    if "ciudad" in cols and location_val:
        payload["ciudad"] = location_val
    if "city" in cols and location_val:
        payload["city"] = location_val

    if "dominio" in cols:
        payload["dominio"] = domain
    if "domain" in cols:
        payload["domain"] = domain

    if "content_hash" in cols:
        payload["content_hash"] = job_hash

    if "fingerprint" in cols:
        # fingerprint = same as content_hash for our purposes
        payload["fingerprint"] = job_hash

    # Named body sections — populated by extended scrapers
    for db_col, scraper_keys in [
        ("responsibilities", ("responsabilidades", "responsibilities")),
        ("requirements",     ("requisitos", "requirements")),
        ("modalidad",        ("modalidad",)),
        ("salario",          ("salario",)),
        ("seniority",        ("seniority",)),
    ]:
        if db_col in cols:
            val = pick(db_col, *scraper_keys)
            if val:
                payload[db_col] = val

    return payload


def _insert_job(conn, payload: dict[str, Any]) -> int | None:
    """Insert one job row, return the new id or None on conflict."""
    cols = list(payload.keys())
    placeholders = ["%s"] * len(cols)
    sql = (
        f"INSERT INTO public.jobs ({', '.join(cols)}) "
        f"VALUES ({', '.join(placeholders)}) "
        f"ON CONFLICT DO NOTHING "
        f"RETURNING id"
    )
    with conn.cursor() as cur:
        cur.execute(sql, [payload[c] for c in cols])
        row = cur.fetchone()
    if row is None:
        return None
    return int(row["id"] if isinstance(row, dict) else row[0])


def _insert_job_skills(conn, job_id: int, skills: list[str]) -> None:
    """Insert rows into public.job_skills for each skill."""
    if not skills or not job_id:
        return
    sql = (
        "INSERT INTO public.job_skills (job_id, canonical_skill, skill_category, skill_family, confidence, evidence_type, source_section) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (job_id, canonical_skill) DO NOTHING"
    )
    with conn.cursor() as cur:
        for skill in skills:
            if skill and str(skill).strip():
                cur.execute(sql, [job_id, str(skill).strip(), "Unknown", "Unknown", 0.5, "job_evidence", "description"])


def _load_scraper(source_name: str):
    """Return the scrape_jobs function for a source, or None on failure."""
    try:
        if source_name == "elempleo":
            from scrapers.sources.elempleo_scraper import scrape_jobs
            return scrape_jobs
        elif source_name == "bebee":
            from scrapers.sources.bebee_scraper import scrape_jobs
            return scrape_jobs
        else:
            import importlib
            mod = importlib.import_module(f"scrapers.sources.{source_name}_scraper")
            return getattr(mod, "scrape_jobs")
    except Exception as exc:
        logger.error("Could not load scraper '%s': %s", source_name, exc)
        return None


# ---------------------------------------------------------------------------
# Main acquisition logic
# ---------------------------------------------------------------------------

def run_acquisition(
    domains: list[str],
    source_names: list[str],
    limit: int,
    dry_run: bool,
    max_queries: int = 3,
) -> dict[str, Any]:
    """Run the full acquisition pipeline.

    source_names are processed in sequence.  A source whose scraper fails to
    load is recorded in the per-source stats and skipped; the remaining sources
    still run.  content_hash deduplication is applied across all sources within
    the same invocation (the existing_hashes set is shared).
    dry_run suppresses DB writes for every source.
    """
    # ------------------------------------------------------------------
    # 1. Get crawler plans from academic intelligence
    # ------------------------------------------------------------------
    crawler_plans_by_domain: dict[str, dict[str, Any]] = {}
    try:
        from graduate_intelligence_platform.backend.app.academic_job_acquisition import (
            get_academic_search_intelligence,
        )
        logger.info("Loading academic search intelligence...")
        intelligence = get_academic_search_intelligence()
        for prog in intelligence.get("programs", []):
            dom = prog.get("domain", "")
            if dom and dom not in crawler_plans_by_domain:
                crawler_plans_by_domain[dom] = prog.get("source_plans", {})
        logger.info("Academic intelligence loaded for domains: %s", list(crawler_plans_by_domain.keys()))
    except Exception as exc:
        logger.warning("get_academic_search_intelligence() failed (%s) — using fallback queries", exc)

    # ------------------------------------------------------------------
    # 2. Connect to DB (unless dry-run)
    # ------------------------------------------------------------------
    conn = None
    jobs_cols: set[str] = set()
    job_skills_exists = False
    # existing_hashes is shared across all sources to deduplicate within the run
    existing_hashes: set[str] = set()

    if not dry_run:
        try:
            from backend.db import get_conn
            conn = get_conn()
            conn.autocommit = False
            jobs_cols, job_skills_exists = _introspect_columns(conn)
            existing_hashes = _existing_hashes(conn)
            logger.info(
                "DB connected. jobs table has %d columns. job_skills exists: %s",
                len(jobs_cols), job_skills_exists,
            )
        except Exception as exc:
            logger.warning("DB connection failed (%s) — switching to dry-run mode", exc)
            dry_run = True

    # ------------------------------------------------------------------
    # 3. Resolve per-domain search terms once (shared across sources)
    # ------------------------------------------------------------------
    domain_terms: dict[str, list[str]] = {}
    for domain in domains:
        all_terms = _get_search_terms_for_domain(
            domain, crawler_plans_by_domain.get(domain)
        )
        domain_terms[domain] = all_terms[:max_queries]

    # ------------------------------------------------------------------
    # 4. Run per source, then per domain
    # ------------------------------------------------------------------
    total_scraped = 0
    total_inserted = 0
    total_duplicates = 0
    total_errors = 0
    by_source: dict[str, Any] = {}

    for source_name in source_names:
        scrape_fn = _load_scraper(source_name)

        source_scraped = 0
        source_new = 0
        source_duplicates = 0
        source_errors = 0
        source_queries_run = 0
        source_load_error: str | None = None

        if scrape_fn is None:
            source_load_error = f"Could not load scraper '{source_name}'"
            logger.error(source_load_error)
            by_source[source_name] = {
                "queries_run": 0,
                "jobs_scraped": 0,
                "jobs_new": 0,
                "jobs_duplicates": 0,
                "errors": 1,
                "error": source_load_error,
            }
            total_errors += 1
            continue

        for domain in domains:
            selected_terms = domain_terms[domain]

            for term in selected_terms:
                source_queries_run += 1
                jobs: list[dict[str, Any]] = []
                try:
                    logger.info(
                        "Scraping source=%s domain=%s query='%s' limit=%d ...",
                        source_name, domain, term, limit,
                    )
                    jobs = scrape_fn(query=term, limit=limit)
                    logger.info("  → %d jobs returned", len(jobs))
                except Exception as exc:
                    logger.error("Scraper error source=%s query='%s': %s", source_name, term, exc)
                    source_errors += 1
                    total_errors += 1
                    continue

                source_scraped += len(jobs)
                total_scraped += len(jobs)

                # Deduplicate: existing_hashes covers DB + already-processed jobs
                # this run (across sources), so duplicates are caught correctly.
                new_jobs: list[tuple[dict[str, Any], str]] = []
                for job in jobs:
                    h = content_hash(job)
                    if h in existing_hashes:
                        source_duplicates += 1
                        total_duplicates += 1
                        continue
                    # Mark as seen immediately so the same hash in a later
                    # source/query within this run is also treated as duplicate.
                    existing_hashes.add(h)
                    new_jobs.append((job, h))

                if dry_run:
                    for job, h in new_jobs:
                        title = job.get("titulo") or job.get("title") or "(no title)"
                        company = job.get("empresa") or job.get("company") or "(no company)"
                        print(
                            f"  [DRY-RUN] Would insert: {title!r} @ {company!r} "
                            f"source={source_name} (hash={h[:8]})"
                        )
                    source_new += len(new_jobs)
                    total_inserted += len(new_jobs)
                    print(
                        f"domain {domain} | source {source_name} | query '{term}' "
                        f"| {len(new_jobs)} new jobs (dry-run)"
                    )
                else:
                    inserted_count = 0
                    for job, h in new_jobs:
                        payload = _build_insert_payload(
                            job,
                            domain=domain,
                            query=term,
                            cols=jobs_cols,
                            job_hash=h,
                        )
                        try:
                            job_id = _insert_job(conn, payload)
                            if job_id is not None:
                                inserted_count += 1
                                if job_skills_exists:
                                    skills = job.get("skills") or []
                                    if skills:
                                        _insert_job_skills(conn, job_id, skills)
                        except Exception as exc:
                            logger.error(
                                "DB insert error source=%s job='%s': %s",
                                source_name,
                                job.get("titulo") or job.get("title"),
                                exc,
                            )
                            source_errors += 1
                            total_errors += 1

                    try:
                        conn.commit()
                    except Exception as exc:
                        logger.error("Commit failed source=%s: %s", source_name, exc)
                        conn.rollback()

                    source_new += inserted_count
                    total_inserted += inserted_count
                    logger.info(
                        "source=%s domain=%s query='%s' | %d inserted",
                        source_name, domain, term, inserted_count,
                    )
                    print(
                        f"domain {domain} | source {source_name} | query '{term}' "
                        f"| {inserted_count} new jobs inserted"
                    )

        by_source[source_name] = {
            "queries_run": source_queries_run,
            "jobs_scraped": source_scraped,
            "jobs_new": source_new,
            "jobs_duplicates": source_duplicates,
            "errors": source_errors,
            "error": None,
        }

    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass

    return {
        "dry_run": dry_run,
        "total_scraped": total_scraped,
        "total_inserted": total_inserted,
        "total_duplicates": total_duplicates,
        "total_errors": total_errors,
        "by_source": by_source,
    }


def _print_source_summary(by_source: dict[str, Any]) -> None:
    """Print a per-source summary table."""
    if not by_source:
        return
    header = f"{'Source':<20} {'Queries':>8} {'Scraped':>8} {'New':>8} {'Dupes':>8} {'Errors':>8}"
    print("\n" + "=" * len(header))
    print("Per-source summary")
    print("=" * len(header))
    print(header)
    print("-" * len(header))
    for src, info in by_source.items():
        err_note = f"  ← {info['error']}" if info.get("error") else ""
        print(
            f"{src:<20} {info['queries_run']:>8} {info['jobs_scraped']:>8} "
            f"{info['jobs_new']:>8} {info['jobs_duplicates']:>8} {info['errors']:>8}"
            f"{err_note}"
        )
    print("=" * len(header))


def write_report(stats: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    mode = "dry-run" if stats["dry_run"] else "live"
    lines = [
        "# Acquisition Run Report",
        f"Date: {now}",
        f"Mode: {mode}",
        "",
        "## Summary",
        f"- Total jobs scraped: {stats['total_scraped']}",
        f"- Total jobs inserted: {stats['total_inserted']}",
        f"- Total duplicates skipped: {stats['total_duplicates']}",
        f"- Errors: {stats['total_errors']}",
        "",
        "## By Source",
    ]
    for src, info in stats.get("by_source", {}).items():
        lines.append(f"### {src}")
        lines.append(f"- Queries run: {info['queries_run']}")
        lines.append(f"- Jobs scraped: {info['jobs_scraped']}")
        lines.append(f"- Jobs new: {info['jobs_new']}")
        lines.append(f"- Duplicates: {info['jobs_duplicates']}")
        lines.append(f"- Errors: {info['errors']}")
        if info.get("error"):
            lines.append(f"- Error detail: {info['error']}")
        lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info("Report written to %s", output_path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Playwright scrapers and persist results to PostgreSQL.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Don't insert to DB, just print what would be inserted",
    )
    parser.add_argument(
        "--domain",
        metavar="DOMAIN",
        default=None,
        help="Only run for this domain (e.g. data_analytics). Default: all domains.",
    )
    parser.add_argument(
        "--source",
        metavar="SOURCE[,SOURCE,...]",
        default="elempleo",
        help=(
            "Comma-separated list of scrapers to use (default: elempleo). "
            "Sources run in sequence; a failed source is skipped, not an abort. "
            "Available: elempleo, magneto, magneto_api, computrabajo, indeed_co, "
            "occ, torre, ticjob, hirelatam, getonbrd, tecnoempleo, spe, "
            "remoterocketship, bebee, simo_cnsc"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        metavar="N",
        help="Max jobs per query (default: 10)",
    )
    parser.add_argument(
        "--all-queries",
        action="store_true",
        default=False,
        help=(
            "Use all available queries for each domain instead of the default first 3. "
            "Takes precedence over --max-queries."
        ),
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        default=3,
        metavar="N",
        help="Maximum number of queries to run per domain (default: 3, minimum: 1).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    # Validate --max-queries
    if args.max_queries < 1:
        print("ERROR: --max-queries must be >= 1", file=sys.stderr)
        sys.exit(1)

    # Parse and validate sources before doing anything
    source_names = [s.strip() for s in args.source.split(",") if s.strip()]
    if not source_names:
        print("ERROR: --source must specify at least one source", file=sys.stderr)
        sys.exit(1)
    try:
        validate_sources(source_names)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    domains = [args.domain] if args.domain else DEFAULT_DOMAINS

    # Resolve effective max_queries
    if args.all_queries:
        # Sentinel: a large number guarantees all terms are used
        max_queries = 10_000
    else:
        max_queries = args.max_queries

    logger.info(
        "Starting acquisition: domains=%s sources=%s limit=%d "
        "max_queries=%s dry_run=%s",
        domains, source_names, args.limit,
        "all" if args.all_queries else max_queries,
        args.dry_run,
    )

    stats = run_acquisition(
        domains=domains,
        source_names=source_names,
        limit=args.limit,
        dry_run=args.dry_run,
        max_queries=max_queries,
    )

    _print_source_summary(stats["by_source"])

    output_path = ROOT_DIR / "outputs" / "acquisition_run_report.md"
    write_report(stats, output_path)

    print("\n=== Acquisition complete ===")
    print(f"Mode       : {'dry-run' if stats['dry_run'] else 'live'}")
    print(f"Scraped    : {stats['total_scraped']}")
    print(f"Inserted   : {stats['total_inserted']}")
    print(f"Duplicates : {stats['total_duplicates']}")
    print(f"Errors     : {stats['total_errors']}")
    print(f"Report     : {output_path}")


if __name__ == "__main__":
    main()
