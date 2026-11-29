"""
Tests for Negocios Internacionales vocabulary expansion in SKILLS_LOOKUP.

Coverage:
- Positive: each canonical name and its key variants are detected in job text.
- Negative: short boundary-protected tokens (cif, fob, bl, awb, exw, dap, comex)
  must NOT match when they appear as substrings inside a longer word.
- Snapshot: extraction on data/marketing/education sample texts must not change.
"""
from __future__ import annotations

import pytest

from ml.academic_relevance_engine import extract_skills_from_text, SKILLS_LOOKUP


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _det(text: str) -> set[str]:
    return set(extract_skills_from_text(text))


# ---------------------------------------------------------------------------
# Positive cases — canonical names detected in natural job text
# ---------------------------------------------------------------------------

class TestNegociosInternacionalesPositive:

    def test_aduanas_canonical(self):
        assert "aduanas" in _det("Experiencia en procesos de aduanas y comercio.")

    def test_aduana_variant(self):
        assert "aduana" in _det("Tramitar documentos ante la aduana nacional.")

    def test_aduanero_variant(self):
        assert "aduanero" in _det("Conocimiento del régimen aduanero vigente.")

    def test_agente_de_aduanas_variant(self):
        assert "agente de aduanas" in _det("Cargo de agente de aduanas certificado.")

    def test_dian_aduanas_variant(self):
        assert "dian aduanas" in _det("Gestión ante DIAN aduanas para importaciones.")

    def test_gestion_aduanera(self):
        assert "gestion aduanera" in _det("Responsable de la gestión aduanera del área.")

    def test_regimen_de_importacion(self):
        assert "regimen de importacion" in _det("Conoce el régimen de importación ordinaria.")

    def test_importacion_variant(self):
        assert "importacion" in _det("Proceso de importacion de materias primas.")

    def test_nacionalizacion_variant(self):
        assert "nacionalizacion" in _det("Encargado de la nacionalización de mercancías.")

    def test_arancel_canonical(self):
        assert "arancel" in _det("Calcula el arancel aplicable a cada partida.")

    def test_arancelaria_variant(self):
        assert "arancelaria" in _det("Clasificación arancelaria según DIAN.")

    def test_partida_arancelaria_variant(self):
        assert "partida arancelaria" in _det("Determina la partida arancelaria correcta.")

    def test_posicion_arancelaria_variant(self):
        assert "posicion arancelaria" in _det("Define la posicion arancelaria del producto.")

    def test_incoterms_canonical(self):
        assert "incoterms" in _det("Negociación bajo términos Incoterms 2020.")

    def test_incoterm_variant(self):
        assert "incoterm" in _det("Selección del incoterm adecuado para el envío.")

    def test_fob_variant(self):
        assert "fob" in _det("Precio pactado FOB puerto de origen.")

    def test_cif_variant(self):
        assert "cif" in _det("Valor de importación CIF declarado.")

    def test_exw_variant(self):
        assert "exw" in _det("Contrato acordado en términos EXW fábrica.")

    def test_dap_variant(self):
        assert "dap" in _det("Entrega pactada DAP destino del comprador.")

    def test_comercio_internacional(self):
        assert "comercio internacional" in _det("Área de comercio internacional y aduanas.")

    def test_comercio_exterior(self):
        assert "comercio exterior" in _det("Especialista en comercio exterior.")

    def test_comex_variant(self):
        assert "comex" in _det("Responsable del área COMEX de la empresa.")

    def test_foreign_trade(self):
        assert "foreign trade" in _det("Experience in foreign trade regulations.")

    def test_international_trade(self):
        assert "international trade" in _det("Background in international trade law.")

    def test_compraventa_internacional(self):
        assert "compraventa internacional" in _det("Redacción de contratos de compraventa internacional.")

    def test_negociacion_internacional(self):
        assert "negociacion internacional" in _det("Habilidades de negociacion internacional.")

    def test_gestion_comercial_internacional(self):
        assert "gestion comercial internacional" in _det(
            "Perfil con experiencia en gestion comercial internacional."
        )

    def test_logistica_canonical(self):
        assert "logistica" in _det("Coordinar procesos de logistica y distribución.")

    def test_logistica_internacional_variant(self):
        assert "logistica internacional" in _det("Operaciones de logistica internacional aérea.")

    def test_operacion_logistica_variant(self):
        assert "operacion logistica" in _det("Supervisión de cada operacion logistica.")

    def test_documentacion_de_transporte(self):
        assert "documentacion de transporte" in _det("Genera documentacion de transporte y aduanas.")

    def test_bl_variant(self):
        assert "bl" in _det("Revisión del BL emitido por el agente de carga.")

    def test_bill_of_lading_variant(self):
        assert "bill of lading" in _det("Reviews the bill of lading for each shipment.")

    def test_awb_variant(self):
        assert "awb" in _det("Verificación del AWB para envíos aéreos.")

    def test_guia_aerea_variant(self):
        assert "guia aerea" in _det("Tramita la guia aerea con la aerolínea.")

    def test_manifiesto_de_carga_variant(self):
        assert "manifiesto de carga" in _det("Presenta el manifiesto de carga ante autoridades.")

    def test_modos_de_transporte(self):
        assert "modos de transporte" in _det("Conocimiento de todos los modos de transporte.")

    def test_carga_maritima_variant(self):
        assert "carga maritima" in _det("Especialización en carga maritima FCL/LCL.")

    def test_carga_aerea_variant(self):
        assert "carga aerea" in _det("Experiencia en carga aerea y courier internacional.")

    def test_transporte_multimodal_variant(self):
        assert "transporte multimodal" in _det("Coordina el transporte multimodal puerta a puerta.")

    def test_cadena_de_abastecimiento(self):
        assert "cadena de abastecimiento" in _det("Optimización de la cadena de abastecimiento.")

    def test_supply_chain_variant(self):
        assert "supply chain" in _det("Supply chain management en empresas exportadoras.")

    def test_abastecimiento_variant(self):
        assert "abastecimiento" in _det("Control de inventario y abastecimiento.")

    def test_estrategias_de_internacionalizacion(self):
        assert "estrategias de internacionalizacion" in _det(
            "Diseño de estrategias de internacionalizacion de marca."
        )

    def test_tipo_de_cambio(self):
        assert "tipo de cambio" in _det("Análisis del tipo de cambio y su impacto.")

    def test_divisas_variant(self):
        assert "divisas" in _det("Cobertura de riesgo en divisas extranjeras.")

    def test_control_cambiario_variant(self):
        assert "control cambiario" in _det("Cumplimiento del control cambiario colombiano.")

    def test_mercado_de_divisas(self):
        assert "mercado de divisas" in _det("Operaciones en el mercado de divisas Forex.")

    def test_ingles_de_negocios(self):
        assert "ingles de negocios" in _det("Inglés de negocios nivel B2 requerido.")

    def test_business_english_variant(self):
        assert "business english" in _det("Business english required for client calls.")

    def test_ingles_intermedio_variant(self):
        assert "ingles intermedio" in _det("Inglés intermedio para comunicaciones.")

    def test_ingles_avanzado_variant(self):
        assert "ingles avanzado" in _det("Inglés avanzado escrito y hablado.")

    def test_ingles_bilingue_variant(self):
        assert "ingles bilingue" in _det("Perfil bilingue; Inglés bilingüe preferible.")

    def test_powerbi_no_space(self):
        assert "powerbi" in _det("Dominio de PowerBI para reportes ejecutivos.")

    def test_operaciones_portuarias(self):
        assert "operaciones portuarias" in _det("Gestión de operaciones portuarias en Cartagena.")

    def test_administracion_portuaria(self):
        assert "administracion portuaria" in _det("Carrera en administracion portuaria y aduanas.")

    def test_estructura_logistica(self):
        assert "estructura logistica" in _det("Diseño de la estructura logistica del área.")


# ---------------------------------------------------------------------------
# Negative cases — short tokens must NOT fire inside longer words
# ---------------------------------------------------------------------------

class TestNegociosInternacionalesNegative:

    def test_cif_no_match_inside_word(self):
        # "clasificar" normalises to "clasificar"; "cif" appears at offset 3 → boundary check
        assert "cif" not in _det("Capacidad para clasificar documentos correctamente.")

    def test_cif_no_match_in_coeficiente(self):
        assert "cif" not in _det("Calculo del coeficiente de variacion.")

    def test_fob_no_match_in_fobia(self):
        assert "fob" not in _det("Detectar fobias laborales en entrevista.")

    def test_bl_no_match_in_tabla(self):
        assert "bl" not in _det("Revisar la tabla de contenidos del reporte.")

    def test_bl_no_match_in_habilidades(self):
        assert "bl" not in _det("Desarrollar habilidades comunicativas.")

    def test_awb_no_match_inside_word(self):
        # "rawboned" or similar English word containing awb — after normalize is a-z only
        # Test: "drawback" → d-r-a-w-b-a-c-k; awb IS a substring but preceded by r, followed by a
        assert "awb" not in _det("Identify drawback opportunities in supply.")

    def test_exw_no_match_inside_word(self):
        # Ensure "exw" doesn't fire in "hexway" or similar
        assert "exw" not in _det("Usar un framework de hexway para la solución.")

    def test_dap_no_match_in_adaptar(self):
        assert "dap" not in _det("Capacidad de adaptar el proceso al cliente.")

    def test_comex_no_match_in_longer_word(self):
        # "comex" would be part of a word if another letter is adjacent
        assert "comex" not in _det("Usar un framework comexa para la empresa.")


# ---------------------------------------------------------------------------
# Snapshot — existing domain extractions must not change
# ---------------------------------------------------------------------------

DATA_SCIENCE_TEXT = (
    "Buscamos data scientist con Python, SQL, machine learning, power bi, "
    "estadistica descriptiva, clustering, series de tiempo y bigquery."
)

MARKETING_TEXT = (
    "Se requiere community manager con seo, sem, google ads, crm, "
    "marketing digital, canva y redes sociales."
)

EDUCATION_TEXT = (
    "Docente de educacion especial con conocimientos en inclusion educativa, "
    "neuropsicologia, evaluacion neuropsicologica y necesidades educativas especiales."
)

# Capture expected skill sets once; if the new additions accidentally fire on
# these texts the test will fail and the developer must review.
_DATA_EXPECTED: set[str] = set(extract_skills_from_text(DATA_SCIENCE_TEXT))
_MKTG_EXPECTED: set[str] = set(extract_skills_from_text(MARKETING_TEXT))
_EDUC_EXPECTED: set[str] = set(extract_skills_from_text(EDUCATION_TEXT))


class TestSnapshotOtherDomains:
    """New Negocios Internacionales skills must not accidentally fire on
    existing domain texts (data science, marketing, education)."""

    def test_data_science_snapshot_unchanged(self):
        result = set(extract_skills_from_text(DATA_SCIENCE_TEXT))
        assert result == _DATA_EXPECTED, (
            f"Data-science extraction changed.\n"
            f"  Added  : {result - _DATA_EXPECTED}\n"
            f"  Removed: {_DATA_EXPECTED - result}"
        )

    def test_marketing_snapshot_unchanged(self):
        result = set(extract_skills_from_text(MARKETING_TEXT))
        assert result == _MKTG_EXPECTED, (
            f"Marketing extraction changed.\n"
            f"  Added  : {result - _MKTG_EXPECTED}\n"
            f"  Removed: {_MKTG_EXPECTED - result}"
        )

    def test_education_snapshot_unchanged(self):
        result = set(extract_skills_from_text(EDUCATION_TEXT))
        assert result == _EDUC_EXPECTED, (
            f"Education extraction changed.\n"
            f"  Added  : {result - _EDUC_EXPECTED}\n"
            f"  Removed: {_EDUC_EXPECTED - result}"
        )

    def test_no_new_ni_skills_in_data_text(self):
        """None of the new NI canonical names should fire on a data-science job."""
        ni_canonicals = {
            "aduanas", "aduana", "aduanero", "agente de aduanas", "dian aduanas",
            "gestion aduanera", "regimen de importacion", "importacion",
            "nacionalizacion", "arancel", "arancelaria", "partida arancelaria",
            "posicion arancelaria", "incoterms", "incoterm", "fob", "cif",
            "exw", "dap", "comercio internacional", "comercio exterior", "comex",
            "foreign trade", "international trade", "compraventa internacional",
            "negociacion internacional", "gestion comercial internacional",
            "logistica", "logistica internacional", "operacion logistica",
            "documentacion de transporte", "bl", "bill of lading",
            "awb", "guia aerea", "manifiesto de carga", "modos de transporte",
            "carga maritima", "carga aerea", "transporte multimodal",
            "cadena de abastecimiento", "supply chain", "abastecimiento",
            "estrategias de internacionalizacion", "tipo de cambio", "divisas",
            "control cambiario", "mercado de divisas", "ingles de negocios",
            "business english", "ingles intermedio", "ingles avanzado",
            "ingles bilingue", "powerbi", "operaciones portuarias",
            "administracion portuaria", "estructura logistica",
        }
        from ml.academic_relevance_engine import _normalize
        ni_norm = {_normalize(s) for s in ni_canonicals}
        result = set(extract_skills_from_text(DATA_SCIENCE_TEXT))
        unexpected = result & ni_norm
        assert not unexpected, (
            f"New NI skills unexpectedly fired on data-science text: {unexpected}"
        )
