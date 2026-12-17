/**
 * Tests for the nivel segmentation pure functions in ObservatorioStorytelling.
 */
import { describe, it, expect } from 'vitest';
import { PROGRAMS, nivelForId, firstProgramOfNivel, mergeCatalog, NivelPrograma, ProgramEntry } from './ObservatorioStorytelling';

describe('PROGRAMS constant', () => {
  it('every program has a nivel field', () => {
    for (const p of PROGRAMS) {
      expect(['pregrado', 'especializacion']).toContain(p.nivel);
    }
  });

  it('pregrado ids are 109, 146, 147, 148, 149, 150', () => {
    const pregradoIds = PROGRAMS.filter(p => p.nivel === 'pregrado').map(p => p.id).sort((a, b) => a - b);
    expect(pregradoIds).toEqual([109, 146, 147, 148, 149, 150]);
  });

  it('all other ids are especializacion', () => {
    const espIds = PROGRAMS.filter(p => p.nivel === 'especializacion').map(p => p.id);
    for (const id of espIds) {
      expect([109, 146, 147, 148, 149, 150]).not.toContain(id);
    }
  });
});

describe('nivelForId', () => {
  it('returns pregrado for id 150', () => {
    expect(nivelForId(150)).toBe('pregrado');
  });

  it('returns pregrado for id 109', () => {
    expect(nivelForId(109)).toBe('pregrado');
  });

  it('returns especializacion for id 13', () => {
    expect(nivelForId(13)).toBe('especializacion');
  });

  it('returns especializacion for id 11', () => {
    expect(nivelForId(11)).toBe('especializacion');
  });

  it('returns especializacion as default for unknown id', () => {
    expect(nivelForId(9999)).toBe('especializacion');
  });

  it('a direct link ?program=150 resolves to pregrado nivel', () => {
    // simulate: nivelForId(150) must be 'pregrado' so the UI opens the right tab
    const id = 150;
    const nivel: NivelPrograma = nivelForId(id);
    expect(nivel).toBe('pregrado');
    // and the program should appear in the filtered list for that nivel
    const programasDelNivel = PROGRAMS.filter(p => p.nivel === nivel);
    expect(programasDelNivel.some(p => p.id === id)).toBe(true);
  });
});

describe('firstProgramOfNivel', () => {
  it('returns a valid pregrado program id', () => {
    const id = firstProgramOfNivel('pregrado');
    const prog = PROGRAMS.find(p => p.id === id);
    expect(prog).toBeDefined();
    expect(prog!.nivel).toBe('pregrado');
  });

  it('returns a valid especializacion program id', () => {
    const id = firstProgramOfNivel('especializacion');
    const prog = PROGRAMS.find(p => p.id === id);
    expect(prog).toBeDefined();
    expect(prog!.nivel).toBe('especializacion');
  });
});

describe('nivelForId with dynamic list', () => {
  it('uses provided programs list instead of default PROGRAMS', () => {
    const customPrograms: ProgramEntry[] = [
      { id: 999, nivel: 'pregrado', label: 'API-only Pregrado', nombre: 'API-only Pregrado', creditos: null, duracion: null, periodicidad: null },
    ];
    expect(nivelForId(999, customPrograms)).toBe('pregrado');
    // Not in PROGRAMS, falls back to especializacion when no list given
    expect(nivelForId(999)).toBe('especializacion');
  });
});

describe('firstProgramOfNivel with dynamic list', () => {
  it('returns id from provided list', () => {
    const customPrograms: ProgramEntry[] = [
      { id: 999, nivel: 'pregrado', label: 'API-only Pregrado', nombre: 'API-only Pregrado', creditos: null, duracion: null, periodicidad: null },
      { id: 998, nivel: 'especializacion', label: 'API-only Esp', nombre: 'API-only Esp', creditos: null, duracion: null, periodicidad: null },
    ];
    expect(firstProgramOfNivel('pregrado', customPrograms)).toBe(999);
    expect(firstProgramOfNivel('especializacion', customPrograms)).toBe(998);
  });
});

describe('mergeCatalog', () => {
  const knownId = PROGRAMS[0].id; // first static program

  it('preserves label, creditos, duracion, periodicidad for known IDs from PROGRAMS', () => {
    const staticEntry = PROGRAMS[0];
    const apiRows = [
      {
        id: staticEntry.id,
        label: 'API label (should be ignored)',
        nombre: 'API nombre (should be ignored)',
        nivel: 'especializacion' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    const found = merged.find(p => p.id === staticEntry.id);
    expect(found).toBeDefined();
    expect(found!.label).toBe(staticEntry.label);
    expect(found!.creditos).toBe(staticEntry.creditos);
    expect(found!.duracion).toBe(staticEntry.duracion);
    expect(found!.periodicidad).toBe(staticEntry.periodicidad);
  });

  it('strips "Pregrado en " prefix for API-only programs', () => {
    const apiRows = [
      {
        id: 9001,
        label: 'Pregrado en Ingeniería de Sistemas',
        nombre: 'Pregrado en Ingeniería de Sistemas',
        nivel: 'pregrado' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    const found = merged.find(p => p.id === 9001);
    expect(found).toBeDefined();
    expect(found!.label).toBe('Ingeniería de Sistemas');
  });

  it('strips "Especialización en " prefix for API-only programs', () => {
    const apiRows = [
      {
        id: 9002,
        label: 'Especialización en Gerencia de Proyectos',
        nombre: 'Especialización en Gerencia de Proyectos',
        nivel: 'especializacion' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    const found = merged.find(p => p.id === 9002);
    expect(found!.label).toBe('Gerencia de Proyectos');
  });

  it('assigns correct nivel from API for API-only programs', () => {
    const apiRows = [
      {
        id: 9003,
        label: 'Pregrado en Algo',
        nombre: 'Pregrado en Algo',
        nivel: 'pregrado' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    const found = merged.find(p => p.id === 9003);
    expect(found!.nivel).toBe('pregrado');
  });

  it('sets null creditos/duracion/periodicidad for API-only programs', () => {
    const apiRows = [
      {
        id: 9004,
        label: 'API Program',
        nombre: 'API Program',
        nivel: 'especializacion' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    const found = merged.find(p => p.id === 9004);
    expect(found!.creditos).toBeNull();
    expect(found!.duracion).toBeNull();
    expect(found!.periodicidad).toBeNull();
  });

  it('when apiRows is non-empty, only programs from the API appear (no static fallback appended)', () => {
    // The API returned only one program — the selector should show ONLY that one.
    const apiRows = [
      {
        id: knownId,
        label: 'whatever',
        nombre: 'whatever',
        nivel: 'especializacion' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    // Only the API-returned program should be in the list.
    expect(merged.length).toBe(1);
    expect(merged[0].id).toBe(knownId);
    // Static programs absent from the API are NOT appended.
    const staticAbsent = PROGRAMS.filter(p => p.id !== knownId);
    for (const p of staticAbsent) {
      expect(merged.some(m => m.id === p.id)).toBe(false);
    }
  });

  it('when apiRows is empty, includes all static programs (API-failure fallback)', () => {
    const merged = mergeCatalog([]);
    for (const p of PROGRAMS) {
      expect(merged.some(m => m.id === p.id)).toBe(true);
    }
    expect(merged.length).toBe(PROGRAMS.length);
  });

  it('merged list works with nivelForId and firstProgramOfNivel', () => {
    const apiRows = [
      {
        id: 9005,
        label: 'Pregrado en Nutrición',
        nombre: 'Pregrado en Nutrición',
        nivel: 'pregrado' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    expect(nivelForId(9005, merged)).toBe('pregrado');
    expect(firstProgramOfNivel('pregrado', merged)).toBeDefined();
  });

  it('known pregrado ID keeps pregrado nivel even when API returns especializacion (bug fix)', () => {
    // This is the production bug: migration 038 not yet applied means the API fallback
    // returns 'especializacion' for ALL rows.  mergeCatalog must NOT adopt that.
    const pregradoId = 150; // known pregrado in PROGRAMS
    const apiRowsWithWrongNivel = [
      {
        id: pregradoId,
        label: 'whatever from API',
        nombre: 'whatever from API',
        nivel: 'especializacion' as const, // API fallback returns wrong nivel
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRowsWithWrongNivel);
    const found = merged.find(p => p.id === pregradoId);
    expect(found).toBeDefined();
    // Static PROGRAMS is authoritative: nivel must be 'pregrado', not the API's 'especializacion'
    expect(found!.nivel).toBe('pregrado');
    // nivelForId using the merged list must also return 'pregrado'
    expect(nivelForId(pregradoId, merged)).toBe('pregrado');
    // program 150 must appear in the pregrado-filtered list
    const pregradoList = merged.filter(p => p.nivel === 'pregrado');
    expect(pregradoList.some(p => p.id === pregradoId)).toBe(true);
  });

  it('deep link ?program=150 opens pregrado segment even when API returns wrong nivel', () => {
    // Simulate component init: nivelForId before catalog load uses static PROGRAMS
    expect(nivelForId(150)).toBe('pregrado');
    // After catalog loads with wrong nivel from API: merged list still has 'pregrado'
    const apiRows = PROGRAMS.map(p => ({
      ...p,
      nivel: 'especializacion' as const, // all wrong
    }));
    const merged = mergeCatalog(apiRows);
    // Known IDs keep their static nivel
    expect(merged.find(p => p.id === 150)!.nivel).toBe('pregrado');
    expect(merged.find(p => p.id === 13)!.nivel).toBe('especializacion');
  });

  it('deep link ?program=13 opens especializacion segment', () => {
    // Program 13 is in PROGRAMS as especializacion
    expect(nivelForId(13)).toBe('especializacion');
    const merged = mergeCatalog([]);
    expect(nivelForId(13, merged)).toBe('especializacion');
    const espList = merged.filter(p => p.nivel === 'especializacion');
    expect(espList.some(p => p.id === 13)).toBe(true);
  });

  it('deep link with ID not in catalog falls back to first program of guessed nivel', () => {
    // Simulate: ?program=150 but catalog no longer contains 150 (e.g. removed or no microcurrículos).
    const catalogWithout150 = PROGRAMS.filter(p => p.id !== 150);
    const urlParamId = 150;
    // nivelForId with static PROGRAMS guesses 'pregrado'
    const guessedNivel = nivelForId(urlParamId); // uses static PROGRAMS
    expect(guessedNivel).toBe('pregrado');
    // firstProgramOfNivel picks first pregrado from the catalog that doesn't have 150
    const fallbackId = firstProgramOfNivel(guessedNivel, catalogWithout150);
    const fallbackProg = catalogWithout150.find(p => p.id === fallbackId);
    expect(fallbackProg).toBeDefined();
    expect(fallbackProg!.nivel).toBe('pregrado');
  });

  it('deep link with completely unknown ID falls back to first especializacion', () => {
    // ID 9999 is not in PROGRAMS or catalog: nivelForId defaults to 'especializacion'
    const guessedNivel = nivelForId(9999);
    expect(guessedNivel).toBe('especializacion');
    const merged = mergeCatalog([]);
    const fallbackId = firstProgramOfNivel(guessedNivel, merged);
    expect(merged.find(p => p.id === fallbackId)?.nivel).toBe('especializacion');
  });

  it('deep link with API-only ID resolves using merged list', () => {
    // Simulate: ?program=9006 arrives; program exists only in API
    const apiOnlyId = 9006;
    const apiRows = [
      {
        id: apiOnlyId,
        label: 'Especialización en Telemedicina',
        nombre: 'Especialización en Telemedicina',
        nivel: 'especializacion' as const,
        creditos: null,
        duracion: null,
        periodicidad: null,
      },
    ];
    const merged = mergeCatalog(apiRows);
    // After catalog loads, component looks for urlParamId in merged list
    const found = merged.find(p => p.id === apiOnlyId);
    expect(found).toBeDefined();
    expect(found!.nivel).toBe('especializacion');
    // nivelForId also works
    expect(nivelForId(apiOnlyId, merged)).toBe('especializacion');
  });
});

describe('nivel filtering', () => {
  it('changing to pregrado keeps current program when it belongs to pregrado', () => {
    // simulate handleNivelChange('pregrado') when programaId=150 (pregrado)
    const programaId = 150;
    const newNivel: NivelPrograma = 'pregrado';
    const currentStillValid = PROGRAMS.find(p => p.id === programaId)?.nivel === newNivel;
    expect(currentStillValid).toBe(true);
    // so programaId stays 150
  });

  it('changing to especializacion when on pregrado switches to first especializacion', () => {
    // simulate handleNivelChange('especializacion') when programaId=150 (pregrado)
    const programaId = 150;
    const newNivel: NivelPrograma = 'especializacion';
    const currentStillValid = PROGRAMS.find(p => p.id === programaId)?.nivel === newNivel;
    expect(currentStillValid).toBe(false);
    // so we fall back to firstProgramOfNivel('especializacion')
    const fallback = firstProgramOfNivel(newNivel);
    expect(PROGRAMS.find(p => p.id === fallback)?.nivel).toBe('especializacion');
  });

  it('programasDelNivel only contains programs of the selected nivel', () => {
    for (const nivel of ['pregrado', 'especializacion'] as NivelPrograma[]) {
      const filtered = PROGRAMS.filter(p => p.nivel === nivel);
      expect(filtered.length).toBeGreaterThan(0);
      for (const p of filtered) {
        expect(p.nivel).toBe(nivel);
      }
    }
  });
});

// ---------------------------------------------------------------------------
// Brechas expansion deduplication
// Tests that the "Otras brechas detectadas" section never repeats rows from topBrechas.
// The deduplication logic mirrors the IIFE inside the JSX:
//   otrasBrechas = brechas.filter(b => !topSkillNames.has(b.skill))
// ---------------------------------------------------------------------------
describe('brechas expansion deduplication', () => {
  type Brecha = { skill: string; frecuencia_mercado?: number; tipo_skill?: string };

  function computeOtrasBrechas(topBrechas: Brecha[], allBrechas: Brecha[]): Brecha[] {
    const topSkillNames = new Set(topBrechas.map(b => b.skill));
    return [...allBrechas]
      .filter(b => !topSkillNames.has(b.skill))
      .sort((a, b) => (b.frecuencia_mercado ?? 0) - (a.frecuencia_mercado ?? 0));
  }

  it('otrasBrechas excludes all skills already in topBrechas', () => {
    const topBrechas: Brecha[] = [
      { skill: 'excel', frecuencia_mercado: 50 },
      { skill: 'liderazgo', frecuencia_mercado: 40 },
    ];
    const allBrechas: Brecha[] = [
      { skill: 'excel', frecuencia_mercado: 50 },
      { skill: 'liderazgo', frecuencia_mercado: 40 },
      { skill: 'power bi', frecuencia_mercado: 20 },
      { skill: 'comunicacion', frecuencia_mercado: 10 },
    ];
    const otras = computeOtrasBrechas(topBrechas, allBrechas);
    expect(otras.map(b => b.skill)).not.toContain('excel');
    expect(otras.map(b => b.skill)).not.toContain('liderazgo');
    expect(otras.map(b => b.skill)).toContain('power bi');
    expect(otras.map(b => b.skill)).toContain('comunicacion');
    expect(otras).toHaveLength(2);
  });

  it('otrasBrechas is empty when allBrechas equals topBrechas', () => {
    const topBrechas: Brecha[] = [
      { skill: 'excel', frecuencia_mercado: 50 },
    ];
    const allBrechas: Brecha[] = [
      { skill: 'excel', frecuencia_mercado: 50 },
    ];
    const otras = computeOtrasBrechas(topBrechas, allBrechas);
    expect(otras).toHaveLength(0);
  });

  it('otrasBrechas is sorted descending by frecuencia_mercado', () => {
    const topBrechas: Brecha[] = [{ skill: 'excel', frecuencia_mercado: 50 }];
    const allBrechas: Brecha[] = [
      { skill: 'excel', frecuencia_mercado: 50 },
      { skill: 'comunicacion', frecuencia_mercado: 5 },
      { skill: 'power bi', frecuencia_mercado: 30 },
    ];
    const otras = computeOtrasBrechas(topBrechas, allBrechas);
    expect(otras[0].skill).toBe('power bi');
    expect(otras[1].skill).toBe('comunicacion');
  });

  it('no row appears in both topBrechas and otrasBrechas', () => {
    const topBrechas: Brecha[] = [
      { skill: 'excel' },
      { skill: 'liderazgo' },
      { skill: 'analisis financiero' },
    ];
    const allBrechas: Brecha[] = [
      ...topBrechas,
      { skill: 'power bi' },
      { skill: 'gestion comercial' },
    ];
    const otras = computeOtrasBrechas(topBrechas, allBrechas);
    const topNames = new Set(topBrechas.map(b => b.skill));
    for (const b of otras) {
      expect(topNames.has(b.skill)).toBe(false);
    }
  });
});
