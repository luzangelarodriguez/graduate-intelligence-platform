-- Migration 037: occupational profiles — Seguridad y Salud en el Trabajo
--
-- Adds 12 profiles and their ILIKE mapping patterns for the
-- "Pregrado en Administración de la Seguridad y Salud en el Trabajo"
-- program (id=150, SNIES 109058).
--
-- Families added
-- ──────────────
--   "Gestión del SG-SST"               — 3 profiles
--   "Seguridad Industrial y HSE"       — 3 profiles
--   "Salud Ocupacional e Higiene"      — 3 profiles
--   "Gestión de Riesgos y Emergencias" — 3 profiles
--
-- Design notes
-- ────────────
-- * ON CONFLICT (nombre) DO NOTHING → profiles are idempotent.
-- * ON CONFLICT (patron)  DO NOTHING → patterns are idempotent.
-- * Patterns use _ (single-char wildcard) at accented-vowel positions.
-- * No bare %sst%  — too broad; use compound patterns only.
-- * No bare %hse%  — use hse% / % hse% / %gestor%hse% / %director%hse%.

-- ── 1. Profiles ─────────────────────────────────────────────────────────────

INSERT INTO public.occupational_profiles (nombre, familia, descripcion) VALUES
    -- Gestión del SG-SST
    ('Coordinador SST',
     'Gestión del SG-SST',
     'Diseña, implementa y mantiene el Sistema de Gestión de Seguridad y Salud en el Trabajo conforme a la normativa colombiana'),
    ('Profesional SST',
     'Gestión del SG-SST',
     'Ejecuta actividades del SG-SST: identificación de peligros, valoración de riesgos, seguimiento de indicadores y auditorías internas'),
    ('Asesor SST',
     'Gestión del SG-SST',
     'Brinda consultoría a empresas en la implementación del SG-SST, certificaciones y cumplimiento legal ante la ARL y el Ministerio de Trabajo'),

    -- Seguridad Industrial y HSE
    ('Inspector de Seguridad Industrial',
     'Seguridad Industrial y HSE',
     'Realiza inspecciones de puestos de trabajo, verifica el uso de EPP y reporta condiciones inseguras'),
    ('Gestor HSE',
     'Seguridad Industrial y HSE',
     'Gestiona los procesos de salud, seguridad y medio ambiente (HSE) en proyectos de construcción, minería o industria'),
    ('Técnico en Seguridad Industrial',
     'Seguridad Industrial y HSE',
     'Apoya la operación del SG-SST, realiza inspecciones rutinarias, actualiza la documentación y lidera brigadas'),

    -- Salud Ocupacional e Higiene
    ('Médico del Trabajo',
     'Salud Ocupacional e Higiene',
     'Realiza evaluaciones médicas ocupacionales, gestiona la vigilancia epidemiológica y asesora en enfermedades laborales'),
    ('Enfermero/a Ocupacional',
     'Salud Ocupacional e Higiene',
     'Brinda atención de primeros auxilios, desarrolla programas de promoción y prevención, y coordina exámenes médicos'),
    ('Higienista Industrial',
     'Salud Ocupacional e Higiene',
     'Identifica, evalúa y controla factores de riesgo higiénico (ruido, polvo, sustancias químicas) en el ambiente de trabajo'),

    -- Gestión de Riesgos y Emergencias
    ('Analista de Riesgos Laborales',
     'Gestión de Riesgos y Emergencias',
     'Elabora matrices de riesgos, analiza accidentes e incidentes y formula planes de acción correctivos y preventivos'),
    ('Coordinador de Emergencias',
     'Gestión de Riesgos y Emergencias',
     'Diseña y lidera los planes de emergencia, coordina brigadas y organiza simulacros en la organización'),
    ('Director HSE',
     'Gestión de Riesgos y Emergencias',
     'Dirige la estrategia corporativa de salud, seguridad y medio ambiente, garantizando el cumplimiento normativo y la cultura preventiva')
ON CONFLICT (nombre) DO NOTHING;

-- ── 2. Mapping patterns ──────────────────────────────────────────────────────

-- ── Coordinador SST ──────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%sst%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%seguridad%salud%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%hse%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Coordinador SST'
ON CONFLICT (patron) DO NOTHING;

-- ── Profesional SST ──────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%profesional%sst%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Profesional SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%profesional%seguridad%salud%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Profesional SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%sst%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Profesional SST'
ON CONFLICT (patron) DO NOTHING;

-- ── Asesor SST ───────────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%sst%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Asesor SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%asesor%seguridad%salud%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Asesor SST'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%consultor%sst%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Asesor SST'
ON CONFLICT (patron) DO NOTHING;

-- ── Inspector de Seguridad Industrial ────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%inspector%sst%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Inspector de Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%inspector%seguridad%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Inspector de Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%inspector%industrial%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Inspector de Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

-- ── Gestor HSE ───────────────────────────────────────────────────────────────
-- Compound patterns beat the bare hse% / % hse% fallbacks
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestor%hse%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Gestor HSE'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%especialista%hse%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Gestor HSE'
ON CONFLICT (patron) DO NOTHING;

-- Bare prefix fallbacks: match "HSE Manager", "HSE Coordinator" etc.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'hse%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Gestor HSE'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% hse%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Gestor HSE'
ON CONFLICT (patron) DO NOTHING;

-- ── Técnico en Seguridad Industrial ──────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%tecnico%seguridad%industrial%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Técnico en Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%tecnico%sst%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Técnico en Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%sst%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Técnico en Seguridad Industrial'
ON CONFLICT (patron) DO NOTHING;

-- ── Médico del Trabajo ───────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%medico%trabajo%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Médico del Trabajo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%medico%ocupacional%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Médico del Trabajo'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%medicina%laboral%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Médico del Trabajo'
ON CONFLICT (patron) DO NOTHING;

-- ── Enfermero/a Ocupacional ───────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%enfermero%ocupacional%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Enfermero/a Ocupacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%enfermera%ocupacional%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Enfermero/a Ocupacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%enfermero%laboral%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Enfermero/a Ocupacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%enfermera%laboral%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Enfermero/a Ocupacional'
ON CONFLICT (patron) DO NOTHING;

-- ── Higienista Industrial ─────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%higienista%industrial%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Higienista Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%higienista%ocupacional%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Higienista Industrial'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%higiene%industrial%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Higienista Industrial'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Riesgos Laborales ─────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%riesgo%laboral%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Analista de Riesgos Laborales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%riesgo%ocupacional%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Riesgos Laborales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestion%riesgo%laboral%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Riesgos Laborales'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Emergencias ────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%emergencia%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Emergencias'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%brigada%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Emergencias'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%brigada%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Emergencias'
ON CONFLICT (patron) DO NOTHING;

-- ── Director HSE ──────────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%hse%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Director HSE'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%sst%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Director HSE'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%seguridad%salud%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Director HSE'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%hse%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Director HSE'
ON CONFLICT (patron) DO NOTHING;
