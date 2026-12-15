-- Migration 039: occupational profiles — Administración de Empresas
--
-- Adds 25 profiles and their ILIKE mapping patterns for the
-- "Pregrado en Administración de Empresas" program (id=151).
--
-- Families added
-- ──────────────
--   "Gestión Administrativa y Operaciones"    — 4 profiles
--   "Talento Humano y Gestión de Personal"    — 3 profiles
--   "Gestión Comercial y Ventas"              — 4 profiles
--   "Gerencia y Dirección de Empresas"        — 3 profiles
--   "Finanzas y Presupuesto Empresarial"      — 3 profiles
--   "Logística y Cadena de Suministro"        — 3 profiles
--   "Emprendimiento y Desarrollo de Negocios" — 3 profiles
--   "Calidad y Mejora de Procesos"            — 3 profiles
--
-- Design notes
-- ────────────
-- * ON CONFLICT (nombre) DO NOTHING → profiles are idempotent.
-- * ON CONFLICT (patron)  DO NOTHING → patterns are idempotent.
-- * Patterns use _ (single-char wildcard) at accented-vowel positions.
-- * No bare %administra% — too broad; use compound patterns only.
-- * Profiles are scoped to Administración de Empresas (specialization_id = 151).
--   Not included: contador, revisor fiscal, auditor (→ Contaduría 036),
--   analista de marketing (→ Marketing), analista comercio exterior (→ Neg. Int.).

-- ── 1. Profiles ─────────────────────────────────────────────────────────────

INSERT INTO public.occupational_profiles (nombre, familia, descripcion) VALUES
    -- Gestión Administrativa y Operaciones
    ('Analista Administrativo',
     'Gestión Administrativa y Operaciones',
     'Apoya la gestión administrativa de la organización: elabora informes, controla documentos, coordina proveedores y da soporte operativo a las áreas'),
    ('Coordinador Administrativo',
     'Gestión Administrativa y Operaciones',
     'Coordina los procesos administrativos y operativos del área o de la empresa, supervisa el cumplimiento de procedimientos y lidera el equipo de apoyo'),
    ('Jefe Administrativo',
     'Gestión Administrativa y Operaciones',
     'Dirige el área administrativa, optimiza recursos, controla costos operativos y garantiza la eficiencia de los procesos internos'),
    ('Asistente de Gerencia',
     'Gestión Administrativa y Operaciones',
     'Brinda soporte directo a la gerencia: agenda reuniones, prepara informes ejecutivos, gestiona comunicaciones y coordina actividades estratégicas'),

    -- Talento Humano y Gestión de Personal
    ('Analista de Talento Humano',
     'Talento Humano y Gestión de Personal',
     'Ejecuta procesos de selección, contratación, nómina y bienestar; apoya la gestión del desempeño y el desarrollo de competencias del personal'),
    ('Coordinador de Talento Humano',
     'Talento Humano y Gestión de Personal',
     'Coordina los subsistemas de gestión humana: reclutamiento, formación, compensación y clima organizacional, alineados con la estrategia empresarial'),
    ('Jefe de RRHH',
     'Talento Humano y Gestión de Personal',
     'Dirige la estrategia de gestión del talento humano, define políticas de compensación, desarrollo organizacional y cultura empresarial'),

    -- Gestión Comercial y Ventas
    ('Jefe Comercial',
     'Gestión Comercial y Ventas',
     'Lidera el equipo de ventas, define estrategias comerciales, gestiona portafolio de clientes y cumple metas de ingresos y participación de mercado'),
    ('Ejecutivo Comercial',
     'Gestión Comercial y Ventas',
     'Gestiona cuentas clave, identifica oportunidades de negocio y negocia acuerdos comerciales con clientes corporativos o del canal'),
    ('Asesor Comercial',
     'Gestión Comercial y Ventas',
     'Promueve y vende productos o servicios, asesora a clientes según sus necesidades y cumple cuotas de ventas asignadas'),
    ('Gerente de Sucursal',
     'Gestión Comercial y Ventas',
     'Administra la operación integral de una sucursal o punto de venta: personal, inventario, servicio al cliente y resultados financieros'),

    -- Gerencia y Dirección de Empresas
    ('Administrador de Empresas',
     'Gerencia y Dirección de Empresas',
     'Gestiona los recursos de la organización, diseña estructuras organizacionales y toma decisiones estratégicas orientadas a la sostenibilidad del negocio'),
    ('Gerente de Operaciones',
     'Gerencia y Dirección de Empresas',
     'Supervisa la eficiencia operativa de la empresa, optimiza procesos productivos o de servicio y gestiona indicadores de desempeño organizacional'),
    ('Director de Área',
     'Gerencia y Dirección de Empresas',
     'Dirige un área funcional de la organización (comercial, operaciones, talento humano) alineando sus objetivos con la visión estratégica corporativa'),

    -- Finanzas y Presupuesto Empresarial
    ('Analista de Presupuestos',
     'Finanzas y Presupuesto Empresarial',
     'Formula, controla y hace seguimiento al presupuesto corporativo; analiza desviaciones y elabora reportes de ejecución presupuestal para la gerencia'),
    ('Analista de Planeación Financiera',
     'Finanzas y Presupuesto Empresarial',
     'Elabora modelos financieros, proyecciones de flujo de caja y análisis de viabilidad para apoyar la toma de decisiones estratégicas de la empresa'),
    ('Analista de Costos',
     'Finanzas y Presupuesto Empresarial',
     'Calcula, registra y analiza los costos de producción o de servicio para apoyar la fijación de precios, la eficiencia operativa y la toma de decisiones'),

    -- Logística y Cadena de Suministro
    ('Analista de Logística',
     'Logística y Cadena de Suministro',
     'Coordina el flujo de mercancías, gestiona transportistas y proveedores, y analiza indicadores logísticos para reducir costos y tiempos de entrega'),
    ('Coordinador de Cadena de Suministro',
     'Logística y Cadena de Suministro',
     'Planifica y controla la cadena de suministro desde la compra de insumos hasta la entrega al cliente, garantizando disponibilidad y eficiencia'),
    ('Analista de Inventarios',
     'Logística y Cadena de Suministro',
     'Controla y optimiza los niveles de inventario, realiza tomas físicas, analiza rotación y propone políticas de reposición para minimizar rupturas de stock'),

    -- Emprendimiento y Desarrollo de Negocios
    ('Orientador de Emprendimiento',
     'Emprendimiento y Desarrollo de Negocios',
     'Acompaña a emprendedores en la formulación y validación de modelos de negocio, planes empresariales y estrategias de acceso a financiamiento'),
    ('Asesor de Negocios',
     'Emprendimiento y Desarrollo de Negocios',
     'Brinda consultoría a pequeñas y medianas empresas en áreas de gestión, estrategia, finanzas y mercadeo para mejorar su competitividad'),
    ('Analista de Proyectos Empresariales',
     'Emprendimiento y Desarrollo de Negocios',
     'Formula, evalúa y hace seguimiento a proyectos de inversión o de mejora organizacional, aplicando metodologías de gestión de proyectos empresariales'),

    -- Calidad y Mejora de Procesos
    ('Analista de Calidad',
     'Calidad y Mejora de Procesos',
     'Implementa y hace seguimiento a los sistemas de gestión de calidad (ISO 9001), realiza auditorías internas y analiza indicadores de satisfacción'),
    ('Coordinador de Procesos',
     'Calidad y Mejora de Procesos',
     'Documenta, optimiza y controla los procesos organizacionales, lidera iniciativas de estandarización y asegura el cumplimiento de los procedimientos'),
    ('Analista de Mejora Continua',
     'Calidad y Mejora de Procesos',
     'Identifica oportunidades de mejora en los procesos de la organización aplicando metodologías Lean, Six Sigma o PHVA para aumentar la eficiencia')
ON CONFLICT (nombre) DO NOTHING;

-- ── 2. Mapping patterns ──────────────────────────────────────────────────────
-- Each INSERT resolves perfil_id via subquery so order does not matter.
-- _ in a pattern is a single-char wildcard (PostgreSQL ILIKE semantics).
-- skill_keywords per profile: 5-8 compound ILIKE patterns that cover the
-- most common titles in the Colombian job market for Administración de Empresas.

-- ── Analista Administrativo ───────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%administrativ%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%administrativ%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Analista Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asistente%administrativ%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Analista Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%apoyo%administrativ%', 0.860
FROM public.occupational_profiles WHERE nombre = 'Analista Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestion%administrativa%documental%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Analista Administrativo'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador Administrativo ────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%administrativ%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supervisor%administrativ%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Coordinador Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%lider%administrativ%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Coordinador Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%responsable%administrativ%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Coordinador Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%administrativ%operacion%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador Administrativo'
ON CONFLICT (patron) DO NOTHING;

-- ── Jefe Administrativo ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%administrativ%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%administrativ%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Jefe Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%administrativ%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Jefe Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%general%administrativ%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe Administrativo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%vicepresidente%administrativ%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Jefe Administrativo'
ON CONFLICT (patron) DO NOTHING;

-- ── Asistente de Gerencia ─────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asistente%gerencia%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Asistente de Gerencia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asistente%gerente%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Asistente de Gerencia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%secretaria%gerencia%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Asistente de Gerencia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%secretaria%ejecutiva%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Asistente de Gerencia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%apoyo%ejecutiv%gerencia%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Asistente de Gerencia'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Talento Humano ────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%talento%humano%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%recursos%humanos%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%gestion%humana%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%talento%humano%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%seleccion%personal%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%nomina%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Talento Humano ─────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%talento%humano%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%gestion%humana%', 0.955
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%recursos%humanos%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%lider%talento%humano%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supervisor%talento%humano%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Talento Humano'
ON CONFLICT (patron) DO NOTHING;

-- ── Jefe de RRHH ──────────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%recursos%humanos%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%talento%humano%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%recursos%humanos%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%talento%humano%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%gestion%humana%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%vicepresidente%talento%humano%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Jefe de RRHH'
ON CONFLICT (patron) DO NOTHING;

-- ── Jefe Comercial ────────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%comercial%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%comercial%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%comercial%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Jefe Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%lider%equipo%ventas%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Jefe Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supervisor%ventas%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Jefe Comercial'
ON CONFLICT (patron) DO NOTHING;

-- ── Ejecutivo Comercial ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%ejecutivo%comercial%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%ejecutivo%cuenta%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%ejecutivo%ventas%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%representante%ventas%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%key%account%manager%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%account%manager%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo Comercial'
ON CONFLICT (patron) DO NOTHING;

-- ── Asesor Comercial ──────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%comercial%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Asesor Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%ventas%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Asesor Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%vendedor%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Asesor Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%consultor%comercial%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Asesor Comercial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%promotor%ventas%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Asesor Comercial'
ON CONFLICT (patron) DO NOTHING;

-- ── Gerente de Sucursal ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%sucursal%', 0.970
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%administrador%sucursal%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%punto%venta%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%administrador%punto%venta%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%punto%venta%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%store%manager%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Gerente de Sucursal'
ON CONFLICT (patron) DO NOTHING;

-- ── Administrador de Empresas ─────────────────────────────────────────────────
-- Compound patterns only — avoids matching bare "administrador" (too broad)
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%administrador%empresa%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%administrador%negocio%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%general%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%general%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% ceo %', 0.900
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'ceo %', 0.900
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% ceo', 0.900
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%chief%executive%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Administrador de Empresas'
ON CONFLICT (patron) DO NOTHING;

-- ── Gerente de Operaciones ────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gerente%operaciones%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%operaciones%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%operaciones%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%operations%manager%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% coo %', 0.900
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'coo %', 0.900
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% coo', 0.900
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%chief%operating%officer%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Gerente de Operaciones'
ON CONFLICT (patron) DO NOTHING;

-- ── Director de Área ──────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%_rea%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%departamento%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%vicepresidente%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%head of operations%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%head of area%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%head of department%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%strategico%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Director de Área'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Presupuestos ──────────────────────────────────────────────────
-- Note: occupational_profiles already has 'Analista de Presupuesto' (from 036).
-- This profile is 'Analista de Presupuestos' (plural) — distinct nombre, same UNIQUE.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%presupuesto%corporativ%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%planeacion%presupuestal%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%ejecucion%presupuestal%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%presupuesto%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%budget%analyst%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuestos'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Planeación Financiera ─────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%planeacion%financiera%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%planeacion%estrategica%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%fp%a%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%financial%planning%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%proyecciones%financiera%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%planeacion%financiera%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Planeación Financiera'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Costos (Administración) ──────────────────────────────────────
-- Note: 'Analista de Costos' also appears in migration 036 (Contaduría).
-- The INSERT ... ON CONFLICT (nombre) DO NOTHING ensures idempotency:
-- this entry is skipped if the profile already exists from migration 036.
-- The mapping patterns below are complementary (not duplicated in 036).
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costos%operativos%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costeo%producto%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costos%produccion%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%costos%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%cost%analyst%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Logística ─────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%log_stica%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%distribucion%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%transporte%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%log_stica%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%logistics%analyst%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%log_stica%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Cadena de Suministro ──────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%cadena%suministro%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supply%chain%coordinator%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%cadena%abastecimiento%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%abastecimiento%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supply%chain%manager%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%compras%log_stica%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Cadena de Suministro'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Inventarios ───────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%inventario%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Inventarios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%inventarios%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Inventarios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%inventario%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Analista de Inventarios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%controlador%inventario%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Inventarios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%almacen%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Inventarios'
ON CONFLICT (patron) DO NOTHING;

-- ── Orientador de Emprendimiento ──────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%orientador%emprendimiento%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%mentor%emprendimiento%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%emprendimiento%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestor%emprendimiento%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%emprendimiento%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%promotor%emprendimiento%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Orientador de Emprendimiento'
ON CONFLICT (patron) DO NOTHING;

-- ── Asesor de Negocios ────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%negocio%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Asesor de Negocios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%consultor%negocio%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Asesor de Negocios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%consultor%empresa%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Asesor de Negocios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%pyme%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Asesor de Negocios'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%business%advisor%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Asesor de Negocios'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Proyectos Empresariales ───────────────────────────────────────
-- Note: does NOT conflict with 'Analista de Proyectos' (from 032) — different nombre.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%proyecto%empresarial%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Proyectos Empresariales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%formulacion%proyecto%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Proyectos Empresariales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestor%proyecto%empresa%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Proyectos Empresariales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%plan%negocio%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Proyectos Empresariales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%viabilidad%empresa%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Proyectos Empresariales'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Calidad ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%calidad%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%inspector%calidad%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%tecnico%calidad%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%quality%analyst%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%quality%assurance%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%calidad%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Calidad'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Procesos ───────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%procesos%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%procesos%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%procesos%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%procesos%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%process%coordinator%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%l_der%procesos%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Procesos'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Mejora Continua ───────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%mejora%continua%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%mejora%continua%', 0.955
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%lean%specialist%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%six%sigma%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%excelencia%operacional%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%optimizacion%proceso%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%continuous%improvement%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Mejora Continua'
ON CONFLICT (patron) DO NOTHING;
