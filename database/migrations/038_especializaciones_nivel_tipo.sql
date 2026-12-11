-- Migration 038: add nivel_tipo ('pregrado'|'especializacion') to especializaciones.
-- The existing `nivel` column uses values like 'Posgrado'/'Especialización' and is NOT touched.
-- nivel_tipo is used by /api/programs/catalog for the Observatorio segmentador.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name   = 'especializaciones'
          AND column_name  = 'nivel_tipo'
    ) THEN
        ALTER TABLE especializaciones
            ADD COLUMN nivel_tipo TEXT NOT NULL DEFAULT 'especializacion';
        RAISE NOTICE 'Column nivel_tipo added to especializaciones';
    ELSE
        RAISE NOTICE 'Column nivel_tipo already exists in especializaciones — skipping ADD';
    END IF;
END $$;

-- Set pregrado for the known ids (idempotent).
UPDATE especializaciones
   SET nivel_tipo = 'pregrado'
 WHERE id IN (109, 146, 147, 148, 149, 150)
   AND nivel_tipo <> 'pregrado';
