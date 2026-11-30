"""
Tests para la expansión de vocabulario (Negocios Internacionales) en SKILLS_LOOKUP
+ SKILL_ALIASES.

Diseño del extractor:
  - SKILLS_LOOKUP contiene SOLO nombres canónicos del programa.
  - SKILL_ALIASES mapea variante_normalizada → canónico.
  - extract_skills_by_lookup agrega el CANÓNICO, nunca la variante.
  - Variantes cortas (≤5 chars: fob, cif, exw, dap, bl, awb, comex) usan
    límite de palabra para evitar falsos positivos.

Cobertura:
  1. TestAliasesMapToCanonical   — alias en texto → canónico en resultado, alias ausente.
  2. TestCanonicalDirectDetection — canónico en texto → canónico en resultado.
  3. TestWordBoundaryAliases     — tokens cortos NO disparan dentro de palabras largas.
  4. TestSnapshotOtherDomains   — canónicos NI no aparecen en textos de otros dominios.
"""
from __future__ import annotations

import pytest

from ml.academic_relevance_engine import (
    SKILL_ALIASES,
    SKILLS_LOOKUP,
    extract_skills_from_text,
)


def _det(text: str) -> set[str]:
    return set(extract_skills_from_text(text))


# ---------------------------------------------------------------------------
# 1. Alias → canónico (el alias NO debe aparecer en el resultado)
# ---------------------------------------------------------------------------

class TestAliasesMapToCanonical:
    """Alias terms must yield the canonical, never themselves."""

    # aduanas
    def test_aduana_yields_aduanas_not_aduana(self):
        result = _det("Analista de aduana Jr en Bogotá.")
        assert "aduanas" in result
        assert "aduana" not in result

    def test_aduanero_yields_aduanas(self):
        result = _det("Conocimiento del régimen aduanero nacional.")
        assert "aduanas" in result
        assert "aduanero" not in result

    def test_agente_de_aduanas_yields_aduanas(self):
        result = _det("Cargo: agente de aduanas certificado DIAN.")
        assert "aduanas" in result
        assert "agente de aduanas" not in result

    def test_dian_aduanas_yields_aduanas(self):
        result = _det("Gestiones ante DIAN aduanas para importar.")
        assert "aduanas" in result
        assert "dian aduanas" not in result

    # regimen de importacion
    def test_importacion_yields_regimen_de_importacion(self):
        result = _det("Proceso de importacion de materias primas.")
        assert "regimen de importacion" in result
        assert "importacion" not in result

    def test_importaciones_yields_regimen_de_importacion(self):
        result = _det("Gestión de importaciones y exportaciones.")
        assert "regimen de importacion" in result
        assert "importaciones" not in result

    def test_nacionalizacion_yields_regimen_de_importacion(self):
        result = _det("Responsable de la nacionalización de mercancías.")
        assert "regimen de importacion" in result
        assert "nacionalizacion" not in result

    # arancel
    def test_arancelaria_yields_arancel(self):
        result = _det("Clasificación arancelaria según DIAN.")
        assert "arancel" in result
        assert "arancelaria" not in result

    def test_partida_arancelaria_yields_arancel(self):
        result = _det("Determina la partida arancelaria correcta.")
        assert "arancel" in result
        assert "partida arancelaria" not in result

    def test_posicion_arancelaria_yields_arancel(self):
        result = _det("Define la posicion arancelaria del producto.")
        assert "arancel" in result
        assert "posicion arancelaria" not in result

    # incoterms
    def test_incoterm_yields_incoterms(self):
        result = _det("Selección del incoterm adecuado para el envío.")
        assert "incoterms" in result
        assert "incoterm" not in result

    def test_fob_yields_incoterms_not_fob(self):
        result = _det("Precio pactado FOB puerto de origen.")
        assert "incoterms" in result
        assert "fob" not in result

    def test_cif_yields_incoterms_not_cif(self):
        result = _det("Valor de importación CIF declarado en aduana.")
        assert "incoterms" in result
        assert "cif" not in result

    def test_exw_yields_incoterms(self):
        result = _det("Contrato acordado en términos EXW fábrica.")
        assert "incoterms" in result
        assert "exw" not in result

    def test_dap_yields_incoterms(self):
        result = _det("Entrega pactada DAP destino del comprador.")
        assert "incoterms" in result
        assert "dap" not in result

    def test_fob_cif_together_yields_incoterms_once(self):
        """FOB y CIF en el mismo texto → un solo canónico 'incoterms'."""
        result = _det("Conocimiento FOB/CIF es indispensable para el rol.")
        assert "incoterms" in result
        assert "fob" not in result
        assert "cif" not in result

    # comercio internacional
    def test_comercio_exterior_yields_comercio_internacional(self):
        result = _det("Experiencia en comercio exterior requerida.")
        assert "comercio internacional" in result
        assert "comercio exterior" not in result

    def test_comex_yields_comercio_internacional(self):
        result = _det("Responsable del área COMEX de la empresa.")
        assert "comercio internacional" in result
        assert "comex" not in result

    def test_foreign_trade_yields_comercio_internacional(self):
        result = _det("Background in foreign trade regulations.")
        assert "comercio internacional" in result
        assert "foreign trade" not in result

    def test_international_trade_yields_comercio_internacional(self):
        result = _det("Experience in international trade law.")
        assert "comercio internacional" in result
        assert "international trade" not in result

    # logistica
    def test_logistica_internacional_yields_logistica(self):
        result = _det("Operaciones de logistica internacional aérea.")
        assert "logistica" in result
        assert "logistica internacional" not in result

    def test_operacion_logistica_yields_logistica(self):
        result = _det("Supervisión de cada operacion logistica.")
        assert "logistica" in result
        assert "operacion logistica" not in result

    # documentacion de transporte
    def test_bl_yields_documentacion_de_transporte(self):
        result = _det("Revisión del BL emitido por el agente de carga.")
        assert "documentacion de transporte" in result
        assert "bl" not in result

    def test_bill_of_lading_yields_documentacion_de_transporte(self):
        result = _det("Reviews the bill of lading for each shipment.")
        assert "documentacion de transporte" in result
        assert "bill of lading" not in result

    def test_awb_yields_documentacion_de_transporte(self):
        result = _det("Verificación del AWB para envíos aéreos.")
        assert "documentacion de transporte" in result
        assert "awb" not in result

    def test_guia_aerea_yields_documentacion_de_transporte(self):
        result = _det("Tramita la guia aerea con la aerolínea.")
        assert "documentacion de transporte" in result
        assert "guia aerea" not in result

    def test_manifiesto_de_carga_yields_documentacion_de_transporte(self):
        result = _det("Presenta el manifiesto de carga ante autoridades.")
        assert "documentacion de transporte" in result
        assert "manifiesto de carga" not in result

    # modos de transporte
    def test_carga_maritima_yields_modos_de_transporte(self):
        result = _det("Especialización en carga maritima FCL/LCL.")
        assert "modos de transporte" in result
        assert "carga maritima" not in result

    def test_carga_aerea_yields_modos_de_transporte(self):
        result = _det("Experiencia en carga aerea y courier internacional.")
        assert "modos de transporte" in result
        assert "carga aerea" not in result

    def test_transporte_multimodal_yields_modos_de_transporte(self):
        result = _det("Coordina el transporte multimodal puerta a puerta.")
        assert "modos de transporte" in result
        assert "transporte multimodal" not in result

    # cadena de abastecimiento
    def test_supply_chain_yields_cadena_de_abastecimiento(self):
        result = _det("Supply chain management en empresa exportadora.")
        assert "cadena de abastecimiento" in result
        assert "supply chain" not in result

    def test_abastecimiento_yields_cadena_de_abastecimiento(self):
        result = _det("Control de inventario y abastecimiento.")
        assert "cadena de abastecimiento" in result
        assert "abastecimiento" not in result

    # tipo de cambio
    def test_divisas_yields_tipo_de_cambio(self):
        result = _det("Conocimiento en divisas y mercados internacionales.")
        assert "tipo de cambio" in result
        assert "divisas" not in result

    def test_control_cambiario_yields_tipo_de_cambio(self):
        result = _det("Cumplimiento del control cambiario colombiano.")
        assert "tipo de cambio" in result
        assert "control cambiario" not in result

    # ingles de negocios
    def test_business_english_yields_ingles_de_negocios(self):
        result = _det("Business english required for client calls.")
        assert "ingles de negocios" in result
        assert "business english" not in result

    def test_ingles_intermedio_yields_ingles_de_negocios(self):
        result = _det("Inglés intermedio para comunicaciones con proveedores.")
        assert "ingles de negocios" in result
        assert "ingles intermedio" not in result

    def test_ingles_avanzado_yields_ingles_de_negocios(self):
        result = _det("Inglés avanzado escrito y hablado.")
        assert "ingles de negocios" in result
        assert "ingles avanzado" not in result

    def test_ingles_bilingue_yields_ingles_de_negocios(self):
        result = _det("Perfil bilingüe; Inglés bilingue preferible.")
        assert "ingles de negocios" in result
        assert "ingles bilingue" not in result


# ---------------------------------------------------------------------------
# 2. Canónicos detectados directamente en el texto
# ---------------------------------------------------------------------------

class TestCanonicalDirectDetection:
    """Canonical terms appearing verbatim in job text are detected directly."""

    def test_aduanas_direct(self):
        assert "aduanas" in _det("Responsable de gestionar aduanas y comercio.")

    def test_incoterms_direct(self):
        assert "incoterms" in _det("Negociación bajo términos Incoterms 2020.")

    def test_comercio_internacional_direct(self):
        assert "comercio internacional" in _det("Área de comercio internacional y aduanas.")

    def test_logistica_direct(self):
        assert "logistica" in _det("Coordinar procesos de logistica y distribución.")

    def test_tipo_de_cambio_direct(self):
        assert "tipo de cambio" in _det("Análisis del tipo de cambio y su impacto.")

    def test_cadena_de_abastecimiento_direct(self):
        assert "cadena de abastecimiento" in _det("Optimización de la cadena de abastecimiento.")

    def test_documentacion_de_transporte_direct(self):
        assert "documentacion de transporte" in _det("Genera documentacion de transporte.")

    def test_modos_de_transporte_direct(self):
        assert "modos de transporte" in _det("Conocimiento de todos los modos de transporte.")

    def test_arancel_direct(self):
        assert "arancel" in _det("Calcula el arancel aplicable a cada partida.")

    def test_regimen_de_importacion_direct(self):
        assert "regimen de importacion" in _det("Conoce el régimen de importación ordinaria.")

    def test_ingles_de_negocios_direct(self):
        assert "ingles de negocios" in _det("Inglés de negocios nivel B2 requerido.")

    def test_powerbi_direct(self):
        assert "powerbi" in _det("Dominio de PowerBI para reportes ejecutivos.")

    def test_operaciones_portuarias_direct(self):
        assert "operaciones portuarias" in _det("Gestión de operaciones portuarias en Cartagena.")

    def test_mercado_de_divisas_direct(self):
        assert "mercado de divisas" in _det("Operaciones en el mercado de divisas Forex.")


# ---------------------------------------------------------------------------
# 3. Límite de palabra — tokens cortos NO disparan dentro de palabras largas
# ---------------------------------------------------------------------------

class TestWordBoundaryAliases:
    """Short boundary-protected alias tokens must not fire inside longer words."""

    def test_cif_no_match_in_cifra(self):
        # "cifra" normalizado; "cif" precede a "r" → no match
        assert "incoterms" not in _det("Capacidad para calcular la cifra de ventas.")

    def test_cif_no_match_in_coeficiente(self):
        assert "incoterms" not in _det("Calculo del coeficiente de variacion.")

    def test_dap_no_match_in_dapper(self):
        # "dapper" → "d-a-p-p-e-r"; "dap" seguido de "p" → no match
        assert "incoterms" not in _det("Dapper framework knowledge required.")

    def test_fob_no_match_in_fobia(self):
        assert "incoterms" not in _det("Detectar fobias laborales en entrevista.")

    def test_bl_no_match_in_tabla(self):
        # "tabla" → "t-a-b-l-a"; "bl" precedido por "a" → no match
        assert "documentacion de transporte" not in _det(
            "Revisar la tabla de contenidos del reporte."
        )

    def test_bl_no_match_in_habilidades(self):
        assert "documentacion de transporte" not in _det(
            "Desarrollar habilidades comunicativas."
        )

    def test_bl_no_match_in_tubl(self):
        # "tubl" → "t-u-b-l"; "bl" precedido de "u" → no match
        assert "documentacion de transporte" not in _det("Tubl is not a word in this context.")

    def test_awb_no_match_in_drawback(self):
        # "drawback" → "d-r-a-w-b-a-c-k"; "awb" precede a "a" pero "r" la precede → no match
        assert "documentacion de transporte" not in _det(
            "Identify drawback opportunities in supply contracts."
        )

    def test_exw_no_match_inside_word(self):
        assert "incoterms" not in _det("Usar un framework hexway para la solución.")

    def test_comex_no_match_in_longer_word(self):
        # "comexa" → "comex" seguido de "a" → no match
        assert "comercio internacional" not in _det("Usar un sistema comexa para la empresa.")


# ---------------------------------------------------------------------------
# 4. Snapshot — canónicos NI no aparecen en textos de otros dominios
# ---------------------------------------------------------------------------

_NI_CANONICALS = {
    "aduanas", "gestion aduanera", "regimen de importacion", "arancel",
    "incoterms", "comercio internacional", "compraventa internacional",
    "negociacion internacional", "gestion comercial internacional",
    "logistica", "documentacion de transporte", "modos de transporte",
    "cadena de abastecimiento", "estrategias de internacionalizacion",
    "tipo de cambio", "mercado de divisas", "ingles de negocios",
    "powerbi", "operaciones portuarias", "administracion portuaria",
    "estructura logistica",
}

_DATA_TEXT = (
    "Buscamos data scientist con Python, SQL, machine learning, power bi, "
    "estadistica descriptiva, clustering, series de tiempo y bigquery."
)
_MKTG_TEXT = (
    "Se requiere community manager con seo, sem, google ads, crm, "
    "marketing digital, canva y redes sociales."
)
_EDUC_TEXT = (
    "Docente de educacion especial con conocimientos en inclusion educativa, "
    "neuropsicologia, evaluacion neuropsicologica y necesidades educativas especiales."
)


class TestSnapshotOtherDomains:
    """NI canonical skills must not accidentally fire on other-domain job texts."""

    def test_no_ni_canonicals_in_data_science_text(self):
        from ml.academic_relevance_engine import _normalize
        ni_norm = {_normalize(s) for s in _NI_CANONICALS}
        result = _det(_DATA_TEXT)
        unexpected = result & ni_norm
        assert not unexpected, (
            f"NI canonicals inesperados en texto de data science: {unexpected}"
        )

    def test_no_ni_canonicals_in_marketing_text(self):
        from ml.academic_relevance_engine import _normalize
        ni_norm = {_normalize(s) for s in _NI_CANONICALS}
        result = _det(_MKTG_TEXT)
        unexpected = result & ni_norm
        assert not unexpected, (
            f"NI canonicals inesperados en texto de marketing: {unexpected}"
        )

    def test_no_ni_canonicals_in_education_text(self):
        from ml.academic_relevance_engine import _normalize
        ni_norm = {_normalize(s) for s in _NI_CANONICALS}
        result = _det(_EDUC_TEXT)
        unexpected = result & ni_norm
        assert not unexpected, (
            f"NI canonicals inesperados en texto de educación: {unexpected}"
        )

    def test_data_science_skills_still_detected(self):
        """Verifica que los skills de data science se siguen detectando."""
        result = _det(_DATA_TEXT)
        for expected in ("python", "sql", "machine learning", "power bi",
                         "estadistica", "clustering", "bigquery"):
            assert expected in result, f"'{expected}' ya no se detecta en texto de data science"


# ---------------------------------------------------------------------------
# 5. Integridad del diccionario SKILL_ALIASES
# ---------------------------------------------------------------------------

class TestSkillAliasesIntegrity:
    """SKILL_ALIASES canonicals must all be present in SKILLS_LOOKUP."""

    def test_all_alias_canonicals_in_skills_lookup(self):
        from ml.academic_relevance_engine import _normalize
        lookup_norm = {_normalize(s) for s in SKILLS_LOOKUP}
        missing = []
        for variant, canonical in SKILL_ALIASES.items():
            if _normalize(canonical) not in lookup_norm:
                missing.append((variant, canonical))
        assert not missing, (
            f"Canónicos de SKILL_ALIASES ausentes en SKILLS_LOOKUP: {missing}"
        )

    def test_no_alias_key_duplicates_canonical_in_lookup(self):
        """Ninguna variante debe también estar como canónico en SKILLS_LOOKUP
        (inflación del vector)."""
        from ml.academic_relevance_engine import _normalize
        lookup_norm = {_normalize(s) for s in SKILLS_LOOKUP}
        conflicts = [
            v for v in SKILL_ALIASES
            if _normalize(v) in lookup_norm
        ]
        assert not conflicts, (
            f"Estas variantes están a la vez en SKILL_ALIASES y SKILLS_LOOKUP: {conflicts}"
        )
