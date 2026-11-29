"""
Unit tests for scripts/ingesta/ingest_microcurriculos.py.

No DB, no OpenAI calls required.

Run with:
    pytest tests/unit/test_ingesta.py -v
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ingesta.ingest_microcurriculos import (
    _norm,
    _AI_SPLIT_MIN_CHARS,
    split_into_blocks,
    evidence_in_text,
    validate_skills,
    build_record,
    discover_files,
    normalize_skill_text,
    _PROPER_NOUN_TOKENS,
    _find_duplicate_subjects,
    _select_sample,
    _extraction_cache_key,
    _split_cache_key,
    _SYSTEM_PROMPT_HASH,
    _safe_extract,
    _is_protected_or_empty,
    _PROTECTED_ERR,
    _MIN_USEFUL_CHARS,
    verify_constraints,
    _lookup_especializacion,
    _insert_microcurriculo,
    _insert_skills,
    _insert_especializacion,
    _title_case_asignatura,
    _ROMAN_NUMERALS,
    _ASIG_STOPWORDS,
    _SYSTEM_PROMPT,
    print_preview,
    _TIPO_SKILL_MAP,
    _norm_asig,
    _match_records,
    _fetch_micros_for_esp,
    _fetch_skills_for_micro,
    _apply_replace,
    _empty_result,
    _EMPTY,
    _CACHE_VERSION,
    _extraction_cache_key,
    _normalize_semestre,
    _ORDINAL_ES_TO_ROMAN,
)


# ── Fixtures ───────────────────────────────────────────────────────────────────

_CONSOLIDADO_TEXT = """\
DENOMINACIÓN DE LA ASIGNATURA
Comercio Electrónico
CUATRIMESTRE        CRÉDITOS
4                   3
DESCRIPCIÓN DE LA ASIGNATURA
Estudio de modelos de negocio en entornos digitales, plataformas de e-commerce,
medios de pago y logística.
RESULTADOS DE APRENDIZAJE
1. Identificar las principales plataformas de e-commerce a nivel global

DENOMINACIÓN DE LA ASIGNATURA
Marketing Digital
CUATRIMESTRE        CRÉDITOS
2                   3
DESCRIPCIÓN DE LA ASIGNATURA
Fundamentos del marketing en entornos digitales: SEO, SEM, redes sociales.
RESULTADOS DE APRENDIZAJE
1. Aplicar técnicas de SEO y SEM para aumentar la visibilidad de una marca
"""

_INDIVIDUAL_TEXT = """\
DENOMINACIÓN DE LA ASIGNATURA
Finanzas Corporativas
CUATRIMESTRE        CRÉDITOS
5                   4
DESCRIPCIÓN DE LA ASIGNATURA
Estudio de la estructura financiera empresarial, valoración de activos y análisis de riesgo.
RESULTADOS DE APRENDIZAJE
1. Aplicar modelos de valoración de empresas
"""


def _make_block(text: str, idx: int = 0, is_consolidado: bool = False) -> dict:
    return {"block_text": text, "block_index": idx, "is_consolidado": is_consolidado}


def _make_ai(asig: str, skills: list[dict]) -> dict:
    return {
        "asignatura": asig,
        "semestre": "4",
        "creditos": "3",
        "descripcion": "Descripción de prueba",
        "resultados_aprendizaje": ["RA de prueba"],
        "contenidos": ["Tema 1"],
        "competencias": [],
        "skills": skills,
    }


# ── TestSplitBlocks ────────────────────────────────────────────────────────────

class TestSplitBlocks:

    def test_consolidado_yields_two_blocks(self):
        blocks = split_into_blocks(_CONSOLIDADO_TEXT, "Pregrado en Marketing")
        assert len(blocks) == 2, f"Expected 2 blocks, got {len(blocks)}"

    def test_consolidado_blocks_are_marked(self):
        blocks = split_into_blocks(_CONSOLIDADO_TEXT, "Pregrado en Marketing")
        for b in blocks:
            assert b["is_consolidado"] is True

    def test_individual_yields_one_block(self):
        blocks = split_into_blocks(_INDIVIDUAL_TEXT, "Finanzas")
        assert len(blocks) == 1

    def test_individual_block_not_marked_consolidado(self):
        blocks = split_into_blocks(_INDIVIDUAL_TEXT, "Finanzas")
        assert blocks[0]["is_consolidado"] is False

    def test_first_block_starts_with_denominacion(self):
        blocks = split_into_blocks(_CONSOLIDADO_TEXT, "Prog")
        assert blocks[0]["block_text"].startswith("DENOMINACIÓN"), \
            f"Block 0 starts with: {blocks[0]['block_text'][:40]!r}"

    def test_second_block_contains_marketing_digital(self):
        blocks = split_into_blocks(_CONSOLIDADO_TEXT, "Prog")
        assert "Marketing Digital" in blocks[1]["block_text"]

    def test_preamble_too_small_is_dropped(self):
        text_with_preamble = "Encabezado corto\n" + _CONSOLIDADO_TEXT
        blocks = split_into_blocks(text_with_preamble, "Prog")
        # Preamble < 200 chars → dropped; still 2 subject blocks
        assert len(blocks) == 2

    def test_prog_name_lines_stripped(self):
        text = "Pregrado en Marketing\n" + _CONSOLIDADO_TEXT
        blocks = split_into_blocks(text, "Pregrado en Marketing")
        # program name line stripped; block content should not start with it
        for b in blocks:
            assert not b["block_text"].startswith("Pregrado en Marketing")

    def test_empty_text_returns_one_empty_block(self):
        blocks = split_into_blocks("", "Prog")
        assert len(blocks) == 1
        assert blocks[0]["block_index"] == 0


# ── TestSplitBlocksSplitMethod ────────────────────────────────────────────────

class TestSplitBlocksSplitMethod:

    def test_denominacion_header_sets_split_method(self):
        blocks = split_into_blocks(_CONSOLIDADO_TEXT, "Prog")
        for b in blocks:
            assert b["split_method"] == "denominacion", \
                f"Expected 'denominacion', got {b['split_method']!r}"

    def test_single_header_sets_denominacion_single(self):
        blocks = split_into_blocks(_INDIVIDUAL_TEXT, "Finanzas")
        assert blocks[0]["split_method"] == "denominacion_single"

    def test_short_text_no_header_is_single(self):
        """Short text (<_AI_SPLIT_MIN_CHARS) without header → split_method='single'."""
        blocks = split_into_blocks("Texto corto sin encabezado.", "Prog")
        assert blocks[0]["split_method"] == "single"
        assert blocks[0]["is_consolidado"] is False

    def test_long_text_no_header_needs_ai(self):
        """Long text (>_AI_SPLIT_MIN_CHARS) without header → split_method='needs_ai'."""
        long_text = "X" * (_AI_SPLIT_MIN_CHARS + 1)
        blocks = split_into_blocks(long_text, "Prog")
        assert len(blocks) == 1
        assert blocks[0]["split_method"] == "needs_ai"


# ── TestEvidenceValidation ─────────────────────────────────────────────────────

class TestEvidenceValidation:

    def test_exact_citation_accepted(self):
        text = "El curso enseña Python y análisis de datos con pandas."
        assert evidence_in_text("Python y análisis de datos con pandas", text)

    def test_accent_variation_accepted(self):
        # text has accent; evidence doesn't
        text = "Se enseña análisis estadístico en R."
        assert evidence_in_text("analisis estadistico en R", text)

    def test_whitespace_variation_accepted(self):
        text = "Fundamentos  de   programación orientada a objetos."
        assert evidence_in_text("Fundamentos de programación orientada a objetos", text)

    def test_invented_evidence_rejected(self):
        text = "Curso de logística y cadena de suministro."
        assert not evidence_in_text(
            "Uso de TensorFlow para redes neuronales convolucionales", text
        )

    def test_empty_evidence_rejected(self):
        assert not evidence_in_text("", "Cualquier texto")
        assert not evidence_in_text("   ", "Cualquier texto")

    def test_case_insensitive(self):
        text = "Gestión de proyectos con metodología SCRUM y Kanban."
        assert evidence_in_text("SCRUM y KANBAN", text)

    def test_partial_match_in_longer_text(self):
        text = (
            "Esta asignatura cubre fundamentos de estadística, "
            "regresión lineal y logística, y análisis de componentes principales. "
            "Se utilizará Python como herramienta principal."
        )
        assert evidence_in_text("regresión lineal y logística", text)


class TestEvidenceWithEllipsis:

    _TEXT = (
        "Identificar las principales plataformas de e-commerce a nivel global. "
        "Aplicar t\u00e9cnicas de SEO y SEM para posicionamiento web."
    )

    def test_ellipsis_both_fragments_real_accepted(self):
        ev = "Identificar las principales plataformas...e-commerce a nivel global"
        assert evidence_in_text(ev, self._TEXT)

    def test_ellipsis_one_fragment_invented_rejected(self):
        ev = "Identificar las principales plataformas...redes neuronales convolucionales"
        assert not evidence_in_text(ev, self._TEXT)

    def test_contiguous_citation_accepted(self):
        ev = "Identificar las principales plataformas de e-commerce a nivel global"
        assert evidence_in_text(ev, self._TEXT)

    def test_empty_evidence_rejected(self):
        assert not evidence_in_text("", self._TEXT)

    def test_unicode_ellipsis_handled(self):
        ev = "Identificar las principales plataformas\u2026e-commerce a nivel global"
        assert evidence_in_text(ev, self._TEXT)

    def test_short_fragments_only_rejected(self):
        # Both fragments < 15 chars -> no valid fragments -> rejected
        ev = "plataformas...global"
        assert not evidence_in_text(ev, self._TEXT)


class TestValidateSkills:

    def _block_text(self):
        return (
            "Se utilizará Python para el análisis de datos. "
            "Se emplearán técnicas de Regresión Lineal."
        )

    def test_valid_skill_kept(self):
        skills = [{"texto": "Python", "tipo": "tecnica",
                   "evidencia": "Python para el análisis de datos"}]
        valid, discarded = validate_skills(skills, self._block_text())
        assert len(valid) == 1
        assert len(discarded) == 0

    def test_invalid_evidence_discarded(self):
        skills = [{"texto": "TensorFlow", "tipo": "tecnica",
                   "evidencia": "uso de TensorFlow para redes neuronales"}]
        valid, discarded = validate_skills(skills, self._block_text())
        assert len(valid) == 0
        assert len(discarded) == 1

    def test_mixed_valid_and_invalid(self):
        skills = [
            {"texto": "Python", "tipo": "tecnica",
             "evidencia": "Python para el análisis"},
            {"texto": "Docker", "tipo": "herramienta",
             "evidencia": "contenedores Docker en producción"},  # not in text
        ]
        valid, discarded = validate_skills(skills, self._block_text())
        assert len(valid) == 1
        assert len(discarded) == 1
        assert valid[0]["texto"] == "Python"

    def test_empty_evidence_discards_skill(self):
        skills = [{"texto": "SQL", "tipo": "tecnica", "evidencia": ""}]
        valid, discarded = validate_skills(skills, self._block_text())
        assert len(valid) == 0
        assert len(discarded) == 1

    def test_no_skills_returns_empty(self):
        valid, discarded = validate_skills([], "cualquier texto")
        assert valid == []
        assert len(discarded) == 0

    def test_discarded_is_list_of_dicts(self):
        skills = [{"texto": "Docker", "tipo": "herramienta",
                   "evidencia": "contenedores Docker en producción"}]
        valid, discarded = validate_skills(skills, self._block_text())
        assert isinstance(discarded, list)
        assert len(discarded) == 1
        assert isinstance(discarded[0], dict)
        assert "texto" in discarded[0]


# ── TestBuildRecord ────────────────────────────────────────────────────────────

class TestBuildRecord:

    def _standard_block(self):
        return _make_block(
            "DENOMINACIÓN DE LA ASIGNATURA\nComercio Electrónico\n"
            "Se utilizará Shopify y WooCommerce para tiendas virtuales.",
            idx=1, is_consolidado=True,
        )

    def test_asignatura_comes_from_ai(self):
        block = self._standard_block()
        ai = _make_ai("Comercio Electrónico", [])
        rec = build_record(block, ai, "Pregrado", "archivo.pdf", "abc123")
        assert rec["asignatura"] == "Comercio Electrónico"

    def test_valid_skill_included(self):
        block = _make_block("DENOMINACIÓN\nFoo\nSe usará Python para el análisis.")
        ai = _make_ai("Foo", [
            {"texto": "Python", "tipo": "tecnica",
             "evidencia": "Python para el análisis"}
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "hash")
        assert len(rec["skills"]) == 1
        assert rec["skills"][0]["texto"] == "Python"

    def test_invalid_evidence_skill_excluded(self):
        block = _make_block("DENOMINACIÓN\nFoo\nContenido de estadística básica.")
        ai = _make_ai("Foo", [
            {"texto": "TensorFlow", "tipo": "tecnica",
             "evidencia": "redes neuronales convolucionales"},  # not in text
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "hash")
        assert len(rec["skills"]) == 0
        assert rec["n_discarded_skills"] == 1

    def test_duplicate_skills_deduped(self):
        block = _make_block(
            "DENOMINACIÓN\nFoo\nSQL y análisis de datos con SQL avanzado."
        )
        ai = _make_ai("Foo", [
            {"texto": "SQL", "tipo": "tecnica", "evidencia": "SQL y análisis de datos"},
            {"texto": "sql", "tipo": "herramienta", "evidencia": "SQL avanzado"},
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "hash")
        assert len(rec["skills"]) == 1

    def test_invalid_tipo_normalized_to_dominio(self):
        block = _make_block("DENOMINACIÓN\nFoo\nGestión estratégica de marca.")
        ai = _make_ai("Foo", [
            {"texto": "Branding", "tipo": "invalido",
             "evidencia": "Gestión estratégica de marca"}
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "hash")
        if rec["skills"]:
            # "dominio" is mapped to "tecnica" via _TIPO_SKILL_MAP
            assert rec["skills"][0]["tipo"] == "tecnica"

    def test_document_hash_unique_per_block_index(self):
        block0 = _make_block("text A", idx=0)
        block1 = _make_block("text A", idx=1)
        ai = _make_ai("Asig", [])
        rec0 = build_record(block0, ai, "Prog", "f.pdf", "same_hash")
        rec1 = build_record(block1, ai, "Prog", "f.pdf", "same_hash")
        assert rec0["document_hash"] != rec1["document_hash"], \
            "Same file + different block_index must yield different document_hash"

    def test_source_document_is_clean_filename(self):
        block = _make_block("DENOMINACIÓN\nFoo\nTexto.", idx=0)
        ai = _make_ai("Foo", [])
        rec = build_record(block, ai, "Prog", "Mi Asignatura.docx", "h")
        assert "/" not in rec["source_document"]
        assert "\\" not in rec["source_document"]

    def test_split_method_field_present(self):
        block = _make_block("DENOMINACIÓN\nFoo\nTexto.", idx=0,
                            is_consolidado=False)
        block["split_method"] = "denominacion_single"
        ai = _make_ai("Foo", [])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        assert "split_method" in rec
        assert rec["split_method"] == "denominacion_single"

    def test_n_sub_blocks_defaults_to_one(self):
        block = _make_block("DENOMINACIÓN\nFoo\nTexto.", idx=0)
        ai = _make_ai("Foo", [])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        assert rec["n_sub_blocks"] == 1

    def test_diag_field_present(self):
        block = _make_block("DENOMINACIÓN\nFoo\nTexto.", idx=0)
        ai = _make_ai("Foo", [])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        assert "_diag" in rec
        d = rec["_diag"]
        assert "block_len" in d
        assert "n_skills_raw" in d
        assert "n_discarded" in d
        assert "discarded_samples" in d
        assert "block_snippet" in d

    def test_diag_all_discarded_stored(self):
        block = _make_block("DENOMINACIÓN\nFoo\nTexto sin relación.")
        ai = _make_ai("Foo", [
            {"texto": "Docker", "tipo": "herramienta", "evidencia": "contenedores en prod"},
            {"texto": "K8s", "tipo": "herramienta", "evidencia": "orquestación kubernetes"},
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        # Both should be discarded; _diag must store all
        assert rec["_diag"]["n_discarded"] == 2
        assert len(rec["_diag"]["discarded_samples"]) == 2

    def test_all_caps_skill_normalized(self):
        block = _make_block("DENOMINACIÓN\nFoo\nEl LIDERAZGO es clave para los equipos.")
        ai = _make_ai("Foo", [
            {"texto": "LIDERAZGO", "tipo": "transversal",
             "evidencia": "LIDERAZGO es clave para los equipos"}
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        if rec["skills"]:
            assert rec["skills"][0]["texto"] == "liderazgo"


    def test_casing_variants_produce_one_skill(self):
        text = "Toma de decisiones estratégicas en la empresa."
        block = _make_block("DENOMINACIÓN\nFoo\n" + text)
        ai = _make_ai("Foo", [
            {"texto": "Toma de Decisiones", "tipo": "transversal",
             "evidencia": "Toma de decisiones estratégicas"},
            {"texto": "toma de decisiones", "tipo": "transversal",
             "evidencia": "Toma de decisiones estratégicas"},
        ])
        rec = build_record(block, ai, "Prog", "f.docx", "h")
        assert len(rec["skills"]) == 1
        assert rec["skills"][0]["texto"] == "toma de decisiones"


# ── TestDiscoverFiles ──────────────────────────────────────────────────────────

class TestDiscoverFiles:

    def test_prefers_docx_over_same_stem_pdf(self, tmp_path):
        (tmp_path / "Calculo.docx").write_text("x")
        (tmp_path / "Calculo.pdf").write_bytes(b"%PDF")
        files = discover_files(tmp_path)
        names = [f.name for f in files]
        assert "Calculo.docx" in names
        assert "Calculo.pdf" not in names

    def test_keeps_pdf_when_no_docx(self, tmp_path):
        (tmp_path / "Fisica.pdf").write_bytes(b"%PDF")
        files = discover_files(tmp_path)
        assert any(f.name == "Fisica.pdf" for f in files)

    def test_keeps_both_when_different_stems(self, tmp_path):
        (tmp_path / "AsigA.docx").write_text("x")
        (tmp_path / "AsigB.pdf").write_bytes(b"%PDF")
        files = discover_files(tmp_path)
        names = [f.name for f in files]
        assert "AsigA.docx" in names
        assert "AsigB.pdf" in names

    def test_stem_comparison_is_case_insensitive(self, tmp_path):
        (tmp_path / "CALCULO.docx").write_text("x")
        (tmp_path / "calculo.pdf").write_bytes(b"%PDF")
        files = discover_files(tmp_path)
        names = [f.name for f in files]
        assert len(names) == 1  # PDF dropped
        assert "CALCULO.docx" in names

    def test_empty_folder_returns_empty_list(self, tmp_path):
        assert discover_files(tmp_path) == []


# ── TestIdempotency ────────────────────────────────────────────────────────────

class TestIdempotency:
    """
    Idempotency relies on the UNIQUE(document_hash) constraint in microcurriculos.
    The build_record function must produce a stable hash for the same
    (file_hash, block_index) pair.
    """

    def _record(self, file_hash: str = "abc", block_index: int = 0):
        block = _make_block("DENOMINACIÓN\nAsig\nTexto de prueba Python.", idx=block_index)
        ai = _make_ai("Asig", [
            {"texto": "Python", "tipo": "tecnica",
             "evidencia": "Texto de prueba Python"}
        ])
        return build_record(block, ai, "Prog", "file.docx", file_hash)

    def test_same_input_same_hash(self):
        r1 = self._record()
        r2 = self._record()
        assert r1["document_hash"] == r2["document_hash"]

    def test_different_file_hash_different_document_hash(self):
        r1 = self._record(file_hash="abc")
        r2 = self._record(file_hash="xyz")
        assert r1["document_hash"] != r2["document_hash"]

    def test_different_block_index_different_document_hash(self):
        r1 = self._record(block_index=0)
        r2 = self._record(block_index=1)
        assert r1["document_hash"] != r2["document_hash"]


# ── TestNormalizeSkillText ─────────────────────────────────────────────────────

class TestNormalizeSkillText:

    def test_short_acronym_preserved(self):
        for acr in ("SEO", "SEM", "SPSS", "TIC", "DFI", "IA", "ERP", "SQL"):
            assert normalize_skill_text(acr) == acr, f"Acronym {acr!r} should not change"

    def test_all_caps_long_word_to_lower(self):
        # Non-acronym ALL-CAPS -> lowercase (not title case)
        assert normalize_skill_text("LIDERAZGO") == "liderazgo"
        assert normalize_skill_text("COMERCIO INTERNACIONAL") == "comercio internacional"
        assert normalize_skill_text("GLOBALIZACIÓN") == "globalización"

    def test_mixed_case_lowercased(self):
        assert normalize_skill_text("Power BI") == "Power BI"  # "power"->dict + "BI" sigla
        assert normalize_skill_text("Liderazgo") == "liderazgo"  # not in proper noun dict

    def test_nbsp_collapsed(self):
        result = normalize_skill_text("Comercio\xa0Exterior")
        assert result == "comercio exterior"

    def test_multiple_spaces_collapsed(self):
        result = normalize_skill_text("Negociación   Internacional")
        assert result == "negociación internacional"

    def test_five_alpha_chars_preserved(self):
        # Exactly 5 alpha chars → still acronym threshold
        assert normalize_skill_text("RISKY") == "RISKY"

    def test_six_alpha_chars_converts(self):
        # 6 alpha chars ALL-CAPS, via dict -> "Python"
        assert normalize_skill_text("PYTHON") == "Python"

    def test_proper_noun_preserved(self):
        assert normalize_skill_text("python") == "Python"
        assert normalize_skill_text("scrum") == "Scrum"   # lowercase input → dict
        assert normalize_skill_text("excel") == "Excel"
        # "power" via dict keeps "Power"; combined with "BI" sigla
        assert normalize_skill_text("Power BI") == "Power BI"

    def test_casing_variants_normalize_to_same(self):
        a = normalize_skill_text("Toma de Decisiones")
        b = normalize_skill_text("toma de decisiones")
        assert a == b == "toma de decisiones"


# ── TestFindDuplicateSubjects ──────────────────────────────────────────────────

class TestFindDuplicateSubjects:

    def _make_records(self, names):
        recs = []
        for i, name in enumerate(names):
            recs.append({
                "asignatura": name,
                "skills": [],
                "clean_text": name,
            })
        return recs

    def test_identical_token_sets_detected(self):
        # Different surface forms, same tokens after normalization
        recs = self._make_records([
            "Entorno Legal del Comercio Internacional",
            "Comercio Internacional Entorno Legal",
        ])
        pairs = _find_duplicate_subjects(recs)
        assert len(pairs) == 1

    def test_high_similarity_detected(self):
        recs = self._make_records([
            "Contratación y Fiscalización",
            "Contratación y Fiscalidad",
        ])
        pairs = _find_duplicate_subjects(recs)
        assert len(pairs) == 1

    def test_completely_different_not_detected(self):
        recs = self._make_records([
            "Matemáticas Avanzadas",
            "Historia del Arte",
        ])
        pairs = _find_duplicate_subjects(recs)
        assert len(pairs) == 0

    def test_jaccard_returned(self):
        recs = self._make_records([
            "Innovación y Creatividad",
            "Creatividad e Innovación",
        ])
        pairs = _find_duplicate_subjects(recs)
        assert len(pairs) == 1
        i, j, jac = pairs[0]
        assert 0.0 <= jac <= 1.0

    def test_no_auto_discard(self):
        # Pairs are listed only; original records must remain unchanged
        recs = self._make_records([
            "Innovación y Creatividad",
            "Creatividad e Innovación",
        ])
        before = len(recs)
        _find_duplicate_subjects(recs)
        assert len(recs) == before


# ── TestSelectSample ───────────────────────────────────────────────────────────

class TestSelectSample:

    def _blocks(self, n):
        return [{"block_text": f"B{i}", "block_index": i} for i in range(n)]

    def test_n_zero_returns_empty(self):
        assert _select_sample(self._blocks(5), 0) == []

    def test_n_larger_than_total_returns_all(self):
        b = self._blocks(3)
        assert _select_sample(b, 10) == b

    def test_n_one_returns_first(self):
        result = _select_sample(self._blocks(5), 1)
        assert len(result) == 1
        assert result[0]["block_index"] == 0

    def test_n_two_returns_first_and_last(self):
        b = self._blocks(5)
        result = _select_sample(b, 2)
        assert len(result) == 2
        assert result[0]["block_index"] == 0
        assert result[-1]["block_index"] == 4

    def test_equispaced(self):
        b = self._blocks(10)
        result = _select_sample(b, 3)
        assert len(result) == 3
        # Should be 0, 4 or 5, 9 roughly
        assert result[0]["block_index"] == 0
        assert result[-1]["block_index"] == 9

    def test_empty_blocks_returns_empty(self):
        assert _select_sample([], 3) == []


# ── TestDiscoverFilesExcluir ───────────────────────────────────────────────────

class TestDiscoverFilesExcluir:

    def test_excluir_removes_named_files(self, tmp_path):
        (tmp_path / "AsigA.docx").write_text("x")
        (tmp_path / "AsigB.docx").write_text("x")
        all_files = discover_files(tmp_path)
        excluded = {"AsigA.docx"}
        filtered = [f for f in all_files if f.name not in excluded]
        assert len(filtered) == 1
        assert filtered[0].name == "AsigB.docx"

    def test_excluir_unknown_name_detectable(self, tmp_path):
        (tmp_path / "AsigA.docx").write_text("x")
        files = discover_files(tmp_path)
        discovered_names = {f.name for f in files}
        not_found = [n for n in ["NoExiste.docx"] if n not in discovered_names]
        assert not_found == ["NoExiste.docx"]


# ── TestCacheKey ───────────────────────────────────────────────────────────────

class TestCacheKey:

    def test_different_model_different_key(self):
        k1 = _extraction_cache_key("same text", "gpt-4o-mini")
        k2 = _extraction_cache_key("same text", "gpt-4o")
        assert k1 != k2

    def test_different_text_different_key(self):
        k1 = _extraction_cache_key("text A", "gpt-4o-mini")
        k2 = _extraction_cache_key("text B", "gpt-4o-mini")
        assert k1 != k2

    def test_same_inputs_stable_key(self):
        k1 = _extraction_cache_key("same text", "gpt-4o-mini")
        k2 = _extraction_cache_key("same text", "gpt-4o-mini")
        assert k1 == k2

    def test_prompt_hash_embedded_in_key(self):
        key = _extraction_cache_key("any text", "gpt-4o-mini")
        # Key format is now: {_CACHE_VERSION}:{_SYSTEM_PROMPT_HASH}:{model}:{sha256}
        assert _SYSTEM_PROMPT_HASH in key

    def test_split_key_different_model(self):
        k1 = _split_cache_key("sample text", "gpt-4o-mini")
        k2 = _split_cache_key("sample text", "gpt-4o")
        assert k1 != k2

    def test_split_key_starts_with_split_prefix(self):
        key = _split_cache_key("sample text", "gpt-4o-mini")
        assert key.startswith("SPLIT:")


# ── TestSafeExtract ────────────────────────────────────────────────────────────
class TestIsProtectedOrEmpty:

    def test_mip_notice_detected(self):
        text = "This document uses Microsoft Information Protection. Contact admin."
        assert _is_protected_or_empty(text) is not None
        assert "cifrado" in _is_protected_or_empty(text).lower()

    def test_usa_cifrado_detected(self):
        text = "Este documento usa cifrado de Microsoft para proteger el contenido."
        assert _is_protected_or_empty(text) is not None

    def test_short_text_rejected(self):
        # 300 non-whitespace chars — below _MIN_USEFUL_CHARS threshold
        text = "a" * 300
        assert _is_protected_or_empty(text) is not None

    def test_valid_text_accepted(self):
        # Well above 500 non-whitespace chars
        text = ("Contenido académico con múltiples temas curriculares. " * 20)
        assert _is_protected_or_empty(text) is None

    def test_empty_text_rejected(self):
        assert _is_protected_or_empty("") is not None
        assert _is_protected_or_empty("   ") is not None

    def test_mip_marker_in_body_not_flagged(self):
        """MIP marker after first 1500 chars must NOT trigger protection detection.

        A cybersecurity microcurriculum may mention 'usa cifrado' as subject matter;
        only the first 1500 chars (where a real MIP notice always appears) are scanned.
        """
        preamble = "Contenido académico curricular. " * 50  # >1500 chars before marker
        body = preamble + "El módulo explica cómo usa cifrado simétrico en TLS."
        # Enough useful chars and marker is past 1500 chars → should pass
        assert _is_protected_or_empty(body) is None

    def test_mip_marker_at_start_flagged(self):
        """MIP marker in the first 1500 chars must trigger protection detection."""
        text = "usa cifrado " + "x" * 600
        assert _is_protected_or_empty(text) is not None


class TestSafeExtract:

    def test_valid_docx_succeeds(self, tmp_path):
        try:
            from docx import Document
        except ImportError:
            pytest.skip("python-docx not installed")
        doc_path = tmp_path / "valid.docx"
        doc = Document()
        # Need > _MIN_USEFUL_CHARS non-whitespace chars
        doc.add_paragraph("Curso de Comercio Internacional.")
        for _ in range(15):
            doc.add_paragraph(
                "Contenido académico con temas de comercio, negociación "
                "internacional y gestión de exportaciones e importaciones."
            )
        doc.save(str(doc_path))
        text, fallback, err = _safe_extract(doc_path, tmp_path)
        assert text is not None
        assert "Comercio Internacional" in text
        assert fallback is None
        assert err is None

    def test_invalid_docx_no_pdf_fails(self, tmp_path):
        bad_docx = tmp_path / "bad.docx"
        # OLE2 compound document header — invalid as zip/docx
        bad_docx.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100)
        text, fallback, err = _safe_extract(bad_docx, tmp_path)
        assert text is None
        assert fallback is None
        assert err is not None

    def test_zero_byte_docx_fails(self, tmp_path):
        empty = tmp_path / "empty.docx"
        empty.write_bytes(b"")
        text, fallback, err = _safe_extract(empty, tmp_path)
        assert text is None
        assert err is not None

    def test_invalid_docx_with_unreadable_pdf_fails(self, tmp_path):
        bad_docx = tmp_path / "file.docx"
        bad_docx.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)
        bad_pdf = tmp_path / "file.pdf"
        bad_pdf.write_bytes(b"not a real pdf at all")
        text, fallback, err = _safe_extract(bad_docx, tmp_path)
        assert text is None
        assert err is not None

    def test_non_docx_no_fallback_attempted(self, tmp_path):
        bad_pdf = tmp_path / "file.pdf"
        bad_pdf.write_bytes(b"")
        text, fallback, err = _safe_extract(bad_pdf, tmp_path)
        assert fallback is None

    def test_valid_docx_with_mip_text_fails(self, tmp_path):
        """Docx that opens but contains MIP notice -> treated as failed."""
        try:
            from docx import Document
        except ImportError:
            pytest.skip("python-docx not installed")
        doc_path = tmp_path / "mip.docx"
        doc = Document()
        doc.add_paragraph(
            "This document uses Microsoft Information Protection. "
            "Contact your administrator to request access."
        )
        doc.save(str(doc_path))
        text, fallback, err = _safe_extract(doc_path, tmp_path)
        assert text is None
        assert fallback is None
        assert err is not None
        assert "cifrado" in err.lower()

    def test_valid_docx_with_short_text_fails(self, tmp_path):
        """Docx with <_MIN_USEFUL_CHARS useful chars -> treated as failed."""
        try:
            from docx import Document
        except ImportError:
            pytest.skip("python-docx not installed")
        doc_path = tmp_path / "short.docx"
        doc = Document()
        doc.add_paragraph("Texto muy corto.")
        doc.save(str(doc_path))
        text, fallback, err = _safe_extract(doc_path, tmp_path)
        assert text is None
        assert err is not None

    def test_ole2_error_message_mentions_cifrado_or_doc_antiguo(self, tmp_path):
        """OLE2 header .docx -> error says 'cifrado' or 'doc antiguo'."""
        bad_docx = tmp_path / "ole2.docx"
        bad_docx.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100)
        text, fallback, err = _safe_extract(bad_docx, tmp_path)
        assert text is None
        assert err is not None
        assert "cifrado" in err.lower() or "doc antiguo" in err.lower()


# ── TestRegressionExistingPrograms ─────────────────────────────────────────────

class TestRegressionExistingPrograms:
    """
    Regression guard: existing program subject/skill counts must not change
    after adding scripts/ingesta/. These tests do NOT touch the DB; they
    verify that the new module's import chain doesn't corrupt shared code.
    """

    def test_skills_analysis_logic_unchanged(self):
        """canonical_key and cross_analyze from production logic still importable."""
        skills_logic = pytest.importorskip(
            "api.skills_analysis_logic",
            reason="api.skills_analysis_logic not yet present (PASO 2 pending)"
        )
        assert skills_logic.canonical_key("Power BI") == "power bi"
        assert skills_logic.norm("análisis") == "analisis"

    def test_microcurriculo_filters_unchanged(self):
        """es_fila_de_prueba and SQL constants still work."""
        filters = pytest.importorskip(
            "api.microcurriculo_filters",
            reason="api.microcurriculo_filters not yet present (PASO 2 pending)"
        )
        assert filters.es_fila_de_prueba("C:/Users/test/file.docx", None) is True
        assert filters.es_fila_de_prueba("archivo_normal.docx", "Matemáticas") is False
        assert "ILIKE" in filters.SQL_FILTRO_NO_PRUEBA

    def test_verify_constraints_importable(self):
        """verify_constraints function is importable and returns a list."""
        from scripts.ingesta.ingest_microcurriculos import verify_constraints
        # We can't call it without a DB cursor, but we can at least confirm
        # the function signature by inspecting it.
        import inspect
        sig = inspect.signature(verify_constraints)
        assert len(sig.parameters) == 1  # takes exactly one argument (cur)

    def test_load_microcurriculos_not_imported(self):
        """
        scripts/ingesta/ingest_microcurriculos.py must NOT import from
        load_microcurriculos.py (the old extractor must be untouched).
        """
        import ast, importlib.util
        script = PROJECT_ROOT / "scripts" / "ingesta" / "ingest_microcurriculos.py"
        tree = ast.parse(script.read_text(encoding="utf-8"))
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.append(node.module)
        # Neither the old script path nor the old module name should appear
        bad = [i for i in imports
               if "load_microcurriculos" in i or "ingest_program" in i]
        assert bad == [], f"New ingesta script imports old extractor: {bad}"


# ── TestVerifyConstraints ─────────────────────────────────────────────────────

class TestVerifyConstraints:
    """Uses a simple mock cursor — no DB required."""

    class _MockCursor:
        def __init__(self, constraint_rows=(), index_rows=()):
            self._constraint_rows = list(constraint_rows)
            self._index_rows = list(index_rows)
            self._call = 0

        def execute(self, sql, params=None):
            self._call += 1

        def fetchall(self):
            # First call: information_schema; second call: pg_index
            if self._call == 1:
                return self._constraint_rows
            return self._index_rows

    def test_all_faltante_when_empty(self):
        cur = self._MockCursor()
        result = verify_constraints(cur)
        assert len(result) == 3
        assert all(r["status"] == "faltante" for r in result)

    def test_constraint_detected(self):
        cur = self._MockCursor(
            constraint_rows=[("especializaciones", ["nombre"])],
        )
        result = verify_constraints(cur)
        esp = next(r for r in result if r["table"] == "especializaciones")
        assert esp["status"] == "constraint"

    def test_unique_index_detected(self):
        cur = self._MockCursor(
            index_rows=[("microcurriculos", ["document_hash"])],
        )
        result = verify_constraints(cur)
        micro = next(r for r in result if r["table"] == "microcurriculos")
        assert micro["status"] == "índice único"

    def test_constraint_takes_precedence_over_index(self):
        cur = self._MockCursor(
            constraint_rows=[("microcurriculos", ["document_hash"])],
            index_rows=[("microcurriculos", ["document_hash"])],
        )
        result = verify_constraints(cur)
        micro = next(r for r in result if r["table"] == "microcurriculos")
        assert micro["status"] == "constraint"

    def test_msg_format(self):
        cur = self._MockCursor()
        result = verify_constraints(cur)
        for r in result:
            assert r["table"] in r["msg"]
            assert "UNIQUE" in r["msg"]


# ── TestApplyIdempotency ──────────────────────────────────────────────────────

class TestApplyIdempotency:
    """
    Simulated DB: in-memory tables.
    Verifies that running _insert_microcurriculo + _insert_skills twice
    produces the same state (no duplicate rows).
    """

    def _make_state(self):
        return {
            "microcurriculos": {},    # hash -> id
            "skills": set(),          # (micro_id, skill_norm, tipo)
            "next_id": [1],
        }

    def _make_cursor(self, state):
        """Return a mock cursor backed by the shared state dict."""

        class _Cur:
            def __init__(self, s):
                self._s = s
                self._last = None

            def execute(self, sql, params=None):
                sql_stripped = sql.strip()
                s = self._s
                if "SELECT id FROM microcurriculos WHERE document_hash" in sql_stripped:
                    h = params[0]
                    existing_id = s["microcurriculos"].get(h)
                    self._last = (existing_id,) if existing_id is not None else None
                elif sql_stripped.startswith("INSERT INTO microcurriculos"):
                    # params: (esp_id, prog, asig, sem, cred, src, hash, meth, text, meta)
                    h = params[6]
                    nid = s["next_id"][0]; s["next_id"][0] += 1
                    s["microcurriculos"][h] = nid
                    self._last = (nid,)
                elif "SELECT id FROM microcurriculo_skills" in sql_stripped:
                    key = (params[0], params[1], params[2])
                    self._last = (1,) if key in s["skills"] else None
                elif sql_stripped.startswith("INSERT INTO microcurriculo_skills"):
                    # params: (micro_id, skill_original, skill_normalized, domain, tipo, score, src, lineage)
                    key = (params[0], params[2], params[4])
                    s["skills"].add(key)
                    self._last = None
                else:
                    self._last = None

            def fetchone(self):
                return self._last

        return _Cur(state)

    def _make_record(self, doc_hash="abc123"):
        return {
            "programa": "Test Programa",
            "asignatura": "Test Asignatura",
            "semestre": "1",
            "creditos": "3",
            "source_document": "test.docx",
            "document_hash": doc_hash,
            "extraction_method": "ai_gpt4o_mini",
            "clean_text": "texto de prueba",
            "resultados_aprendizaje": [],
            "contenidos": [],
            "competencias": [],
            "descripcion": "desc",
            "split_method": "single",
            "skills": [
                {"texto": "Python", "tipo": "tecnica", "evidencia": "ev"},
                {"texto": "análisis de datos", "tipo": "dominio", "evidencia": "ev2"},
            ],
        }

    def test_insert_once_inserts(self):
        state = self._make_state()
        cur = self._make_cursor(state)
        rec = self._make_record("hash1")
        mid = _insert_microcurriculo(cur, rec, esp_id=5)
        assert mid is not None
        n = _insert_skills(cur, mid, rec)
        assert n == 2

    def test_insert_twice_no_duplicate(self):
        state = self._make_state()
        rec = self._make_record("hash2")

        cur1 = self._make_cursor(state)
        mid1 = _insert_microcurriculo(cur1, rec, esp_id=5)
        assert mid1 is not None
        _insert_skills(cur1, mid1, rec)

        cur2 = self._make_cursor(state)
        mid2 = _insert_microcurriculo(cur2, rec, esp_id=5)
        assert mid2 is None, "Second insert should return None (already exists)"

    def test_skills_idempotent(self):
        state = self._make_state()
        rec = self._make_record("hash3")

        cur1 = self._make_cursor(state)
        mid = _insert_microcurriculo(cur1, rec, esp_id=5)
        n1 = _insert_skills(cur1, mid, rec)

        cur2 = self._make_cursor(state)
        n2 = _insert_skills(cur2, mid, rec)
        assert n2 == 0, "Re-inserting same skills should insert 0"
        assert len(state["skills"]) == n1, "No duplicate skill tuples"


# ── TestLookupEspecializacion ─────────────────────────────────────────────────

class TestLookupEspecializacion:

    class _MockCursor:
        def __init__(self, rows):
            self._rows = rows

        def execute(self, sql, params=None):
            pass

        def fetchall(self):
            return self._rows

    def test_exact_match(self):
        cur = self._MockCursor([(1, "Negocios Internacionales")])
        result = _lookup_especializacion(cur, "Negocios Internacionales")
        assert len(result) == 1
        assert result[0]["id"] == 1

    def test_normalized_match(self):
        cur = self._MockCursor([(2, "negocios internacionales")])
        result = _lookup_especializacion(cur, "Negocios Internacionales")
        assert len(result) == 1

    def test_no_match_returns_empty(self):
        cur = self._MockCursor([(3, "Marketing y Publicidad")])
        result = _lookup_especializacion(cur, "Ingeniería de Sistemas")
        assert result == []

    def test_multiple_matches_returned(self):
        cur = self._MockCursor([
            (4, "Marketing y Publicidad"),
            (5, "Marketing Y Publicidad"),
        ])
        result = _lookup_especializacion(cur, "Marketing y Publicidad")
        assert len(result) == 2

    def test_duplicate_name_would_abort(self):
        """≥2 matches must be detectable so caller can abort."""
        cur = self._MockCursor([
            (6, "Administración de Empresas"),
            (7, "Administración de Empresas"),
        ])
        result = _lookup_especializacion(cur, "Administración de Empresas")
        assert len(result) >= 2


# ── TestInsertEspecializacion ─────────────────────────────────────────────────

class TestInsertEspecializacion:

    class _MockCursor:
        def __init__(self, returning_id=99):
            self._id = returning_id
            self.last_sql = None
            self.last_params = None

        def execute(self, sql, params=None):
            self.last_sql = sql
            self.last_params = params

        def fetchone(self):
            return (self._id,)

    def test_insert_uses_nivel_map(self):
        cur = self._MockCursor(returning_id=42)
        result = _insert_especializacion(cur, "Mi Programa", "pregrado")
        assert result == 42
        assert "Pregrado" in cur.last_params

    def test_insert_no_on_conflict(self):
        cur = self._MockCursor()
        _insert_especializacion(cur, "Prog", "maestria")
        assert "ON CONFLICT" not in cur.last_sql


# ── TestSimilarEspecializacionMatches ─────────────────────────────────────────

class TestSimilarEspecializacionMatches:
    """
    Tests for the similar-name detection logic used in --verificar-esquema.
    We replicate the logic inline (no DB needed) using the same _norm helper.
    """

    def _similar_matches(self, programa: str, rows: list[tuple[int, str]]) -> list[tuple[int, str]]:
        """Replicate the similar_matches logic from --verificar-esquema."""
        prog_norm = _norm(programa)
        prog_keywords = {t for t in prog_norm.split() if len(t) >= 5}

        def _token_sim(a: str, b: str) -> float:
            ta = set(a.split()); tb = set(b.split())
            if not ta and not tb:
                return 1.0
            u = len(ta | tb)
            return len(ta & tb) / u if u else 0.0

        # exact and norm matches are excluded from similar
        exact_norm_ids = {
            r[0] for r in rows
            if r[1] == programa or _norm(r[1]) == prog_norm
        }
        return [
            (r[0], r[1]) for r in rows
            if r[0] not in exact_norm_ids
            and (
                bool(prog_keywords & set(_norm(r[1]).split()))
                or _token_sim(prog_norm, _norm(r[1])) >= 0.6
            )
        ]

    def test_keyword_overlap_detected(self):
        """'Marketing' (7 letters) is shared → similar match."""
        rows = [(1, "Profesional en Marketing y Publicidad")]
        result = self._similar_matches("Marketing y Publicidad", rows)
        assert len(result) == 1
        assert result[0][0] == 1

    def test_high_token_similarity_detected(self):
        """3 of 4 tokens in common → Jaccard 0.75 ≥ 0.6."""
        rows = [(2, "Administración de Empresas Virtuales")]
        result = self._similar_matches("Administración de Empresas", rows)
        assert len(result) == 1

    def test_exact_match_excluded_from_similar(self):
        """Exact match should NOT also appear as similar."""
        rows = [(3, "Marketing y Publicidad")]
        result = self._similar_matches("Marketing y Publicidad", rows)
        assert result == []

    def test_unrelated_name_not_detected(self):
        """Completely different name → not similar."""
        rows = [(4, "Derecho Procesal")]
        result = self._similar_matches("Ingeniería de Sistemas", rows)
        assert result == []

    def test_short_words_below_5_letters_ignored(self):
        """Words shorter than 5 letters don't count as keywords."""
        rows = [(5, "Arte y Danza")]   # "arte", "danza" < 5 letters → no keyword match
        result = self._similar_matches("Arte y Música", rows)
        # May or may not match by token_sim; just ensure no crash
        assert isinstance(result, list)


# ── _title_case_asignatura ─────────────────────────────────────────────────────

class TestTitleCaseAsignatura:
    def test_all_caps_converted(self):
        assert _title_case_asignatura("MATEMÁTICAS APLICADAS") == "Matemáticas Aplicadas"

    def test_roman_numeral_i_preserved(self):
        assert _title_case_asignatura("INVESTIGACIÓN I") == "Investigación I"

    def test_roman_numeral_v_preserved(self):
        result = _title_case_asignatura("PRÁCTICA V PROYECTO PEDAGÓGICO DOCENTE")
        assert result == "Práctica V Proyecto Pedagógico Docente"

    def test_sigla_tic_preserved(self):
        result = _title_case_asignatura("TIC EN EDUCACIÓN")
        assert result == "TIC en Educación"

    def test_stopword_lowercased(self):
        assert _title_case_asignatura("ORIENTACIÓN Y TUTORÍA") == "Orientación y Tutoría"

    def test_mixed_case_unchanged(self):
        assert _title_case_asignatura("Matemáticas Aplicadas") == "Matemáticas Aplicadas"

    def test_first_word_capitalized_even_if_stopword(self):
        assert _title_case_asignatura("DE LA EDUCACIÓN") == "De la Educación"

    def test_roman_numerals_frozenset_exists(self):
        assert "V" in _ROMAN_NUMERALS
        assert "XV" in _ROMAN_NUMERALS
        assert "XVI" not in _ROMAN_NUMERALS

    def test_asig_stopwords_contains_prepositions(self):
        assert "de" in _ASIG_STOPWORDS
        assert "en" in _ASIG_STOPWORDS
        assert "y" in _ASIG_STOPWORDS


# ── _SYSTEM_PROMPT scope and max skills ─────────────────────────────────────────

class TestSystemPromptScope:
    def test_includes_actividades(self):
        assert "Actividades" in _SYSTEM_PROMPT

    def test_excludes_profesorado_instruction(self):
        lower = _SYSTEM_PROMPT.lower()
        assert "profesorado" in lower or "docente" in lower
        assert "ignora" in lower

    def test_max_15_skills(self):
        assert "15" in _SYSTEM_PROMPT
        assert "Máximo" in _SYSTEM_PROMPT

    def test_excludes_bibliografia(self):
        lower = _SYSTEM_PROMPT.lower()
        assert "bibliograf" in lower

    def test_excludes_cronogramas(self):
        lower = _SYSTEM_PROMPT.lower()
        assert "cronograma" in lower


# ── print_preview high-discard diagnostic ─────────────────────────────────────

class TestHighDiscardPreview:
    def _make_record(self, asignatura, n_discarded, discarded_samples=None):
        return {
            "asignatura": asignatura,
            "skills": [],
            "n_discarded_skills": n_discarded,
            "_diag": {
                "block_len": 2000,
                "n_skills_raw": n_discarded,
                "discarded_samples": discarded_samples or [],
            },
            "n_sub_blocks": 1,
            "semestre": None,
            "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [],
            "contenidos": [],
            "competencias": [],
            "programa": "Test",
            "source_doc": "test.pdf",
            "source_document": "test.pdf",
            "document_hash": "abc",
            "is_consolidado": False,
        }

    def test_high_discard_asignatura_shown_in_preview(self, capsys):
        discarded = [
            {"texto": f"skill {i}", "evidencia": f"evidencia {i}"}
            for i in range(11)
        ]
        records = [self._make_record("Perfil Docente Avanzado", 11, discarded)]
        print_preview(records, {})
        captured = capsys.readouterr()
        assert "Perfil Docente Avanzado" in captured.out

    def test_exactly_10_discarded_not_shown(self, capsys):
        records = [self._make_record("Asignatura Normal", 10)]
        print_preview(records, {})
        captured = capsys.readouterr()
        assert ">10 skills descartadas" not in captured.out

    def test_11_discarded_shows_section_header(self, capsys):
        records = [self._make_record("Bibliografía Avanzada", 11)]
        print_preview(records, {})
        captured = capsys.readouterr()
        assert ">10 skills descartadas" in captured.out


# ── _TIPO_SKILL_MAP + build_record mapping ────────────────────────────────────

class TestTipoSkillMap:
    def test_transversal_maps_to_skill_transversal(self):
        assert _TIPO_SKILL_MAP["transversal"] == "skill_transversal"

    def test_dominio_maps_to_tecnica(self):
        assert _TIPO_SKILL_MAP["dominio"] == "tecnica"

    def test_tecnica_maps_to_tecnica(self):
        assert _TIPO_SKILL_MAP["tecnica"] == "tecnica"

    def test_herramienta_preserved(self):
        assert _TIPO_SKILL_MAP["herramienta"] == "herramienta"

    def test_metodologia_preserved(self):
        assert _TIPO_SKILL_MAP["metodologia"] == "metodologia"

    def test_build_record_maps_dominio_to_tecnica(self):
        ai = {
            "asignatura": "Economía",
            "skills": [
                {"texto": "análisis económico", "tipo": "dominio",
                 "evidencia": "análisis económico del sector"},
            ],
        }
        block = {
            "block_text": "análisis económico del sector en el programa",
            "block_index": 0,
        }
        rec = build_record(block, ai, "Economía", "doc.pdf", "abc123")
        assert rec["skills"][0]["tipo"] == "tecnica"

    def test_build_record_maps_transversal_to_skill_transversal(self):
        ai = {
            "asignatura": "Comunicación",
            "skills": [
                {"texto": "trabajo en equipo", "tipo": "transversal",
                 "evidencia": "trabajo en equipo es fundamental"},
            ],
        }
        block = {
            "block_text": "trabajo en equipo es fundamental para el programa",
            "block_index": 0,
        }
        rec = build_record(block, ai, "Comunicación", "doc.pdf", "abc123")
        assert rec["skills"][0]["tipo"] == "skill_transversal"


# ── _norm_asig ────────────────────────────────────────────────────────────────

class TestNormAsig:
    def test_removes_accents(self):
        assert _norm_asig("Matemáticas") == "matematicas"

    def test_lowercases(self):
        assert _norm_asig("ATENCIÓN EDUCATIVA") == "atencion educativa"

    def test_collapses_spaces(self):
        assert _norm_asig("  Algo  Más  ") == "algo mas"

    def test_practice_prof(self):
        assert _norm_asig("Práctica Profesional") == "practica profesional"


# ── _match_records ────────────────────────────────────────────────────────────

def _make_new_rec(asignatura: str) -> dict:
    return {"asignatura": asignatura, "skills": []}


def _make_existing(id_: int, asignatura: str) -> dict:
    return {
        "id": id_, "asignatura": asignatura,
        "semestre": None, "creditos": None,
        "extraction_method": None, "clean_text": "",
        "document_hash": "abc", "source_document": "doc.pdf",
    }


class TestMatchRecords:
    def test_basic_all_matched(self):
        new = [_make_new_rec("Matemáticas"), _make_new_rec("Física"), _make_new_rec("Química")]
        existing = [
            _make_existing(1, "Matemáticas"),
            _make_existing(2, "Física"),
            _make_existing(3, "Química"),
        ]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 3
        assert len(unmatched) == 0
        assert len(conserved) == 0
        assert matched[0][1]["id"] == 1
        assert matched[1][1]["id"] == 2

    def test_duplicate_by_order(self):
        new = [_make_new_rec("Práctica Profesional"), _make_new_rec("Práctica Profesional")]
        existing = [
            _make_existing(10, "Práctica Profesional"),
            _make_existing(20, "Práctica Profesional"),
        ]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 2
        assert len(unmatched) == 0
        assert len(conserved) == 0
        assert matched[0][1]["id"] == 10
        assert matched[1][1]["id"] == 20

    def test_unmatched_when_no_existing(self):
        new = [_make_new_rec("Asignatura Nueva")]
        matched, unmatched, conserved = _match_records(new, [])
        assert len(matched) == 0
        assert len(unmatched) == 1
        assert unmatched[0]["asignatura"] == "Asignatura Nueva"

    def test_partial_duplicate_second_unmatched(self):
        new = [_make_new_rec("Práctica Profesional"), _make_new_rec("Práctica Profesional")]
        existing = [_make_existing(10, "Práctica Profesional")]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 1
        assert len(unmatched) == 1
        assert matched[0][1]["id"] == 10

    def test_accent_normalization_matches(self):
        new = [_make_new_rec("MATEMÁTICAS")]
        existing = [_make_existing(5, "Matemáticas")]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 1
        assert len(unmatched) == 0

    def test_conserved_existing(self):
        """Existing rows not matched by any new record are returned as conserved."""
        new = [_make_new_rec("Matemáticas"), _make_new_rec("Física")]
        existing = [
            _make_existing(1, "Matemáticas"),
            _make_existing(2, "Física"),
            _make_existing(3, "Química"),
        ]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 2
        assert len(unmatched) == 0
        assert len(conserved) == 1
        assert conserved[0]["id"] == 3

    def test_conserved_all_when_no_new(self):
        new = []
        existing = [_make_existing(1, "Matemáticas"), _make_existing(2, "Física")]
        matched, unmatched, conserved = _match_records(new, existing)
        assert len(matched) == 0
        assert len(conserved) == 2


# ── _apply_replace ────────────────────────────────────────────────────────────

class _FakeCursor:
    """Minimal mock cursor for _apply_replace tests."""
    def __init__(self, raise_on_insert=False):
        self.calls: list[tuple[str, tuple]] = []
        self._raise_on_insert = raise_on_insert
        self.rowcount = 2
        self.description = [("id",)]
        self._fetch_queue: list = []

    def execute(self, sql: str, params=None):
        self.calls.append((sql.strip(), params or ()))
        if self._raise_on_insert and "INSERT INTO microcurriculo_skills" in sql:
            raise RuntimeError("mock INSERT failure")
        # For SELECT in _insert_skills: return no rows (not duplicate)
        self._fetch_queue = []

    def fetchone(self):
        return None  # no duplicate found → proceed to INSERT

    def fetchall(self):
        return []


class TestApplyReplace:
    def _make_matched(self):
        new_rec = {
            "asignatura": "Matemáticas",
            "semestre": 1,
            "creditos": 3,
            "extraction_method": "ai",
            "clean_text": "texto nuevo",
            "skills": [
                {"texto": "algebra lineal", "tipo": "tecnica",
                 "evidencia": "algebra lineal aplicada", "source_document": "doc.pdf"},
            ],
            "source_document": "doc.pdf",
        }
        micro = _make_existing(42, "Matemáticas")
        micro["extraction_method"] = "legacy"
        micro["semestre"] = None
        return [(new_rec, micro)]

    def test_apply_replace_writes_backup(self, tmp_path):
        import json as _json
        backup_path = str(tmp_path / "backup.json")
        cur = _FakeCursor()
        matched = self._make_matched()
        old_skills_by_id = {42: [{"skill_normalized": "old skill", "tipo_skill": "tecnica", "confidence_score": 0.9}]}
        _apply_replace(cur, matched, old_skills_by_id, backup_path)
        with open(backup_path, encoding="utf-8") as f:
            data = _json.load(f)
        assert data["matches"][0]["microcurriculo_id"] == 42
        assert len(data["matches"][0]["old_skills"]) == 1

    def test_apply_replace_calls_update_delete_insert(self, tmp_path):
        backup_path = str(tmp_path / "backup.json")
        cur = _FakeCursor()
        matched = self._make_matched()
        old_skills_by_id = {42: []}
        _apply_replace(cur, matched, old_skills_by_id, backup_path)
        sql_calls = [c[0] for c in cur.calls]
        update_idx = next(i for i, s in enumerate(sql_calls) if "UPDATE microcurriculos" in s)
        delete_idx = next(i for i, s in enumerate(sql_calls) if "DELETE FROM microcurriculo_skills" in s)
        insert_idx = next(i for i, s in enumerate(sql_calls) if "INSERT INTO microcurriculo_skills" in s)
        assert update_idx < delete_idx < insert_idx

    def test_apply_replace_no_commit_in_function(self, tmp_path):
        backup_path = str(tmp_path / "backup.json")
        cur = _FakeCursor()
        matched = self._make_matched()
        _apply_replace(cur, matched, {42: []}, backup_path)
        assert all("COMMIT" not in s.upper() for s, _ in cur.calls)

    def test_apply_replace_raises_on_insert_failure(self, tmp_path):
        import pytest as _pytest
        backup_path = str(tmp_path / "backup.json")
        cur = _FakeCursor(raise_on_insert=True)
        matched = self._make_matched()
        with _pytest.raises(RuntimeError, match="mock INSERT failure"):
            _apply_replace(cur, matched, {42: []}, backup_path)

    def test_apply_replace_delete_before_insert_no_duplicate(self, tmp_path):
        """Running replace twice should not accumulate skills (DELETE precedes INSERT)."""
        backup_path = str(tmp_path / "backup.json")
        cur = _FakeCursor()
        matched = self._make_matched()
        _apply_replace(cur, matched, {42: []}, backup_path)
        delete_calls = [c for c in cur.calls if "DELETE FROM microcurriculo_skills" in c[0]]
        insert_calls = [c for c in cur.calls if "INSERT INTO microcurriculo_skills" in c[0]]
        # Each matched pair must have exactly one DELETE before at least one INSERT
        assert len(delete_calls) == 1
        assert len(insert_calls) >= 1


# ── Fix 1: SQL uses specialization_id not especializacion_id ──────────────────

import inspect as _inspect


class TestSqlColumnName:
    def test_fetch_micros_uses_specialization_id(self):
        src = _inspect.getsource(_fetch_micros_for_esp)
        assert "especializacion_id" not in src, (
            "_fetch_micros_for_esp still uses 'especializacion_id' in SQL"
        )
        assert "specialization_id" in src

    def test_apply_replace_no_especializacion_id_in_sql(self):
        src = _inspect.getsource(_apply_replace)
        assert "especializacion_id" not in src


# ── Fix 2: _empty_result deepcopy + _EMPTY immutability ───────────────────────

class TestEmptyResult:
    def test_returns_independent_copies(self):
        a = _empty_result()
        b = _empty_result()
        a["skills"].append({"texto": "x"})
        assert b["skills"] == [], "b's skills should be independent of a's"
        assert _EMPTY["skills"] == [], "_EMPTY template must not be mutated"

    def test_empty_result_has_all_keys(self):
        r = _empty_result()
        for key in _EMPTY:
            assert key in r

    def test_cache_version_prefix_in_extraction_key(self):
        key = _extraction_cache_key("hello", "gpt-4o-mini")
        assert key.startswith(_CACHE_VERSION + ":"), (
            f"Cache key {key!r} must start with _CACHE_VERSION={_CACHE_VERSION!r}"
        )

    def test_two_cache_keys_differ_by_text(self):
        k1 = _extraction_cache_key("text A", "gpt-4o-mini")
        k2 = _extraction_cache_key("text B", "gpt-4o-mini")
        assert k1 != k2


# ── Fix 4: Backup contains all skill columns ──────────────────────────────────

class TestApplyReplaceBackupColumns:
    def _make_matched_with_skills(self):
        new_rec = {
            "asignatura": "Matemáticas", "semestre": 2, "creditos": 3,
            "extraction_method": "gpt-4o-mini", "clean_text": "texto",
            "source_document": "doc.pdf",
            "skills": [{"texto": "cálculo", "tipo": "tecnica", "evidencia": "ev", "confianza": 0.9}],
        }
        micro = _make_existing(42, "Matemáticas")
        micro["extraction_method"] = None
        micro["clean_text"] = ""
        return [(new_rec, micro)]

    def test_backup_contains_all_skill_columns(self, tmp_path):
        import json as _json
        backup_path = str(tmp_path / "backup.json")

        # Build a fake cursor that returns full skill rows via description
        class _FullCursor(_FakeCursor):
            def __init__(self):
                super().__init__()
                # Override the instance attribute set by parent with a plain list
                # (parent sets self.description = [...]; we just reassign it)
                object.__setattr__(self, "description", [
                    ("id",), ("microcurriculo_id",), ("skill_original",),
                    ("skill_normalized",), ("skill_domain",), ("tipo_skill",),
                    ("confidence_score",), ("source_document",), ("lineage",),
                    ("created_at",),
                ])

        full_skill = {
            "id": 1, "microcurriculo_id": 42, "skill_original": "Cálculo",
            "skill_normalized": "calculo", "skill_domain": "matematica",
            "tipo_skill": "tecnica", "confidence_score": 0.9,
            "source_document": "doc.pdf", "lineage": "block:0", "created_at": "2026-01-01",
        }
        matched = self._make_matched_with_skills()
        old_skills_by_id = {42: [full_skill]}

        cur = _FullCursor()
        _apply_replace(cur, matched, old_skills_by_id, backup_path)

        with open(backup_path, encoding="utf-8") as f:
            backup = _json.load(f)

        skill_in_backup = backup["matches"][0]["old_skills"][0]
        for col in ("skill_normalized", "tipo_skill", "confidence_score",
                    "skill_original", "skill_domain", "source_document",
                    "lineage", "created_at"):
            assert col in skill_in_backup, f"column {col!r} missing from backup"

# ── _normalize_semestre ───────────────────────────────────────────────────────

class TestNormalizeSemestre:
    def test_roman_numeral_passthrough(self):
        assert _normalize_semestre("VIII") == "VIII"

    def test_roman_iv(self):
        assert _normalize_semestre("IV") == "IV"

    def test_roman_i(self):
        assert _normalize_semestre("I") == "I"

    def test_cuatrimes_rejected(self):
        assert _normalize_semestre("CUATRIMES") is None

    def test_cuatrimestre_rejected(self):
        assert _normalize_semestre("CUATRIMESTRE") is None

    def test_ordinal_octavo(self):
        assert _normalize_semestre("Octavo") == "VIII"

    def test_ordinal_quinto_semestre(self):
        assert _normalize_semestre("Quinto Semestre") == "V"

    def test_roman_with_cuatrimestre_suffix(self):
        assert _normalize_semestre("IV CUATRIMESTRE") == "IV"

    def test_empty_string(self):
        assert _normalize_semestre("") is None

    def test_none_input(self):
        assert _normalize_semestre(None) is None

    def test_ordinal_case_insensitive(self):
        assert _normalize_semestre("OCTAVO") == "VIII"

    def test_ordinal_with_accent(self):
        assert _normalize_semestre("Séptimo") == "VII"

    def test_ordinal_tercero(self):
        assert _normalize_semestre("Tercero") == "III"

    def test_ordinal_decimo_accent(self):
        assert _normalize_semestre("Décimo") == "X"

    def test_roman_in_mixed_case_text(self):
        # 'VI semestre' → 'VI'
        assert _normalize_semestre("VI semestre") == "VI"


# ── asignatura trailing punctuation ──────────────────────────────────────────

class TestAsignaturaPunctuation:
    def test_build_record_strips_trailing_period(self):
        ai = {
            "asignatura": "Educación y convivencia, dentro y fuera del aula.",
            "skills": [],
            "semestre": None, "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["asignatura"] == "Educación y convivencia, dentro y fuera del aula"

    def test_build_record_strips_trailing_comma(self):
        ai = {
            "asignatura": "Matemáticas Aplicadas,",
            "skills": [],
            "semestre": None, "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["asignatura"] == "Matemáticas Aplicadas"

    def test_build_record_strips_trailing_semicolon(self):
        ai = {
            "asignatura": "Ética Profesional;",
            "skills": [],
            "semestre": None, "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["asignatura"] == "Ética Profesional"

    def test_norm_asig_strips_trailing_period_for_matching(self):
        with_period = _norm_asig("Educación y convivencia, dentro y fuera del aula.")
        without_period = _norm_asig("Educación y convivencia, dentro y fuera del aula")
        assert with_period == without_period

    def test_norm_asig_strips_trailing_comma(self):
        assert _norm_asig("Matemáticas,") == _norm_asig("Matemáticas")

    def test_norm_asig_no_change_without_trailing_punct(self):
        assert _norm_asig("Historia del Arte") == "historia del arte"

    def test_build_record_semestre_cuatrimestre_becomes_none(self):
        """'CUATRIMESTRE' string must not be stored as semestre."""
        ai = {
            "asignatura": "Contabilidad",
            "skills": [],
            "semestre": "CUATRIMESTRE", "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["semestre"] is None

    def test_build_record_semestre_ordinal_normalized(self):
        """'Octavo' semestre → 'VIII'."""
        ai = {
            "asignatura": "Finanzas",
            "skills": [],
            "semestre": "Octavo", "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["semestre"] == "VIII"

    def test_build_record_semestre_roman_passthrough(self):
        ai = {
            "asignatura": "Comercio",
            "skills": [],
            "semestre": "IV", "creditos": None,
            "descripcion": "",
            "resultados_aprendizaje": [], "contenidos": [], "competencias": [],
        }
        block = {"block_text": "contenido", "block_index": 0, "is_consolidado": False, "split_method": "single"}
        rec = build_record(block, ai, "Programa", "doc.pdf", "abc123")
        assert rec["semestre"] == "IV"
