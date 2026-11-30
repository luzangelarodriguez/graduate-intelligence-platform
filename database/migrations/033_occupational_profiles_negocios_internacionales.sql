-- Migration 033: occupational profiles — Comercio Exterior, Logística Internacional,
--                Compras y Negocios Internacionales
--
-- Adds 9 profiles and their ILIKE mapping patterns for the
-- "Pregrado en Negocios Internacionales" program (id=147).
--
-- Families added
-- ──────────────
--   "Comercio Exterior y Aduanas"       — 3 profiles
--   "Logística Internacional"            — 2 profiles
--   "Compras y Negocios Internacionales" — 4 profiles
--
-- Design notes
-- ────────────
-- * All profiles use ON CONFLICT (nombre) DO NOTHING → idempotent.
-- * All patterns use ON CONFLICT (patron)  DO NOTHING → idempotent.
-- * Patterns are compound (keyword + domain qualifier) to avoid collisions
--   with existing generic patterns (e.g. %analista%proyecto%, %data analyst%).
-- * Where multiple patterns can match a single title the engine picks the one
--   with the highest confianza — no manual disambiguation is needed.

-- ── 1. Profiles ─────────────────────────────────────────────────────────────

INSERT INTO public.occupational_profiles (nombre, familia, descripcion) VALUES
    -- Comercio Exterior y Aduanas
    ('Analista de Comercio Exterior',
     'Comercio Exterior y Aduanas',
     'Gestiona operaciones de comercio exterior: trámites, aranceles, Incoterms y acuerdos comerciales'),
    ('Analista de Aduanas',
     'Comercio Exterior y Aduanas',
     'Tramita importaciones y exportaciones ante aduanas (DIAN), gestiona agenciamiento aduanero'),
    ('Coordinador de Comercio Exterior',
     'Comercio Exterior y Aduanas',
     'Coordina el área de comercio exterior: equipo, procesos, cumplimiento normativo'),

    -- Logística Internacional
    ('Analista de Logística Internacional',
     'Logística Internacional',
     'Gestiona operaciones de carga internacional, freight forwarding y cadena de suministro global'),
    ('Coordinador de Logística Internacional',
     'Logística Internacional',
     'Coordina la operación logística internacional: transportistas, navieras, operadores aéreos y almacenes'),

    -- Compras y Negocios Internacionales
    ('Analista de Compras Internacionales',
     'Compras y Negocios Internacionales',
     'Gestiona proveedores y procesos de compras en mercados internacionales'),
    ('Negociador Internacional',
     'Compras y Negocios Internacionales',
     'Negocia contratos y acuerdos comerciales con contrapartes extranjeras'),
    ('Analista de Negocios Internacionales',
     'Compras y Negocios Internacionales',
     'Analiza oportunidades de expansión y operación en mercados internacionales'),
    ('Ejecutivo de Desarrollo Internacional',
     'Compras y Negocios Internacionales',
     'Desarrolla nuevos mercados y canales comerciales internacionales; gestión de cuentas clave')
ON CONFLICT (nombre) DO NOTHING;

-- ── 2. Mapping patterns ──────────────────────────────────────────────────────
-- Each INSERT resolves perfil_id via subquery so order does not matter.
-- Patterns are intentionally compound to minimise false positives.

-- ── Analista de Comercio Exterior ────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%comercio exterior%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Comercio Exterior'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%foreign trade%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Comercio Exterior'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%comex%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Analista de Comercio Exterior'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Aduanas ──────────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%agente de aduanas%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Aduanas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%analista%aduan%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Aduanas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%aduana%importa%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Analista de Aduanas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%aduana%exporta%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Analista de Aduanas'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%auxiliar%aduan%', 0.870
FROM public.occupational_profiles WHERE nombre = 'Analista de Aduanas'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Comercio Exterior ─────────────────────────────────────────
-- Higher confidence than %comercio exterior% (0.950) so "Coordinador de …" wins
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%comercio exterior%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Comercio Exterior'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Logística Internacional ──────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%logistica internacional%', 0.950
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%freight forwarder%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%agente de carga%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%supply chain internacional%', 0.900
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%carga internacional%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Analista de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

-- ── Coordinador de Logística Internacional ───────────────────────────────────
-- Higher confidence than %logistica internacional% (0.950) so coordinator wins
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%coordinador%logistica internacional%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

-- "jefe de carga internacional" → confianza > %carga internacional% (0.880) so wins
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%carga internacional%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Coordinador de Logística Internacional'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Compras Internacionales ──────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%compras internacional%', 0.930
FROM public.occupational_profiles WHERE nombre = 'Analista de Compras Internacionales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%responsable%compras internacional%', 0.940
FROM public.occupational_profiles WHERE nombre = 'Analista de Compras Internacionales'
ON CONFLICT (patron) DO NOTHING;

-- ── Negociador Internacional ─────────────────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%negociador internacional%', 0.960
FROM public.occupational_profiles WHERE nombre = 'Negociador Internacional'
ON CONFLICT (patron) DO NOTHING;

-- ── Analista de Negocios Internacionales ─────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%negocios internacionales%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Analista de Negocios Internacionales'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%jefe%negocios internacional%', 0.910
FROM public.occupational_profiles WHERE nombre = 'Analista de Negocios Internacionales'
ON CONFLICT (patron) DO NOTHING;

-- ── Ejecutivo de Desarrollo Internacional ────────────────────────────────────
INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%business development%', 0.870
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo de Desarrollo Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%ejecutivo%cuenta%internacional%', 0.880
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo de Desarrollo Internacional'
ON CONFLICT (patron) DO NOTHING;

INSERT INTO public.job_profile_mappings (perfil_id, patron, confianza)
SELECT id, '%ejecutivo internacional%', 0.830
FROM public.occupational_profiles WHERE nombre = 'Ejecutivo de Desarrollo Internacional'
ON CONFLICT (patron) DO NOTHING;
