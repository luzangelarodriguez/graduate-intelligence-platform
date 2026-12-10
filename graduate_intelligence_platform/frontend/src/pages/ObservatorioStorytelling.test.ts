/**
 * Tests for the nivel segmentation pure functions in ObservatorioStorytelling.
 */
import { describe, it, expect } from 'vitest';
import { PROGRAMS, nivelForId, firstProgramOfNivel, NivelPrograma } from './ObservatorioStorytelling';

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
