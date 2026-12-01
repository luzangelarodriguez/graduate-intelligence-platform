-- Migration 036: occupational profiles — Contaduría Pública
--
-- Adds 12 profiles and their ILIKE mapping patterns for the
-- "Pregrado en Contaduría Pública" program (id=149, SNIES 108027).
--
-- Families added
-- ──────────────
--   "Contabilidad General y Financiera"  — 4 profiles
--   "Auditoría y Control"                — 3 profiles
--   "Tributaria y Fiscal"                — 3 profiles
--   "Costos, Presupuesto y Gestión"      — 2 profiles
--
-- Design notes
-- ────────────
-- * All profiles use ON CONFLICT (nombre) DO NOTHING → idempotent.
-- * All patterns use ON CONFLICT (patron)  DO NOTHING → idempotent.
-- * Patterns use _ (single-char wildcard) at accented-vowel positions
--   (e.g. p_blica matches 'pública' and 'publica').
-- * 'auditor%' and '% auditor%' instead of '%auditor%' to avoid matching
--   "auditorio" (concert hall).
-- * 'contador%' and '% contador%' as bare fallbacks (like rector% in 035).

-- ── 1. Profiles ─────────────────────────────────────────────────────────────

INSERT INTO public.occupational_profiles (nombre, familia, descripcion) VALUES
    -- Contabilidad General y Financiera
    ('Auxiliar Contable',
     'Contabilidad General y Financiera',
     'Registra operaciones contables, apoya el cierre mensual y mantiene auxiliares y libros contables'),
    ('Analista Contable',
     'Contabilidad General y Financiera',
     'Analiza y verifica registros contables, prepara estados financieros y conciliaciones bancarias'),
    ('Contador Público',
     'Contabilidad General y Financiera',
     'Gestiona la contabilidad general de la organización, firma estados financieros y da fe pública de actos contables'),
    ('Jefe de Contabilidad',
     'Contabilidad General y Financiera',
     'Dirige el área contable, supervisa el equipo y garantiza la correcta presentación de informes financieros'),

    -- Auditoría y Control
    ('Auditor Interno',
     'Auditoría y Control',
     'Evalúa el sistema de control interno, identifica riesgos y formula recomendaciones de mejora'),
    ('Revisor Fiscal',
     'Auditoría y Control',
     'Ejerce la revisoría fiscal según el Código de Comercio colombiano: dictamina estados financieros y vigila el cumplimiento normativo'),
    ('Auditor Externo',
     'Auditoría y Control',
     'Realiza auditorías independientes a estados financieros de empresas y emite opinión profesional'),

    -- Tributaria y Fiscal
    ('Analista de Impuestos',
     'Tributaria y Fiscal',
     'Prepara y presenta declaraciones tributarias (renta, IVA, retención en la fuente, ICA) ante la DIAN y entes territoriales'),
    ('Asesor Tributario',
     'Tributaria y Fiscal',
     'Asesora a personas naturales y jurídicas en planeación tributaria, cumplimiento fiscal y controversias ante la DIAN'),
    ('Analista de Costos',
     'Tributaria y Fiscal',
     'Calcula, registra y analiza costos de producción o servicios para apoyar la toma de decisiones gerenciales'),

    -- Costos, Presupuesto y Gestión
    ('Analista de Costos y Presupuesto',
     'Costos, Presupuesto y Gestión',
     'Elabora y controla el presupuesto, analiza desviaciones y apoya el costeo de productos o proyectos'),
    ('Analista de Presupuesto',
     'Costos, Presupuesto y Gestión',
     'Coordina la formulación, seguimiento y control presupuestal de la organización o de un área específica')
ON CONFLICT (nombre) DO NOTHING;

-- ── 2. Mapping patterns ──────────────────────────────────────────────────────
-- Each INSERT resolves perfil_id via subquery so order does not matter.
-- _ in a pattern is a single-char wildcard (PostgreSQL ILIKE semantics).

-- ── Auxiliar Contable ────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%contable%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Auxiliar Contable'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asistente%contable%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Auxiliar Contable'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asistente%contabilidad%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Auxiliar Contable'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista Contable ────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%contable%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista Contable'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%contabilidad%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista Contable'
ON CONFLICT (patron) DO NOTHING;

-- ── Contador Público ─────────────────────────────────────────────────────────
-- Compound patterns beat the bare fallbacks below.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'contador p_blico%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Contador Público'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% contador p_blico%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Contador Público'
ON CONFLICT (patron) DO NOTHING;

-- Bare fallbacks (like rector% in 035): catch "Contador" / "Contador@" titles
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'contador%', 0.800
FROM public.occupational_profiles WHERE nombre = 'Contador Público'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% contador%', 0.800
FROM public.occupational_profiles WHERE nombre = 'Contador Público'
ON CONFLICT (patron) DO NOTHING;

-- ── Jefe de Contabilidad ─────────────────────────────────────────────────────
-- confianza > Contador Público bare (0.800) so "Jefe Contador" resolves here if the
-- compound %jefe%contabilidad% also matches; otherwise Contador Público wins.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%contabilidad%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Jefe de Contabilidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%contable%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Jefe de Contabilidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%contabilidad%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Jefe de Contabilidad'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supervisor%contable%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Jefe de Contabilidad'
ON CONFLICT (patron) DO NOTHING;

-- ── Auditor Interno ──────────────────────────────────────────────────────────
-- Compound patterns only — avoids matching "auditorio de música" etc.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'auditor interno%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Auditor Interno'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% auditor interno%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Auditor Interno'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auditor%interno%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Auditor Interno'
ON CONFLICT (patron) DO NOTHING;

-- ── Revisor Fiscal ───────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'revisor fiscal%', 0.970
FROM public.occupational_profiles WHERE nombre = 'Revisor Fiscal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% revisor fiscal%', 0.970
FROM public.occupational_profiles WHERE nombre = 'Revisor Fiscal'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%revisor%fiscal%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Revisor Fiscal'
ON CONFLICT (patron) DO NOTHING;

-- ── Auditor Externo ──────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'auditor externo%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Auditor Externo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% auditor externo%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Auditor Externo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auditor%externo%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Auditor Externo'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Impuestos ────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%impuestos%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Impuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%tributar%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Impuestos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%impuestos%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Analista de Impuestos'
ON CONFLICT (patron) DO NOTHING;

-- ── Asesor Tributario ────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%tributar%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Asesor Tributario'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%consultor%tributar%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Asesor Tributario'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%tributar%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Asesor Tributario'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Costos ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costos%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costeo%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Costos y Presupuesto ─────────────────────────────────────────
-- confianza > Analista de Costos (0.940) so compound wins when both keywords present
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%costos%presupuesto%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos y Presupuesto'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%presupuesto%costos%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Costos y Presupuesto'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Presupuesto ──────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%presupuesto%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuesto'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%presupuesto%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuesto'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%presupuesto%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Presupuesto'
ON CONFLICT (patron) DO NOTHING;
