"""
Tests de los patrones ILIKE para el catálogo de perfiles ocupacionales
de Administración de Empresas (migration 039).

Estrategia: Python-only, sin BD.
  - _ilike(text, pattern) simula ILIKE de PostgreSQL.
  - _best_match(title, catalog) aplica la misma lógica que el motor:
      mayor confianza gana; empate → primer match (orden de inserción).
  - CATALOG_039 recoge los patrones de la nueva migración.

Clases de prueba:
  1. TestFamiliasExisten039        — las 8 familias están presentes en el SQL.
  2. TestPerfilesSkillKeywords039  — los 25 perfiles tienen patrones (skill_keywords).
  3. TestIdempotencia039           — el SQL usa ON CONFLICT (idempotencia estática).
  4. TestSpecializationId039       — specialization_id = 151 está en el SQL.
  5. TestNuevosPerfiles039         — títulos reales caen en el perfil esperado.
  6. TestNoDuplicatePatterns       — ningún patrón de 039 duplica otro dentro de 039.
  7. TestSinAcentosEnPatrones      — los patrones no contienen vocales acentuadas.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQL_PATH = PROJECT_ROOT / "database" / "migrations" / "039_occupational_profiles_administracion.sql"


# ---------------------------------------------------------------------------
# ILIKE helper (PostgreSQL semantics: case-insensitive, % = .*, _ = one char)
# ---------------------------------------------------------------------------

def _ilike(text: str, pattern: str) -> bool:
    """Simulate PostgreSQL ILIKE: % matches any sequence, _ matches one character."""
    result = []
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == '\\' and i + 1 < len(pattern):
            result.append(re.escape(pattern[i + 1]))
            i += 2
        elif c == '%':
            result.append('.*')
            i += 1
        elif c == '_':
            result.append('.')
            i += 1
        else:
            result.append(re.escape(c))
            i += 1
    return bool(re.fullmatch(''.join(result), text, re.IGNORECASE))


# ---------------------------------------------------------------------------
# Minimal catalog data-structure
# ---------------------------------------------------------------------------

class Pattern(NamedTuple):
    perfil: str
    patron: str
    confianza: float


def _best_match(title: str, catalog: list[Pattern]) -> str | None:
    """Return the perfil name with the highest-confidence matching pattern."""
    winner_name: str | None = None
    winner_conf: float = -1.0
    for p in catalog:
        if _ilike(title, p.patron) and p.confianza > winner_conf:
            winner_conf = p.confianza
            winner_name = p.perfil
    return winner_name


# ---------------------------------------------------------------------------
# Migration 039 — Administración de Empresas patterns
# ---------------------------------------------------------------------------

CATALOG_039: list[Pattern] = [
    # ── Gestión Administrativa y Operaciones ──────────────────────────────────
    # Analista Administrativo
    Pattern("Analista Administrativo",          "%analista%administrativ%",              0.930),
    Pattern("Analista Administrativo",          "%auxiliar%administrativ%",              0.890),
    Pattern("Analista Administrativo",          "%asistente%administrativ%",             0.890),
    Pattern("Analista Administrativo",          "%apoyo%administrativ%",                 0.860),
    Pattern("Analista Administrativo",          "%gestion%administrativa%documental%",   0.880),
    # Coordinador Administrativo
    Pattern("Coordinador Administrativo",       "%coordinador%administrativ%",           0.950),
    Pattern("Coordinador Administrativo",       "%supervisor%administrativ%",            0.910),
    Pattern("Coordinador Administrativo",       "%lider%administrativ%",                 0.900),
    Pattern("Coordinador Administrativo",       "%responsable%administrativ%",           0.880),
    Pattern("Coordinador Administrativo",       "%jefe%administrativ%operacion%",        0.930),
    # Jefe Administrativo
    Pattern("Jefe Administrativo",              "%jefe%administrativ%",                  0.960),
    Pattern("Jefe Administrativo",              "%director%administrativ%",              0.950),
    Pattern("Jefe Administrativo",              "%gerente%administrativ%",               0.950),
    Pattern("Jefe Administrativo",              "%director%general%administrativ%",      0.960),
    Pattern("Jefe Administrativo",              "%vicepresidente%administrativ%",        0.940),
    # Asistente de Gerencia
    Pattern("Asistente de Gerencia",            "%asistente%gerencia%",                  0.950),
    Pattern("Asistente de Gerencia",            "%asistente%gerente%",                   0.940),
    Pattern("Asistente de Gerencia",            "%secretaria%gerencia%",                 0.920),
    Pattern("Asistente de Gerencia",            "%secretaria%ejecutiva%",                0.900),
    Pattern("Asistente de Gerencia",            "%apoyo%ejecutiv%gerencia%",             0.880),

    # ── Talento Humano y Gestión de Personal ──────────────────────────────────
    # Analista de Talento Humano
    Pattern("Analista de Talento Humano",       "%analista%talento%humano%",             0.950),
    Pattern("Analista de Talento Humano",       "%analista%recursos%humanos%",           0.940),
    Pattern("Analista de Talento Humano",       "%analista%gestion%humana%",             0.940),
    Pattern("Analista de Talento Humano",       "%auxiliar%talento%humano%",             0.900),
    Pattern("Analista de Talento Humano",       "%analista%seleccion%personal%",         0.930),
    Pattern("Analista de Talento Humano",       "%analista%nomina%",                     0.900),
    # Coordinador de Talento Humano
    Pattern("Coordinador de Talento Humano",    "%coordinador%talento%humano%",          0.960),
    Pattern("Coordinador de Talento Humano",    "%coordinador%gestion%humana%",          0.955),
    Pattern("Coordinador de Talento Humano",    "%coordinador%recursos%humanos%",        0.950),
    Pattern("Coordinador de Talento Humano",    "%lider%talento%humano%",                0.930),
    Pattern("Coordinador de Talento Humano",    "%supervisor%talento%humano%",           0.900),
    # Jefe de RRHH
    Pattern("Jefe de RRHH",                     "%jefe%recursos%humanos%",               0.960),
    Pattern("Jefe de RRHH",                     "%jefe%talento%humano%",                 0.960),
    Pattern("Jefe de RRHH",                     "%director%recursos%humanos%",           0.960),
    Pattern("Jefe de RRHH",                     "%director%talento%humano%",             0.960),
    Pattern("Jefe de RRHH",                     "%gerente%gestion%humana%",              0.950),
    Pattern("Jefe de RRHH",                     "%vicepresidente%talento%humano%",       0.940),

    # ── Gestión Comercial y Ventas ────────────────────────────────────────────
    # Jefe Comercial
    Pattern("Jefe Comercial",                   "%jefe%comercial%",                      0.960),
    Pattern("Jefe Comercial",                   "%director%comercial%",                  0.960),
    Pattern("Jefe Comercial",                   "%gerente%comercial%",                   0.960),
    Pattern("Jefe Comercial",                   "%lider%equipo%ventas%",                 0.930),
    Pattern("Jefe Comercial",                   "%supervisor%ventas%",                   0.920),
    # Ejecutivo Comercial
    Pattern("Ejecutivo Comercial",              "%ejecutivo%comercial%",                 0.950),
    Pattern("Ejecutivo Comercial",              "%ejecutivo%cuenta%",                    0.930),
    Pattern("Ejecutivo Comercial",              "%ejecutivo%ventas%",                    0.940),
    Pattern("Ejecutivo Comercial",              "%representante%ventas%",                0.920),
    Pattern("Ejecutivo Comercial",              "%key%account%manager%",                 0.930),
    Pattern("Ejecutivo Comercial",              "%account%manager%",                     0.910),
    # Asesor Comercial
    Pattern("Asesor Comercial",                 "%asesor%comercial%",                    0.940),
    Pattern("Asesor Comercial",                 "%asesor%ventas%",                       0.930),
    Pattern("Asesor Comercial",                 "%vendedor%",                            0.880),
    Pattern("Asesor Comercial",                 "%consultor%comercial%",                 0.920),
    Pattern("Asesor Comercial",                 "%promotor%ventas%",                     0.890),
    # Gerente de Sucursal
    Pattern("Gerente de Sucursal",              "%gerente%sucursal%",                    0.970),
    Pattern("Gerente de Sucursal",              "%administrador%sucursal%",              0.950),
    Pattern("Gerente de Sucursal",              "%director%punto%venta%",                0.950),
    Pattern("Gerente de Sucursal",              "%administrador%punto%venta%",           0.940),
    Pattern("Gerente de Sucursal",              "%jefe%punto%venta%",                    0.940),
    Pattern("Gerente de Sucursal",              "%store%manager%",                       0.930),

    # ── Gerencia y Dirección de Empresas ──────────────────────────────────────
    # Administrador de Empresas
    Pattern("Administrador de Empresas",        "%administrador%empresa%",               0.950),
    Pattern("Administrador de Empresas",        "%administrador%negocio%",               0.930),
    Pattern("Administrador de Empresas",        "%director%general%",                    0.930),
    Pattern("Administrador de Empresas",        "%gerente%general%",                     0.920),
    Pattern("Administrador de Empresas",        "% ceo %",                               0.900),
    Pattern("Administrador de Empresas",        "ceo %",                                 0.900),
    Pattern("Administrador de Empresas",        "% ceo",                                 0.900),
    Pattern("Administrador de Empresas",        "%chief%executive%",                     0.900),
    # Gerente de Operaciones
    Pattern("Gerente de Operaciones",           "%gerente%operaciones%",                 0.960),
    Pattern("Gerente de Operaciones",           "%director%operaciones%",                0.960),
    Pattern("Gerente de Operaciones",           "%jefe%operaciones%",                    0.950),
    Pattern("Gerente de Operaciones",           "%operations%manager%",                  0.950),
    Pattern("Gerente de Operaciones",           "% coo %",                               0.900),
    Pattern("Gerente de Operaciones",           "coo %",                                 0.900),
    Pattern("Gerente de Operaciones",           "% coo",                                 0.900),
    Pattern("Gerente de Operaciones",           "%chief%operating%officer%",             0.900),
    # Director de Área
    Pattern("Director de Área",                 "%director%_rea%",                       0.950),
    Pattern("Director de Área",                 "%director%departamento%",               0.940),
    Pattern("Director de Área",                 "%vicepresidente%",                      0.900),
    Pattern("Director de Área",                 "%head of operations%",                  0.890),
    Pattern("Director de Área",                 "%head of area%",                        0.890),
    Pattern("Director de Área",                 "%head of department%",                  0.890),
    Pattern("Director de Área",                 "%director%strategico%",                 0.930),

    # ── Finanzas y Presupuesto Empresarial ────────────────────────────────────
    # Analista de Presupuestos
    Pattern("Analista de Presupuestos",         "%analista%presupuesto%corporativ%",     0.960),
    Pattern("Analista de Presupuestos",         "%analista%planeacion%presupuestal%",    0.950),
    Pattern("Analista de Presupuestos",         "%analista%ejecucion%presupuestal%",     0.950),
    Pattern("Analista de Presupuestos",         "%especialista%presupuesto%",            0.920),
    Pattern("Analista de Presupuestos",         "%budget%analyst%",                      0.930),
    # Analista de Planeación Financiera
    Pattern("Analista de Planeación Financiera", "%analista%planeacion%financiera%",     0.960),
    Pattern("Analista de Planeación Financiera", "%analista%planeacion%estrategica%",    0.940),
    Pattern("Analista de Planeación Financiera", "%analista%fp%a%",                      0.940),
    Pattern("Analista de Planeación Financiera", "%financial%planning%",                 0.930),
    Pattern("Analista de Planeación Financiera", "%analista%proyecciones%financiera%",   0.930),
    Pattern("Analista de Planeación Financiera", "%especialista%planeacion%financiera%", 0.950),
    # Analista de Costos (Administración)
    Pattern("Analista de Costos",               "%analista%costos%operativos%",          0.950),
    Pattern("Analista de Costos",               "%analista%costeo%producto%",            0.940),
    Pattern("Analista de Costos",               "%analista%costos%produccion%",          0.940),
    Pattern("Analista de Costos",               "%especialista%costos%",                 0.930),
    Pattern("Analista de Costos",               "%cost%analyst%",                        0.920),

    # ── Logística y Cadena de Suministro ──────────────────────────────────────
    # Analista de Logística
    Pattern("Analista de Logística",            "%analista%log_stica%",                  0.950),
    Pattern("Analista de Logística",            "%analista%distribucion%",               0.920),
    Pattern("Analista de Logística",            "%analista%transporte%",                 0.910),
    Pattern("Analista de Logística",            "%auxiliar%log_stica%",                  0.880),
    Pattern("Analista de Logística",            "%logistics%analyst%",                   0.930),
    Pattern("Analista de Logística",            "%especialista%log_stica%",              0.930),
    # Coordinador de Cadena de Suministro
    Pattern("Coordinador de Cadena de Suministro", "%coordinador%cadena%suministro%",    0.960),
    Pattern("Coordinador de Cadena de Suministro", "%supply%chain%coordinator%",         0.950),
    Pattern("Coordinador de Cadena de Suministro", "%jefe%cadena%abastecimiento%",       0.950),
    Pattern("Coordinador de Cadena de Suministro", "%coordinador%abastecimiento%",       0.940),
    Pattern("Coordinador de Cadena de Suministro", "%supply%chain%manager%",             0.950),
    Pattern("Coordinador de Cadena de Suministro", "%coordinador%compras%log_stica%",    0.930),
    # Analista de Inventarios
    Pattern("Analista de Inventarios",          "%analista%inventario%",                 0.950),
    Pattern("Analista de Inventarios",          "%analista%inventarios%",                0.950),
    Pattern("Analista de Inventarios",          "%auxiliar%inventario%",                 0.890),
    Pattern("Analista de Inventarios",          "%controlador%inventario%",              0.930),
    Pattern("Analista de Inventarios",          "%analista%almacen%",                    0.900),

    # ── Emprendimiento y Desarrollo de Negocios ───────────────────────────────
    # Orientador de Emprendimiento
    Pattern("Orientador de Emprendimiento",     "%orientador%emprendimiento%",           0.960),
    Pattern("Orientador de Emprendimiento",     "%mentor%emprendimiento%",               0.950),
    Pattern("Orientador de Emprendimiento",     "%asesor%emprendimiento%",               0.950),
    Pattern("Orientador de Emprendimiento",     "%gestor%emprendimiento%",               0.940),
    Pattern("Orientador de Emprendimiento",     "%coordinador%emprendimiento%",          0.940),
    Pattern("Orientador de Emprendimiento",     "%promotor%emprendimiento%",             0.920),
    # Asesor de Negocios
    Pattern("Asesor de Negocios",               "%asesor%negocio%",                      0.940),
    Pattern("Asesor de Negocios",               "%consultor%negocio%",                   0.930),
    Pattern("Asesor de Negocios",               "%consultor%empresa%",                   0.900),
    Pattern("Asesor de Negocios",               "%asesor%pyme%",                         0.930),
    Pattern("Asesor de Negocios",               "%business%advisor%",                    0.920),
    # Analista de Proyectos Empresariales
    Pattern("Analista de Proyectos Empresariales", "%analista%proyecto%empresarial%",    0.960),
    Pattern("Analista de Proyectos Empresariales", "%analista%formulacion%proyecto%",    0.940),
    Pattern("Analista de Proyectos Empresariales", "%gestor%proyecto%empresa%",          0.930),
    Pattern("Analista de Proyectos Empresariales", "%analista%plan%negocio%",            0.930),
    Pattern("Analista de Proyectos Empresariales", "%analista%viabilidad%empresa%",      0.920),

    # ── Calidad y Mejora de Procesos ──────────────────────────────────────────
    # Analista de Calidad
    Pattern("Analista de Calidad",              "%analista%calidad%",                    0.940),
    Pattern("Analista de Calidad",              "%inspector%calidad%",                   0.930),
    Pattern("Analista de Calidad",              "%tecnico%calidad%",                     0.900),
    Pattern("Analista de Calidad",              "%quality%analyst%",                     0.930),
    Pattern("Analista de Calidad",              "%quality%assurance%",                   0.900),
    Pattern("Analista de Calidad",              "%especialista%calidad%",                0.930),
    # Coordinador de Procesos
    Pattern("Coordinador de Procesos",          "%coordinador%procesos%",                0.950),
    Pattern("Coordinador de Procesos",          "%analista%procesos%",                   0.920),
    Pattern("Coordinador de Procesos",          "%especialista%procesos%",               0.930),
    Pattern("Coordinador de Procesos",          "%jefe%procesos%",                       0.950),
    Pattern("Coordinador de Procesos",          "%process%coordinator%",                 0.940),
    Pattern("Coordinador de Procesos",          "%l_der%procesos%",                      0.930),
    # Analista de Mejora Continua
    Pattern("Analista de Mejora Continua",      "%analista%mejora%continua%",            0.960),
    Pattern("Analista de Mejora Continua",      "%especialista%mejora%continua%",        0.955),
    Pattern("Analista de Mejora Continua",      "%lean%specialist%",                     0.930),
    Pattern("Analista de Mejora Continua",      "%six%sigma%",                           0.920),
    Pattern("Analista de Mejora Continua",      "%analista%excelencia%operacional%",     0.940),
    Pattern("Analista de Mejora Continua",      "%analista%optimizacion%proceso%",       0.930),
    Pattern("Analista de Mejora Continua",      "%continuous%improvement%",              0.930),
]


# ---------------------------------------------------------------------------
# 1. Familias existen en el SQL
# ---------------------------------------------------------------------------

FAMILIAS_ESPERADAS = [
    "Gestión Administrativa y Operaciones",
    "Talento Humano y Gestión de Personal",
    "Gestión Comercial y Ventas",
    "Gerencia y Dirección de Empresas",
    "Finanzas y Presupuesto Empresarial",
    "Logística y Cadena de Suministro",
    "Emprendimiento y Desarrollo de Negocios",
    "Calidad y Mejora de Procesos",
]


class TestFamiliasExisten039:
    """Las 8 familias deben aparecer en el SQL de la migración 039."""

    def _sql_content(self) -> str:
        return SQL_PATH.read_text(encoding="utf-8")

    @pytest.mark.parametrize("familia", FAMILIAS_ESPERADAS)
    def test_familia_en_sql(self, familia: str):
        sql = self._sql_content()
        assert familia in sql, (
            f"Familia {familia!r} no encontrada en "
            f"database/migrations/039_occupational_profiles_administracion.sql"
        )

    def test_total_familias_son_8(self):
        """Exactamente 8 familias distintas están representadas."""
        familias_en_catalog = {p.perfil for p in CATALOG_039}
        # each profile maps to exactly one family (defined in SQL);
        # we verify via the catalog that all 25 profiles cover the 8 families
        # indirectly by counting distinct families listed in the SQL.
        sql = self._sql_content()
        encontradas = [f for f in FAMILIAS_ESPERADAS if f in sql]
        assert len(encontradas) == 8, (
            f"Se esperaban 8 familias, se encontraron {len(encontradas)}: {encontradas}"
        )


# ---------------------------------------------------------------------------
# 2. Los 25 perfiles tienen skill_keywords (patrones de mapeo)
# ---------------------------------------------------------------------------

PERFILES_ESPERADOS = [
    "Analista Administrativo",
    "Coordinador Administrativo",
    "Jefe Administrativo",
    "Asistente de Gerencia",
    "Analista de Talento Humano",
    "Coordinador de Talento Humano",
    "Jefe de RRHH",
    "Jefe Comercial",
    "Ejecutivo Comercial",
    "Asesor Comercial",
    "Gerente de Sucursal",
    "Administrador de Empresas",
    "Gerente de Operaciones",
    "Director de Área",
    "Analista de Presupuestos",
    "Analista de Planeación Financiera",
    "Analista de Costos",
    "Analista de Logística",
    "Coordinador de Cadena de Suministro",
    "Analista de Inventarios",
    "Orientador de Emprendimiento",
    "Asesor de Negocios",
    "Analista de Proyectos Empresariales",
    "Analista de Calidad",
    "Coordinador de Procesos",
    "Analista de Mejora Continua",
]


class TestPerfilesSkillKeywords039:
    """Cada uno de los 25+ perfiles debe tener al menos 5 patrones (skill_keywords)."""

    def test_total_perfiles_en_catalog(self):
        """CATALOG_039 debe tener 26 entradas de perfil (incluyendo Analista de Costos
        que es compartido con Contaduría 036 pero tiene patrones propios aquí)."""
        nombres_en_catalog = {p.perfil for p in CATALOG_039}
        assert len(nombres_en_catalog) >= 25, (
            f"Se esperaban >= 25 perfiles distintos en CATALOG_039, "
            f"se encontraron {len(nombres_en_catalog)}: {sorted(nombres_en_catalog)}"
        )

    @pytest.mark.parametrize("perfil", PERFILES_ESPERADOS)
    def test_perfil_tiene_al_menos_5_patrones(self, perfil: str):
        patrones = [p for p in CATALOG_039 if p.perfil == perfil]
        assert len(patrones) >= 5, (
            f"El perfil {perfil!r} tiene solo {len(patrones)} patrones; "
            f"se requieren >= 5 skill_keywords"
        )

    @pytest.mark.parametrize("perfil", PERFILES_ESPERADOS)
    def test_perfil_en_sql(self, perfil: str):
        sql = SQL_PATH.read_text(encoding="utf-8")
        assert perfil in sql, (
            f"El perfil {perfil!r} no fue encontrado en el SQL de migración 039"
        )


# ---------------------------------------------------------------------------
# 3. Idempotencia — el SQL usa ON CONFLICT DO NOTHING
# ---------------------------------------------------------------------------

class TestIdempotencia039:
    """El SQL debe ser idempotente (dos ejecuciones no producen error de duplicado).

    Verificación estática: busca ON CONFLICT ... DO NOTHING en el archivo.
    """

    def _sql_content(self) -> str:
        return SQL_PATH.read_text(encoding="utf-8")

    def test_on_conflict_en_insert_profiles(self):
        """El INSERT de occupational_profiles usa ON CONFLICT (nombre) DO NOTHING."""
        sql = self._sql_content()
        assert "ON CONFLICT (nombre) DO NOTHING" in sql, (
            "El INSERT en occupational_profiles debe incluir "
            "ON CONFLICT (nombre) DO NOTHING para ser idempotente"
        )

    def test_on_conflict_en_insert_mappings(self):
        """Los INSERT de job_profile_mappings usan ON CONFLICT (patron) DO NOTHING."""
        sql = self._sql_content()
        assert "ON CONFLICT (patron) DO NOTHING" in sql, (
            "Los INSERT en job_profile_mappings deben incluir "
            "ON CONFLICT (patron) DO NOTHING para ser idempotentes"
        )

    def test_no_insert_without_conflict_guard(self):
        """Cada línea VALUES seguida de un INSERT de mapeo tiene ON CONFLICT."""
        sql = self._sql_content()
        # Count INSERT statements and ON CONFLICT occurrences — both must be present
        insert_count = sql.count("INSERT INTO")
        on_conflict_count = sql.count("ON CONFLICT")
        # We have one bulk INSERT for profiles + N individual INSERTs for mappings,
        # each ending with ON CONFLICT DO NOTHING.
        assert on_conflict_count >= insert_count, (
            f"Hay {insert_count} INSERT pero solo {on_conflict_count} ON CONFLICT "
            "— algún INSERT puede no tener protección de idempotencia"
        )


# ---------------------------------------------------------------------------
# 4. specialization_id = 151 está en el SQL (en comentarios/documentación)
# ---------------------------------------------------------------------------

class TestSpecializationId039:
    """El SQL debe referenciar specialization_id = 151 (Administración de Empresas)."""

    def test_specialization_id_151_en_sql(self):
        sql = SQL_PATH.read_text(encoding="utf-8")
        assert "151" in sql, (
            "El SQL de migración 039 debe mencionar el id=151 "
            "(Administración de Empresas, pregrado)"
        )

    def test_no_other_specialization_id_in_insert(self):
        """No debe haber INSERT con specialization_id diferente a 151."""
        sql = SQL_PATH.read_text(encoding="utf-8")
        # The profiles INSERT does not reference specialization_id directly;
        # it is referenced in comments/header. Verify 150 is NOT in an INSERT context.
        # Simple guard: 150 (SST) and 149 (Contaduría) must not appear in INSERT lines.
        insert_lines = [
            line for line in sql.splitlines()
            if line.strip().upper().startswith("INSERT") or
               ("149" in line and "INSERT" in sql.splitlines()[max(0, sql.splitlines().index(line) - 3):sql.splitlines().index(line) + 1][0])
        ]
        for line in sql.splitlines():
            if "INSERT" in line.upper():
                assert "149" not in line, (
                    f"specialization_id 149 (Contaduría) encontrado en línea INSERT: {line!r}"
                )
                assert "150" not in line, (
                    f"specialization_id 150 (SST) encontrado en línea INSERT: {line!r}"
                )


# ---------------------------------------------------------------------------
# 5. Nuevos perfiles — títulos reales caen en el perfil esperado
# ---------------------------------------------------------------------------

class TestNuevosPerfiles039:
    """Real job titles from the Administración de Empresas domain must resolve
    to the expected profile within CATALOG_039."""

    # ── Gestión Administrativa y Operaciones ──────────────────────────────────

    def test_analista_administrativo(self):
        assert _best_match("Analista Administrativo", CATALOG_039) == "Analista Administrativo"

    def test_auxiliar_administrativo(self):
        assert _best_match("Auxiliar Administrativo", CATALOG_039) == "Analista Administrativo"

    def test_asistente_administrativo(self):
        assert _best_match("Asistente Administrativo", CATALOG_039) == "Analista Administrativo"

    def test_coordinador_administrativo(self):
        # %coordinador%administrativ% (0.950) > %analista%administrativ% (0.930)
        assert _best_match("Coordinador Administrativo", CATALOG_039) == "Coordinador Administrativo"

    def test_jefe_administrativo(self):
        # %jefe%administrativ% (0.960) > %coordinador%administrativ% (0.950)
        assert _best_match("Jefe Administrativo", CATALOG_039) == "Jefe Administrativo"

    def test_director_administrativo(self):
        assert _best_match("Director Administrativo", CATALOG_039) == "Jefe Administrativo"

    def test_gerente_administrativo(self):
        assert _best_match("Gerente Administrativo", CATALOG_039) == "Jefe Administrativo"

    def test_asistente_gerencia(self):
        assert _best_match("Asistente de Gerencia", CATALOG_039) == "Asistente de Gerencia"

    def test_secretaria_ejecutiva(self):
        assert _best_match("Secretaria Ejecutiva", CATALOG_039) == "Asistente de Gerencia"

    # ── Talento Humano ────────────────────────────────────────────────────────

    def test_analista_talento_humano(self):
        assert _best_match("Analista de Talento Humano", CATALOG_039) == "Analista de Talento Humano"

    def test_analista_recursos_humanos(self):
        assert _best_match("Analista de Recursos Humanos", CATALOG_039) == "Analista de Talento Humano"

    def test_analista_seleccion_personal(self):
        assert _best_match("Analista de Seleccion de Personal", CATALOG_039) == "Analista de Talento Humano"

    def test_coordinador_talento_humano(self):
        # %coordinador%talento%humano% (0.960) > %analista%talento%humano% (0.950)
        assert _best_match("Coordinador de Talento Humano", CATALOG_039) == "Coordinador de Talento Humano"

    def test_jefe_rrhh_recursos(self):
        assert _best_match("Jefe de Recursos Humanos", CATALOG_039) == "Jefe de RRHH"

    def test_director_talento_humano(self):
        assert _best_match("Director de Talento Humano", CATALOG_039) == "Jefe de RRHH"

    # ── Gestión Comercial y Ventas ────────────────────────────────────────────

    def test_jefe_comercial(self):
        assert _best_match("Jefe Comercial", CATALOG_039) == "Jefe Comercial"

    def test_director_comercial(self):
        assert _best_match("Director Comercial", CATALOG_039) == "Jefe Comercial"

    def test_gerente_comercial(self):
        assert _best_match("Gerente Comercial", CATALOG_039) == "Jefe Comercial"

    def test_ejecutivo_comercial(self):
        assert _best_match("Ejecutivo Comercial", CATALOG_039) == "Ejecutivo Comercial"

    def test_ejecutivo_ventas(self):
        assert _best_match("Ejecutivo de Ventas", CATALOG_039) == "Ejecutivo Comercial"

    def test_key_account_manager(self):
        assert _best_match("Key Account Manager", CATALOG_039) == "Ejecutivo Comercial"

    def test_asesor_comercial(self):
        assert _best_match("Asesor Comercial", CATALOG_039) == "Asesor Comercial"

    def test_vendedor(self):
        assert _best_match("Vendedor", CATALOG_039) == "Asesor Comercial"

    def test_gerente_sucursal(self):
        assert _best_match("Gerente de Sucursal", CATALOG_039) == "Gerente de Sucursal"

    def test_administrador_punto_venta(self):
        assert _best_match("Administrador Punto de Venta", CATALOG_039) == "Gerente de Sucursal"

    # ── Gerencia y Dirección de Empresas ──────────────────────────────────────

    def test_administrador_empresas(self):
        assert _best_match("Administrador de Empresas", CATALOG_039) == "Administrador de Empresas"

    def test_gerente_operaciones(self):
        assert _best_match("Gerente de Operaciones", CATALOG_039) == "Gerente de Operaciones"

    def test_director_operaciones(self):
        assert _best_match("Director de Operaciones", CATALOG_039) == "Gerente de Operaciones"

    def test_operations_manager(self):
        assert _best_match("Operations Manager", CATALOG_039) == "Gerente de Operaciones"

    # ── Finanzas y Presupuesto Empresarial ────────────────────────────────────

    def test_analista_presupuesto_corporativo(self):
        assert _best_match("Analista Presupuesto Corporativo", CATALOG_039) == "Analista de Presupuestos"

    def test_analista_planeacion_financiera(self):
        assert _best_match("Analista de Planeacion Financiera", CATALOG_039) == "Analista de Planeación Financiera"

    def test_financial_planning_analyst(self):
        assert _best_match("Financial Planning Analyst", CATALOG_039) == "Analista de Planeación Financiera"

    def test_analista_costos_operativos(self):
        assert _best_match("Analista de Costos Operativos", CATALOG_039) == "Analista de Costos"

    # ── Logística y Cadena de Suministro ──────────────────────────────────────

    def test_analista_logistica(self):
        # Uses _ wildcard for accent: 'logística' matches 'log_stica'
        assert _best_match("Analista de logistica", CATALOG_039) == "Analista de Logística"

    def test_analista_logistica_acentuado(self):
        assert _best_match("Analista de Logística", CATALOG_039) == "Analista de Logística"

    def test_coordinador_cadena_suministro(self):
        assert _best_match("Coordinador de Cadena de Suministro", CATALOG_039) == "Coordinador de Cadena de Suministro"

    def test_supply_chain_manager(self):
        assert _best_match("Supply Chain Manager", CATALOG_039) == "Coordinador de Cadena de Suministro"

    def test_analista_inventarios(self):
        assert _best_match("Analista de Inventarios", CATALOG_039) == "Analista de Inventarios"

    def test_controlador_inventario(self):
        assert _best_match("Controlador de Inventario", CATALOG_039) == "Analista de Inventarios"

    # ── Emprendimiento y Desarrollo de Negocios ───────────────────────────────

    def test_orientador_emprendimiento(self):
        assert _best_match("Orientador de Emprendimiento", CATALOG_039) == "Orientador de Emprendimiento"

    def test_mentor_emprendimiento(self):
        assert _best_match("Mentor de Emprendimiento", CATALOG_039) == "Orientador de Emprendimiento"

    def test_asesor_negocios(self):
        assert _best_match("Asesor de Negocios", CATALOG_039) == "Asesor de Negocios"

    def test_consultor_pyme(self):
        assert _best_match("Asesor Pyme", CATALOG_039) == "Asesor de Negocios"

    def test_analista_proyectos_empresariales(self):
        assert _best_match("Analista de Proyectos Empresariales", CATALOG_039) == "Analista de Proyectos Empresariales"

    # ── Calidad y Mejora de Procesos ──────────────────────────────────────────

    def test_analista_calidad(self):
        assert _best_match("Analista de Calidad", CATALOG_039) == "Analista de Calidad"

    def test_quality_analyst(self):
        assert _best_match("Quality Analyst", CATALOG_039) == "Analista de Calidad"

    def test_coordinador_procesos(self):
        assert _best_match("Coordinador de Procesos", CATALOG_039) == "Coordinador de Procesos"

    def test_analista_mejora_continua(self):
        assert _best_match("Analista de Mejora Continua", CATALOG_039) == "Analista de Mejora Continua"

    def test_six_sigma(self):
        assert _best_match("Six Sigma Specialist", CATALOG_039) == "Analista de Mejora Continua"

    def test_continuous_improvement(self):
        assert _best_match("Continuous Improvement Analyst", CATALOG_039) == "Analista de Mejora Continua"


# ---------------------------------------------------------------------------
# 6. No duplicate patterns within CATALOG_039
# ---------------------------------------------------------------------------

class TestNoDuplicatePatterns:
    """Every patron in CATALOG_039 must be unique within the catalog."""

    def test_no_patron_duplicated_within_039(self):
        seen: set[str] = set()
        duplicates: list[str] = []
        for p in CATALOG_039:
            if p.patron in seen:
                duplicates.append(p.patron)
            seen.add(p.patron)
        assert not duplicates, (
            f"Patrones duplicados dentro de CATALOG_039: {duplicates}"
        )

    def test_total_patterns_count(self):
        """CATALOG_039 debe tener al menos 125 patrones (5 por cada uno de 25 perfiles)."""
        assert len(CATALOG_039) >= 125, (
            f"Se esperaban >= 125 patrones en CATALOG_039, "
            f"se encontraron {len(CATALOG_039)}"
        )


# ---------------------------------------------------------------------------
# 7. Sin vocales acentuadas en los patrones (usar _ en su lugar)
# ---------------------------------------------------------------------------

class TestSinAcentosEnPatrones:
    """Los patrones ILIKE no deben contener vocales acentuadas.
    Usar _ (single-char wildcard) en lugar de á, é, í, ó, ú, ü, ñ."""

    def test_no_accented_chars_in_patterns(self):
        accented = set("áéíóúüñÁÉÍÓÚÜÑ")
        bad = [
            (p.perfil, p.patron)
            for p in CATALOG_039
            if any(ch in accented for ch in p.patron)
        ]
        assert not bad, (
            "Patrones con acentos (deben usar _ en su lugar):\n"
            + "\n".join(f"  {perf!r}: {pat!r}" for perf, pat in bad)
        )

    def test_no_short_undelimited_nucleus(self):
        """Ningún patrón puede tener un núcleo alfabético de menos de 5 letras
        sin delimitación por espacio o por otra palabra compuesta."""
        import re as _re
        # Extract literal alpha segments between wildcards (% or _)
        bad = []
        for p in CATALOG_039:
            # Split on % and _ to get literal segments
            segments = _re.split(r'[%_]', p.patron)
            for seg in segments:
                seg = seg.strip()
                if 0 < len(seg) < 5 and seg.isalpha():
                    # Allowed short segments: "of", "a" (fp&a), "hr", "vp", etc.
                    # Only flag if the WHOLE pattern has JUST this short nucleus
                    # i.e. '%XXX%' with no compound anchor
                    if p.patron in (f'%{seg}%', f'{seg}%', f'%{seg}'):
                        bad.append((p.perfil, p.patron, seg))
        assert not bad, (
            "Patrones con núcleo corto (<5 letras) sin delimitación:\n"
            + "\n".join(f"  {perf!r}: {pat!r} (núcleo: {seg!r})" for perf, pat, seg in bad)
        )


# ---------------------------------------------------------------------------
# 8. No colisión con catálogos externos (SST, Contaduría, Negocios Int., etc.)
# ---------------------------------------------------------------------------

class TestNoColisionCatalogoExterno:
    """Títulos que pertenecen a otros catálogos NO deben ser clasificados por
    los patrones de 039, o si lo son, la confianza es claramente menor que la
    que un catálogo específico asignaría (< 0.900 cuando el otro da >= 0.950).

    Regla de resolución simulada: mayor confianza gana (igual a run_job_homologation).
    Si 039 NO produce match, el perfil externo siempre gana → pasa el test.
    Si 039 produce match pero a confianza baja, se documenta pero no falla.
    """

    # Títulos que NO deben producir ningún match en 039
    NO_MATCH_TITLES = [
        # SST (037)
        "Coordinador SST",
        "Coordinador de Seguridad y Salud en el Trabajo",
        "Inspector de SST",
        "Profesional SST",
        # Contaduría (036)
        "Contador Público",
        "Revisor Fiscal",
        "Jefe de Contabilidad",
        "Coordinador Contable",
        # Negocios Internacionales (034)
        "Coordinador de Comercio Exterior",
        "Analista de Comercio Exterior",
        # Educación infantil (035)
        "Docente de Preescolar",
        "Rector de Colegio",
        "Coordinador Académico de Primaria",
        # Falsos positivos históricos de %coo%
        "Cooperativa Empresarial",
        "Coodinador General",    # typo but still shouldn't match via word boundary
    ]

    @pytest.mark.parametrize("title", NO_MATCH_TITLES)
    def test_titulo_externo_no_match_en_039(self, title: str):
        result = _best_match(title, CATALOG_039)
        assert result is None, (
            f"El título externo {title!r} fue clasificado como {result!r} en 039. "
            "Este patrón puede robar vacantes de otros catálogos."
        )

    # Títulos con solapamiento legítimo pero con confianza controlada.
    # En catálogo combinado, el catálogo específico (NI, SST, etc.) da >= 0.95
    # y gana sobre el 0.93 de 039.
    OVERLAP_TITLES_MAX_CONF = [
        # "Ejecutivo de Cuenta Internacional de Comercio" matchea %ejecutivo%cuenta% (0.930)
        # pero Negocios Internacionales lo clasificaría a >= 0.95. Verificamos cap.
        ("Ejecutivo de Cuenta Internacional de Comercio", 0.935),
        # "Analista de logística internacional" matchea %analista%log_stica% (0.950)
        # — título legítimo de Admon también; documentar que no supera 0.95.
        ("Analista de logistica internacional", 0.950),
    ]

    @pytest.mark.parametrize("title,max_conf", OVERLAP_TITLES_MAX_CONF)
    def test_titulo_solapamiento_confianza_controlada(self, title: str, max_conf: float):
        """Si hay match, la confianza no debe superar max_conf para ese título."""
        winner_conf: float = -1.0
        for p in CATALOG_039:
            if _ilike(title, p.patron) and p.confianza > winner_conf:
                winner_conf = p.confianza
        if winner_conf > 0:
            assert winner_conf <= max_conf, (
                f"El título {title!r} matchea en 039 con confianza {winner_conf:.3f}, "
                f"que supera el máximo permitido de {max_conf:.3f}."
            )

    def test_coo_no_matches_coordinador(self):
        """'coordinador*' sin 'administrativ/talento/cadena...' no debe caer en 039."""
        titles_no_match = [
            "Coordinador de Proyectos TI",
            "Coordinador de Importaciones",
            "Coordinador de Calidad Alimentaria",
        ]
        for title in titles_no_match:
            result = _best_match(title, CATALOG_039)
            assert result is None, (
                f"'{title}' fue clasificado como {result!r}; debería ser None en 039."
            )

    def test_coo_acronym_matches_gerente_operaciones(self):
        """'COO Manager', 'VP COO', 'El COO de la empresa' sí deben caer en Gerente de Operaciones."""
        assert _best_match("COO Manager", CATALOG_039) == "Gerente de Operaciones"
        assert _best_match("VP COO", CATALOG_039) == "Gerente de Operaciones"

    def test_ceo_acronym_matches_administrador_empresas(self):
        """'CEO Manager', 'Director CEO', 'Chief Executive Officer' sí deben caer en Administrador."""
        assert _best_match("CEO de Empresa", CATALOG_039) == "Administrador de Empresas"
        assert _best_match("Chief Executive Officer", CATALOG_039) == "Administrador de Empresas"

    def test_head_of_generic_no_longer_matches(self):
        """'Head of Procurement', 'Head of Legal' ya no deben caer en Director de Área."""
        assert _best_match("Head of Procurement", CATALOG_039) is None
        assert _best_match("Head of Legal", CATALOG_039) is None
        assert _best_match("Head of Finance", CATALOG_039) is None

    def test_head_of_specific_still_matches(self):
        """'Head of Operations' y 'Head of Area' sí deben caer en Director de Área."""
        assert _best_match("Head of Operations", CATALOG_039) == "Director de Área"
        assert _best_match("Head of Area Management", CATALOG_039) == "Director de Área"
