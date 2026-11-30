-- Migration 035: occupational profiles — Educación Infantil y Preescolar
--
-- Adds 12 profiles and their ILIKE mapping patterns for the
-- "Licenciatura en Educación Infantil" program (id=148).
--
-- Families added
-- ──────────────
--   "Docencia en Primera Infancia y Preescolar"  — 4 profiles
--   "Apoyo Pedagógico e Inclusión"               — 3 profiles
--   "Coordinación y Gestión Educativa"           — 4 profiles
--   "Orientación y Bienestar Escolar"            — 1 profile
--
-- Design notes
-- ────────────
-- * All profiles use ON CONFLICT (nombre) DO NOTHING → idempotent.
-- * All patterns use ON CONFLICT (patron)  DO NOTHING → idempotent.
-- * Patterns are compound (keyword + domain qualifier) to avoid collisions
--   with existing generic patterns from migrations 032 and 034.
-- * rector% / % rector% at 0.800 cover the gender-neutral form "Rector@"
--   common in Colombian job postings, without matching "director".
-- * Titles in the DB may carry or omit accent marks; patterns use _ (single-char
--   wildcard) at accented-vowel positions (e.g. transici_n matches 'transición' and 'transicion').

-- ── 1. Profiles ─────────────────────────────────────────────────────────────

INSERT INTO public.occupational_profiles (nombre, familia, descripcion) VALUES
    -- Docencia en Primera Infancia y Preescolar
    ('Docente de Preescolar',
     'Docencia en Primera Infancia y Preescolar',
     'Imparte clases en grados de preescolar, jardín o primera infancia en instituciones educativas'),
    ('Docente de Transición',
     'Docencia en Primera Infancia y Preescolar',
     'Enseña en el grado de transición (último año de preescolar antes de primaria)'),
    ('Pedagogo de Primera Infancia',
     'Docencia en Primera Infancia y Preescolar',
     'Diseña e implementa propuestas pedagógicas para el desarrollo integral de la primera infancia'),
    ('Docente Bilingüe de Preescolar',
     'Docencia en Primera Infancia y Preescolar',
     'Imparte clases de preescolar en dos idiomas (español e inglés) siguiendo metodologías bilingües'),

    -- Apoyo Pedagógico e Inclusión
    ('Auxiliar Pedagógico',
     'Apoyo Pedagógico e Inclusión',
     'Apoya al docente titular en la planificación y ejecución de actividades pedagógicas'),
    ('Auxiliar de Aula',
     'Apoyo Pedagógico e Inclusión',
     'Acompaña a niños dentro del aula, apoya la gestión del grupo y el desarrollo de actividades'),
    ('Docente o Mentor de Inclusión',
     'Apoyo Pedagógico e Inclusión',
     'Diseña estrategias y acompaña procesos de inclusión educativa para estudiantes con necesidades diversas'),

    -- Coordinación y Gestión Educativa
    ('Coordinador de Preescolar',
     'Coordinación y Gestión Educativa',
     'Gestiona y coordina la sección de preescolar o jardín: equipo docente, horarios y procesos pedagógicos'),
    ('Coordinador de Convivencia Escolar',
     'Coordinación y Gestión Educativa',
     'Promueve la convivencia pacífica, previene el acoso y gestiona los conflictos en la comunidad educativa'),
    ('Coordinador Académico',
     'Coordinación y Gestión Educativa',
     'Supervisa el currículo, los procesos académicos y la calidad educativa de la institución'),
    ('Director o Rector de Jardín o Colegio',
     'Coordinación y Gestión Educativa',
     'Dirige la institución educativa: planeación estratégica, gestión del talento humano y relación con la comunidad'),

    -- Orientación y Bienestar Escolar
    ('Psicólogo/Orientador Escolar',
     'Orientación y Bienestar Escolar',
     'Brinda orientación psicoeducativa, acompaña el bienestar socioemocional y apoya la comunidad escolar')
ON CONFLICT (nombre) DO NOTHING;

-- ── 2. Mapping patterns ──────────────────────────────────────────────────────
-- Each INSERT resolves perfil_id via subquery so order does not matter.
-- Patterns are intentionally compound to minimise false positives.
-- _ in a pattern is a single-char wildcard (PostgreSQL ILIKE semantics).

-- ── Docente de Preescolar ────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%preescolar%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Docente de Preescolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%primera infancia%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Docente de Preescolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%jard_n%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Docente de Preescolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%maestro%preescolar%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Docente de Preescolar'
ON CONFLICT (patron) DO NOTHING;

-- ── Docente de Transición ────────────────────────────────────────────────────
-- confianza > %docente%preescolar% (0.930) so "Docente de Transición" wins over
-- "Docente de Preescolar" when both keywords appear in the title.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%grado transici_n%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Docente de Transición'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%transici_n%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Docente de Transición'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%profesor%transici_n%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Docente de Transición'
ON CONFLICT (patron) DO NOTHING;

-- ── Pedagogo de Primera Infancia ─────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%pedagogo%primera infancia%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Pedagogo de Primera Infancia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%pedagogo%jard_n%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Pedagogo de Primera Infancia'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%pedagogo%preescolar%', 0.890
FROM public.occupational_profiles WHERE nombre = 'Pedagogo de Primera Infancia'
ON CONFLICT (patron) DO NOTHING;

-- ── Docente Bilingüe de Preescolar ──────────────────────────────────────────
-- confianza > %docente%preescolar% (0.930) so the bilingual profile wins.
-- biling_e matches both "bilingüe" (ü→_) and "bilingue" (u→_).
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%biling_e%preescolar%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Docente Bilingüe de Preescolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%biling_e%preescolar%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Docente Bilingüe de Preescolar'
ON CONFLICT (patron) DO NOTHING;

-- ── Auxiliar Pedagógico ──────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%pedag_gic%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Auxiliar Pedagógico'
ON CONFLICT (patron) DO NOTHING;

-- ── Auxiliar de Aula ─────────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%aula%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Auxiliar de Aula'
ON CONFLICT (patron) DO NOTHING;

-- ── Docente o Mentor de Inclusión ───────────────────────────────────────────
-- %auxiliar%pedag_gic%inclusi_n% (0.940) beats %auxiliar%pedag_gic% (0.930) so
-- "Auxiliar Pedagógico para la Inclusión" resolves here.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%pedag_gic%inclusi_n%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Docente o Mentor de Inclusión'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%mentor%inclusi_n%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Docente o Mentor de Inclusión'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%docente%inclusi_n%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Docente o Mentor de Inclusión'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%inclusi_n%diversidad%escolar%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Docente o Mentor de Inclusión'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Preescolar ────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%preescolar%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Preescolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%jard_n%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Preescolar'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Convivencia Escolar ───────────────────────────────────────
-- confianza > %coordinador%preescolar% (0.950) so convivencia wins when both appear.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%convivencia%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Convivencia Escolar'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador Académico ────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%acad_mico%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador Académico'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%gestor%pedag_gic%', 0.820
FROM public.occupational_profiles WHERE nombre = 'Coordinador Académico'
ON CONFLICT (patron) DO NOTHING;

-- ── Director o Rector de Jardín o Colegio ───────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%rector%jard_n%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%rector%preescolar%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%rector%colegio%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%jard_n%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%director%colegio%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

-- word-boundary fallbacks for "Rector@" and similar: avoids matching "director"
-- which ends in "rector" but would be caught by %rector%.
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, 'rector%', 0.800
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '% rector%', 0.800
FROM public.occupational_profiles WHERE nombre = 'Director o Rector de Jardín o Colegio'
ON CONFLICT (patron) DO NOTHING;

-- ── Psicólogo/Orientador Escolar ─────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%psic_logo%orientador%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Psicólogo/Orientador Escolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%orientador%escolar%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Psicólogo/Orientador Escolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%psic_logo%escolar%', 0.920
FROM public.occupational_profiles WHERE nombre = 'Psicólogo/Orientador Escolar'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%orientador%educativ%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Psicólogo/Orientador Escolar'
ON CONFLICT (patron) DO NOTHING;
