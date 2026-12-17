import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { useBreakpoint, type Breakpoint } from '../hooks/useBreakpoint';
import unirLogoPng from '../assets/logos/UNIR_fundacion_vertical_blanco.png';
import { blueGradient } from '../utils/chartColors';
import {
  Chart as ChartJS,
  CategoryScale, LinearScale, BarElement,
  ArcElement, Tooltip, Legend,
  ScatterController, PointElement,
} from 'chart.js';
import { Bar, Doughnut, Scatter } from 'react-chartjs-2';
import {
  IconGauge, IconChartBar, IconSchool, IconTarget,
  IconBriefcase, IconListCheck,
  IconWorld, IconChartDonut, IconClipboardList, IconCircleCheck,
  IconBrain, IconBolt,
  IconCalendar, IconCoin, IconShield, IconAward,
  IconBulb, IconMessage, IconUsers, IconCheck,
  type IconProps,
} from '@tabler/icons-react';
import type { ForwardRefExoticComponent, RefAttributes } from 'react';

ChartJS.register(CategoryScale, LinearScale, BarElement, ArcElement, Tooltip, Legend, ScatterController, PointElement);

// ─── Config ────────────────────────────────────────────────────────────────────
const API = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '');

const C = {
  navy:      '#0D2158',
  red:       '#E63329',
  bg:        '#F7F8FC',
  border:    '#E5E7EB',
  white:     '#FFFFFF',
  gold:      '#B7791F',
  goldBg:    '#FEF3C7',
  mid:       '#7B93D4',
};

// ─── Responsive grid helper ───────────────────────────────────────────────────
function gc(bp: Breakpoint, desk: string, tab = '1fr', mob = '1fr'): string {
  return bp === 'desktop' ? desk : bp === 'tablet' ? tab : mob;
}

// ─── Types ─────────────────────────────────────────────────────────────────────
interface Programa {
  id: number; nombre: string; matches_total: number;
  score_promedio: number; score_maximo: number;
  labels: { high: number; medium: number; low: number };
}
interface TopMatch {
  programa: string; empleo: string; empresa: string; score: number; label: string;
  skills_en_comun: string[]; skills_faltantes: string[];
  fuente?: string; familia?: string;
}
interface Summary {
  run_id: number | null; fecha: string;
  programas: Programa[]; top_matches: TopMatch[]; skill_matches: TopMatch[];
  totales: { matches: number; alta: number; media: number; baja: number; empleos_compatibles: number };
}
interface SkillMercado  { skill: string; frecuencia: number; tipo_skill?: string }
interface SkillPrograma { skill: string; cobertura: number; asignaturas?: string[] }
interface Brecha           { skill: string; frecuencia_mercado: number; tipo_skill?: string }
interface TransversalSkill { skill: string; frecuencia_mercado: number; tipo_skill?: string }
interface Fortaleza     { skill: string; frecuencia_mercado: number; cobertura_programa: number; regla?: string; prog_skill_match?: string; tipo_skill?: string }
interface Exclusiva     { skill: string; cobertura: number }
interface MatrizSkill   { skill: string; demanda_mercado: number; oferta_programa: number; tipo?: 'fortaleza' | 'brecha' | 'transversal' | 'solo_programa' }
interface SkillsAnalysis {
  program_id: number;
  skills_mercado: SkillMercado[]; skills_programa: SkillPrograma[];
  brechas: Brecha[]; fortalezas: Fortaleza[]; exclusivas_programa: Exclusiva[];
  cobertura_pct: number;
  matriz_completa?: MatrizSkill[];
  brechas_criticas?: Brecha[];
  transversales?: TransversalSkill[];
  evidencia_baja?: boolean;
  n_matches?: number;
  n_vacantes_muestra?: number;
}
interface Competitor {
  nombre_ies: string; nombre_programa: string; ciudad: string; modalidad: string;
  nivel_academico: string; creditos: number | null; duracion: string;
  area_conocimiento: string; municipio: string; departamento: string;
  periodicidad_admision: string; matriculados: number; graduados: number; inscritos: number;
}
interface UniversityData { program_id: number; competitors: Competitor[]; total: number }

interface MarketHallazgo {
  texto: string; fuente: string; url: string; fecha: string; verificada: boolean;
}
interface MarketStudiesData {
  resumen?: string;
  hallazgos: MarketHallazgo[];
  habilidades_al_alza?: string[];
  pierde_peso?: { texto: string; lectura_propia: boolean };
  evidencia?: 'industria' | 'academica' | 'mixta';
}
interface OfertaDemandaMercado {
  programas_similares: number; instituciones: number;
  matriculados_total: number; graduados_total: number;
}
interface OfertaDemandaBenchmark {
  institucion: string; matriculados: number; graduados: number; es_unir: boolean;
}
interface OfertaDemandaGeo { departamento: string; municipio: string; universidades: number }
interface OfertaDemandaData {
  program_id: number; snies_vinculado: boolean;
  anios_disponibles: number[];
  serie_matriculados: { anio: number; valor: number }[];
  serie_graduados: { anio: number; valor: number }[];
  nota_cobertura: string | null;
  mercado: OfertaDemandaMercado | null;
  benchmark: OfertaDemandaBenchmark[];
  oferta_geografica: OfertaDemandaGeo[];
}
interface RAPropuesto {
  codigo: string; texto: string; tipo: 'nuevo' | 'modificado'; skills_incorporadas: string[];
}
interface RedisenioPropuesta {
  asignatura: string; relevancia_score: number; confianza?: 'alta' | 'media' | 'baja';
  brechas_relevantes: string[]; ras_actuales_texto: string;
  ras_propuestos: RAPropuesto[]; skills_incorporadas: string[]; justificacion?: string;
}
interface RediseniResult {
  program_id: number; asignaturas_analizadas: number;
  brechas_totales?: number; brechas_criticas_count?: number;
  propuestas: RedisenioPropuesta[];
  brechas_sin_asignatura?: { skill: string; frecuencia_mercado: number }[];
  advertencia?: string; evidencia_baja?: boolean; debug?: Record<string, unknown>;
}
interface RediseniJob {
  job_id: string; status: 'queued' | 'running' | 'done' | 'error';
  current_step?: string | null; result?: RediseniResult; error?: string;
}

// ─── Static program metadata ──────────────────────────────────────────────────
// nivel is authoritative here — not inferred from name.
// pregrado: 109, 146, 147, 148, 149, 150
// especializacion: everything else (1–26, 108)
export type NivelPrograma = 'pregrado' | 'especializacion';

export type ProgramEntry = {
  id: number;
  nivel: NivelPrograma;
  label: string;
  nombre: string;
  creditos: number | null;
  duracion: string | null;
  periodicidad: string | null;
};

export const PROGRAMS = [
  { id: 13,  nivel: 'especializacion' as NivelPrograma, label: 'Visual Analytics & Big Data',    nombre: 'Especialización en Visual Analytics y Big Data', creditos: 30, duracion: '2', periodicidad: 'Semestral' },
  { id: 11,  nivel: 'especializacion' as NivelPrograma, label: 'Inteligencia Artificial',        nombre: 'Especialización en Inteligencia Artificial',     creditos: 30, duracion: '2', periodicidad: 'Semestral' },
  { id: 108, nivel: 'especializacion' as NivelPrograma, label: 'Especialización en Criminología', nombre: 'Especialización en Criminología',               creditos: 24, duracion: '2', periodicidad: 'Semestral' },
  { id: 20,  nivel: 'especializacion' as NivelPrograma, label: 'Neuropsicología y Educación',    nombre: 'Especialización en Neuropsicología y Educación', creditos: 30, duracion: '2', periodicidad: 'Semestral' },
  { id: 9,   nivel: 'especializacion' as NivelPrograma, label: 'Dirección y Gestión de Proyectos', nombre: 'Especialización en Dirección y Gestión de Proyectos', creditos: 24, duracion: '2', periodicidad: 'Semestral' },
  { id: 109, nivel: 'pregrado'        as NivelPrograma, label: 'Ingeniería Informática',           nombre: 'Ingeniería Informática',                             creditos: null, duracion: '4', periodicidad: 'Semestral' },
  { id: 146, nivel: 'pregrado'        as NivelPrograma, label: 'Marketing y Publicidad',           nombre: 'Pregrado en Marketing y Publicidad',                creditos: null, duracion: '5', periodicidad: 'Semestral' },
  { id: 147, nivel: 'pregrado'        as NivelPrograma, label: 'Negocios Internacionales',         nombre: 'Pregrado en Negocios Internacionales',              creditos: null, duracion: '5', periodicidad: 'Semestral' },
  { id: 148, nivel: 'pregrado'        as NivelPrograma, label: 'Educación Infantil',               nombre: 'Pregrado en Educación Infantil',                    creditos: null, duracion: '4', periodicidad: 'Semestral' },
  { id: 149, nivel: 'pregrado'        as NivelPrograma, label: 'Contaduría Pública',               nombre: 'Pregrado en Contaduría Pública',                     creditos: null, duracion: null, periodicidad: 'Semestral' },
  { id: 150, nivel: 'pregrado'        as NivelPrograma, label: 'Seguridad y Salud en el Trabajo', nombre: 'Pregrado en Administración de la Seguridad y Salud en el Trabajo', creditos: null, duracion: null, periodicidad: 'Semestral' },
];

export function nivelForId(id: number, programs: ProgramEntry[] = PROGRAMS): NivelPrograma {
  return programs.find(p => p.id === id)?.nivel ?? 'especializacion';
}

export function firstProgramOfNivel(nivel: NivelPrograma, programs: ProgramEntry[] = PROGRAMS): number {
  return programs.find(p => p.nivel === nivel)?.id ?? programs[0]?.id ?? PROGRAMS[0].id;
}

/** Merge API catalog with the static PROGRAMS constant.
 * - For IDs already in PROGRAMS: keep ALL curated static fields (label, nivel, creditos,
 *   duracion, periodicidad). The static PROGRAMS is authoritative; the API fallback returns
 *   'especializacion' for all rows when migration 038 is pending, which must not overwrite
 *   correct 'pregrado' values stored in the constant.
 * - For new IDs (only in API): clean "Pregrado en "/"Especialización en " prefixes from
 *   the name to produce a compact label; leave creditos/duracion/periodicidad as null.
 * - PROGRAMS entries absent from the API are only appended when apiRows is empty (API
 *   failed or returned nothing). When the API returns data, only those programs are shown.
 */
export function mergeCatalog(
  apiRows: Array<{ id: number; label: string; nombre: string; nivel: string; creditos: number | null; duracion: string | null; periodicidad: string | null }>,
  staticPrograms: ProgramEntry[] = PROGRAMS,
): ProgramEntry[] {
  const staticMap = new Map<number, ProgramEntry>(staticPrograms.map(p => [p.id, p]));
  const merged: ProgramEntry[] = [];
  const seenIds = new Set<number>();

  for (const p of apiRows) {
    const existing = staticMap.get(p.id);
    if (existing) {
      // Known ID: keep ALL curated static fields including nivel.
      // The static PROGRAMS constant is authoritative for pregrado/especializacion on known IDs.
      // The API fallback returns 'especializacion' for all rows when migration 038 is pending,
      // which would silently overwrite the correct 'pregrado' values.
      merged.push({ ...existing });
    } else {
      // New ID from API: clean common prefixes to build a short label.
      const cleanLabel = (p.nombre || p.label || '')
        .replace(/^(Pregrado en |Especialización en |Especialidad en |Posgrado en )/i, '')
        .trim();
      merged.push({
        id:          p.id,
        nivel:       (p.nivel === 'pregrado' ? 'pregrado' : 'especializacion') as NivelPrograma,
        label:       cleanLabel || p.nombre || p.label,
        nombre:      p.nombre,
        creditos:    null,
        duracion:    null,
        periodicidad: null,
      });
    }
    seenIds.add(p.id);
  }

  // Only append static programs when the API returned nothing (failed or empty).
  // When the API returns data, only those programs are shown in the selector.
  if (apiRows.length === 0) {
    for (const p of staticPrograms) {
      if (!seenIds.has(p.id)) merged.push(p);
    }
  }

  return merged;
}

// ─── Nav items ────────────────────────────────────────────────────────────────
type ViewId = 'resumen' | 'mercado' | 'programa' | 'cobertura' | 'recomendaciones' | 'contexto';

const NAV_ITEMS: { id: ViewId; label: string; Icon: ForwardRefExoticComponent<IconProps & RefAttributes<SVGSVGElement>> }[] = [
  { id: 'resumen',         label: 'Resumen',         Icon: IconGauge         },
  { id: 'mercado',         label: 'Mercado',          Icon: IconChartBar      },
  { id: 'programa',        label: 'Programa',         Icon: IconSchool        },
  { id: 'cobertura',       label: 'Oferta y Demanda', Icon: IconTarget        },
  { id: 'recomendaciones', label: 'Recomendaciones',  Icon: IconListCheck     },
  { id: 'contexto',        label: 'Contexto',         Icon: IconWorld         },
];

// ─── Fallback data ─────────────────────────────────────────────────────────────
const FALLBACK: Summary = {
  run_id: 6, fecha: '2026-06-01',
  programas: [
    { id: 11,  nombre: 'Inteligencia Artificial',         matches_total: 38, score_promedio: 71.2, score_maximo: 88.4, labels: { high: 18, medium: 14, low: 6 } },
    { id: 13,  nombre: 'Visual Analytics and Big Data',   matches_total: 31, score_promedio: 68.5, score_maximo: 85.1, labels: { high: 14, medium: 12, low: 5 } },
    { id: 108, nombre: 'Especialización en Criminología', matches_total: 22, score_promedio: 52.3, score_maximo: 67.8, labels: { high: 4,  medium: 10, low: 8 } },
    { id: 20,  nombre: 'Neuropsicología y Educación',     matches_total: 0,  score_promedio: 0,    score_maximo: 0,    labels: { high: 0,  medium: 0,  low: 0 } },
    { id: 9,   nombre: 'Dirección y Gestión de Proyectos', matches_total: 0, score_promedio: 0,    score_maximo: 0,    labels: { high: 0,  medium: 0,  low: 0 } },
  ],
  top_matches: [
    { programa: 'Visual Analytics', empleo: 'Data Scientist Senior', empresa: 'Bancolombia', score: 88.4, label: 'high', skills_en_comun: ['Python', 'Machine Learning', 'SQL'], skills_faltantes: ['Spark', 'Kafka'] },
    { programa: 'Visual Analytics', empleo: 'Analista BI',           empresa: 'Rappi',       score: 85.1, label: 'high', skills_en_comun: ['Power BI', 'SQL'],                  skills_faltantes: ['dbt', 'Airflow'] },
    { programa: 'Visual Analytics', empleo: 'ML Engineer',           empresa: 'Mercado Libre', score: 83.7, label: 'high', skills_en_comun: ['TensorFlow', 'Python'],           skills_faltantes: ['Kubernetes'] },
  ],
  totales: { matches: 91, alta: 36, media: 36, baja: 19, empleos_compatibles: 3 },
  skill_matches: [],
};

const FALLBACK_SKILLS: Record<number, SkillsAnalysis> = {
  13: {
    program_id: 13, cobertura_pct: 54,
    skills_mercado:  [
      { skill: 'Python', frecuencia: 28 }, { skill: 'Power BI', frecuencia: 24 },
      { skill: 'SQL', frecuencia: 22 },    { skill: 'Tableau', frecuencia: 18 },
      { skill: 'Spark', frecuencia: 16 },  { skill: 'AWS', frecuencia: 14 },
      { skill: 'Airflow', frecuencia: 12 },{ skill: 'dbt', frecuencia: 10 },
    ],
    skills_programa: [
      { skill: 'Python', cobertura: 5 }, { skill: 'Power BI', cobertura: 4 },
      { skill: 'SQL', cobertura: 4 },    { skill: 'Tableau', cobertura: 3 },
      { skill: 'R', cobertura: 3 },      { skill: 'Estadística', cobertura: 3 },
    ],
    fortalezas:  [
      { skill: 'Python', frecuencia_mercado: 28, cobertura_programa: 5 },
      { skill: 'Power BI', frecuencia_mercado: 24, cobertura_programa: 4 },
      { skill: 'SQL', frecuencia_mercado: 22, cobertura_programa: 4 },
    ],
    brechas: [
      { skill: 'Spark', frecuencia_mercado: 16 }, { skill: 'AWS', frecuencia_mercado: 14 },
      { skill: 'Airflow', frecuencia_mercado: 12 }, { skill: 'dbt', frecuencia_mercado: 10 },
    ],
    exclusivas_programa: [{ skill: 'R', cobertura: 3 }, { skill: 'Estadística', cobertura: 3 }],
    brechas_criticas: [{ skill: 'Spark', frecuencia_mercado: 16 }, { skill: 'AWS', frecuencia_mercado: 14 }],
    transversales: [], evidencia_baja: false, n_matches: 0,
  },
  11: {
    program_id: 11, cobertura_pct: 61,
    skills_mercado:  [
      { skill: 'Python', frecuencia: 31 }, { skill: 'TensorFlow', frecuencia: 22 },
      { skill: 'Machine Learning', frecuencia: 20 }, { skill: 'PyTorch', frecuencia: 18 },
      { skill: 'SQL', frecuencia: 17 }, { skill: 'AWS', frecuencia: 15 },
    ],
    skills_programa: [
      { skill: 'Python', cobertura: 6 }, { skill: 'TensorFlow', cobertura: 5 },
      { skill: 'Machine Learning', cobertura: 5 }, { skill: 'PyTorch', cobertura: 4 },
    ],
    fortalezas: [
      { skill: 'Python', frecuencia_mercado: 31, cobertura_programa: 6 },
      { skill: 'TensorFlow', frecuencia_mercado: 22, cobertura_programa: 5 },
    ],
    brechas: [
      { skill: 'AWS', frecuencia_mercado: 15 }, { skill: 'Docker', frecuencia_mercado: 13 },
      { skill: 'Kubernetes', frecuencia_mercado: 11 },
    ],
    exclusivas_programa: [{ skill: 'Estadística', cobertura: 4 }, { skill: 'Álgebra Lineal', cobertura: 3 }],
    brechas_criticas: [{ skill: 'AWS', frecuencia_mercado: 15 }, { skill: 'Docker', frecuencia_mercado: 13 }],
    transversales: [], evidencia_baja: false, n_matches: 0,
  },
  108: {
    program_id: 108, cobertura_pct: 38,
    skills_mercado:  [
      { skill: 'Investigación', frecuencia: 18 }, { skill: 'Excel', frecuencia: 15 },
      { skill: 'Análisis datos', frecuencia: 14 }, { skill: 'Derecho Penal', frecuencia: 13 },
    ],
    skills_programa: [
      { skill: 'Investigación', cobertura: 5 }, { skill: 'Derecho Penal', cobertura: 4 },
    ],
    fortalezas: [{ skill: 'Investigación', frecuencia_mercado: 18, cobertura_programa: 5 }],
    brechas: [
      { skill: 'Análisis datos', frecuencia_mercado: 14 }, { skill: 'SPSS', frecuencia_mercado: 11 },
    ],
    exclusivas_programa: [{ skill: 'Criminología', cobertura: 4 }],
    brechas_criticas: [{ skill: 'Análisis datos', frecuencia_mercado: 14 }],
    transversales: [], evidencia_baja: false, n_matches: 0,
  },
  20: { program_id: 20, skills_mercado: [], skills_programa: [], brechas: [], fortalezas: [], exclusivas_programa: [], cobertura_pct: 0, brechas_criticas: [], transversales: [], evidencia_baja: false, n_matches: 0 },
  9:  { program_id: 9, cobertura_pct: 0, skills_mercado: [], skills_programa: [], brechas: [], fortalezas: [], exclusivas_programa: [], brechas_criticas: [], transversales: [], evidencia_baja: false, n_matches: 0 },
};


// ─── veredictoPrograma — single unified verdict ───────────────────────────────
type Veredicto = 'Evidencia limitada' | 'Actualizar' | 'Fortalecer' | 'Mantener';

interface VeredictoOutput {
  label: Veredicto;
  color: string;
  bg: string;
  rule: string;      // cifras reales del programa, e.g. "Cobertura 55.2 % · 5 brechas críticas"
  threshold: string; // umbral que disparó el resultado o motivo de la guardia
  // Solo presente cuando evidenciaBaja=true (hay datos pero confianza baja).
  // Ausente cuando dataPobre=true o skills=null (sin datos suficientes).
  preliminar?: { label: Veredicto; rule: string };
}

const UMBRALES_VEREDICTO = {
  actualizar_cobertura: 50,
  actualizar_criticas:  6,
  fortalecer_cobertura: 75,
  fortalecer_criticas:  3,
} as const;

function _veredictoSinGuardia(cobertura: number, criticas: number, ruleStr: string): VeredictoOutput {
  const { actualizar_cobertura: AC, actualizar_criticas: AK, fortalecer_cobertura: FC, fortalecer_criticas: FK } = UMBRALES_VEREDICTO;
  if (cobertura < AC || criticas >= AK) {
    const parts: string[] = [];
    if (cobertura < AC) parts.push(`Cobertura < ${AC} %`);
    if (criticas >= AK) parts.push(`≥ ${AK} brechas críticas`);
    return {
      label: 'Actualizar', color: '#DC2626', bg: '#FEE2E2',
      rule: ruleStr, threshold: parts.join(' y '),
    };
  }
  if (cobertura < FC || criticas >= FK) {
    const parts: string[] = [];
    if (cobertura < FC) parts.push(`Cobertura < ${FC} %`);
    if (criticas >= FK) parts.push(`≥ ${FK} brechas críticas`);
    return {
      label: 'Fortalecer', color: '#D97706', bg: '#FEF3C7',
      rule: ruleStr, threshold: parts.join(' y '),
    };
  }
  return {
    label: 'Mantener', color: '#059669', bg: '#D1FAE5',
    rule: ruleStr, threshold: `Cobertura ≥ ${FC} % y < ${FK} brechas críticas`,
  };
}

function veredictoPrograma({
  cobertura, criticas, evidenciaBaja, dataPobre,
}: { cobertura: number; criticas: number; evidenciaBaja: boolean; dataPobre: boolean }): VeredictoOutput {
  const coberturaValida = Number.isFinite(cobertura) ? cobertura : 0;
  const criticasValidas = Number.isFinite(criticas)  ? criticas  : 0;
  const ruleStr = `Cobertura ${coberturaValida.toFixed(1)} % · ${criticasValidas} brechas críticas`;

  if (dataPobre || !Number.isFinite(cobertura) || !Number.isFinite(criticas)) {
    return {
      label: 'Evidencia limitada', color: '#6B7280', bg: '#F3F4F6',
      rule: 'Sin datos suficientes', threshold: 'Sin vacantes suficientes para este programa',
    };
  }
  if (evidenciaBaja) {
    const prel = _veredictoSinGuardia(coberturaValida, criticasValidas, ruleStr);
    return {
      label: 'Evidencia limitada', color: '#6B7280', bg: '#F3F4F6',
      rule: ruleStr, threshold: 'Menos de 15 vacantes en la muestra de mercado',
      preliminar: { label: prel.label, rule: ruleStr },
    };
  }
  return _veredictoSinGuardia(coberturaValida, criticasValidas, ruleStr);
}

// ─── Skill normalization + classification ─────────────────────────────────────
const SKILL_ALIASES: Record<string, string> = { 'powerbi': 'power bi', 'power-bi': 'power bi', 'rstudio': 'r', 'r studio': 'r' };
function normalizeSkill(s: string): string {
  const lower = s.toLowerCase().replace(/\s+/g, ' ').trim();
  return SKILL_ALIASES[lower] ?? lower;
}

// Maps no-tilde forms (as they may arrive from DB) to properly accented display names
const ACCENT_MAP: Record<string, string> = {
  'gestion': 'gestión', 'administracion': 'administración', 'comunicacion': 'comunicación',
  'orientacion': 'orientación', 'atencion': 'atención', 'evaluacion': 'evaluación',
  'intervencion': 'intervención', 'formacion': 'formación', 'educacion': 'educación',
  'investigacion': 'investigación', 'informacion': 'información', 'planificacion': 'planificación',
  'implementacion': 'implementación', 'creacion': 'creación', 'revision': 'revisión',
  'elaboracion': 'elaboración', 'redaccion': 'redacción', 'coordinacion': 'coordinación',
  'capacitacion': 'capacitación', 'medicion': 'medición', 'seleccion': 'selección',
  'organizacion': 'organización', 'decision': 'decisión', 'produccion': 'producción',
  'actualizacion': 'actualización', 'aplicacion': 'aplicación', 'resolucion': 'resolución',
  'integracion': 'integración', 'participacion': 'participación', 'motivacion': 'motivación',
  'negociacion': 'negociación', 'presentacion': 'presentación', 'atencion al cliente': 'atención al cliente',
  'gestion de proyectos': 'gestión de proyectos', 'gestion del tiempo': 'gestión del tiempo',
  'comunicacion efectiva': 'comunicación efectiva', 'comunicacion asertiva': 'comunicación asertiva',
  'orientacion al logro': 'orientación al logro', 'atencion al detalle': 'atención al detalle',
  'gestion de riesgos': 'gestión de riesgos', 'gestion del cambio': 'gestión del cambio',
};

// Relabeling map: purely visual — replaces generic single-word terms with more specific display labels.
// Matching is accent-insensitive and case-insensitive. Data/logic always uses the original term.
const LABEL_MAP: Record<string, string> = {
  'gestion':        'Gestión de proyectos, procesos o equipos',
  'administracion': 'Administración de recursos',
  'comunicacion':   'Comunicación de resultados y presentación ejecutiva',
  'indicadores':    'Diseño y seguimiento de KPIs',
  'financiero':     'Análisis financiero o modelación financiera',
  'estrategia':     'Planeación estratégica basada en datos',
  'atencion':       'Atención al cliente o gestión de servicios',
  'orientacion':    'Orientación a resultados o al cliente',
};

function stripAccents(s: string): string {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '');
}

// Returns the display label for a skill:
//   1. Checks LABEL_MAP for generic-term relabeling (accent-insensitive exact match)
//   2. Falls back to ACCENT_MAP for accent restoration
//   3. Capitalizes first letter, preserving ñ and tildes
function displaySkill(s: string): string {
  const lookupKey = stripAccents(s.toLowerCase().trim());
  if (LABEL_MAP[lookupKey]) return LABEL_MAP[lookupKey];
  const lower = s.toLowerCase().trim();
  const fixed = ACCENT_MAP[lower] ?? s;
  return fixed.charAt(0).toUpperCase() + fixed.slice(1);
}

const SKILL_CATS = {
  herramienta: new Set([
    // Languages & runtimes
    'python','sql','r','java','javascript','typescript','scala','c++','c#','go','kotlin','matlab','node','nodejs','node.js','php','ruby','swift',
    // BI & viz tools
    'power bi','tableau','looker','qlik','metabase','grafana','excel','powerpoint','word','google sheets',
    // Cloud & infra
    'aws','azure','gcp','google cloud','docker','kubernetes','terraform','ansible','linux','unix','bash','shell',
    // Data & ML frameworks
    'spark','hadoop','databricks','tensorflow','pytorch','sklearn','scikit-learn','keras','xgboost','lightgbm','hugging face','langchain','openai',
    // Databases
    'postgresql','mysql','mongodb','redis','elasticsearch','oracle','snowflake','bigquery','dbt','cassandra','dynamodb','hive',
    // Data tools
    'kafka','airflow','luigi','prefect','numpy','pandas','scipy','statsmodels','jupyter','colab','streamlit','fastapi','django','flask','react','angular','vue',
    // Dev tools
    'git','github','jenkins','gitlab','jira','confluence','sharepoint','figma',
    // ERP / vertical tools
    'sap','salesforce','crm','erp','power automate','zapier',
    // Psych assessment tools
    'spss','wais','wisc','rorschach','bender','rstudio','powerbi','sas',
    // Security tools
    'nmap','wireshark','metasploit','burp suite','splunk','siem',
  ]),
  competencia: new Set([
    // Data science
    'machine learning','deep learning','nlp','procesamiento lenguaje natural','data visualization','visualizacion de datos','big data','etl','business intelligence','analisis de datos','data engineering','mlops','estadistica','data warehouse','data lake','cloud computing','feature engineering','computer vision','forecasting','data governance','data mining','series de tiempo','inteligencia artificial','ciencia de datos','analítica avanzada','analitica de datos',
    // Cybersecurity
    'seguridad informatica','ciberseguridad','security','seguridad','hacking etico','pentesting','riesgos informaticos','criptografia','redes','networking',
    // DevOps / Arch
    'devops','mlops','arquitectura de software','microservicios','api rest','api','microservices','sistemas distribuidos','data architecture',
    // Methodology
    'pmbok','lean','scrum','agile','six sigma','metodologia','kanban','design thinking','gestion de proyectos',
    // Psychology competences
    'neuropsicolog','neuropsicologia','cognitiv','funciones ejecutivas','evaluacion','intervencion','psicodiagnostico','psicometria','aprendizaje','memoria','atencion','percepcion','lenguaje','trastorno','discapacidad','rehabilitacion','psicologia','diagnostico','neuropsi',
    // Legal/criminology
    'derecho penal','investigacion criminal','criminologia','criminalistica','peritaje','victimologia',
    // General
    'analisis','investigacion','redaccion','escritura','excel avanzado','elaboracion de informes',
  ]),
  habilidad: new Set([
    'gestion','liderazgo','comunicacion','trabajo en equipo','pensamiento critico','innovacion','negociacion','planeacion','orientacion a resultados','toma de decisiones','resolucion de problemas','adaptabilidad','creatividad','empatia','servicio al cliente','orientacion','diversidad','inclusion','desarrollo','inteligencia emocional','pedagogia','docencia','didactica','ensenanza','formacion','facilitacion','presentaciones','relaciones interpersonales','trabajo bajo presion','autonomia','proactividad',
    // Education-specific
    'educacion','orientacion vocacional','coaching','mentoría',
  ]),
};
// Force specific skills into herramienta regardless of backend classification
const SKILL_FORCE_HERRAMIENTA = new Set([
  'excel avanzado', 'excel basico', 'excel intermedio', 'excel avanzado y tablas dinamicas',
  'power automate', 'google analytics', 'google data studio', 'looker studio',
]);

// Skills that are certifications/frameworks — shown with a "Marco/Cert." badge in cards
const CERT_SKILLS = new Set(['pmi', 'pmbok', 'pmp', 'capm', 'prince2', 'itil', 'cobit', 'iso 27001']);

type SkillCat = 'herramienta' | 'competencia' | 'habilidad' | 'otro';
function classifySkill(s: string): SkillCat {
  const key = normalizeSkill(s);
  if (SKILL_FORCE_HERRAMIENTA.has(key)) return 'herramienta';
  if (SKILL_CATS.herramienta.has(key)) return 'herramienta';
  if (SKILL_CATS.competencia.has(key))  return 'competencia';
  if (SKILL_CATS.habilidad.has(key))    return 'habilidad';
  for (const cat of ['herramienta', 'competencia', 'habilidad'] as ('herramienta' | 'competencia' | 'habilidad')[]) {
    for (const term of SKILL_CATS[cat]) {
      if (term.length >= 6 && (key.startsWith(term) || term.startsWith(key))) return cat;
    }
  }
  return 'otro';
}

function isCertSkill(s: string): boolean {
  return CERT_SKILLS.has(normalizeSkill(s));
}
const CAT_META: Record<SkillCat, { label: string; color: string; bar: string }> = {
  herramienta: { label: 'Herramientas', color: '#2563EB', bar: '#3B82F6' },
  competencia:  { label: 'Competencias', color: '#059669', bar: '#10B981' },
  habilidad:    { label: 'Habilidades',  color: '#D97706', bar: '#F59E0B' },
  otro:         { label: 'Otros',        color: '#64748B', bar: '#94A3B8' },
};

// ─── Shared UI components ─────────────────────────────────────────────────────

function Spinner() {
  return (
    <div className="flex items-center justify-center py-8">
      <div className="w-8 h-8 rounded-full border-4 border-blue-200 border-t-blue-800 animate-spin" />
    </div>
  );
}

function ExplorandoMsg() {
  return (
    <div style={{ textAlign: 'center', padding: '32px 16px', background: '#F8F9FC', borderRadius: 8, border: '1px dashed #D8DEF0' }}>
      <div style={{ fontSize: 28, marginBottom: 8 }}>🔍</div>
      <div style={{ fontSize: 14, fontWeight: 600, color: '#334670', marginBottom: 6 }}>Mercado laboral en exploración</div>
      <div style={{ fontSize: 12, color: '#6B7A9E', maxWidth: 360, margin: '0 auto', lineHeight: 1.6 }}>
        La oferta digital para este perfil en Colombia es limitada. Los datos estarán disponibles en la próxima adquisición.
      </div>
    </div>
  );
}

function SkillTag({ skill, variant = 'default' }: { skill: string; variant?: 'default' | 'gap' | 'match' }) {
  if (variant === 'gap')
    return <span className="rounded-full px-2 py-0.5 text-xs font-medium" style={{ background: 'rgba(220,38,38,0.1)', color: '#dc2626', border: '1px solid rgba(220,38,38,0.25)' }}>− {skill}</span>;
  if (variant === 'match')
    return <span className="rounded-full px-2 py-0.5 text-xs font-medium" style={{ background: 'rgba(5,150,105,0.1)', color: '#059669', border: '1px solid rgba(5,150,105,0.25)' }}>✓ {skill}</span>;
  const m = CAT_META[classifySkill(skill)];
  return <span className="rounded-full px-2 py-0.5 text-xs font-medium" style={{ background: `${m.bar}22`, color: m.color, border: `1px solid ${m.bar}44` }}>{skill}</span>;
}

function ProposalCard({ prop, bp = 'desktop' }: { prop: RedisenioPropuesta; bp?: Breakpoint }) {
  const [expanded, setExpanded] = useState(false);
  const confStyle: Record<string, { bg: string; color: string; label: string }> = {
    alta:  { bg: '#D1FAE5', color: '#065F46', label: 'Confianza alta'  },
    media: { bg: '#FEF3C7', color: '#92400E', label: 'Confianza media' },
    baja:  { bg: '#F3F4F6', color: '#374151', label: 'Confianza baja'  },
  };
  const conf = prop.confianza ? (confStyle[prop.confianza] ?? confStyle.baja) : null;
  const TRUNCATE = 300;
  const truncated = prop.ras_actuales_texto.length > TRUNCATE && !expanded;
  const displayText = truncated ? prop.ras_actuales_texto.slice(0, TRUNCATE) + '…' : prop.ras_actuales_texto;
  return (
    <div style={{ border: `1px solid ${C.border}`, borderRadius: 12, overflow: 'hidden', marginBottom: 16, background: C.white }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 16px', borderBottom: `1px solid ${C.border}`, background: '#F9FAFB' }}>
        <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: 0 }}>{prop.asignatura}</p>
        {conf && <span style={{ fontSize: 10, fontWeight: 700, background: conf.bg, color: conf.color, borderRadius: 20, padding: '2px 8px' }}>{conf.label}</span>}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 1fr', '1fr 1fr', '1fr') }}>
        <div style={{ padding: '14px 16px', borderRight: bp !== 'mobile' ? `1px solid ${C.border}` : 'none', borderBottom: bp === 'mobile' ? `1px solid ${C.border}` : 'none', background: '#F9FAFB' }}>
          <p style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase' as const, color: '#6B7280', marginBottom: 8 }}>RAs Actuales</p>
          <p style={{ fontSize: 11, color: '#374151', lineHeight: 1.7, margin: 0, whiteSpace: 'pre-wrap' as const }}>{displayText}</p>
          {prop.ras_actuales_texto.length > TRUNCATE && (
            <button onClick={() => setExpanded(e => !e)} style={{ marginTop: 6, fontSize: 10, color: C.navy, fontWeight: 700, background: 'transparent', border: 'none', cursor: 'pointer', padding: 0 }}>
              {expanded ? 'Ver menos ▲' : 'Ver más ▼'}
            </button>
          )}
        </div>
        <div style={{ padding: '14px 16px', background: '#F0FDF4' }}>
          <p style={{ fontSize: 9, fontWeight: 700, letterSpacing: '0.08em', textTransform: 'uppercase' as const, color: '#065F46', marginBottom: 8 }}>RAs Propuestos</p>
          {prop.ras_propuestos.length === 0 ? (
            <p style={{ fontSize: 11, color: '#6B7280', fontStyle: 'italic', margin: 0 }}>Ninguna brecha coherente con esta asignatura.</p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              {prop.ras_propuestos.map((ra, i) => (
                <div key={i} style={{ paddingBottom: 12, borderBottom: i < prop.ras_propuestos.length - 1 ? '1px solid #BBF7D0' : 'none' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                    <span style={{ fontSize: 10, fontWeight: 800, color: '#065F46' }}>{ra.codigo}</span>
                    <span style={{ fontSize: 9, fontWeight: 700, background: ra.tipo === 'nuevo' ? '#DCFCE7' : '#E0F2FE', color: ra.tipo === 'nuevo' ? '#166534' : '#075985', borderRadius: 20, padding: '1px 7px' }}>{ra.tipo}</span>
                  </div>
                  <p style={{ fontSize: 11, color: '#166534', lineHeight: 1.6, margin: '0 0 6px' }}>{ra.texto}</p>
                  {ra.skills_incorporadas.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
                      {ra.skills_incorporadas.map((s, si) => (
                        <span key={si} style={{ fontSize: 9, background: '#D1FAE5', color: '#065F46', borderRadius: 20, padding: '1px 7px', fontWeight: 600 }}>{s}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      {(prop.justificacion || prop.brechas_relevantes.length > 0) && (
        <div style={{ padding: '10px 16px', borderTop: `1px solid ${C.border}`, background: C.white }}>
          {prop.justificacion && <p style={{ fontSize: 10, color: '#6B7280', fontStyle: 'italic', margin: '0 0 6px' }}>{prop.justificacion}</p>}
          {prop.brechas_relevantes.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
              <span style={{ fontSize: 9, fontWeight: 700, color: '#6B7280', alignSelf: 'center', marginRight: 4 }}>Brechas:</span>
              {prop.brechas_relevantes.slice(0, 5).map((b, bi) => (
                <span key={bi} style={{ fontSize: 9, background: '#EEF2FB', color: C.navy, borderRadius: 20, padding: '1px 7px', fontWeight: 600 }}>{b}</span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ─── Chart.js wrappers ─────────────────────────────────────────────────────────

function HorizBarChart({ labels, values, color, valueLabel = 'vacantes' }: {
  labels: string[]; values: number[]; color?: string | string[]; valueLabel?: string;
}) {
  const bg = color ?? blueGradient(values.length);
  const data = {
    labels,
    datasets: [{ data: values, backgroundColor: bg, borderRadius: 4, barThickness: 14 }],
  };
  const options = {
    indexAxis: 'y' as const,
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: (c: { raw: unknown }) => ` ${c.raw} ${valueLabel}` } },
    },
    scales: {
      x: { grid: { color: '#F3F4F6' }, ticks: { font: { size: 10 }, color: '#9CA3AF' } },
      y: { grid: { display: false }, ticks: { font: { size: 11 }, color: '#374151' } },
    },
  };
  return <Bar data={data} options={options} />;
}

function DonutChart({ labels, values, colors }: { labels: string[]; values: number[]; colors: string[] }) {
  const data = {
    labels,
    datasets: [{ data: values, backgroundColor: colors, borderWidth: 0, hoverOffset: 4 }],
  };
  const options = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom' as const, labels: { font: { size: 10 }, padding: 10, boxWidth: 10 } },
      tooltip: { callbacks: { label: (c: { label: string; raw: unknown }) => ` ${c.label}: ${c.raw}` } },
    },
    cutout: '62%',
  };
  return <Doughnut data={data} options={options} />;
}

// ─── Dashboard primitives ─────────────────────────────────────────────────────

function isNoiseSkill(skill: string): boolean {
  return skill.length > 40 || skill.toLowerCase().includes('confianza extraccion');
}

function DashPanel({ title, children, style, className, badge }: {
  title: string; children: React.ReactNode; style?: React.CSSProperties; className?: string; badge?: string | number;
}) {
  return (
    <div className={className} style={{ background: '#fff', borderRadius: 12, border: `1px solid ${C.border}`, padding: '1.1rem 1.25rem', display: 'flex', flexDirection: 'column', ...style }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
        <p style={{ fontSize: 10, fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.07em', color: '#9CA3AF', margin: 0 }}>{title}</p>
        {badge !== undefined && (
          <span style={{ fontSize: 10, fontWeight: 600, color: '#6B7280', background: '#F3F4F6', borderRadius: 20, padding: '2px 7px', whiteSpace: 'nowrap' }}>{badge}</span>
        )}
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>{children}</div>
    </div>
  );
}

function MetricCard({ label, value, badge, color = C.navy, sub }: {
  label: string; value: string | number; badge?: string; color?: string; sub?: string;
}) {
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid ${C.border}`, padding: '14px 16px' }}>
      <p style={{ fontSize: 10, fontWeight: 600, color: '#9CA3AF', margin: '0 0 6px', textTransform: 'uppercase', letterSpacing: '0.06em' }}>{label}</p>
      <p style={{ fontSize: 28, fontWeight: 800, color, margin: 0, lineHeight: 1 }}>{value}</p>
      {badge && <span style={{ display: 'inline-block', marginTop: 6, fontSize: 11, fontWeight: 700, background: `${color}22`, color, borderRadius: 20, padding: '2px 10px' }}>{badge}</span>}
      {sub && <p style={{ fontSize: 11, color: '#6B7280', margin: '4px 0 0' }}>{sub}</p>}
    </div>
  );
}

// ─── Views ────────────────────────────────────────────────────────────────────

interface ViewProps {
  summary: Summary;
  prog: Programa;
  meta: ProgramEntry;
  veredicto: VeredictoOutput | null;
  coberturaPct: number;
  brechaPct: number;
  empCompatibles: number;
  skills: SkillsAnalysis | null;
  skillsMercadoDeduped: SkillMercado[];
  univ: UniversityData | null;
  totales: Summary['totales'];
  top_matches: TopMatch[];
  skill_matches: TopMatch[];
  dataPobre: boolean;
  programaId: number;
  redesignJob: RediseniJob | null;
  redesignDlError: boolean;
  onStartRedesign: () => void;
  onDownloadRedesign: () => void;
  onClearRedesign: () => void;
  bp: Breakpoint;
}

// ─── Tipo-skill palette for market bar chart ──────────────────────────────────
const TIPO_META: Record<string, { bar: string; label: string; badgeBg: string; badgeColor: string }> = {
  herramienta: { bar: '#3B82F6', label: 'Herramienta', badgeBg: '#DBEAFE', badgeColor: '#1D4ED8' },
  tecnica:     { bar: '#059669', label: 'Conocimiento', badgeBg: '#D1FAE5', badgeColor: '#065F46' },
  habilidad:   { bar: '#F59E0B', label: 'Habilidad blanda', badgeBg: '#FEF3C7', badgeColor: '#92400E' },
  competencia: { bar: '#14B8A6', label: 'Competencia',  badgeBg: '#CCFBF1', badgeColor: '#0F766E' },
};
function tipoMeta(tipo: string | undefined) {
  return TIPO_META[tipo ?? ''] ?? { bar: '#94A3B8', label: 'Otro', badgeBg: '#F1F5F9', badgeColor: '#475569' };
}

function ViewResumen({ summary, prog, meta, veredicto, coberturaPct, empCompatibles, skills, skillsMercadoDeduped, univ, totales, dataPobre }: ViewProps) {
  const topMarket  = skillsMercadoDeduped.slice(0, 8);
  const topBrechas = [...(skills?.brechas_criticas ?? skills?.brechas ?? [])].sort((a, b) => (b.frecuencia_mercado ?? 0) - (a.frecuencia_mercado ?? 0)).slice(0, 6);
  const maxMarket  = topMarket[0]?.frecuencia ?? 1;

  // Afinidad ocupacional: (high + medium) vacantes / total
  const afinidadCount = (prog?.labels?.high ?? 0) + (prog?.labels?.medium ?? 0);
  const afinidadPct   = Math.round((afinidadCount / Math.max(totales.matches, 1)) * 100);
  const afinidadBadge = afinidadPct >= 70
    ? { label: 'Alta oportunidad', bg: '#D1FAE5', color: '#065F46' }
    : afinidadPct >= 40
    ? { label: 'Oportunidad media', bg: '#FEF3C7', color: '#92400E' }
    : { label: 'Baja demanda', bg: '#FEE2E2', color: '#991B1B' };

  // Cobertura
  const fracDivisor   = coberturaPct > 0 ? Math.round(100 / coberturaPct) : 0;
  const coberturaBadge = coberturaPct >= 70
    ? { label: 'Cubierto', bg: '#D1FAE5', color: '#065F46' }
    : coberturaPct >= 40
    ? { label: 'Parcial', bg: '#FEF3C7', color: '#92400E' }
    : { label: 'Brecha', bg: '#FEE2E2', color: '#991B1B' };

  // Brechas badge
  const totalBrechas         = skills?.brechas?.length ?? 0;
  const criticalBrechasCount = skills?.brechas_criticas?.length ?? totalBrechas;
  const brechasBadge         = criticalBrechasCount > 0
    ? { label: 'Atención', bg: '#FEF3C7', color: '#92400E' }
    : { label: 'Sin brechas', bg: '#D1FAE5', color: '#065F46' };

  // Requisitos analizados
  const requisitosCount = skillsMercadoDeduped.length;

  // Referencia competitiva: top 5 by matriculados
  const topUniv = univ?.competitors
    ? [...univ.competitors].sort((a, b) => (b.matriculados ?? 0) - (a.matriculados ?? 0)).slice(0, 5)
    : [];

  // Category coverage helper
  const catKeyFor = (skill: string): string => {
    const c = classifySkill(skill);
    if (c === 'herramienta') return 'herramienta';
    if (c === 'habilidad')   return 'habilidad';
    if (c === 'competencia') return 'competencia';
    return 'tecnica';
  };

  type CovCat = { key: string; label: string; color: string; cubiertos: number; total: number; pct: number; topSkills: string[] };
  const covCategories: CovCat[] = (() => {
    const catDef: Record<string, { label: string; color: string; cubiertos: number; brechas: number; topSkills: string[] }> = {
      herramienta: { label: 'Herramientas',       color: '#3B82F6', cubiertos: 0, brechas: 0, topSkills: [] },
      tecnica:     { label: 'Competencias técnicas', color: '#059669', cubiertos: 0, brechas: 0, topSkills: [] },
      habilidad:   { label: 'Habilidades blandas', color: '#F59E0B', cubiertos: 0, brechas: 0, topSkills: [] },
      competencia: { label: 'Gestión y negocio',  color: '#14B8A6', cubiertos: 0, brechas: 0, topSkills: [] },
    };
    if (skills) {
      for (const f of [...skills.fortalezas].sort((a, b) => (b.cobertura_programa ?? 0) - (a.cobertura_programa ?? 0))) {
        const k = catKeyFor(f.skill);
        if (catDef[k]) {
          catDef[k].cubiertos += 1;
          if (catDef[k].topSkills.length < 4) catDef[k].topSkills.push(displaySkill(f.skill));
        }
      }
      for (const b of skills.brechas) {
        const k = catKeyFor(b.skill);
        if (catDef[k]) catDef[k].brechas += 1;
      }
    }
    return Object.entries(catDef).map(([key, v]) => {
      const total = v.cubiertos + v.brechas;
      return { key, label: v.label, color: v.color, cubiertos: v.cubiertos, total, pct: total === 0 ? 0 : Math.round((v.cubiertos / total) * 100), topSkills: v.topSkills };
    });
  })();
  const weakest = skills ? [...covCategories].sort((a, b) => a.pct - b.pct)[0] : null;

  // Brechas table: evidencia + acción sugerida
  const fortalezaSet = new Set((skills?.fortalezas ?? []).map(f => f.skill.toLowerCase()));
  const brechaAccion = (skill: string): string => {
    const c = classifySkill(skill);
    if (c === 'herramienta') return 'Incluir como tecnología del perfil';
    if (c === 'habilidad')   return 'Incorporar en actividades colaborativas';
    if (c === 'competencia') return 'Integrar gestión aplicada al currículo';
    return 'Fortalecer en asignaturas troncales';
  };

  // Recommended actions
  const brechaNames = topBrechas.slice(0, 2).map(b => displaySkill(b.skill));
  const actions: string[] = [
    brechaNames.length > 0
      ? `Fortalecer ${brechaNames.join(' y ')} en asignaturas troncales.`
      : 'Revisar y actualizar el plan de estudios con habilidades emergentes.',
    `Elevar la cobertura curricular del ${coberturaPct}% hacia una meta institucional definida por el comité.`,
    `Integrar proyectos empresariales con ${topMarket.slice(0, 3).map(s => displaySkill(s.skill)).join(', ')}.`,
  ];
  const decisionEjecutiva = veredicto === null ? null
    : veredicto.label === 'Mantener'
    ? `Sostener la actualización curricular continua y monitorear el mercado para anticipar cambios en la demanda.`
    : veredicto.label === 'Fortalecer'
    ? `Priorizar las brechas identificadas en el plan de mejora curricular y revisar la alineación con el mercado de forma periódica.`
    : veredicto.label === 'Actualizar'
    ? `Iniciar una revisión curricular estructurada con participación del sector productivo para cerrar las brechas identificadas.`
    : `Ampliar el seguimiento de vacantes antes de tomar decisiones curriculares de fondo.`;

  // Interpretation callout — derived from veredicto, never from score_promedio
  const interpretacion = veredicto === null ? null
    : veredicto.label === 'Mantener'
    ? `El currículo responde bien a las demandas actuales del mercado. Se recomienda mantener la actualización continua para sostener esta posición.`
    : veredicto.label === 'Fortalecer'
    ? `El programa cubre parcialmente los requisitos del mercado. Fortalecer las áreas con mayor demanda y menor cobertura puede mejorar su alineación con el mercado.`
    : veredicto.label === 'Actualizar'
    ? `El programa presenta brechas significativas frente a las demandas del mercado. Se requiere actualización curricular prioritaria en las áreas identificadas.`
    : `Los datos disponibles no son suficientes para un diagnóstico preciso. Interpreta los indicadores con cautela hasta contar con más vacantes analizadas.`;

  const TH = { textAlign: 'left' as const, padding: '5px 8px', fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase' as const, letterSpacing: '0.06em', borderBottom: `1px solid ${C.border}` };

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:overflow-y-auto" style={{ padding: '20px 24px' }}>

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, flexShrink: 0, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
          <span style={{ fontSize: 22, lineHeight: 1, marginTop: 2 }}>🎓</span>
          <div>
            <h1 style={{ fontSize: 17, fontWeight: 800, color: C.navy, margin: 0, lineHeight: 1.2 }}>Resumen ejecutivo de pertinencia</h1>
            <p style={{ fontSize: 12, color: '#6B7280', margin: '3px 0 0' }}>{meta.nombre}</p>
          </div>
        </div>
        <div style={{ textAlign: 'right', flexShrink: 1 }}>
          <p style={{ fontSize: 11, color: '#6B7280', margin: 0 }}>{totales.matches} vacantes evaluadas · Corte: {summary.fecha}</p>
          <p style={{ fontSize: 8, fontWeight: 800, color: '#D1D5DB', letterSpacing: '0.12em', textTransform: 'uppercase', margin: '4px 0 0' }}>DATOS QUE IMPULSAN FUTUROS</p>
        </div>
      </div>

      {/* ── evidencia_baja warning ──────────────────────────────────────────── */}
      {skills?.evidencia_baja && (
        <div style={{ background: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: 10, padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <span style={{ fontSize: 16, flexShrink: 0 }}>⚠️</span>
          <span style={{ fontSize: 12, color: '#92400E' }}>Pocas vacantes en la muestra de mercado: interpreta estos resultados con cautela.</span>
        </div>
      )}

      {/* ── 5 KPI cards ────────────────────────────────────────────────────── */}
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-2.5 flex-shrink-0">
        {/* 1. Afinidad ocupacional */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '12px 14px' }}>
          <p style={{ fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.07em', margin: '0 0 5px' }}>Afinidad ocupacional</p>
          <p style={{ fontSize: 26, fontWeight: 800, color: '#059669', margin: '0 0 2px', lineHeight: 1 }}>{afinidadCount}</p>
          <p style={{ fontSize: 9, color: '#6B7280', margin: '0 0 5px', lineHeight: 1.4 }}>vacantes con afinidad alta o media</p>
          <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 8px', background: afinidadBadge.bg, color: afinidadBadge.color }}>{afinidadBadge.label}</span>
        </div>
        {/* 2. Cobertura curricular */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '12px 14px' }}>
          <p style={{ fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.07em', margin: '0 0 5px' }}>Cobertura curricular</p>
          <p style={{ fontSize: 26, fontWeight: 800, color: '#2563EB', margin: '0 0 2px', lineHeight: 1 }}>{coberturaPct}<span style={{ fontSize: 13, fontWeight: 600, color: '#9CA3AF' }}>%</span></p>
          <p style={{ fontSize: 9, color: '#6B7280', margin: '0 0 5px', lineHeight: 1.4 }}>
            {fracDivisor > 1 ? `El programa evidencia 1 de cada ${fracDivisor} requisitos demandados` : 'Cobertura completa de requisitos'}
          </p>
          <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 8px', background: coberturaBadge.bg, color: coberturaBadge.color }}>{coberturaBadge.label}</span>
        </div>
        {/* 3. Veredicto curricular */}
        <div style={{ background: veredicto ? veredicto.bg : '#F9FAFB', border: `1px solid ${veredicto ? veredicto.color + '44' : C.border}`, borderRadius: 12, padding: '12px 14px' }}>
          <p style={{ fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.07em', margin: '0 0 5px' }}>Veredicto curricular</p>
          <p style={{ fontSize: 22, fontWeight: 900, color: veredicto ? veredicto.color : '#9CA3AF', margin: '0 0 4px', lineHeight: 1.1 }}>{veredicto ? veredicto.label : '—'}</p>
          <p style={{ fontSize: 9, color: '#374151', margin: '0 0 2px', lineHeight: 1.4 }}>{veredicto ? veredicto.rule : 'Cargando datos…'}</p>
          <p style={{ fontSize: 8, color: '#9CA3AF', margin: veredicto?.preliminar ? '0 0 4px' : 0, lineHeight: 1.3 }}>{veredicto ? veredicto.threshold : ''}</p>
          {veredicto?.preliminar && (
            <p style={{ fontSize: 8, color: '#6B7280', margin: 0, lineHeight: 1.3 }}>Lectura preliminar: {veredicto.preliminar.label}</p>
          )}
        </div>
        {/* 4. Brechas críticas */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '12px 14px' }}>
          <p style={{ fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.07em', margin: '0 0 5px' }}>Brechas críticas</p>
          <p style={{ fontSize: 26, fontWeight: 800, color: '#DC2626', margin: '0 0 2px', lineHeight: 1 }}>{criticalBrechasCount}</p>
          <p style={{ fontSize: 9, color: '#6B7280', margin: '0 0 5px', lineHeight: 1.4 }}>{totalBrechas} brechas en total</p>
          <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 8px', background: brechasBadge.bg, color: brechasBadge.color }}>{brechasBadge.label}</span>
        </div>
        {/* 5. Requisitos analizados */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '12px 14px' }}>
          <p style={{ fontSize: 9, fontWeight: 700, color: '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.07em', margin: '0 0 5px' }}>Requisitos analizados</p>
          <p style={{ fontSize: 26, fontWeight: 800, color: C.navy, margin: '0 0 2px', lineHeight: 1 }}>{requisitosCount}</p>
          <p style={{ fontSize: 9, color: '#6B7280', margin: 0, lineHeight: 1.4 }}>Herramientas, conocimientos, competencias y habilidades</p>
        </div>
      </div>

      {/* ── Interpretation callout ──────────────────────────────────────────── */}
      {interpretacion && (
        <div style={{ background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 10, padding: '12px 16px', display: 'flex', gap: 12, alignItems: 'flex-start', flexShrink: 0 }}>
          <span style={{ fontSize: 18, lineHeight: 1, flexShrink: 0 }}>🧭</span>
          <div>
            <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 3px' }}>¿Cómo se interpreta?</p>
            <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.6 }}>{interpretacion}</p>
          </div>
        </div>
      )}

      {dataPobre ? (
        <ExplorandoMsg />
      ) : (
        <>
          {/* ── Two-column: market bar chart + category coverage ─────────────── */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 flex-shrink-0">

            {/* Left: Requisitos más solicitados por el mercado */}
            <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 18px' }}>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 2px' }}>Requisitos más solicitados por el mercado</p>
              <p style={{ fontSize: 10, color: '#9CA3AF', margin: '0 0 12px' }}>De las {afinidadCount} vacantes con afinidad alta o media</p>
              {topMarket.length === 0 ? <Spinner /> : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {topMarket.map((s, i) => {
                    const pct  = Math.round((s.frecuencia / maxMarket) * 100);
                    const tm   = tipoMeta(s.tipo_skill);
                    return (
                      <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span title={displaySkill(s.skill)} style={{ fontSize: 11, color: '#374151', width: 160, flexShrink: 0, overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', lineHeight: 1.3 }}>{displaySkill(s.skill)}</span>
                        <div style={{ flex: 1, height: 9, background: '#F3F4F6', borderRadius: 5, overflow: 'hidden' }}>
                          <div style={{ width: `${pct}%`, height: '100%', background: tm.bar, borderRadius: 5 }} />
                        </div>
                        <span style={{ fontSize: 10, color: '#6B7280', minWidth: 28, textAlign: 'right' }}>{s.frecuencia}</span>
                        <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 7px', background: tm.badgeBg, color: tm.badgeColor, minWidth: 60, textAlign: 'center' }}>{tm.label}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Right: Cobertura del programa por categoría */}
            <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 18px' }}>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 2px' }}>Cobertura del programa por categoría</p>
              <p style={{ fontSize: 10, color: '#9CA3AF', margin: '0 0 12px' }}>Evidencia encontrada en asignaturas, microcurrículos y resultados de aprendizaje</p>
              {covCategories.length === 0 ? <Spinner /> : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {covCategories.map((cat, i) => {
                    const badge = cat.pct >= 70
                      ? { label: 'Cubierto', bg: '#D1FAE5', color: '#065F46' }
                      : cat.pct >= 40
                      ? { label: 'Parcial',  bg: '#FEF3C7', color: '#92400E' }
                      : { label: 'Brecha',   bg: '#FEE2E2', color: '#991B1B' };
                    return (
                      <div key={i}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 }}>
                          <span style={{ fontSize: 12, color: '#111827', fontWeight: 700 }}>{cat.label}</span>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <span style={{ fontSize: 12, fontWeight: 800, color: cat.color }}>{cat.pct}%</span>
                            <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 8px', background: badge.bg, color: badge.color }}>{badge.label}</span>
                          </div>
                        </div>
                        {cat.topSkills.length > 0 && (
                          <p style={{ fontSize: 9, color: '#9CA3AF', margin: '0 0 4px' }}>{cat.topSkills.join(' · ')}</p>
                        )}
                        <div style={{ height: 7, background: '#F3F4F6', borderRadius: 4, overflow: 'hidden' }}>
                          <div style={{ width: `${cat.pct}%`, height: '100%', background: cat.color, borderRadius: 4 }} />
                        </div>
                      </div>
                    );
                  })}
                  {weakest && weakest.pct < 70 && (
                    <div style={{ marginTop: 2, background: '#FEF2F2', border: '1px solid #FECACA', borderRadius: 8, padding: '8px 12px', fontSize: 10, color: '#991B1B', display: 'flex', alignItems: 'flex-start', gap: 6 }}>
                      <span>⚠️</span>
                      <span>Área más débil: <strong>{weakest.label.toLowerCase()}</strong>, con {weakest.pct}% de cobertura.</span>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* ── Brechas prioritarias y respuesta curricular ──────────────────── */}
          <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 18px', flexShrink: 0 }}>
            <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 10px' }}>Brechas prioritarias y respuesta curricular</p>
            {topBrechas.length === 0 ? (
              <p style={{ fontSize: 12, color: '#6B7280', textAlign: 'center', paddingTop: 8 }}>Sin brechas críticas identificadas ✓</p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                  <thead>
                    <tr>
                      <th style={{ ...TH, minWidth: 140 }}>Requisito</th>
                      <th style={{ ...TH, textAlign: 'right', minWidth: 70 }}>Vacantes</th>
                      <th style={{ ...TH, textAlign: 'center', minWidth: 100 }}>Evidencia curricular</th>
                      <th style={{ ...TH, textAlign: 'center', minWidth: 80 }}>Prioridad</th>
                      <th style={{ ...TH, minWidth: 180 }}>Acción sugerida</th>
                    </tr>
                  </thead>
                  <tbody>
                    {topBrechas.map((b, i) => {
                      const isAlta     = i < 3;
                      const prioridad  = isAlta
                        ? { label: 'Alta',  bg: '#FEE2E2', color: '#991B1B' }
                        : { label: 'Media', bg: '#FEF3C7', color: '#92400E' };
                      const isPartial  = fortalezaSet.has(b.skill.toLowerCase());
                      const evidencia  = isPartial
                        ? { label: 'Parcial', bg: '#FEF3C7', color: '#92400E' }
                        : { label: 'Baja',    bg: '#FEE2E2', color: '#991B1B' };
                      return (
                        <tr key={i} style={{ borderBottom: `1px solid #F3F4F6` }}>
                          <td style={{ padding: '8px 8px', fontWeight: 600, color: '#111827', display: 'flex', alignItems: 'center', gap: 6 }}>
                            {isAlta && <span style={{ width: 3, height: 18, background: '#EF4444', borderRadius: 2, flexShrink: 0, display: 'inline-block' }} />}
                            {displaySkill(b.skill)}
                          </td>
                          <td style={{ padding: '8px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{b.frecuencia_mercado ?? 0}</td>
                          <td style={{ padding: '8px 8px', textAlign: 'center' }}>
                            <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 9px', background: evidencia.bg, color: evidencia.color }}>{evidencia.label}</span>
                          </td>
                          <td style={{ padding: '8px 8px', textAlign: 'center' }}>
                            <span style={{ fontSize: 9, fontWeight: 700, borderRadius: 20, padding: '2px 9px', background: prioridad.bg, color: prioridad.color }}>{prioridad.label}</span>
                          </td>
                          <td style={{ padding: '8px 8px', fontSize: 10, color: '#6B7280' }}>{brechaAccion(b.skill)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* ── Decisión recomendada + Referencia competitiva ───────────────── */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 flex-shrink-0">

            {/* Decisión recomendada */}
            <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 18px' }}>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 10px' }}>Decisión recomendada</p>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 12 }}>
                {actions.map((a, i) => (
                  <div key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                    <span style={{ width: 20, height: 20, borderRadius: '50%', background: C.navy, color: '#fff', fontSize: 10, fontWeight: 800, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{i + 1}</span>
                    <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.6 }}>{a}</p>
                  </div>
                ))}
              </div>
              {/* Decisión ejecutiva callout */}
              {decisionEjecutiva && (
                <div style={{ background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 10, padding: '12px 14px', display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                  <span style={{ fontSize: 16, lineHeight: 1, flexShrink: 0 }}>⚙️</span>
                  <div>
                    <p style={{ fontSize: 11, fontWeight: 700, color: '#1D4ED8', margin: '0 0 3px' }}>Decisión ejecutiva</p>
                    <p style={{ fontSize: 10, color: '#1E40AF', margin: 0, lineHeight: 1.6 }}>{decisionEjecutiva}</p>
                  </div>
                </div>
              )}
            </div>

            {/* Referencia competitiva */}
            <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 18px' }}>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 2px' }}>Referencia competitiva</p>
              <p style={{ fontSize: 10, color: '#9CA3AF', margin: '0 0 10px' }}>Contexto del mercado académico; no forma parte del cálculo de pertinencia</p>
              {topUniv.length === 0 ? (
                <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>Sin programas similares en SNIES.</p>
              ) : (
                <>
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                    <thead>
                      <tr>
                        <th style={{ ...TH }}>Universidad</th>
                        <th style={{ ...TH, textAlign: 'right' }}>Matriculados</th>
                        <th style={{ ...TH, textAlign: 'right' }}>Graduados</th>
                      </tr>
                    </thead>
                    <tbody>
                      {topUniv.map((c, i) => (
                        <tr key={i} style={{ borderBottom: '1px solid #F9FAFB' }}>
                          <td style={{ padding: '6px 8px', color: '#374151', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.nombre_ies}</td>
                          <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{(c.matriculados ?? 0).toLocaleString('es-CO')}</td>
                          <td style={{ padding: '6px 8px', textAlign: 'right', color: '#6B7280' }}>{(c.graduados ?? 0).toLocaleString('es-CO')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {topUniv.length > 0 && (
                    <p style={{ fontSize: 10, color: '#6B7280', margin: '10px 0 0', lineHeight: 1.6 }}>
                      📊 El mercado académico es atractivo; la diferenciación debe centrarse en empleabilidad y actualización curricular.
                    </p>
                  )}
                </>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

interface MarketFilterOptions { periodos: string[]; dominios: string[]; seniorities: string[]; ciudades: string[]; portales: string[] }
interface DeepAnalysisItem { nombre: string; evidencia: number; asignaturas: string[] }
interface DeepAnalysisData {
  herramientas_tecnicas?: DeepAnalysisItem[];
  competencias_metodologicas?: DeepAnalysisItem[];
  habilidades_transversales?: DeepAnalysisItem[];
  gestion_y_negocio?: DeepAnalysisItem[];
  marcos_estandares_referentes?: DeepAnalysisItem[];
}

const DA_CATS: (keyof DeepAnalysisData)[] = [
  'herramientas_tecnicas', 'competencias_metodologicas',
  'habilidades_transversales', 'gestion_y_negocio', 'marcos_estandares_referentes',
];

function alignSkill(skill: string, daItems: DeepAnalysisItem[]): { estado: 'alineada' | 'parcial' | 'brecha'; evidencia: string } {
  const norm = skill.toLowerCase().replace(/[^a-z0-9\s]/gi, '').trim();
  let best: DeepAnalysisItem | null = null;
  let bestEv = 0;
  for (const item of daItems) {
    const n = item.nombre.toLowerCase().replace(/[^a-z0-9\s]/gi, '').trim();
    const match = n === norm || n.includes(norm) || norm.includes(n) ||
      norm.split(' ').some(w => w.length > 3 && n.includes(w));
    if (match && (item.evidencia ?? 0) > bestEv) { best = item; bestEv = item.evidencia ?? 0; }
  }
  if (!best) return { estado: 'brecha', evidencia: 'No incorporado' };
  const asigs = best.asignaturas?.slice(0, 2).join(', ') || best.nombre;
  return { estado: bestEv >= 2 ? 'alineada' : 'parcial', evidencia: asigs };
}


// ─── ViewMercadoLaboral — Pertinencia frente al mercado (6 secciones) ────────

function ViewMercadoLaboral({ prog, meta, veredicto, coberturaPct, skills, skillsMercadoDeduped, univ, totales, programaId, bp }: ViewProps) {
  const [secTab, setSecTab] = useState<string>('perfiles');
  const [perfiles, setPerfiles] = useState<OccupationalProfile[]>([]);
  const [kpis, setKpis] = useState<{ total_ofertas: number; total_perfiles: number; total_skills: number } | null>(null);
  const [sectores, setSectores] = useState<SectorItem[]>([]);
  const [ciudades, setCiudades] = useState<CiudadItem[]>([]);
  const [tendencia, setTendencia] = useState<TendenciaItem[]>([]);
  const [homologado, setHomologado] = useState<HomologadoData | null>(null);
  const [expandedFamilias, setExpandedFamilias] = useState<Set<string>>(new Set());
  const [expandedPerfiles, setExpandedPerfiles] = useState<Set<string>>(new Set());
  const [brechasExpanded, setBrechasExpanded] = useState(false);
  const [skillDetalleSkill, setSkillDetalleSkill] = useState<string | null>(null);
  const [skillDetalleData, setSkillDetalleData] = useState<{ vacantes: { cargo: string; empresa: string; fuente: string; score: number | null; fragmento: string }[]; en_programa: { asignatura: string }[] } | null>(null);
  const [skillDetalleLoading, setSkillDetalleLoading] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!programaId) return;
    let cancelled = false;
    const ctrl = new AbortController();
    const sig = ctrl.signal;
    setLoading(true);
    const safeArr = (url: string) =>
      fetch(url, { signal: sig }).then(r => r.ok ? r.json() : []).then(d => Array.isArray(d) ? d : []).catch(err => { if (err.name === 'AbortError') throw err; return []; });
    const safeObj = (url: string, fb: object) =>
      fetch(url, { signal: sig }).then(r => r.ok ? r.json() : fb).then(d => (d && typeof d === 'object' && !Array.isArray(d)) ? d : fb).catch(err => { if (err.name === 'AbortError') throw err; return fb; });
    Promise.all([
      safeArr(`${API}/api/programas/${programaId}/perfiles-ocupacionales`),
      safeObj(`${API}/api/programas/${programaId}/perfiles-kpis`, { total_ofertas: 0, total_perfiles: 0, total_skills: 0 }),
      safeArr(`${API}/api/programas/${programaId}/sectores`),
      safeArr(`${API}/api/programas/${programaId}/ciudades`),
      safeArr(`${API}/api/programas/${programaId}/tendencia-mensual`),
      safeObj(`${API}/api/programas/${programaId}/perfiles-homologados`, { kpis: null, familias: [] }),
    ]).then(([profs, kpiData, secs, cities, trend, homData]) => {
      if (cancelled) return;
      setPerfiles(profs as OccupationalProfile[]);
      setKpis(kpiData as typeof kpis);
      setSectores(secs as SectorItem[]);
      setCiudades(cities as CiudadItem[]);
      setTendencia(trend as TendenciaItem[]);
      setHomologado(homData as HomologadoData);
      setLoading(false);
    }).catch(() => {});
    return () => { cancelled = true; ctrl.abort(); };
  }, [programaId]);

  const topMarket  = skillsMercadoDeduped.slice(0, 8);
  const topBrechas = [...(skills?.brechas_criticas ?? skills?.brechas ?? [])].sort((a, b) => (b.frecuencia_mercado ?? 0) - (a.frecuencia_mercado ?? 0)).slice(0, 8);
  const totalRequisitos = skillsMercadoDeduped.length;
  const totalBrechas         = skills?.brechas?.length ?? 0;
  const criticalBrechasCount = skills?.brechas_criticas?.length ?? totalBrechas;

  const muestraTotal     = skills?.n_matches ?? 0;
  const nVacantesMuestra = skills?.n_vacantes_muestra ?? muestraTotal;

  const perfilesTotal = homologado?.kpis?.perfiles_homologados ?? (kpis?.total_perfiles ?? perfiles.length);
  const familiasTotal = homologado?.kpis?.familias_identificadas ?? 0;
  const maxPerf = perfiles[0]?.vacantes ?? 1;
  const maxSec  = sectores[0]?.vacantes ?? 1;
  const maxCiu  = ciudades[0]?.vacantes ?? 1;

  // Skills by category for tabs
  const byCategoria = useMemo(() => {
    const cats: Record<string, { skill: string; vacantes: number; tipo: string }[]> = {
      herramientas: [], conocimientos: [], competencias: [], habilidades: [],
    };
    for (const s of topMarket) {
      const cat = classifyTipoSkill(s.tipo_skill ?? '');
      if (cats[cat]) cats[cat].push({ skill: displaySkill(s.skill), vacantes: s.frecuencia ?? 0, tipo: cat });
    }
    return cats;
  }, [topMarket]);

  const brechaAccion = (skill: string): string => {
    const c = classifySkill(skill);
    if (c === 'herramienta') return 'Incluir como tecnología del perfil';
    if (c === 'habilidad')   return 'Incorporar en actividades colaborativas';
    if (c === 'competencia') return 'Integrar gestión aplicada al currículo';
    return 'Fortalecer en asignaturas troncales';
  };

  const brechaActions = [
    topBrechas.slice(0, 2).length > 0
      ? `Fortalecer ${topBrechas.slice(0, 2).map(b => displaySkill(b.skill)).join(' y ')} en asignaturas troncales.`
      : 'Revisar y actualizar el plan de estudios con habilidades emergentes.',
    `Elevar la cobertura curricular del ${coberturaPct}% hacia una meta institucional definida por el comité.`,
    `Integrar proyectos empresariales con ${topMarket.slice(0, 3).map(s => displaySkill(s.skill)).join(', ')}.`,
    criticalBrechasCount > 4 ? 'Priorizar un plan de rediseño curricular con enfoque en empleabilidad.' : 'Mantener actualización continua del plan de estudios.',
  ];

  const TH_ML = { padding: '5px 8px', fontSize: 9, fontWeight: 700 as const, color: '#9CA3AF', textTransform: 'uppercase' as const, letterSpacing: '0.06em', borderBottom: `1px solid ${C.border}`, textAlign: 'left' as const };

  const SEC_TABS = [
    { id: 'perfiles',       label: 'Perfiles ocupacionales' },
    { id: 'herramientas',   label: 'Herramientas' },
    { id: 'conocimientos',  label: 'Conocimientos' },
    { id: 'competencias',   label: 'Competencias' },
    { id: 'habilidades',    label: 'Habilidades blandas' },
    { id: 'sectores',       label: 'Sectores' },
    { id: 'ubicacion',      label: 'Ubicación geográfica' },
  ];

  return (
    <div style={{ padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 18, height: '100%', overflowY: 'auto', background: C.bg }}>

      {/* ── Header ─────────────────────────────────────────────────────────────── */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h1 style={{ fontSize: 20, fontWeight: 800, color: C.navy, margin: '0 0 2px' }}>Pertinencia del programa frente al mercado laboral</h1>
          <p style={{ fontSize: 11, color: '#6B7280', margin: 0 }}>Evidencia para decisiones de renovación, fortalecimiento y actualización curricular</p>
        </div>
        <p style={{ fontSize: 10, color: '#9CA3AF', margin: 0, textAlign: 'right', flexShrink: 1 }}>Corte: {new Date().toLocaleDateString('es-CO')}</p>
      </div>

      {/* ── SECCIÓN 1 — Lectura ejecutiva ─────────────────────────────────────── */}
      <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          <span style={{ background: C.navy, color: '#fff', borderRadius: 6, fontSize: 11, fontWeight: 800, padding: '2px 8px' }}>1</span>
          <div>
            <p style={{ fontSize: 14, fontWeight: 800, color: C.navy, margin: 0 }}>Lectura ejecutiva — ¿Es pertinente?</p>
            <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Indicadores clave para la toma de decisiones</p>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: gc(bp, 'repeat(4, 1fr) 200px', 'repeat(2,1fr)', '1fr'), gap: 10 }}>
          {[
            { icon: '💼', value: nVacantesMuestra.toLocaleString('es-CO'), label: 'Vacantes en la muestra de mercado', sub: `${muestraTotal} con habilidades identificadas` },
            { icon: '👤', value: perfilesTotal, label: 'Perfiles ocupacionales', sub: `agrupados en ${familiasTotal} familias` },
            { icon: '🎓', value: `${coberturaPct}%`, label: 'Cobertura curricular', sub: 'De los requisitos principales' },
            { icon: '⚠️', value: criticalBrechasCount, label: 'Brechas prioritarias', sub: 'De alta demanda' },
          ].map((kpi, i) => (
            <div key={i} style={{ background: C.bg, border: `1px solid ${C.border}`, borderRadius: 10, padding: '12px 14px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                <span style={{ fontSize: 20 }}>{kpi.icon}</span>
              </div>
              <div style={{ fontSize: 24, fontWeight: 800, color: C.navy, lineHeight: 1 }}>{kpi.value}</div>
              <div style={{ fontSize: 10, fontWeight: 700, color: '#374151', margin: '4px 0 2px' }}>{kpi.label}</div>
              <div style={{ fontSize: 9, color: '#9CA3AF' }}>{kpi.sub}</div>
            </div>
          ))}
          {/* Veredicto curricular badge — S1 */}
          <div style={{ background: veredicto ? veredicto.bg : '#F9FAFB', border: `1px solid ${veredicto ? veredicto.color + '33' : C.border}`, borderRadius: 10, padding: '12px 14px', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <div style={{ fontSize: 9, fontWeight: 700, color: veredicto ? veredicto.color : '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: 4 }}>VEREDICTO CURRICULAR</div>
            <div style={{ fontSize: 22, fontWeight: 900, color: veredicto ? veredicto.color : '#9CA3AF', lineHeight: 1.1, marginBottom: 4 }}>{veredicto ? veredicto.label : '—'}</div>
            <div style={{ fontSize: 9, color: '#374151', lineHeight: 1.5, marginBottom: veredicto?.preliminar ? 4 : 0 }}>{veredicto ? veredicto.rule : 'Cargando datos…'}</div>
            <div style={{ fontSize: 8, color: '#9CA3AF', lineHeight: 1.3, marginBottom: veredicto?.preliminar ? 2 : 0 }}>{veredicto ? veredicto.threshold : ''}</div>
            {veredicto?.preliminar && (
              <div style={{ fontSize: 8, color: '#6B7280', lineHeight: 1.3 }}>Lectura preliminar: {veredicto.preliminar.label}</div>
            )}
          </div>
        </div>
      </div>

      {/* ── SECCIÓN 2 — ¿Qué demanda el mercado? ─────────────────────────────── */}
      <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
          <span style={{ background: C.navy, color: '#fff', borderRadius: 6, fontSize: 11, fontWeight: 800, padding: '2px 8px' }}>2</span>
          <div>
            <p style={{ fontSize: 14, fontWeight: 800, color: C.navy, margin: 0 }}>¿Qué está pidiendo el mercado?</p>
            <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Perfiles, requisitos y sectores con mayor demanda</p>
          </div>
        </div>

        {/* Sub-tabs */}
        <div style={{ display: 'flex', gap: 4, marginBottom: 14, borderBottom: `1px solid ${C.border}`, paddingBottom: 0, flexWrap: 'wrap' }}>
          {SEC_TABS.map(t => (
            <button key={t.id} onClick={() => setSecTab(t.id)}
              style={{ padding: '6px 12px', fontSize: 11, fontWeight: secTab === t.id ? 700 : 500, color: secTab === t.id ? '#fff' : C.navy, background: secTab === t.id ? C.navy : 'transparent', border: 'none', borderRadius: '6px 6px 0 0', cursor: 'pointer', marginBottom: -1 }}>
              {t.label}
            </button>
          ))}
        </div>

        {/* Tab content */}
        {secTab === 'perfiles' && (
          <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 1fr', '1fr 1fr', '1fr'), gap: 20 }}>
            {/* ── Familias y perfiles homologados ─────────────────────────── */}
            <div>
              <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 10px' }}>Familias y perfiles ocupacionales más demandados</p>
              {loading ? <Spinner /> : (() => {
                const hk = homologado?.kpis;
                const hf = homologado?.familias ?? [];
                if (!hk || hk.total_vacantes === 0) return (
                  <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos de vacantes para este programa</p>
                );
                // 6 KPI cards
                const KPI_CARDS = [
                  { label: 'Total vacantes',         value: hk.total_vacantes,        color: C.navy },
                  { label: 'Familias identificadas', value: hk.familias_identificadas, color: '#7C3AED' },
                  { label: 'Perfiles homologados',   value: hk.perfiles_homologados,   color: '#059669' },
                  { label: 'Títulos originales',     value: hk.titulos_distintos,      color: '#D97706' },
                  { label: '% homologadas',          value: `${hk.pct_homologadas}%`,  color: hk.pct_homologadas >= 50 ? '#059669' : hk.pct_homologadas >= 25 ? '#D97706' : '#DC2626' },
                  { label: 'Familia líder',          value: hk.familia_top ?? '—',     color: '#6B7280', small: true },
                ];
                return (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {/* KPI row */}
                    <div style={{ display: 'grid', gridTemplateColumns: gc(bp, 'repeat(3, 1fr)', 'repeat(2,1fr)', '1fr'), gap: 6 }}>
                      {KPI_CARDS.map(kc => (
                        <div key={kc.label} style={{ background: '#F9FAFB', border: `1px solid ${C.border}`, borderRadius: 6, padding: '6px 8px' }}>
                          <div style={{ fontSize: kc.small ? 9 : 15, fontWeight: 800, color: kc.color, lineHeight: 1.1, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{kc.value}</div>
                          <div style={{ fontSize: 9, color: '#9CA3AF', marginTop: 1 }}>{kc.label}</div>
                        </div>
                      ))}
                    </div>
                    {/* Cobertura note */}
                    {hk.vacantes_sin_homologar > 0 && (
                      <p style={{ fontSize: 10, color: '#6B7280', margin: 0, background: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: 4, padding: '4px 8px' }}>
                        <strong>{hk.vacantes_sin_homologar}</strong> vacante{hk.vacantes_sin_homologar !== 1 ? 's' : ''} sin clasificar — el catálogo de patrones se amplía progresivamente.
                      </p>
                    )}
                    <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0, lineHeight: 1.4 }}>Los perfiles se calculan sobre la muestra de mercado del programa (vacantes activas, corrida más reciente).</p>
                    {/* Jerarquía expandible */}
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                      <thead><tr>
                        <th style={TH_ML}>Familia / Perfil</th>
                        <th style={{ ...TH_ML, textAlign: 'right' }}>Vacantes</th>
                        <th style={{ ...TH_ML, textAlign: 'right' }}>% total</th>
                      </tr></thead>
                      <tbody>
                        {hf.map(fam => {
                          const famExpanded = expandedFamilias.has(fam.familia);
                          const isSinClasificar = fam.familia === 'Sin clasificar';
                          return (
                            <Fragment key={fam.familia}>
                              {/* Fila de familia */}
                              <tr
                                style={{ background: isSinClasificar ? '#F9FAFB' : '#EEF2FF', cursor: 'pointer' }}
                                onClick={() => setExpandedFamilias(prev => {
                                  const s = new Set(prev);
                                  s.has(fam.familia) ? s.delete(fam.familia) : s.add(fam.familia);
                                  return s;
                                })}
                              >
                                <td style={{ padding: '6px 8px', fontWeight: 700, color: isSinClasificar ? '#9CA3AF' : '#4338CA', fontSize: 11 }}>
                                  <span style={{ marginRight: 5 }}>{famExpanded ? '▾' : '▸'}</span>
                                  {fam.familia}
                                </td>
                                <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: isSinClasificar ? '#9CA3AF' : '#4338CA' }}>{fam.vacantes}</td>
                                <td style={{ padding: '6px 8px', textAlign: 'right', color: '#6B7280' }}>{Math.round(fam.vacantes / hk.total_vacantes * 100)}%</td>
                              </tr>
                              {/* Filas de perfiles (colapsables) */}
                              {famExpanded && fam.perfiles.map(perf => {
                                const perfKey = `${fam.familia}::${perf.perfil}`;
                                const perfExpanded = expandedPerfiles.has(perfKey);
                                return (
                                  <Fragment key={perfKey}>
                                    <tr
                                      style={{ borderBottom: `1px solid #F3F4F6`, cursor: perf.titulos.length > 0 ? 'pointer' : 'default' }}
                                      onClick={() => {
                                        if (perf.titulos.length === 0) return;
                                        setExpandedPerfiles(prev => {
                                          const s = new Set(prev);
                                          s.has(perfKey) ? s.delete(perfKey) : s.add(perfKey);
                                          return s;
                                        });
                                      }}
                                    >
                                      <td style={{ padding: '5px 8px 5px 24px', color: C.navy, fontWeight: 500 }}>
                                        {perf.titulos.length > 0 && <span style={{ marginRight: 5, color: '#9CA3AF', fontSize: 10 }}>{perfExpanded ? '▾' : '▸'}</span>}
                                        {perf.perfil}
                                        <span style={{ marginLeft: 6, fontSize: 9, color: '#9CA3AF' }}>{perf.titulos_distintos} título{perf.titulos_distintos !== 1 ? 's' : ''}</span>
                                      </td>
                                      <td style={{ padding: '5px 8px', textAlign: 'right', fontWeight: 600, color: C.navy }}>{perf.vacantes}</td>
                                      <td style={{ padding: '5px 8px', textAlign: 'right', color: '#6B7280' }}>{perf.pct_total}%</td>
                                    </tr>
                                    {/* Títulos originales (segundo nivel de expansión) */}
                                    {perfExpanded && perf.titulos.map(tit => (
                                      <tr key={tit} style={{ background: '#FAFAFA' }}>
                                        <td style={{ padding: '3px 8px 3px 40px', color: '#6B7280', fontSize: 10, fontStyle: 'italic' }} colSpan={3}>
                                          · {tit}
                                        </td>
                                      </tr>
                                    ))}
                                  </Fragment>
                                );
                              })}
                            </Fragment>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                );
              })()}
            </div>

            {/* Market skills (herramientas / todos) */}
            <div>
              <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>Herramientas y competencias más demandadas</p>
              {topMarket.length === 0
                ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos</p>
                : (
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                    <thead><tr>
                      <th style={TH_ML}>Requisito</th>
                      <th style={{ ...TH_ML, textAlign: 'right' }}>Vacantes</th>
                      <th style={{ ...TH_ML, textAlign: 'right' }}>% del total</th>
                    </tr></thead>
                    <tbody>
                      {topMarket.map(s => {
                        const tm = tipoMeta(s.tipo_skill);
                        return (
                          <tr key={s.skill} style={{ borderBottom: `1px solid #F9FAFB` }}>
                            <td style={{ padding: '6px 8px', color: C.navy, fontWeight: 500 }}>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                <span style={{ fontSize: 8, fontWeight: 700, background: tm.badgeBg, color: tm.badgeColor, borderRadius: 3, padding: '1px 5px', whiteSpace: 'nowrap', flexShrink: 0 }}>{tm.label}</span>
                                {displaySkill(s.skill)}
                              </div>
                            </td>
                            <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{s.frecuencia ?? 0}</td>
                            <td style={{ padding: '6px 8px', textAlign: 'right', color: '#6B7280' }}>{Math.round(((s.frecuencia ?? 0) / Math.max(muestraTotal, 1)) * 100)}%</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )
              }
            </div>
          </div>
        )}

        {['herramientas', 'conocimientos', 'competencias', 'habilidades'].includes(secTab) && (
          <div>
            <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>
              {SEC_TABS.find(t => t.id === secTab)?.label} más demandadas
            </p>
            {(() => {
              const catKey = secTab === 'conocimientos' ? 'conocimientos' : secTab;
              const items = byCategoria[catKey] ?? [];
              const maxV = items[0]?.vacantes ?? 1;
              return items.length === 0
                ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos para esta categoría</p>
                : (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 8 }}>
                    {items.map((item, i) => (
                      <div key={item.skill} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span style={{ fontSize: 10, color: '#9CA3AF', width: 16, flexShrink: 0, textAlign: 'right' }}>{i + 1}</span>
                        <div style={{ flex: 1 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                            <span style={{ fontSize: 11, color: C.navy }}>{item.skill}</span>
                            <span style={{ fontSize: 10, fontWeight: 700, color: C.navy }}>{item.vacantes}</span>
                          </div>
                          <div style={{ height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                            <div style={{ width: `${(item.vacantes / maxV) * 100}%`, height: '100%', background: tipoMeta(item.tipo).bar, borderRadius: 2 }} />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                );
            })()}
          </div>
        )}

        {secTab === 'sectores' && (
          <div>
            <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>Sectores que más demandan el perfil</p>
            {loading ? <Spinner /> : sectores.reduce((a, s) => a + s.vacantes, 0) < 5
              ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos suficientes de sector para este programa</p>
              : (
                <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 1fr', '1fr 1fr', '1fr'), gap: 20, alignItems: 'center' }}>
                  <div>
                    {sectores.slice(0, 7).map((s, i) => (
                      <div key={s.sector} style={{ marginBottom: 8 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                          <span style={{ fontSize: 10, color: C.navy }}><span style={{ color: '#9CA3AF', marginRight: 4 }}>{i + 1}</span>{s.sector}</span>
                          <span style={{ fontSize: 10, fontWeight: 700, color: C.navy }}>{s.vacantes}</span>
                        </div>
                        <div style={{ height: 5, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                          <div style={{ width: `${(s.vacantes / maxSec) * 100}%`, height: '100%', background: C.navy, borderRadius: 2 }} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <div style={{ height: 180 }}><SectorDonut sectors={sectores} /></div>
                </div>
              )
            }
          </div>
        )}

        {secTab === 'ubicacion' && (
          <div>
            <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>Ciudades con mayor demanda</p>
            {loading ? <Spinner /> : ciudades.reduce((a, c) => a + c.vacantes, 0) < 5
              ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos suficientes de ciudad para este programa</p>
              : (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 8 }}>
                  {ciudades.slice(0, 10).map((c, i) => (
                    <div key={c.ciudad} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontSize: 10, color: '#9CA3AF', width: 16, textAlign: 'right', flexShrink: 0 }}>{i + 1}</span>
                      <div style={{ flex: 1 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                          <span style={{ fontSize: 11, color: C.navy }}>{c.ciudad}</span>
                          <span style={{ fontSize: 10, fontWeight: 700, color: C.navy }}>{c.vacantes}</span>
                        </div>
                        <div style={{ height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                          <div style={{ width: `${(c.vacantes / maxCiu) * 100}%`, height: '100%', background: '#F0A500', borderRadius: 2 }} />
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )
            }
          </div>
        )}
      </div>

      {/* ── SECCIÓN 3 — Brechas ─────────────────────────────────────────────── */}
      <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 20px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
            <span style={{ background: '#DC2626', color: '#fff', borderRadius: 6, fontSize: 11, fontWeight: 800, padding: '2px 8px' }}>3</span>
            <div>
              <p style={{ fontSize: 13, fontWeight: 800, color: C.navy, margin: 0 }}>¿Dónde están las brechas?</p>
              <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Requisitos clave y nivel de cobertura curricular</p>
            </div>
          </div>
          {topBrechas.length === 0
            ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin brechas detectadas para este programa</p>
            : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                  <thead><tr>
                    {['Requisito', 'Tipo', 'Vacantes', 'Demanda %', 'Prioridad'].map(h => (
                      <th key={h} style={{ ...TH_ML, whiteSpace: 'nowrap' }}>{h}</th>
                    ))}
                  </tr></thead>
                  <tbody>
                    {topBrechas.map((b, i) => {
                      const cat = b.tipo_skill ?? classifySkill(b.skill);
                      const tm  = tipoMeta(cat);
                      const freq = b.frecuencia_mercado ?? 0;
                      const pctDem = Math.round((freq / Math.max(muestraTotal, 1)) * 100);
                      const esCritica = skills?.brechas_criticas?.some(bc => bc.skill === b.skill) ?? false;
                      const prioColor = esCritica ? '#DC2626' : '#D97706';
                      const prioLabel = esCritica ? 'Crítica' : 'Alta';
                      const isSelected = skillDetalleSkill === b.skill;
                      const handleRowClick = () => {
                        if (isSelected) { setSkillDetalleSkill(null); setSkillDetalleData(null); return; }
                        setSkillDetalleSkill(b.skill);
                        setSkillDetalleData(null);
                        setSkillDetalleLoading(true);
                        fetch(`${API}/api/programas/${programaId}/skill-detalle?skill=${encodeURIComponent(b.skill)}`)
                          .then(r => r.json())
                          .then(d => { setSkillDetalleData(d); setSkillDetalleLoading(false); })
                          .catch(() => { setSkillDetalleLoading(false); });
                      };
                      return (
                        <tr
                          key={b.skill}
                          onClick={handleRowClick}
                          aria-expanded={isSelected}
                          style={{ borderBottom: `1px solid #F9FAFB`, cursor: 'pointer', background: isSelected ? '#F0F9FF' : undefined }}
                        >
                          <td style={{ padding: '6px 8px', color: C.navy, fontWeight: 500 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                              <span style={{ fontSize: 12 }}>{cat === 'herramienta' ? '🔧' : cat === 'habilidad' ? '👥' : cat === 'competencia' ? '📊' : '📚'}</span>
                              {displaySkill(b.skill)}
                              <span style={{ fontSize: 9, color: '#9CA3AF', marginLeft: 2 }}>{isSelected ? '▲' : '▼'}</span>
                            </div>
                          </td>
                          <td style={{ padding: '6px 8px' }}>
                            <span style={{ fontSize: 8, fontWeight: 700, background: tm.badgeBg, color: tm.badgeColor, borderRadius: 3, padding: '1px 5px', whiteSpace: 'nowrap' }}>{tm.label}</span>
                          </td>
                          <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{freq}</td>
                          <td style={{ padding: '6px 8px' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                              <div style={{ width: 36, height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                                <div style={{ width: `${pctDem}%`, height: '100%', background: '#EF4444', borderRadius: 2 }} />
                              </div>
                              <span style={{ fontSize: 9, color: '#9CA3AF' }}>{pctDem}%</span>
                            </div>
                          </td>
                          <td style={{ padding: '6px 8px', textAlign: 'center' }}>
                            <span style={{ fontSize: 9, fontWeight: 700, color: prioColor, background: `${prioColor}22`, borderRadius: 4, padding: '1px 6px' }}>{prioLabel}</span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {/* Panel de detalle de skill */}
                {skillDetalleSkill && (
                  <div style={{ margin: '10px 0', padding: '12px 14px', background: '#F0F9FF', border: '1px solid #BAE6FD', borderRadius: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                      <span style={{ fontSize: 11, fontWeight: 700, color: '#0369A1' }}>Detalle: {displaySkill(skillDetalleSkill)}</span>
                      <button
                        onClick={() => { setSkillDetalleSkill(null); setSkillDetalleData(null); }}
                        aria-label="Cerrar detalle"
                        style={{ fontSize: 12, color: '#6B7280', background: 'none', border: 'none', cursor: 'pointer', padding: '0 4px' }}
                      >✕</button>
                    </div>
                    {skillDetalleLoading && <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Cargando…</p>}
                    {!skillDetalleLoading && skillDetalleData && (
                      <>
                        {skillDetalleData.en_programa.length > 0 && (
                          <div style={{ marginBottom: 8 }}>
                            <p style={{ fontSize: 10, fontWeight: 700, color: '#0369A1', margin: '0 0 4px' }}>En el programa</p>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                              {skillDetalleData.en_programa.map(ep => (
                                <span key={ep.asignatura} style={{ fontSize: 9, background: '#DBEAFE', color: '#1D4ED8', borderRadius: 3, padding: '1px 6px' }}>{ep.asignatura}</span>
                              ))}
                            </div>
                          </div>
                        )}
                        {skillDetalleData.en_programa.length === 0 && (
                          <p style={{ fontSize: 10, color: '#6B7280', margin: '0 0 8px', fontStyle: 'italic' }}>No hay asignaturas que cubran esta skill.</p>
                        )}
                        {skillDetalleData.vacantes.length > 0 ? (
                          <div>
                            <p style={{ fontSize: 10, fontWeight: 700, color: '#0369A1', margin: '0 0 4px' }}>Vacantes que la mencionan ({skillDetalleData.vacantes.length})</p>
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                              {skillDetalleData.vacantes.map((v, idx) => (
                                <div key={idx} style={{ background: '#fff', border: '1px solid #E0F2FE', borderRadius: 6, padding: '7px 10px' }}>
                                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                                    <span style={{ fontSize: 10, fontWeight: 700, color: C.navy }}>{v.cargo}</span>
                                    {v.score != null && <span style={{ fontSize: 9, color: '#059669', whiteSpace: 'nowrap' }}>{v.score}%</span>}
                                  </div>
                                  <div style={{ fontSize: 9, color: '#6B7280', marginTop: 1 }}>{v.empresa} · {v.fuente}</div>
                                  {v.fragmento && <p style={{ fontSize: 9, color: '#374151', margin: '4px 0 0', lineHeight: 1.4 }}>{v.fragmento}</p>}
                                </div>
                              ))}
                            </div>
                          </div>
                        ) : (
                          <p style={{ fontSize: 10, color: '#6B7280', margin: 0, fontStyle: 'italic' }}>No hay vacantes en la muestra que mencionen esta skill.</p>
                        )}
                      </>
                    )}
                  </div>
                )}
                {(() => {
                  const topSkillNames = new Set(topBrechas.map(b => b.skill));
                  const otrasBrechas = [...(skills?.brechas ?? [])]
                    .filter(b => !topSkillNames.has(b.skill))
                    .sort((a, b) => (b.frecuencia_mercado ?? 0) - (a.frecuencia_mercado ?? 0));
                  return (
                    <>
                      {brechasExpanded && otrasBrechas.length > 0 && (
                        <div style={{ marginTop: 12 }}>
                          <p style={{ fontSize: 11, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>Otras brechas detectadas</p>
                          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 10 }}>
                            <thead><tr>
                              {['Requisito', 'Tipo', 'Vacantes', 'Demanda %', 'Prioridad'].map(h => (
                                <th key={h} style={{ ...TH_ML, whiteSpace: 'nowrap' }}>{h}</th>
                              ))}
                            </tr></thead>
                            <tbody>
                              {otrasBrechas.map((b) => {
                                const cat = b.tipo_skill ?? classifySkill(b.skill);
                                const tm  = tipoMeta(cat);
                                const freq = b.frecuencia_mercado ?? 0;
                                const pctDemAll = Math.round((freq / Math.max(muestraTotal, 1)) * 100);
                                const esCriticaAll = skills?.brechas_criticas?.some(bc => bc.skill === b.skill) ?? false;
                                const prioColorAll = esCriticaAll ? '#DC2626' : '#D97706';
                                const prioLabelAll = esCriticaAll ? 'Crítica' : 'Alta';
                                return (
                                  <tr key={b.skill} style={{ borderBottom: `1px solid #F9FAFB` }}>
                                    <td style={{ padding: '6px 8px', color: C.navy, fontWeight: 500 }}>
                                      <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                                        <span style={{ fontSize: 12 }}>{cat === 'herramienta' ? '🔧' : cat === 'habilidad' ? '👥' : cat === 'competencia' ? '📊' : '📚'}</span>
                                        {displaySkill(b.skill)}
                                      </div>
                                    </td>
                                    <td style={{ padding: '6px 8px' }}>
                                      <span style={{ fontSize: 8, fontWeight: 700, background: tm.badgeBg, color: tm.badgeColor, borderRadius: 3, padding: '1px 5px', whiteSpace: 'nowrap' }}>{tm.label}</span>
                                    </td>
                                    <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{freq}</td>
                                    <td style={{ padding: '6px 8px' }}>
                                      <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                                        <div style={{ width: 36, height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                                          <div style={{ width: `${pctDemAll}%`, height: '100%', background: '#EF4444', borderRadius: 2 }} />
                                        </div>
                                        <span style={{ fontSize: 9, color: '#9CA3AF' }}>{pctDemAll}%</span>
                                      </div>
                                    </td>
                                    <td style={{ padding: '6px 8px', textAlign: 'center' }}>
                                      <span style={{ fontSize: 9, fontWeight: 700, color: prioColorAll, background: `${prioColorAll}22`, borderRadius: 4, padding: '1px 6px' }}>{prioLabelAll}</span>
                                    </td>
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>
                      )}
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '8px 0 0' }}>
                        <span style={{ fontSize: 9, color: '#9CA3AF' }}>Calculado sobre {muestraTotal} vacantes con habilidades identificadas</span>
                        {otrasBrechas.length > 0 && (
                          <button
                            onClick={() => setBrechasExpanded(v => !v)}
                            style={{ fontSize: 10, color: '#6B7280', background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}
                          >
                            {brechasExpanded ? 'Ver menos ›' : `Ver otras brechas (${otrasBrechas.length}) ›`}
                          </button>
                        )}
                      </div>
                    </>
                  );
                })()}
              </div>
            )
          }
        </div>

      {/* ── SECCIÓN 4 — Decisiones ───────────────────────────────────────────── */}
      <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          <span style={{ background: C.navy, color: '#fff', borderRadius: 6, fontSize: 11, fontWeight: 800, padding: '2px 8px' }}>4</span>
          <div>
            <p style={{ fontSize: 13, fontWeight: 800, color: C.navy, margin: 0 }}>¿Qué decisiones tomar?</p>
            <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Síntesis y recomendaciones</p>
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '220px 1fr 1fr', '1fr', '1fr'), gap: 16 }}>
          {/* Veredicto curricular badge — S4 */}
          <div style={{ background: veredicto ? veredicto.bg : '#F9FAFB', borderRadius: 10, padding: '14px 16px', border: `1px solid ${veredicto ? veredicto.color + '33' : C.border}` }}>
            <p style={{ fontSize: 9, fontWeight: 700, color: veredicto ? veredicto.color : '#9CA3AF', textTransform: 'uppercase', letterSpacing: '0.1em', margin: '0 0 4px' }}>Veredicto curricular:</p>
            <p style={{ fontSize: 22, fontWeight: 900, color: veredicto ? veredicto.color : '#9CA3AF', margin: '0 0 4px', lineHeight: 1.1 }}>{veredicto ? veredicto.label : '—'}</p>
            <p style={{ fontSize: 9, color: '#374151', lineHeight: 1.5, margin: veredicto?.preliminar ? '0 0 2px' : 0 }}>{veredicto ? veredicto.rule : 'Cargando datos…'}</p>
            <p style={{ fontSize: 8, color: '#9CA3AF', lineHeight: 1.3, margin: veredicto?.preliminar ? '0 0 2px' : 0 }}>{veredicto ? veredicto.threshold : ''}</p>
            {veredicto?.preliminar && (
              <p style={{ fontSize: 8, color: '#6B7280', lineHeight: 1.3, margin: 0 }}>Lectura preliminar: {veredicto.preliminar.label}</p>
            )}
          </div>
          {/* Hallazgos */}
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: C.navy, margin: '0 0 10px' }}>Hallazgos principales</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                <span style={{ fontSize: 16, flexShrink: 0 }}>📈</span>
                <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.5 }}><strong>{nVacantesMuestra.toLocaleString('es-CO')}</strong> vacantes en la muestra de mercado del programa.</p>
              </div>
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                <span style={{ fontSize: 16, flexShrink: 0 }}>⚠️</span>
                <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.5 }}>
                  <strong>{criticalBrechasCount}</strong> competencias críticas no cubiertas en el currículo.
                  <span style={{ display: 'block', fontSize: 10, color: '#9CA3AF', marginTop: 2 }}>{totalBrechas} brechas en total</span>
                </p>
              </div>
            </div>
          </div>
          {/* Recomendaciones */}
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: C.navy, margin: '0 0 10px' }}>Recomendaciones estratégicas</p>
            <ol style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 8 }}>
              {brechaActions.map((a, i) => (
                <li key={i} style={{ fontSize: 11, color: '#374151', lineHeight: 1.5 }}>{a}</li>
              ))}
            </ol>
          </div>
        </div>
      </div>

      {/* ── SECCIÓN 5 — Tendencia ────────────────────────────────────────────── */}
      <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 12, padding: '16px 20px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14 }}>
          <span style={{ background: C.navy, color: '#fff', borderRadius: 6, fontSize: 11, fontWeight: 800, padding: '2px 8px' }}>5</span>
          <div>
            <p style={{ fontSize: 13, fontWeight: 800, color: C.navy, margin: 0 }}>¿La tendencia es favorable?</p>
            <p style={{ fontSize: 10, color: '#6B7280', margin: 0 }}>Evolución y contexto del mercado laboral</p>
          </div>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 1fr', '1fr 1fr', '1fr'), gap: 20 }}>
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: '#374151', margin: '0 0 10px' }}>Evolución de vacantes relacionadas</p>
            {loading ? <Spinner /> : <MiniTrendChart data={tendencia} />}
          </div>
          <div>
            <p style={{ fontSize: 11, fontWeight: 700, color: '#374151', margin: '0 0 10px' }}>Perspectiva del mercado</p>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {[
                { icon: '📈', text: `Demanda activa en el período analizado con ${nVacantesMuestra.toLocaleString('es-CO')} vacantes en la muestra de mercado.` },
                { icon: '🌐', text: 'Mayor crecimiento en sectores de tecnología, servicios profesionales y finanzas.' },
                { icon: '🤖', text: 'Aumento en la adopción de IA y analítica avanzada como competencia transversal.' },
                { icon: '🎯', text: `Oportunidad para perfiles con habilidades digitales y ${topMarket[0] ? displaySkill(topMarket[0].skill) : 'gestión de datos'}.` },
              ].map((item, i) => (
                <div key={i} style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                  <span style={{ fontSize: 16, flexShrink: 0 }}>{item.icon}</span>
                  <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.5 }}>{item.text}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Footer */}
      <div style={{ display: 'flex', gap: 24, borderTop: `1px solid ${C.border}`, paddingTop: 8 }}>
        <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0 }}><strong>Fuente laboral:</strong> portales de empleo scrapeados y normalizados.</p>
        <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0 }}><strong>Fuente académica:</strong> microcurrículos del programa.</p>
        <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0 }}><strong>SNIES:</strong> datos de matrícula y graduados 2025.</p>
      </div>

    </div>
  );
}

// ─── Helper: donut for sectors ─────────────────────────────────────────────────
function SectorDonut({ sectors }: { sectors: SectorItem[] }) {
  const total = sectors.reduce((a, s) => a + s.vacantes, 0) || 1;
  const COLORS = ['#1E3A5F', '#2563EB', '#059669', '#D97706', '#DC2626', '#7C3AED', '#9CA3AF'];
  let cumAngle = -Math.PI / 2;
  const R = 60, cx = 80, cy = 70;
  const slices = sectors.slice(0, 7).map((s, i) => {
    const angle = (s.vacantes / total) * 2 * Math.PI;
    const x1 = cx + R * Math.cos(cumAngle);
    const y1 = cy + R * Math.sin(cumAngle);
    cumAngle += angle;
    const x2 = cx + R * Math.cos(cumAngle);
    const y2 = cy + R * Math.sin(cumAngle);
    const large = angle > Math.PI ? 1 : 0;
    return { d: `M ${cx} ${cy} L ${x1.toFixed(1)} ${y1.toFixed(1)} A ${R} ${R} 0 ${large} 1 ${x2.toFixed(1)} ${y2.toFixed(1)} Z`, color: COLORS[i % COLORS.length], sector: s.sector, pct: Math.round((s.vacantes / total) * 100) };
  });
  return (
    <svg viewBox="0 0 200 140" style={{ width: '100%', height: '100%' }}>
      {slices.map((s, i) => <path key={i} d={s.d} fill={s.color} stroke="#fff" strokeWidth="2" />)}
      <text x={cx} y={cy - 8} textAnchor="middle" fontSize="14" fontWeight="800" fill={C.navy}>{total.toLocaleString('es-CO')}</text>
      <text x={cx} y={cy + 6} textAnchor="middle" fontSize="7" fill="#9CA3AF">vacantes</text>
      {slices.map((s, i) => (
        <g key={i}>
          <rect x={130} y={8 + i * 18} width={8} height={8} rx="2" fill={s.color} />
          <text x={142} y={17 + i * 18} fontSize="7" fill="#374151">{s.sector.slice(0, 22)} {s.pct}%</text>
        </g>
      ))}
    </svg>
  );
}

// ─── ViewPerfiles — occupational profiles + curricular alignment ─────────────

interface OccupationalProfile { perfil: string; vacantes: number }
interface ProfileSkill { nombre: string; tipo_skill: string; vacantes: number }
interface ProfileKpis { total_ofertas: number; total_perfiles: number; total_skills: number }

// Homologated profiles hierarchy (Fase C)
interface HomologadoPerfil {
  perfil_id: number | null;
  perfil: string;
  vacantes: number;
  titulos_distintos: number;
  titulos: string[];
  pct_total: number;
}
interface HomologadoFamilia {
  familia: string;
  vacantes: number;
  perfiles: HomologadoPerfil[];
}
interface HomologadoKpis {
  total_vacantes: number;
  familias_identificadas: number;
  perfiles_homologados: number;
  titulos_distintos: number;
  vacantes_homologadas: number;
  vacantes_sin_homologar: number;
  pct_homologadas: number;
  familia_top: string | null;
}
interface HomologadoData {
  kpis: HomologadoKpis;
  familias: HomologadoFamilia[];
}
interface SectorItem { sector: string; vacantes: number }
interface CiudadItem { ciudad: string; vacantes: number }
interface TendenciaItem { mes: string; vacantes: number }

const SKILL_COLS = [
  { key: 'herramientas', label: 'Herramientas', icon: '🔧', kw: ['herramient', 'tool', 'software', 'plataform', 'tecnolog'] },
  { key: 'conocimientos', label: 'Conocimientos', icon: '📚', kw: ['conocimient', 'saber', 'knowledge', 'marco', 'metodolog', 'estandar', 'estándar'] },
  { key: 'competencias', label: 'Competencias', icon: '📊', kw: ['competenci', 'gestion', 'gestión', 'analisis', 'análisis', 'proceso'] },
  { key: 'habilidades', label: 'Habilidades', icon: '👥', kw: ['habilidad', 'blanda', 'soft', 'transvers', 'interpersonal', 'comunic', 'liderazg'] },
];

function classifyTipoSkill(tipo: string): string {
  const t = (tipo ?? '').toLowerCase();
  // Fast-path: backend normalized values map directly to column keys
  if (t === 'herramienta') return 'herramientas';
  if (t === 'tecnica')     return 'conocimientos';
  if (t === 'habilidad')   return 'habilidades';
  if (t === 'competencia') return 'competencias';
  // Legacy keyword fallback for any raw DB values that weren't cleaned
  for (const col of SKILL_COLS) {
    if (col.kw.some(k => t.includes(k))) return col.key;
  }
  return 'competencias';
}

function MiniTrendChart({ data }: { data: TendenciaItem[] }) {
  if (data.length < 2) return <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic', margin: 0 }}>Sin datos de tendencia</p>;
  const W = 400, H = 90, PAD = { t: 8, r: 12, b: 28, l: 36 };
  const xs = data.map((_, i) => PAD.l + (i / (data.length - 1)) * (W - PAD.l - PAD.r));
  const vals = data.map(d => d.vacantes);
  const maxV = Math.max(...vals) || 1;
  const ys = vals.map(v => PAD.t + (1 - v / maxV) * (H - PAD.t - PAD.b));
  const line = xs.map((x, i) => `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${ys[i].toFixed(1)}`).join(' ');
  const fill = `${line} L ${xs[xs.length - 1].toFixed(1)} ${(H - PAD.b).toFixed(1)} L ${xs[0].toFixed(1)} ${(H - PAD.b).toFixed(1)} Z`;
  const labelStep = Math.ceil(data.length / 5);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 90 }}>
      <path d={fill} fill="#EEF2FB" opacity="0.7" />
      <path d={line} fill="none" stroke={C.navy} strokeWidth="2" strokeLinejoin="round" />
      {xs.map((x, i) => (
        <circle key={i} cx={x} cy={ys[i]} r="3" fill={C.navy} />
      ))}
      {data.map((d, i) => i % labelStep === 0 && (
        <text key={i} x={xs[i]} y={H - 6} textAnchor="middle" fontSize="8" fill="#9CA3AF">{d.mes.slice(5)}/{d.mes.slice(2, 4)}</text>
      ))}
      <text x={PAD.l - 4} y={PAD.t + 4} textAnchor="end" fontSize="8" fill="#9CA3AF">{maxV}</text>
      <text x={PAD.l - 4} y={H - PAD.b} textAnchor="end" fontSize="8" fill="#9CA3AF">0</text>
    </svg>
  );
}

function ViewPerfiles({ programaId, coberturaPct, bp }: ViewProps) {
  const [profiles, setProfiles]         = useState<OccupationalProfile[]>([]);
  const [profilesLoading, setProfilesLoading] = useState(true);
  const [selectedPerfil, setSelectedPerfil]   = useState<string | null>(null);
  const [profileSkills, setProfileSkills]     = useState<ProfileSkill[] | null>(null);
  const [kpis, setKpis]                 = useState<ProfileKpis | null>(null);
  const [sectores, setSectores]         = useState<SectorItem[]>([]);
  const [ciudades, setCiudades]         = useState<CiudadItem[]>([]);
  const [tendencia, setTendencia]       = useState<TendenciaItem[]>([]);
  const [deepAnalysis, setDeepAnalysis] = useState<DeepAnalysisData | null>(null);

  useEffect(() => {
    if (!programaId) return;
    const ctrl = new AbortController();
    fetch(`${API}/api/programs/${programaId}/deep-analysis`, { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: DeepAnalysisData) => setDeepAnalysis(d))
      .catch(err => { if (err.name === 'AbortError') return; setDeepAnalysis({}); });
    return () => ctrl.abort();
  }, [programaId]);

  useEffect(() => {
    if (!programaId) return;
    let cancelled = false;
    const ctrl = new AbortController();
    const sig = ctrl.signal;
    setProfilesLoading(true);
    const safeArray = (url: string) =>
      fetch(url, { signal: sig })
        .then(r => { if (!r.ok) return []; return r.json(); })
        .then(d => Array.isArray(d) ? d : [])
        .catch(err => { if (err.name === 'AbortError') throw err; return []; });
    const safeObj = (url: string, fallback: object) =>
      fetch(url, { signal: sig })
        .then(r => { if (!r.ok) return fallback; return r.json(); })
        .then(d => (d && typeof d === 'object' && !Array.isArray(d)) ? d : fallback)
        .catch(err => { if (err.name === 'AbortError') throw err; return fallback; });
    Promise.all([
      safeArray(`${API}/api/programas/${programaId}/perfiles-ocupacionales`),
      safeObj(`${API}/api/programas/${programaId}/perfiles-kpis`, { total_ofertas: 0, total_perfiles: 0, total_skills: 0 }),
      safeArray(`${API}/api/programas/${programaId}/sectores`),
      safeArray(`${API}/api/programas/${programaId}/ciudades`),
      safeArray(`${API}/api/programas/${programaId}/tendencia-mensual`),
    ]).then(([profs, kpiData, secs, cities, trend]) => {
      if (cancelled) return;
      setProfiles(profs as OccupationalProfile[]);
      setKpis(kpiData as ProfileKpis);
      setSectores(secs as SectorItem[]);
      setCiudades(cities as CiudadItem[]);
      setTendencia(trend as TendenciaItem[]);
      setProfilesLoading(false);
      setSelectedPerfil(prev => {
        if (prev && profs.some((p: OccupationalProfile) => p.perfil === prev)) return prev;
        return profs[0]?.perfil ?? null;
      });
    }).catch(err => { if (err.name === 'AbortError') return; setProfiles([]); setProfilesLoading(false); });
    return () => { cancelled = true; ctrl.abort(); };
  }, [programaId]);

  useEffect(() => {
    if (!programaId || !selectedPerfil) return;
    const ctrl = new AbortController();
    setProfileSkills(null);
    const p = new URLSearchParams({ perfil: selectedPerfil });
    fetch(`${API}/api/programas/${programaId}/perfil-skills?${p}`, { signal: ctrl.signal })
      .then(r => r.json())
      .then((d: ProfileSkill[]) => setProfileSkills(d))
      .catch(err => { if (err.name === 'AbortError') return; setProfileSkills([]); });
    return () => ctrl.abort();
  }, [programaId, selectedPerfil]);

  const groupedSkills = useMemo<Record<string, ProfileSkill[]> | null>(() => {
    if (!profileSkills) return null;
    const groups: Record<string, ProfileSkill[]> = { herramientas: [], conocimientos: [], competencias: [], habilidades: [] };
    for (const sk of profileSkills) {
      groups[classifyTipoSkill(sk.tipo_skill)].push(sk);
    }
    return groups;
  }, [profileSkills]);

  const daItems = useMemo<DeepAnalysisItem[]>(() => {
    if (!deepAnalysis) return [];
    return DA_CATS.flatMap(cat => deepAnalysis[cat] ?? []);
  }, [deepAnalysis]);

  const topSkillsForTable = profileSkills?.slice(0, 8) ?? [];
  const alignmentRows = useMemo(() =>
    topSkillsForTable.map(s => ({ skill: s.nombre, vacantes: s.vacantes, ...alignSkill(s.nombre, daItems) })),
  [topSkillsForTable, daItems]);

  const alinCount  = deepAnalysis === null ? null : alignmentRows.filter(r => r.estado === 'alineada').length;
  const brechasCount = deepAnalysis === null ? null : alignmentRows.filter(r => r.estado !== 'alineada').length;
  const maxVac = profiles[0]?.vacantes ?? 1;
  const maxSec = sectores[0]?.vacantes ?? 1;
  const maxCiu = ciudades[0]?.vacantes ?? 1;

  const ESTADO_STYLE: Record<string, { bg: string; color: string; label: string; action: string; actionColor: string }> = {
    alineada: { bg: '#D1FAE5', color: '#065F46', label: 'Alineada',     action: 'Mantener',    actionColor: '#065F46' },
    parcial:  { bg: '#FEF3C7', color: '#92400E', label: 'Cobertura parcial', action: 'Fortalecer', actionColor: '#92400E' },
    brecha:   { bg: '#FEE2E2', color: '#991B1B', label: 'Brecha',       action: 'Incorporar',  actionColor: '#991B1B' },
  };

  return (
    <div style={{ padding: '20px 24px', display: 'flex', flexDirection: 'column', gap: 14, height: '100%', overflowY: 'auto', background: C.bg }}>

      {/* 1 — Header */}
      <div>
        <h1 style={{ fontSize: 22, fontWeight: 800, color: C.navy, margin: '0 0 3px' }}>Mercado laboral pertinente</h1>
        <p style={{ fontSize: 12, color: '#6B7280', margin: 0 }}>Qué empleos demanda el mercado, qué requieren y cómo responde el programa</p>
      </div>

      {/* 2 — KPIs */}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        {([
          { icon: '💼', value: kpis?.total_ofertas ?? '…',   label: 'Ofertas\npertinentes' },
          { icon: '👤', value: kpis?.total_perfiles ?? '…',  label: 'Perfiles\nocupacionales' },
          { icon: '📋', value: kpis?.total_skills ?? '…',    label: 'Requisitos\nnormalizados' },
          { icon: null, value: `${coberturaPct}%`,            label: 'Alineación\ncurricular', isCircle: true },
          { icon: '⚠️', value: brechasCount ?? '…',           label: 'Brechas\nprioritarias' },
        ] as { icon: string | null; value: number | string; label: string; isCircle?: boolean }[]).map((kpi, i) => (
          <div key={i} style={{ flex: 1, minWidth: 130, background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 10 }}>
            {kpi.isCircle
              ? <div style={{ width: 38, height: 38, borderRadius: '50%', border: `3px solid ${C.navy}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, fontWeight: 800, color: C.navy, flexShrink: 0 }}>{kpi.value}</div>
              : <div style={{ width: 38, height: 38, borderRadius: '50%', background: C.navy, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 17, flexShrink: 0 }}>{kpi.icon}</div>
            }
            <div>
              <div style={{ fontSize: 20, fontWeight: 800, color: C.navy, lineHeight: 1 }}>{kpi.value}</div>
              <div style={{ fontSize: 9, color: '#6B7280', lineHeight: 1.4, marginTop: 2, whiteSpace: 'pre-line' }}>{kpi.label}</div>
            </div>
          </div>
        ))}
      </div>

      {/* 3 — Perfiles + Requisitos */}
      <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '220px 1fr', '1fr', '1fr'), gap: 12 }}>
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>3 · Perfiles demandados</h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {profilesLoading
            ? <Spinner />
            : profiles.length === 0
              ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Sin datos</p>
              : profiles.map((p, i) => {
                  const isSelected = selectedPerfil === p.perfil;
                  return (
                    <button key={p.perfil} onClick={() => setSelectedPerfil(p.perfil)}
                      style={{ width: '100%', textAlign: 'left', background: isSelected ? '#EEF2FB' : 'transparent',
                        border: `1px solid ${isSelected ? C.navy : 'transparent'}`, borderRadius: 7,
                        padding: '8px 10px', marginBottom: 4, cursor: 'pointer' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 3 }}>
                        <span style={{ fontSize: 11, fontWeight: isSelected ? 700 : 500, color: C.navy, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 140 }}>
                          <span style={{ color: '#9CA3AF', marginRight: 6, fontSize: 10 }}>{i + 1}</span>
                          {p.perfil}
                        </span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: C.navy, flexShrink: 0, marginLeft: 4 }}>{p.vacantes}</span>
                      </div>
                      <div style={{ width: '100%', height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                        <div style={{ width: `${(p.vacantes / maxVac) * 100}%`, height: '100%', background: isSelected ? C.navy : C.mid, borderRadius: 2 }} />
                      </div>
                    </button>
                  );
                })
          }
        </div>

        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 2px' }}>
            4 · Requisitos —{' '}
            <span style={{ color: '#F0A500' }}>{selectedPerfil ?? 'selecciona un perfil'}</span>
          </h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {!selectedPerfil
            ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Selecciona un perfil para ver sus requisitos</p>
            : groupedSkills === null
              ? <Spinner />
              : (
                <div style={{ display: 'grid', gridTemplateColumns: gc(bp, 'repeat(4, 1fr)', 'repeat(2,1fr)', '1fr'), gap: 12 }}>
                  {SKILL_COLS.map(col => {
                    const items = (groupedSkills[col.key] ?? []).slice(0, 5);
                    const colMax = items[0]?.vacantes ?? 1;
                    return (
                      <div key={col.key}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
                          <span style={{ fontSize: 16 }}>{col.icon}</span>
                          <span style={{ fontSize: 12, fontWeight: 700, color: C.navy }}>{col.label}</span>
                        </div>
                        <div style={{ fontSize: 9, color: '#9CA3AF', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 6, textAlign: 'right' }}>vacantes</div>
                        {items.length === 0
                          ? <p style={{ fontSize: 10, color: '#D1D5DB', fontStyle: 'italic' }}>Sin datos</p>
                          : items.map((sk, si) => (
                            <div key={sk.nombre} style={{ marginBottom: 8 }}>
                              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                                <span style={{ fontSize: 10, color: C.navy, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 90 }}>{si + 1} {sk.nombre}</span>
                                <span style={{ fontSize: 10, fontWeight: 700, color: C.navy, flexShrink: 0, marginLeft: 4 }}>{sk.vacantes}</span>
                              </div>
                              <div style={{ width: '100%', height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                                <div style={{ width: `${(sk.vacantes / colMax) * 100}%`, height: '100%', background: C.navy, borderRadius: 2 }} />
                              </div>
                            </div>
                          ))
                        }
                      </div>
                    );
                  })}
                </div>
              )
          }
        </div>
      </div>

      {/* 5 — Alineación curricular */}
      <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 280px', '1fr', '1fr'), gap: 12 }}>
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16, overflowX: 'auto' }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>
            5 · Respuesta curricular —{' '}
            <span style={{ color: '#F0A500' }}>{selectedPerfil ?? '—'}</span>
          </h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {!selectedPerfil || topSkillsForTable.length === 0
            ? <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic' }}>Selecciona un perfil para ver la alineación</p>
            : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 11 }}>
                <thead>
                  <tr style={{ borderBottom: `1px solid ${C.border}` }}>
                    {(['Requisito', 'Vacantes', 'Cobertura curricular', 'Estado', 'Acción'] as const).map(h => (
                      <th key={h} style={{ textAlign: h === 'Vacantes' ? 'right' : h === 'Estado' || h === 'Acción' ? 'center' : 'left', padding: '4px 8px', color: '#9CA3AF', fontWeight: 600, fontSize: 9, textTransform: 'uppercase', whiteSpace: 'nowrap' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {alignmentRows.map((row, i) => {
                    const st = ESTADO_STYLE[row.estado];
                    const coverBar = row.estado === 'alineada' ? 100 : row.estado === 'parcial' ? 50 : 0;
                    const coverColor = row.estado === 'alineada' ? '#10B981' : row.estado === 'parcial' ? '#F59E0B' : '#D1D5DB';
                    return (
                      <tr key={i} style={{ borderBottom: `1px solid #F9FAFB` }}>
                        <td style={{ padding: '8px 8px', color: C.navy, fontWeight: 500 }}>
                          <span style={{ marginRight: 6 }}>{row.estado === 'alineada' ? '📗' : row.estado === 'parcial' ? '📒' : '🔧'}</span>
                          {row.skill}
                        </td>
                        <td style={{ padding: '8px 8px', textAlign: 'right', fontWeight: 700, color: C.navy }}>{row.vacantes}</td>
                        <td style={{ padding: '8px 8px' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <span style={{ fontSize: 10, color: '#374151', whiteSpace: 'nowrap', minWidth: 30 }}>
                              {row.estado === 'alineada' ? 'Alta' : row.estado === 'parcial' ? 'Parcial' : 'Nula'}
                            </span>
                            <div style={{ flex: 1, height: 5, background: '#E5E7EB', borderRadius: 3 }}>
                              <div style={{ width: `${coverBar}%`, height: '100%', background: coverColor, borderRadius: 3 }} />
                            </div>
                          </div>
                        </td>
                        <td style={{ padding: '8px 8px', textAlign: 'center' }}>
                          <span style={{ fontSize: 9, fontWeight: 700, padding: '2px 8px', borderRadius: 20, background: st?.bg, color: st?.color, whiteSpace: 'nowrap' }}>
                            {deepAnalysis === null ? '…' : st?.label}
                          </span>
                        </td>
                        <td style={{ padding: '8px 8px', textAlign: 'center' }}>
                          <span style={{ fontSize: 9, fontWeight: 600, color: st?.actionColor, border: `1px solid ${st?.actionColor}`, borderRadius: 5, padding: '2px 8px', whiteSpace: 'nowrap', cursor: 'default' }}>
                            {deepAnalysis === null ? '…' : st?.action} ›
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )
          }
        </div>

        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 20, display: 'flex', flexDirection: 'column', gap: 10 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: 0 }}>Lectura ejecutiva</h3>
          <div style={{ width: 28, height: 2, background: '#F0A500' }} />
          <blockquote style={{ margin: 0, borderLeft: '3px solid #F0A500', paddingLeft: 12, fontSize: 12, color: '#374151', lineHeight: 1.6 }}>
            {selectedPerfil
              ? `El mercado demanda el perfil "${selectedPerfil}" con ${profiles.find(p => p.perfil === selectedPerfil)?.vacantes ?? 0} vacantes. El programa presenta ${alinCount ?? '…'} competencias alineadas y ${brechasCount ?? '…'} brechas a fortalecer.`
              : 'Selecciona un perfil ocupacional para ver la lectura ejecutiva del programa frente al mercado.'
            }
          </blockquote>
          {brechasCount !== null && brechasCount > 0 && (
            <div style={{ background: '#FEF3C7', borderRadius: 8, padding: '10px 12px', marginTop: 4 }}>
              <p style={{ fontSize: 11, color: '#92400E', margin: 0, fontWeight: 600 }}>⚠ {brechasCount} requerimiento{brechasCount !== 1 ? 's' : ''} sin cobertura curricular</p>
              <p style={{ fontSize: 10, color: '#78350F', margin: '4px 0 0', lineHeight: 1.5 }}>
                {alignmentRows.filter(r => r.estado === 'brecha').slice(0, 2).map(r => r.skill).join(', ')}
                {alignmentRows.filter(r => r.estado === 'brecha').length > 2 ? ' y otros' : ''}
              </p>
            </div>
          )}
        </div>
      </div>

      {/* 6 — Contexto de mercado: sector, ciudad, tendencia */}
      <div style={{ display: 'grid', gridTemplateColumns: gc(bp, '1fr 1fr 1fr', 'repeat(2,1fr)', '1fr'), gap: 12 }}>

        {/* Sectores */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>6a · Sectores que demandan</h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {profilesLoading
            ? <Spinner />
            : sectores.reduce((acc, s) => acc + s.vacantes, 0) < 5
              ? (
                <div style={{ padding: '12px 0' }}>
                  <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic', margin: '0 0 6px' }}>Sin datos suficientes de sector para este programa</p>
                  <p style={{ fontSize: 10, color: '#D1D5DB', margin: 0, lineHeight: 1.5 }}>Los portales de empleo no clasifican por sector la mayoría de las vacantes en esta cohorte.</p>
                </div>
              )
              : sectores.slice(0, 7).map((s, i) => (
                  <div key={s.sector} style={{ marginBottom: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                      <span style={{ fontSize: 10, color: C.navy, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 150 }}>
                        <span style={{ color: '#9CA3AF', marginRight: 4, fontSize: 9 }}>{i + 1}</span>{s.sector}
                      </span>
                      <span style={{ fontSize: 10, fontWeight: 700, color: C.navy, flexShrink: 0, marginLeft: 4 }}>{s.vacantes}</span>
                    </div>
                    <div style={{ width: '100%', height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                      <div style={{ width: `${(s.vacantes / maxSec) * 100}%`, height: '100%', background: '#6B7FD4', borderRadius: 2 }} />
                    </div>
                  </div>
                ))
          }
        </div>

        {/* Ciudades */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>6b · Ciudades con mayor demanda</h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {profilesLoading
            ? <Spinner />
            : ciudades.reduce((acc, c) => acc + c.vacantes, 0) < 5
              ? (
                <div style={{ padding: '12px 0' }}>
                  <p style={{ fontSize: 11, color: '#9CA3AF', fontStyle: 'italic', margin: '0 0 6px' }}>Sin datos suficientes de ciudad para este programa</p>
                  <p style={{ fontSize: 10, color: '#D1D5DB', margin: 0, lineHeight: 1.5 }}>Los portales de empleo no clasifican por ciudad la mayoría de las vacantes en esta cohorte.</p>
                </div>
              )
              : ciudades.slice(0, 7).map((c, i) => (
                  <div key={c.ciudad} style={{ marginBottom: 8 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                      <span style={{ fontSize: 10, color: C.navy, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 150 }}>
                        <span style={{ color: '#9CA3AF', marginRight: 4, fontSize: 9 }}>{i + 1}</span>{c.ciudad}
                      </span>
                      <span style={{ fontSize: 10, fontWeight: 700, color: C.navy, flexShrink: 0, marginLeft: 4 }}>{c.vacantes}</span>
                    </div>
                    <div style={{ width: '100%', height: 4, background: '#E5E7EB', borderRadius: 2, overflow: 'hidden' }}>
                      <div style={{ width: `${(c.vacantes / maxCiu) * 100}%`, height: '100%', background: '#F0A500', borderRadius: 2 }} />
                    </div>
                  </div>
                ))
          }
        </div>

        {/* Tendencia mensual */}
        <div style={{ background: '#fff', border: `1px solid ${C.border}`, borderRadius: 10, padding: 16 }}>
          <h3 style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: '0 0 8px' }}>6c · Tendencia de vacantes</h3>
          <div style={{ width: 28, height: 2, background: '#F0A500', marginBottom: 12 }} />
          {profilesLoading ? <Spinner /> : <MiniTrendChart data={tendencia} />}
        </div>
      </div>

      {/* Footer */}
      <div style={{ display: 'flex', gap: 24, borderTop: `1px solid ${C.border}`, paddingTop: 8, flexShrink: 0 }}>
        <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0 }}><strong>Fuente laboral:</strong> ofertas scrapeadas y normalizadas.</p>
        <p style={{ fontSize: 9, color: '#9CA3AF', margin: 0 }}><strong>Fuente académica:</strong> microcurrículos del programa.</p>
      </div>

    </div>
  );
}

// ─── ViewPrograma — deep analysis API consumer (infografía) ──────────────────

type DeepItem = { nombre: string; evidencia: number; asignaturas: string[] };

interface DeepDebilidad {
  hallazgo: string;
  impacto: 'alto' | 'medio' | 'bajo';
  recomendacion: string;
  // Added in v2: enrichment fields (absent in rows persisted before this change)
  origen?: 'mercado' | 'criterio_experto';
  terminos_clave?: string[];
  evidencia_mercado?: {
    frecuencia: number;
    pct_vacantes: number;
    n_matches: number;
  } | null;
}

interface DeepRecomendacion {
  prioridad: 'alta' | 'media' | 'complementaria';
  accion: string;
  razon: string;
}

interface DeepAnalysis {
  programa: string;
  orientacion_predominante: string;
  competencia_global: string;
  herramientas_tecnicas: DeepItem[];
  competencias_metodologicas: DeepItem[];
  habilidades_transversales: DeepItem[];
  gestion_y_negocio: DeepItem[];
  marcos_estandares_referentes: DeepItem[];
  debilidades: DeepDebilidad[];
  recomendaciones_priorizadas: DeepRecomendacion[];
  sintesis_ejecutiva: string;
}

type Prog5Cat =
  | 'herramientas_tecnicas'
  | 'competencias_metodologicas'
  | 'habilidades_transversales'
  | 'gestion_y_negocio'
  | 'marcos_estandares_referentes';

const CATS_ORDER: Prog5Cat[] = [
  'herramientas_tecnicas',
  'competencias_metodologicas',
  'habilidades_transversales',
  'gestion_y_negocio',
  'marcos_estandares_referentes',
];

const CAT_LABEL: Record<Prog5Cat, string> = {
  herramientas_tecnicas:        'Herramientas técnicas',
  competencias_metodologicas:   'Competencias metodológicas',
  habilidades_transversales:    'Habilidades transversales',
  gestion_y_negocio:            'Gestión y negocio',
  marcos_estandares_referentes: 'Marcos y estándares',
};

// Promedio de evidencia de los items de una categoría; devuelve null si vacía
function avgEvidencia(items: DeepItem[]): number | null {
  if (!items || items.length === 0) return null;
  return items.reduce((s, i) => s + i.evidencia, 0) / items.length;
}

// (promedio / 3) × 100 → 0 si categoría vacía
function fortalezaPct(items: DeepItem[]): number {
  const avg = avgEvidencia(items);
  return avg === null ? 0 : Math.round((avg / 3) * 100);
}

// Etiqueta cualitativa de coherencia curricular derivada del promedio global
function coherenciaLabel(allItems: DeepItem[]): string {
  const avg = avgEvidencia(allItems);
  if (avg === null) return '—';
  if (avg >= 2.5) return 'Alta';
  if (avg >= 2.0) return 'Media-alta';
  if (avg >= 1.5) return 'Media';
  return 'En desarrollo';
}

// Icono semánticamente cercano al nombre de la competencia
function iconoCompetencia(nombre: string): React.ReactNode {
  const n = nombre.toLowerCase();
  if (n.includes('planif') || n.includes('cronograma') || n.includes('tiempo'))
    return <IconCalendar size={20} />;
  if (n.includes('costo') || n.includes('presupuesto') || n.includes('financ') || n.includes('valor ganado') || n.includes('evm'))
    return <IconCoin size={20} />;
  if (n.includes('riesgo'))
    return <IconShield size={20} />;
  if (n.includes('calidad'))
    return <IconAward size={20} />;
  if (n.includes('negoci') || n.includes('contrato') || n.includes('adquisic'))
    return <IconBriefcase size={20} />;
  if (n.includes('liderazgo') || n.includes('lider') || n.includes('innovac'))
    return <IconBulb size={20} />;
  if (n.includes('comunicac') || n.includes('stakeholder') || n.includes('interesado'))
    return <IconMessage size={20} />;
  if (n.includes('equipo') || n.includes('team') || n.includes('recurso'))
    return <IconUsers size={20} />;
  if (n.includes('alcance') || n.includes('scope') || n.includes('edt') || n.includes('wbs'))
    return <IconTarget size={20} />;
  if (n.includes('monitoreo') || n.includes('control') || n.includes('seguimiento'))
    return <IconChartBar size={20} />;
  if (n.includes('integrac') || n.includes('coordinac'))
    return <IconListCheck size={20} />;
  if (n.includes('estrateg') || n.includes('direcc'))
    return <IconGauge size={20} />;
  return <IconCircleCheck size={20} />;
}

const IMPACTO_ORDER: Record<string, number> = { alto: 0, medio: 1, bajo: 2 };
const PRIORIDAD_ORDER: Record<string, number> = { alta: 0, media: 1, complementaria: 2 };

// Paleta infografía
const INF = {
  navy:   '#0B1730',
  navy2:  '#112040',
  orange: '#E87722',
  gold:   '#F0A500',
  green:  '#16A34A',
  greenL: '#DCFCE7',
  white:  '#FFFFFF',
  gray50: '#F9FAFB',
  gray100:'#F3F4F6',
  gray400:'#9CA3AF',
  gray600:'#4B5563',
  gray700:'#374151',
  border: '#E5E7EB',
} as const;

function ViewPrograma({ programaId, skills, coberturaPct, bp }: ViewProps) {
  const [data, setData]       = useState<DeepAnalysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError]     = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(false);
    setData(null);
    fetch(`${API}/api/programs/${programaId}/deep-analysis`, { signal: ctrl.signal })
      .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((json) => {
        setData(json.analysis_json ?? json.analysis ?? json);
        setLoading(false);
      })
      .catch(err => { if (err.name === 'AbortError') return; setError(true); setLoading(false); });
    return () => ctrl.abort();
  }, [programaId]);

  if (loading) return <div style={{ padding: 24 }}><Spinner /></div>;
  if (error || !data) return (
    <div style={{ padding: 24, color: INF.gray400, fontSize: 13 }}>
      No hay análisis curricular disponible para este programa.
    </div>
  );

  // ── Derivaciones ────────────────────────────────────────────────────────────

  // KPI 1: asignaturas únicas en las 5 categorías combinadas
  const uniqueAsignaturas = new Set(
    CATS_ORDER.flatMap(k => (data[k] ?? []).flatMap(i => i.asignaturas ?? []))
  ).size;

  // KPI 3: marcos + herramientas (count)
  const metodologiasCount =
    (data.marcos_estandares_referentes?.length ?? 0) +
    (data.herramientas_tecnicas?.length ?? 0);

  // KPI 4: coherencia curricular — promedio evidencia de todos los items
  const allItems = CATS_ORDER.flatMap(k => data[k] ?? []);
  const coherencia = coherenciaLabel(allItems);

  // "Competencias principales" — top 10 de competencias_metodologicas + gestion_y_negocio
  const competenciasPrincipales = [
    ...(data.competencias_metodologicas ?? []),
    ...(data.gestion_y_negocio ?? []),
  ]
    .slice()
    .sort((a, b) => b.evidencia - a.evidencia)
    .slice(0, 10);

  // Oportunidades — debilidades ordenadas por impacto, máx 6
  const oportunidades = [...(data.debilidades ?? [])]
    .sort((a, b) => (IMPACTO_ORDER[a.impacto] ?? 3) - (IMPACTO_ORDER[b.impacto] ?? 3))
    .slice(0, 6);

  // Herramientas pills — marcos + herramientas nombres
  const herramientasPills = [
    ...(data.marcos_estandares_referentes ?? []).map(i => i.nombre),
    ...(data.herramientas_tecnicas ?? []).map(i => i.nombre),
  ];

  // Prioridades — alta primero, máx 4
  const prioridades = [...(data.recomendaciones_priorizadas ?? [])]
    .sort((a, b) => (PRIORIDAD_ORDER[a.prioridad] ?? 3) - (PRIORIDAD_ORDER[b.prioridad] ?? 3))
    .slice(0, 4);

  // ── Render ─────────────────────────────────────────────────────────────────
  const D = {
    bg:      '#0B1730',   // header oscuro
    card:    '#FFFFFF',   // tarjetas blancas
    cardAlt: '#F8FAFC',   // fondo alternativo muy claro
    border:  '#E5E7EB',   // bordes claros
    white:   '#FFFFFF',
    ink:     '#0D2158',   // texto oscuro principal
    text:    '#374151',   // texto cuerpo
    gold:    '#F0A500',
    orange:  '#E87722',
    green:   '#22C55E',   // Aplicado dot
    blue:    '#3B82F6',   // Desarrollado dot
    yellow:  '#F59E0B',   // Mencionado dot
    muted:   '#6B7280',   // muted claro
    mutedD:  '#9CA3AF',   // extra muted
  } as const;

  // KPI total elementos curriculares
  const totalElementos = allItems.length;

  // Icono por prioridad (mapeo semántico para flujo de prioridades)
  const iconosPrioridad = [
    <IconChartBar size={22} color={D.orange} />,
    <IconBrain size={22} color={D.orange} />,
    <IconShield size={22} color={D.orange} />,
    <IconWorld size={22} color={D.orange} />,
  ];

  // Color dot por nivel de evidencia
  const dotColor = (ev: number) =>
    ev === 3 ? D.green : ev === 2 ? D.blue : D.yellow;

  // Label row izquierda
  const SectionLabel = ({ n, q1, q2 }: { n: string; q1: string; q2: string }) => (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
      gap: 6, padding: '10px 8px', minWidth: 82, width: 82, flexShrink: 0,
    }}>
      <span style={{
        width: 30, height: 30, borderRadius: '50%', background: D.gold,
        color: D.bg, fontSize: 15, fontWeight: 900,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}>{n}</span>
      <span style={{ fontSize: 10, color: D.muted, textAlign: 'center', lineHeight: 1.4 }}>{q1}</span>
      <span style={{ fontSize: 10, fontWeight: 700, color: D.ink, textAlign: 'center', lineHeight: 1.3 }}>{q2}</span>
    </div>
  );

  return (
    <div style={{ background: D.cardAlt, minHeight: '100%', fontFamily: 'inherit' }}>

      {/* ══ HEADER ══ */}
      <div style={{ padding: '18px 20px 14px', background: D.bg, borderBottom: `1px solid #1E3560`, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <h1 style={{ fontSize: 20, fontWeight: 900, color: D.white, margin: '0 0 3px', lineHeight: 1.15 }}>
            Análisis de competencias del programa
          </h1>
          <p style={{ fontSize: 12, fontWeight: 600, color: D.orange, margin: '0 0 5px' }}>{data.programa}</p>
          <p style={{ fontSize: 10, color: 'rgba(255,255,255,0.45)', margin: 0 }}>
            Ruta de lectura: alcance → fortalezas → mapa curricular → oportunidades → prioridades
          </p>
        </div>
        <div style={{ width: 40, height: 40, borderRadius: 8, background: D.gold, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <IconChartBar size={22} color={D.bg} />
        </div>
      </div>

      {/* ══ FILA ①: ¿Qué se analizó? — KPIs ══ */}
      <div style={{ display: 'flex', borderBottom: `1px solid ${D.border}` }}>
        <SectionLabel n="1" q1="¿Qué se" q2="analizó?" />
        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: gc(bp, 'repeat(4, 1fr)', 'repeat(2,1fr)', '1fr'), gap: 1, background: D.border }}>
          {([
            { icon: <IconClipboardList size={20} color={D.white} />, value: uniqueAsignaturas, label: 'Asignaturas\ncitadas en el análisis' },
            { icon: <IconSchool        size={20} color={D.white} />, value: totalElementos,    label: 'Elementos\ncurriculares' },
            { icon: <IconListCheck     size={20} color={D.white} />, value: 5,                  label: 'Categorías' },
            { icon: <IconAward         size={20} color={D.white} />, value: coherencia,         label: 'Coherencia\ncurricular', hi: true },
          ] as { icon: React.ReactNode; value: string|number; label: string; hi?: boolean }[]).map((k, i) => (
            <div key={i} style={{ background: D.card, padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 10 }}>
              <div style={{ width: 36, height: 36, borderRadius: 7, background: D.bg, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                {k.icon}
              </div>
              <div>
                <div style={{ fontSize: 24, fontWeight: 900, color: k.hi ? D.orange : D.ink, lineHeight: 1 }}>{k.value}</div>
                <div style={{ fontSize: 10, color: D.muted, marginTop: 2, whiteSpace: 'pre-line' }}>{k.label}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ══ FILA ②: ¿Dónde es fuerte? — Fortaleza + Mapa de capacidades ══ */}
      <div style={{ display: 'flex', borderBottom: `1px solid ${D.border}` }}>
        <SectionLabel n="2" q1="¿Dónde es" q2="fuerte?" />
        <div style={{ flex: 1, display: 'grid', gridTemplateColumns: gc(bp, '220px 1fr', '1fr', '1fr'), gap: 1, background: D.border, minHeight: 0 }}>

          {/* Fortaleza formativa */}
          <div style={{ background: D.card, padding: '14px 14px', borderRight: `1px solid ${D.border}` }}>
            <div style={{ fontSize: 10, fontWeight: 800, color: D.ink, letterSpacing: '0.06em', textTransform: 'uppercase', marginBottom: 4 }}>
              Fortaleza formativa
            </div>
            <div style={{ fontSize: 9, color: D.muted, marginBottom: 12, lineHeight: 1.3 }}>
              Índice estimado por presencia y profundidad curricular
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
              {CATS_ORDER.map(cat => {
                const pct = fortalezaPct(data[cat] ?? []);
                const label = CAT_LABEL[cat];
                return (
                  <div key={cat}>
                    <div style={{ fontSize: 10, color: D.text, marginBottom: 3 }}>{label}</div>
                    <div style={{ position: 'relative', height: 18, borderRadius: 3, background: '#E5E7EB', overflow: 'hidden' }}>
                      <div style={{
                        width: `${pct}%`, height: '100%',
                        background: `linear-gradient(90deg, #16A34A 0%, #22C55E 100%)`,
                        borderRadius: 3, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', paddingRight: 5,
                      }}>
                        {pct >= 20 && <span style={{ fontSize: 10, fontWeight: 700, color: D.white }}>{pct}%</span>}
                      </div>
                      {pct < 20 && (
                        <span style={{ position: 'absolute', right: 4, top: 0, height: '100%', display: 'flex', alignItems: 'center', fontSize: 10, fontWeight: 700, color: D.muted }}>{pct}%</span>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
            {/* Eje x */}
            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6 }}>
              {['0%','20%','40%','60%','80%','100%'].map(t => (
                <span key={t} style={{ fontSize: 8, color: D.mutedD }}>{t}</span>
              ))}
            </div>
          </div>

          {/* Mapa de capacidades */}
          <div style={{ background: D.card, padding: '14px 12px', overflow: 'hidden' }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: D.ink, marginBottom: 12, textAlign: 'center' }}>
              Mapa de capacidades: ¿qué enseña el programa?
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: gc(bp, 'repeat(5, 1fr)', 'repeat(2,1fr)', '1fr'), gap: 8 }}>
              {CATS_ORDER.map((cat, ci) => {
                const items = [...(data[cat] ?? [])].sort((a, b) => b.evidencia - a.evidencia);
                const headerColors = ['#2563EB','#7C3AED','#059669','#D97706','#DC2626'];
                return (
                  <div key={cat} style={{ display: 'flex', flexDirection: 'column' }}>
                    <div style={{
                      fontSize: 10, fontWeight: 700, color: headerColors[ci],
                      marginBottom: 8, lineHeight: 1.3, borderBottom: `1px solid ${D.border}`, paddingBottom: 6,
                    }}>
                      {ci + 1}. {CAT_LABEL[cat]} · {items.length}
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                      {items.map(item => (
                        <div key={item.nombre} style={{ display: 'flex', alignItems: 'flex-start', gap: 5 }}>
                          <span style={{
                            width: 8, height: 8, borderRadius: '50%', flexShrink: 0,
                            background: dotColor(item.evidencia), marginTop: 2,
                          }} />
                          <span style={{ fontSize: 9.5, color: D.text, lineHeight: 1.35 }}>{item.nombre}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
            {/* Leyenda */}
            <div style={{ display: 'flex', justifyContent: 'center', gap: 20, marginTop: 12, paddingTop: 8, borderTop: `1px solid ${D.border}` }}>
              {([
                { color: D.green,  label: 'Aplicado' },
                { color: D.blue,   label: 'Desarrollado' },
                { color: D.yellow, label: 'Mencionado' },
              ]).map(l => (
                <div key={l.label} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                  <span style={{ width: 9, height: 9, borderRadius: '50%', background: l.color, flexShrink: 0 }} />
                  <span style={{ fontSize: 9, color: D.muted }}>{l.label}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* ══ FILA ③: ¿Qué debe fortalecerse? — Oportunidades (tarjetas horizontales) ══ */}
      <div style={{ display: 'flex', borderBottom: `1px solid ${D.border}` }}>
        <SectionLabel n="3" q1="¿Qué debe" q2="fortalecerse?" />
        <div style={{ flex: 1, padding: '14px 12px', background: D.card }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: D.ink, marginBottom: 10 }}>
            Oportunidades de fortalecimiento y evidencia
          </div>
          {oportunidades.length === 0 ? (
            <p style={{ fontSize: 11, color: D.muted, fontStyle: 'italic', margin: 0 }}>Sin oportunidades identificadas.</p>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: gc(bp, `repeat(${oportunidades.length}, 1fr)`, 'repeat(2,1fr)', '1fr'), gap: 8 }}>
              {oportunidades.map((d, i) => (
                <div key={i} style={{ background: D.cardAlt, borderRadius: 8, padding: '10px 10px', border: `1px solid ${D.border}` }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7, marginBottom: 6 }}>
                    <span style={{
                      width: 22, height: 22, borderRadius: '50%', flexShrink: 0,
                      background: D.gold, color: D.white, fontSize: 11, fontWeight: 800,
                      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                    }}>{i + 1}</span>
                    <span style={{ fontSize: 11, fontWeight: 700, color: D.ink, lineHeight: 1.3 }}>
                      {d.hallazgo}
                    </span>
                  </div>
                  {/* Origin badge — only rendered when enrichment fields are present */}
                  {(d.evidencia_mercado != null || d.origen != null) && (
                    <div style={{ marginBottom: 5 }}>
                      {d.evidencia_mercado
                        ? (
                          <span style={{
                            display: 'inline-block', fontSize: 8.5, fontWeight: 700, letterSpacing: 0.2,
                            padding: '2px 6px', borderRadius: 4,
                            background: '#D1FAE5', color: '#065F46',
                          }}>
                            Respaldado por mercado · {d.evidencia_mercado.pct_vacantes}% de vacantes
                          </span>
                        )
                        : (
                          <span style={{
                            display: 'inline-block', fontSize: 8.5, fontWeight: 600, letterSpacing: 0.2,
                            padding: '2px 6px', borderRadius: 4,
                            background: '#F3F4F6', color: '#6B7280',
                          }}>
                            Criterio experto (IA)
                          </span>
                        )
                      }
                    </div>
                  )}
                  <p style={{ fontSize: 9.5, color: D.muted, margin: 0, lineHeight: 1.45 }}>
                    {d.recomendacion}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* ══ FILA ④: ¿Qué se recomienda? — Prioridades flujo horizontal ══ */}
      <div style={{ display: 'flex' }}>
        <SectionLabel n="4" q1="¿Qué se" q2="recomienda?" />
        <div style={{ flex: 1, padding: '14px 12px', background: D.cardAlt, display: 'flex', alignItems: 'center', gap: 0 }}>
          {prioridades.length === 0 ? (
            <p style={{ fontSize: 11, color: D.muted, fontStyle: 'italic', margin: 0 }}>Sin datos.</p>
          ) : (
            <div style={{ display: 'flex', alignItems: 'center', width: '100%', gap: 0 }}>
              {prioridades.map((r, i) => (
                <>
                  <div key={r.accion} style={{
                    flex: 1, background: D.card, borderRadius: 8, padding: '12px 10px',
                    border: `1px solid ${D.border}`, display: 'flex', alignItems: 'center', gap: 10,
                  }}>
                    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                      <span style={{
                        width: 24, height: 24, borderRadius: '50%', background: D.gold,
                        color: D.white, fontSize: 12, fontWeight: 900,
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                      }}>{i + 1}</span>
                      {iconosPrioridad[i] ?? <IconCircleCheck size={22} color={D.orange} />}
                    </div>
                    <span style={{ fontSize: 11, fontWeight: 600, color: D.text, lineHeight: 1.4 }}>{r.accion}</span>
                  </div>
                  {i < prioridades.length - 1 && (
                    <span key={`arr-${i}`} style={{ fontSize: 18, color: D.orange, padding: '0 6px', flexShrink: 0 }}>→</span>
                  )}
                </>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* ── Mapa de pertinencia curricular ── */}
      {(skills?.matriz_completa ?? []).length > 0 && (
        <div style={{ padding: '14px 16px', borderTop: `1px solid ${D.border}` }}>
          <p style={{ fontSize: 13, fontWeight: 700, color: D.ink, margin: '0 0 4px' }}>Mapa de pertinencia curricular</p>
          <p style={{ fontSize: 10, color: D.muted, margin: '0 0 10px' }}>
            Cobertura curricular {coberturaPct}% · Skills críticas en rojo
          </p>
          <BrechasScatter
            matriz={skills!.matriz_completa!}
            criticasSet={new Set((skills?.brechas_criticas ?? []).map(b => b.skill.toLowerCase()))}
          />
        </div>
      )}

      {/* ── Competencias transversales del mercado ── */}
      {(skills?.transversales ?? []).length > 0 && (
        <div style={{ padding: '14px 16px', borderTop: `1px solid ${D.border}` }}>
          <p style={{ fontSize: 13, fontWeight: 700, color: D.ink, margin: '0 0 10px' }}>Competencias transversales del mercado</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {skills!.transversales!.map(t => (
              <span key={t.skill} style={{ fontSize: 11, fontWeight: 500, color: D.text, background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 20, padding: '4px 12px' }}>
                {t.skill}
                <span style={{ fontSize: 9, color: D.mutedD, marginLeft: 5 }}>{t.frecuencia_mercado}</span>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* ── Footer nota metodológica ── */}
      <div style={{ padding: '8px 16px 12px', borderTop: `1px solid ${D.border}`, display: 'flex', alignItems: 'flex-start', gap: 7 }}>
        <IconCircleCheck size={13} color={D.mutedD} style={{ flexShrink: 0, marginTop: 1 }} />
        <p style={{ fontSize: 9.5, color: D.mutedD, margin: 0, lineHeight: 1.6 }}>
          Los niveles reflejan evidencia en resultados de aprendizaje, contenidos y actividades; no equivale al dominio alcanzado por el estudiante. La ausencia documental no confirma que el contenido no se trabaje en otros espacios.
        </p>
      </div>
    </div>
  );
}

function ViewOfertaDemanda({ ofertaDemanda, ofertaDemandaError, programaId, meta }: ViewProps & { ofertaDemanda: OfertaDemandaData | null; ofertaDemandaError?: boolean }) {
  if (ofertaDemandaError) {
    return (
      <div style={{ padding: 24, textAlign: 'center' }}>
        <p style={{ fontSize: 13, color: '#DC2626', margin: '0 0 8px' }}>Error al cargar datos SNIES.</p>
        <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>Verifica que el backend esté disponible e intenta recargar la página.</p>
      </div>
    );
  }
  if (!ofertaDemanda) {
    return (
      <div style={{ padding: 24 }}>
        <div className="mx-auto w-10 h-10 rounded-full border-4 border-blue-200 border-t-blue-900 animate-spin" style={{ marginBottom: 12 }} />
        <p style={{ fontSize: 13, color: '#6B7280', textAlign: 'center' }}>Cargando datos SNIES…</p>
      </div>
    );
  }

  const { snies_vinculado, serie_matriculados, serie_graduados, anios_disponibles,
          nota_cobertura, mercado, benchmark, oferta_geografica } = ofertaDemanda;

  const aniosLabels = serie_matriculados.map(r => String(r.anio));
  const hasHistorico = anios_disponibles.length >= 2;

  // UNIR own stats: use latest year from serie
  const unirMatr = serie_matriculados.length > 0
    ? serie_matriculados[serie_matriculados.length - 1].valor : null;
  const unirGrad = serie_graduados.length > 0
    ? serie_graduados[serie_graduados.length - 1].valor : null;

  // Participation %
  const pctMatr = (unirMatr != null && mercado && mercado.matriculados_total > 0)
    ? ((unirMatr / mercado.matriculados_total) * 100).toFixed(1) : null;
  const pctGrad = (unirGrad != null && mercado && mercado.graduados_total > 0)
    ? ((unirGrad / mercado.graduados_total) * 100).toFixed(1) : null;

  const nombrePrograma = meta?.nombre ?? `Programa ${programaId}`;

  // Participation % per benchmark row for table
  const totalMatrMercado = mercado?.matriculados_total ?? 0;
  const totalGradMercado = mercado?.graduados_total ?? 0;

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:overflow-y-auto" style={{ padding: '20px 24px' }}>

      {/* Header */}
      <div style={{ flexShrink: 0 }}>
        <h1 style={{ fontSize: 17, fontWeight: 800, color: C.navy, margin: '0 0 2px' }}>Oferta y Demanda Académica</h1>
        <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>
          Oferta, demanda y posición de UNIR en el sistema de educación superior (SNIES)
        </p>
      </div>

      {/* ── Doble bloque KPI ── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3" style={{ flexShrink: 0 }}>

        {/* Mercado académico */}
        <div style={{ background: C.white, border: `1px solid ${C.border}`, borderRadius: 10, padding: '14px 16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
            <IconSchool size={16} color="#2563EB" />
            <span style={{ fontSize: 11, fontWeight: 700, color: '#2563EB', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              Mercado Académico (SNIES)
            </span>
          </div>
          {mercado ? (
            <div className="grid grid-cols-2 gap-2">
              {[
                { label: 'Programas similares',  value: mercado.programas_similares.toLocaleString('es-CO'), color: C.navy },
                { label: 'Instituciones',        value: mercado.instituciones.toLocaleString('es-CO'),        color: '#2563EB' },
                { label: 'Matriculados totales', value: mercado.matriculados_total.toLocaleString('es-CO'),   color: '#059669' },
                { label: 'Graduados totales',    value: mercado.graduados_total.toLocaleString('es-CO'),      color: '#7C3AED' },
              ].map(({ label, value, color }) => (
                <div key={label} style={{ textAlign: 'center', padding: '8px 4px' }}>
                  <div style={{ fontSize: 22, fontWeight: 800, color, lineHeight: 1 }}>{value}</div>
                  <div style={{ fontSize: 10, color: '#9CA3AF', marginTop: 3, textTransform: 'uppercase', letterSpacing: '0.04em' }}>{label}</div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>Sin datos de mercado comparable.</p>
          )}
          {/* Chip modalidad */}
          <div style={{ marginTop: 12, paddingTop: 10, borderTop: `1px solid ${C.border}`, display: 'flex', alignItems: 'flex-start', gap: 8 }}>
            <span style={{
              display: 'inline-block', background: '#EFF6FF', color: '#1D4ED8',
              fontSize: 10, fontWeight: 700, padding: '3px 8px', borderRadius: 20,
              whiteSpace: 'nowrap', flexShrink: 0,
            }}>
              100% Virtual
            </span>
            <span style={{ fontSize: 10, color: '#9CA3AF', lineHeight: 1.4 }}>
              Este universo comparable está filtrado a programas virtuales activos; no refleja ausencia de oferta presencial en el mercado.
            </span>
          </div>
        </div>

        {/* UNIR */}
        <div style={{ background: C.navy, borderRadius: 10, padding: '14px 16px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
            <IconAward size={16} color="#93C5FD" />
            <span style={{ fontSize: 11, fontWeight: 700, color: '#93C5FD', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              UNIR — {nombrePrograma}
            </span>
          </div>
          {snies_vinculado && unirMatr != null ? (
            <div className="grid grid-cols-2 gap-2">
              {[
                { label: 'Matriculados',              value: unirMatr.toLocaleString('es-CO'), color: '#60A5FA' },
                { label: 'Graduados',                 value: unirGrad != null ? unirGrad.toLocaleString('es-CO') : '—', color: '#34D399' },
                { label: 'Part. en matrícula',        value: pctMatr != null ? `${pctMatr}%` : '—', color: '#FCD34D' },
                { label: 'Part. en graduados',        value: pctGrad != null ? `${pctGrad}%` : '—', color: '#F9A8D4' },
              ].map(({ label, value, color }) => (
                <div key={label} style={{ textAlign: 'center', padding: '8px 4px' }}>
                  <div style={{ fontSize: 22, fontWeight: 800, color, lineHeight: 1 }}>{value}</div>
                  <div style={{ fontSize: 10, color: '#93C5FD', marginTop: 3, textTransform: 'uppercase', letterSpacing: '0.04em' }}>{label}</div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ fontSize: 12, color: '#93C5FD', margin: 0, fontStyle: 'italic' }}>
              {snies_vinculado ? 'Sin datos de matrícula propios aún.' : 'Programa no vinculado a SNIES todavía.'}
            </p>
          )}
          {anios_disponibles.length > 0 && (
            <div style={{ marginTop: 12, paddingTop: 10, borderTop: '1px solid rgba(255,255,255,0.12)' }}>
              <span style={{ fontSize: 10, color: '#93C5FD' }}>
                {nota_cobertura ?? `Año${anios_disponibles.length > 1 ? 's' : ''} disponible${anios_disponibles.length > 1 ? 's' : ''}: ${anios_disponibles.join(', ')}`}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Serie histórica del programa propio */}
      <DashPanel title={
        snies_vinculado
          ? `Evolución del programa (SNIES)${nota_cobertura ? ` — ${nota_cobertura}` : ''}`
          : 'Evolución del programa (SNIES)'
      }>
        {!snies_vinculado ? (
          <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>
            Este programa no tiene datos SNIES vinculados todavía.
          </p>
        ) : anios_disponibles.length === 0 ? (
          <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>Sin datos de series.</p>
        ) : (
          <div style={{ height: 180 }}>
            <Bar
              data={{
                labels: aniosLabels,
                datasets: [
                  { label: 'Matriculados', data: serie_matriculados.map(r => r.valor), backgroundColor: '#3B82F6', borderRadius: 4 },
                  { label: 'Graduados',    data: serie_graduados.map(r => r.valor),    backgroundColor: '#10B981', borderRadius: 4 },
                ],
              }}
              options={{
                responsive: true, maintainAspectRatio: false,
                plugins: { legend: { position: 'top', labels: { font: { size: 11 } } } },
                scales: {
                  x: { ticks: { font: { size: 11 } } },
                  y: { ticks: { font: { size: 11 } }, beginAtZero: true },
                },
              }}
            />
          </div>
        )}
        {!hasHistorico && snies_vinculado && (
          <p style={{ fontSize: 10, color: '#9CA3AF', margin: '6px 0 0', fontStyle: 'italic' }}>
            Solo disponible el año {anios_disponibles[0] ?? ''}. Se mostrará tendencia cuando haya más de un año.
          </p>
        )}
      </DashPanel>

      {/* Benchmark de instituciones */}
      <DashPanel title={benchmark.length > 0 ? `Principales universidades por matrícula (SNIES) — top ${benchmark.length}` : 'Benchmark instituciones'}>
        {benchmark.length === 0 ? (
          <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>Sin datos de benchmark disponibles.</p>
        ) : (
          <div style={{ overflowX: 'auto', overflowY: 'auto', maxHeight: 240 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12, minWidth: 420 }}>
              <thead>
                <tr style={{ borderBottom: `2px solid ${C.border}` }}>
                  {['#', 'Institución', 'Matr.', 'Grad.', 'Part. Matr.', 'Part. Grad.'].map(h => (
                    <th key={h} style={{
                      textAlign: h === 'Institución' || h === '#' ? 'left' : 'right',
                      padding: '4px 8px', color: '#9CA3AF', fontWeight: 600,
                      fontSize: 10, textTransform: 'uppercase', whiteSpace: 'nowrap',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {benchmark.map((b, i) => {
                  const pm = totalMatrMercado > 0 ? ((b.matriculados / totalMatrMercado) * 100).toFixed(1) : '—';
                  const pg = totalGradMercado > 0 ? ((b.graduados    / totalGradMercado)  * 100).toFixed(1) : '—';
                  return (
                    <tr key={i} style={{
                      borderBottom: `1px solid ${C.border}`,
                      background: b.es_unir ? '#EEF2FF' : (i % 2 === 0 ? '#fff' : '#FAFAFA'),
                    }}>
                      <td style={{ padding: '6px 8px', color: '#9CA3AF', fontSize: 11 }}>{i + 1}</td>
                      <td style={{ padding: '6px 8px', color: b.es_unir ? C.navy : '#374151', fontWeight: b.es_unir ? 700 : 400, whiteSpace: 'nowrap' }}>
                        {b.es_unir ? '★ ' : ''}{b.institucion}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy, whiteSpace: 'nowrap' }}>
                        {b.matriculados.toLocaleString('es-CO')}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#6B7280', whiteSpace: 'nowrap' }}>
                        {b.graduados.toLocaleString('es-CO')}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#059669', fontSize: 11, whiteSpace: 'nowrap' }}>
                        {pm !== '—' ? `${pm}%` : '—'}
                      </td>
                      <td style={{ padding: '6px 8px', textAlign: 'right', color: '#7C3AED', fontSize: 11, whiteSpace: 'nowrap' }}>
                        {pg !== '—' ? `${pg}%` : '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DashPanel>

      {/* Distribución geográfica */}
      {oferta_geografica.length > 0 && (
        <DashPanel title="Distribución geográfica de la oferta (SNIES)">
          <div style={{ overflowX: 'auto', overflowY: 'auto', maxHeight: 200 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12, minWidth: 280 }}>
              <thead>
                <tr style={{ borderBottom: `2px solid ${C.border}` }}>
                  {['Departamento', 'Municipio', 'Programas'].map(h => (
                    <th key={h} style={{
                      textAlign: h === 'Programas' ? 'right' : 'left',
                      padding: '4px 8px', color: '#9CA3AF', fontWeight: 600,
                      fontSize: 10, textTransform: 'uppercase', whiteSpace: 'nowrap',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {oferta_geografica.map((g, i) => (
                  <tr key={i} style={{ borderBottom: `1px solid ${C.border}`, background: i % 2 === 0 ? '#fff' : '#FAFAFA' }}>
                    <td style={{ padding: '6px 8px', color: '#374151', whiteSpace: 'nowrap' }}>{g.departamento}</td>
                    <td style={{ padding: '6px 8px', color: '#6B7280', whiteSpace: 'nowrap' }}>{g.municipio}</td>
                    <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy, whiteSpace: 'nowrap' }}>{g.universidades}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </DashPanel>
      )}
    </div>
  );
}

function ViewCobertura({ coberturaPct, skills, univ, dataPobre }: ViewProps) {
  if (dataPobre) return <div style={{ padding: 24 }}><ExplorandoMsg /></div>;
  if (!skills)   return <div style={{ padding: 24 }}><Spinner /></div>;

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:overflow-y-auto" style={{ padding: '20px 24px' }}>
      <div style={{ flexShrink: 0 }}>
        <h1 style={{ fontSize: 17, fontWeight: 800, color: C.navy, margin: '0 0 2px' }}>Cobertura Curricular</h1>
        <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>% de las skills del mercado que el programa ya cubre</p>
      </div>

      {/* Donut + stats: apilados en móvil, 220px+1fr en desktop */}
      <div className="grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-3 flex-shrink-0">
        {/* Donut coverage */}
        <DashPanel title="Cobertura">
          <div style={{ height: 180 }}>
            <DonutChart
              labels={['Cubiertas', 'Brechas']}
              values={[coberturaPct, 100 - coberturaPct]}
              colors={['#10B981', '#FCA5A5']}
            />
          </div>
        </DashPanel>

        {/* Stats: 3 KPIs + fortalezas */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5" style={{ alignContent: 'start' }}>
          <MetricCard label="Cobertura" value={`${coberturaPct}%`} color="#059669" />
          <MetricCard label="Skills cubiertas" value={skills.fortalezas.length} color="#2563EB" />
          <MetricCard label="Brechas" value={skills.brechas.length} color="#DC2626" />
          <div className="sm:col-span-3">
            <DashPanel title="Fortalezas (en programa y en mercado)">
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {skills.fortalezas.slice(0, 12).map(f => <SkillTag key={f.skill} skill={f.skill} variant="match" />)}
              </div>
            </DashPanel>
          </div>
        </div>
      </div>

      {/* SNIES table — 5 cols, scroll horizontal contenido.
          TODO(verificación visual pendiente): con datos SNIES reales en producción,
          verificar layout de la tabla con filas pobladas en 375px/768px/1440px. */}
      <DashPanel title={univ && univ.competitors.length > 0 ? `Benchmark SNIES — ${univ.total} programas similares activos` : 'Benchmark SNIES'}>
        {!univ ? (
          <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>Cargando datos institucionales…</p>
        ) : univ.competitors.length === 0 ? (
          <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0, fontStyle: 'italic' }}>Sin programas similares en SNIES para este programa.</p>
        ) : (
          <div style={{ overflowX: 'auto', overflowY: 'auto', maxHeight: 220 }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12, minWidth: 540 }}>
              <thead>
                <tr style={{ borderBottom: `2px solid ${C.border}` }}>
                  {['Universidad', 'Programa', 'Modalidad', 'Matr.', 'Grad.'].map(h => (
                    <th key={h} style={{ textAlign: h === 'Matr.' || h === 'Grad.' ? 'right' : 'left', padding: '4px 8px', color: '#9CA3AF', fontWeight: 600, fontSize: 10, textTransform: 'uppercase', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {univ.competitors.slice(0, 12).map((c, i) => (
                  <tr key={i} style={{ borderBottom: `1px solid ${C.border}`, background: i % 2 === 0 ? '#fff' : '#FAFAFA' }}>
                    <td style={{ padding: '6px 8px', color: '#374151', fontWeight: 600, whiteSpace: 'nowrap' }}>{c.nombre_ies}</td>
                    <td style={{ padding: '6px 8px', color: '#6B7280', maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{c.nombre_programa}</td>
                    <td style={{ padding: '6px 8px', color: '#6B7280', whiteSpace: 'nowrap' }}>{c.modalidad}</td>
                    <td style={{ padding: '6px 8px', textAlign: 'right', fontWeight: 700, color: C.navy, whiteSpace: 'nowrap' }}>{(c.matriculados ?? 0).toLocaleString('es-CO')}</td>
                    <td style={{ padding: '6px 8px', textAlign: 'right', color: '#6B7280', whiteSpace: 'nowrap' }}>{(c.graduados ?? 0).toLocaleString('es-CO')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DashPanel>
    </div>
  );
}

// ─── KPI decorative components ───────────────────────────────────────────────
function MiniDonut({ pct, color = '#3B82F6' }: { pct: number; color?: string }) {
  const r = 26, cx = 34, cy = 34, sw = 7;
  const circ = 2 * Math.PI * r;
  return (
    <svg width={68} height={68} style={{ flexShrink: 0 }}>
      <circle cx={cx} cy={cy} r={r} fill="none" stroke="#E5E7EB" strokeWidth={sw} />
      <circle cx={cx} cy={cy} r={r} fill="none" stroke={color} strokeWidth={sw}
        strokeDasharray={`${(pct / 100) * circ} ${circ}`} strokeLinecap="round"
        transform={`rotate(-90 ${cx} ${cy})`} />
      <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle"
        style={{ fontSize: 12, fontWeight: 700, fill: color }}>{pct}%</text>
    </svg>
  );
}

// ─── BrechasScatter ───────────────────────────────────────────────────────────
const UMBRAL_BIEN_CUBIERTA = 2; // oferta_programa >= 2 → skill cubierta por ≥2 asignaturas

export function computeScatterGroups(matriz: MatrizSkill[], criticasSet: Set<string>) {
  const groups = {
    verde:    [] as { x: number; y: number; skill: string }[],
    amarillo: [] as { x: number; y: number; skill: string }[],
    rojo:     [] as { x: number; y: number; skill: string }[],
    gris:     [] as { x: number; y: number; skill: string }[],
  };
  for (const m of matriz) {
    if (m.tipo === 'solo_programa') continue;
    const pt = { x: m.demanda_mercado, y: m.oferta_programa, skill: m.skill };
    if (m.demanda_mercado > 0 && m.oferta_programa >= UMBRAL_BIEN_CUBIERTA) {
      groups.verde.push(pt);
    } else if (m.demanda_mercado > 0 && m.oferta_programa > 0 && m.oferta_programa < UMBRAL_BIEN_CUBIERTA) {
      groups.amarillo.push(pt);
    } else if (m.demanda_mercado > 0 && m.oferta_programa === 0 && criticasSet.has(m.skill.toLowerCase())) {
      groups.rojo.push(pt);
    } else {
      groups.gris.push(pt);
    }
  }
  return groups;
}

const SCATTER_CATS = {
  verde:    { color: '#0ca30c', label: 'Bien cubierta' },
  amarillo: { color: '#D97706', label: 'Cobertura parcial' },
  rojo:     { color: '#d03b3b', label: 'Brecha crítica' },
  gris:     { color: '#898781', label: 'Baja relevancia' },
} as const;
type SCKey = keyof typeof SCATTER_CATS;

function BrechasScatter({ matriz, criticasSet }: { matriz: MatrizSkill[]; criticasSet: Set<string> }) {
  const groups = computeScatterGroups(matriz, criticasSet);

  const datasets = (Object.keys(SCATTER_CATS) as SCKey[]).map(k => ({
    label: SCATTER_CATS[k].label,
    data: groups[k],
    backgroundColor: SCATTER_CATS[k].color + 'CC',
    borderColor: SCATTER_CATS[k].color,
    borderWidth: 1,
    pointRadius: 5,
    pointHoverRadius: 7,
  }));

  const options = {
    responsive: true, maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      tooltip: { callbacks: { label: (ctx: any) => `${(ctx.raw as { skill?: string }).skill ?? ''} — Demanda: ${ctx.raw.x} · Cobertura: ${ctx.raw.y}` } },
    },
    scales: {
      x: { title: { display: true, text: 'Demanda del mercado (percentil)', font: { size: 10 }, color: '#9CA3AF' }, grid: { color: '#E5E7EB', borderDash: [4, 4] }, ticks: { font: { size: 10 }, color: '#9CA3AF' } },
      y: { title: { display: true, text: 'Asignaturas que la cubren (n)', font: { size: 10 }, color: '#9CA3AF' }, grid: { color: '#F3F4F6' }, ticks: { font: { size: 10 }, color: '#9CA3AF' } },
    },
  };

  return (
    <div>
      <div style={{ position: 'relative' }}>
        <div style={{ position: 'absolute', top: 4, left: '8%', zIndex: 1, pointerEvents: 'none' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#374151', lineHeight: 1.2 }}>Revisar vigencia</div>
          <div style={{ fontSize: 9, color: '#9CA3AF' }}>Alta cobertura, baja demanda</div>
        </div>
        <div style={{ position: 'absolute', top: 4, left: '58%', zIndex: 1, pointerEvents: 'none' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#374151', lineHeight: 1.2 }}>Mantener</div>
          <div style={{ fontSize: 9, color: '#9CA3AF' }}>Alta cobertura, alta demanda</div>
        </div>
        <div style={{ position: 'absolute', bottom: 28, left: '8%', zIndex: 1, pointerEvents: 'none' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#374151', lineHeight: 1.2 }}>Monitorear</div>
          <div style={{ fontSize: 9, color: '#9CA3AF' }}>Baja cobertura, baja demanda</div>
        </div>
        <div style={{ position: 'absolute', bottom: 28, left: '58%', zIndex: 1, pointerEvents: 'none' }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: '#374151', lineHeight: 1.2 }}>Incorporar</div>
          <div style={{ fontSize: 9, color: '#9CA3AF' }}>Baja cobertura, alta demanda</div>
        </div>
        <div style={{ height: 280 }}>
          <Scatter data={{ datasets }} options={options} />
        </div>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px 14px', marginTop: 8 }}>
        {(Object.keys(SCATTER_CATS) as SCKey[]).map(k => (
          <div key={k} style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
            <div style={{ width: 9, height: 9, borderRadius: '50%', background: SCATTER_CATS[k].color }} />
            <span style={{ fontSize: 10, color: '#6B7280' }}>{SCATTER_CATS[k].label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function ViewRecomendaciones({
  skills, coberturaPct, brechaPct, empCompatibles, dataPobre,
  redesignJob, redesignDlError, onStartRedesign, onDownloadRedesign, onClearRedesign, bp,
}: ViewProps) {
  const topBrechas   = [...(skills?.brechas ?? [])].sort((a, b) => (b.frecuencia_mercado ?? 0) - (a.frecuencia_mercado ?? 0));
  const brechasAlta  = skills?.brechas_criticas ?? [];
  const topFortalezas = [...(skills?.fortalezas ?? [])].sort((a, b) => b.cobertura_programa - a.cobertura_programa);
  const ruido = (skills?.brechas ?? []).filter(b => classifySkill(b.skill) === 'otro' && (b.frecuencia_mercado ?? 0) < 3);

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:overflow-y-auto" style={{ padding: '20px 24px' }}>
      <div style={{ flexShrink: 0 }}>
        <h1 style={{ fontSize: 17, fontWeight: 800, color: C.navy, margin: '0 0 2px' }}>Recomendaciones & Rediseño</h1>
        <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>Simulación, acciones prioritarias y rediseño curricular asistido por IA</p>
      </div>

      {dataPobre ? <ExplorandoMsg /> : (
        <>
          {/* Simulation scenarios */}
          <DashPanel title="Simulación Curricular — Impacto estimado de incorporar brechas" style={{ flexShrink: 0 }}>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              {[
                { title: 'Escenario A — Mínimo',   sub: `Incorporar top ${Math.min(brechasAlta.length, 2)} brechas críticas`,         pertinencia: `+${Math.round(brechaPct * 0.25)}%`, cobertura: `${Math.min(coberturaPct + 15, 99)}%`, empleos: `+${Math.round(empCompatibles * 0.2)}`, color: C.gold },
                { title: 'Escenario B — Moderado', sub: `Incorporar brechas de prioridad alta (${brechasAlta.length})`,                pertinencia: `+${Math.round(brechaPct * 0.45)}%`, cobertura: `${Math.min(coberturaPct + 25, 99)}%`, empleos: `+${Math.round(empCompatibles * 0.4)}`, color: '#2563eb' },
                { title: 'Escenario C — Completo', sub: `Incorporar todas las brechas (${skills?.brechas.length ?? '—'})`,             pertinencia: `+${Math.round(brechaPct * 0.70)}%`, cobertura: `${Math.min(coberturaPct + 40, 99)}%`, empleos: `+${Math.round(empCompatibles * 0.65)}`, color: '#059669' },
              ].map(sc => (
                <div key={sc.title} style={{ border: `1px solid ${sc.color}44`, borderRadius: 10, padding: '12px 14px', background: `${sc.color}08` }}>
                  <p style={{ fontSize: 12, fontWeight: 700, color: sc.color, margin: '0 0 4px' }}>{sc.title}</p>
                  <p style={{ fontSize: 10, color: '#6B7280', margin: '0 0 10px' }}>{sc.sub}</p>
                  {[{ k: 'Pertinencia', v: sc.pertinencia }, { k: 'Cobertura', v: sc.cobertura }, { k: 'Empleos comp.', v: sc.empleos }].map(({ k, v }) => (
                    <div key={k} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, marginBottom: 4 }}>
                      <span style={{ color: '#6B7280' }}>{k}</span>
                      <span style={{ fontWeight: 700, color: sc.color }}>{v}</span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </DashPanel>

          {/* Recommendations */}
          {skills && (skills.brechas.length > 0 || skills.fortalezas.length > 0) && (
            <DashPanel title="Acciones Prioritarias">
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {topBrechas.slice(0, 3).map(b => (
                  <div key={b.skill} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '10px 12px', background: '#FEF2F2', border: '1px solid #FECACA', borderRadius: 8 }}>
                    <span style={{ fontSize: 16, flexShrink: 0 }}>⚠</span>
                    <div style={{ flex: 1 }}>
                      <p style={{ fontSize: 12, fontWeight: 700, color: '#B91C1C', margin: '0 0 2px' }}>Incorporar "{b.skill}"</p>
                      <p style={{ fontSize: 11, color: '#7F1D1D', margin: 0 }}>{b.frecuencia_mercado} vacantes lo demandan — no está cubierto en el currículo.</p>
                    </div>
                    <span style={{ fontSize: 10, fontWeight: 800, color: '#DC2626', background: '#FEE2E2', borderRadius: 20, padding: '2px 8px', flexShrink: 0, whiteSpace: 'nowrap' }}>
                      {b.frecuencia_mercado >= 10 ? 'Urgente' : 'Alta'}
                    </span>
                  </div>
                ))}
                {topFortalezas.slice(0, 2).map(f => (
                  <div key={f.skill} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '10px 12px', background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 8 }}>
                    <span style={{ fontSize: 16, flexShrink: 0 }}>💪</span>
                    <div style={{ flex: 1 }}>
                      <p style={{ fontSize: 12, fontWeight: 700, color: '#1D4ED8', margin: '0 0 2px' }}>Profundizar "{f.skill}"</p>
                      <p style={{ fontSize: 11, color: '#1E40AF', margin: 0 }}>En {f.cobertura_programa} materias y demandado en {f.frecuencia_mercado} vacantes. Diferenciador potencial.</p>
                    </div>
                    <span style={{ fontSize: 10, fontWeight: 700, color: '#2563EB', background: '#DBEAFE', borderRadius: 20, padding: '2px 8px', flexShrink: 0 }}>Media</span>
                  </div>
                ))}
                {ruido.length > 0 && (
                  <div style={{ padding: '10px 12px', background: '#FFFBEB', border: '1px solid #FDE68A', borderRadius: 8 }}>
                    <p style={{ fontSize: 11, fontWeight: 700, color: '#92400E', margin: '0 0 2px' }}>⚠ Verificar antes de incorporar: {ruido.slice(0, 3).map(b => `"${b.skill}"`).join(', ')}</p>
                    <p style={{ fontSize: 10, color: '#78350F', margin: 0 }}>Pocas vacantes y sin categoría clara — pueden ser ruido contextual.</p>
                  </div>
                )}
              </div>
            </DashPanel>
          )}
        </>
      )}

      {/* Redesign section */}
      <DashPanel title="Rediseño Curricular Asistido por IA">
        {(!redesignJob || redesignJob.job_id === '') ? (
          <div>
            <p style={{ fontSize: 12, color: '#4B5563', lineHeight: 1.7, marginBottom: 14 }}>
              Analiza los microcurrículos contra las brechas detectadas y genera propuestas de nuevos Resultados de Aprendizaje (RAs) por asignatura.
            </p>
            <button
              onClick={onStartRedesign}
              disabled={redesignJob?.status === 'queued' && redesignJob.job_id === ''}
              style={{ background: C.navy, color: '#fff', border: 'none', borderRadius: 8, padding: '10px 20px', fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
              🔬 Analizar y proponer mejoras curriculares
            </button>
          </div>
        ) : redesignJob.status === 'queued' || redesignJob.status === 'running' ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <div className="w-8 h-8 rounded-full border-4 border-blue-200 border-t-blue-800 animate-spin flex-shrink-0" />
            <div>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, margin: 0 }}>{redesignJob.status === 'queued' ? 'En cola…' : 'Analizando con IA…'}</p>
              {redesignJob.current_step && <p style={{ fontSize: 11, color: '#6B7280', margin: '3px 0 0', fontStyle: 'italic' }}>{redesignJob.current_step}</p>}
            </div>
          </div>
        ) : redesignJob.status === 'error' ? (
          <div>
            <p style={{ fontSize: 13, fontWeight: 700, color: '#B91C1C', marginBottom: 6 }}>Error: {redesignJob.error ?? 'Ocurrió un error inesperado.'}</p>
            <button onClick={onClearRedesign} style={{ background: C.navy, color: '#fff', border: 'none', borderRadius: 8, padding: '8px 16px', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}>Reintentar</button>
          </div>
        ) : redesignJob.result ? (() => {
          const { result } = redesignJob;
          if (result.evidencia_baja) {
            return (
              <div style={{ background: '#FEF3C7', border: '1px solid #F59E0B', borderRadius: 10, padding: '14px 18px' }}>
                <p style={{ fontSize: 13, fontWeight: 700, color: '#92400E', margin: '0 0 6px' }}>⚠ Evidencia insuficiente</p>
                <p style={{ fontSize: 12, color: '#78350F', margin: '0 0 12px' }}>{result.advertencia}</p>
                <button onClick={onClearRedesign} style={{ background: 'transparent', color: '#92400E', border: '1px solid #F59E0B', borderRadius: 8, padding: '8px 16px', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}>↺ Nuevo análisis</button>
              </div>
            );
          }
          const propuestas = result.propuestas ?? [];
          return (
            <div>
              <p style={{ fontSize: 13, fontWeight: 700, color: C.navy, marginBottom: 12 }}>
                {result.asignaturas_analizadas} asignaturas · {propuestas.length} con propuestas
                {result.advertencia && <span style={{ fontSize: 10, color: '#92400E', background: '#FEF3C7', borderRadius: 20, padding: '2px 8px', marginLeft: 8 }}>⚠ {result.advertencia}</span>}
              </p>
              {propuestas.map((prop, idx) => <ProposalCard key={idx} prop={prop} bp={bp} />)}
              {/* Brechas sin asignatura natural — tolerates missing key (old results) */}
              {(result.brechas_sin_asignatura ?? []).length > 0 && (
                <div style={{ border: `1px solid #FCD34D`, borderRadius: 10, padding: '12px 16px', background: '#FFFBEB', marginBottom: 16 }}>
                  <p style={{ fontSize: 12, fontWeight: 700, color: '#92400E', margin: '0 0 6px' }}>
                    Brechas sin asignatura natural ({result.brechas_sin_asignatura!.length})
                  </p>
                  <p style={{ fontSize: 10, color: '#78350F', margin: '0 0 10px', lineHeight: 1.5 }}>
                    Estas brechas del mercado no encontraron encaje suficiente en ninguna asignatura existente. Se recomienda considerar una nueva electiva o módulo transversal.
                  </p>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {result.brechas_sin_asignatura!.map((b, bi) => (
                      <span key={bi} style={{ fontSize: 10, background: '#FEF3C7', color: '#78350F', borderRadius: 20, padding: '3px 10px', fontWeight: 600 }}>
                        {b.skill}
                        {b.frecuencia_mercado > 0 && <span style={{ fontWeight: 400, color: '#92400E' }}> · {b.frecuencia_mercado} vac.</span>}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <div style={{ display: 'flex', gap: 10, marginTop: 16 }}>
                <button onClick={onDownloadRedesign} style={{ background: C.navy, color: '#fff', border: 'none', borderRadius: 8, padding: '10px 18px', fontSize: 13, fontWeight: 700, cursor: 'pointer' }}>
                  📥 Descargar (.docx)
                </button>
                <button onClick={onClearRedesign} style={{ background: 'transparent', color: C.navy, border: `1px solid ${C.border}`, borderRadius: 8, padding: '10px 16px', fontSize: 12, fontWeight: 600, cursor: 'pointer' }}>
                  ↺ Nuevo análisis
                </button>
              </div>
              {redesignDlError && <p style={{ fontSize: 11, color: '#B91C1C', marginTop: 8, fontStyle: 'italic' }}>Archivo no disponible. Vuelve a analizar para descargar.</p>}
            </div>
          );
        })() : null}
      </DashPanel>
    </div>
  );
}

// ─── Market context static studies ───────────────────────────────────────────
const MARKET_STUDIES = [
  {
    icon: '🌐',
    title: 'World Economic Forum — Future of Jobs Report 2025',
    summary: 'La IA y el análisis de grandes datos encabezan la lista de habilidades de más rápido crecimiento a nivel global, seguidas de ciberseguridad y alfabetización tecnológica. Se proyecta que el 39% de las habilidades requeridas en el trabajo cambiarán para 2030, y el 63% de los empleadores ya identifican la brecha de habilidades como su principal barrera de transformación.',
    url: 'https://www.weforum.org/publications/the-future-of-jobs-report-2025',
    source: 'weforum.org · 2025',
  },
  {
    icon: '🇨🇴',
    title: 'OLE Colombia — Observatorio Laboral para la Educación',
    summary: 'Sistema oficial del gobierno colombiano que hace seguimiento a la inserción laboral de graduados de educación superior, midiendo la pertinencia entre la oferta educativa y la demanda real del mercado laboral nacional.',
    url: 'https://ole.mineducacion.gov.co',
    source: 'ole.mineducacion.gov.co · MEN',
  },
  {
    icon: '📊',
    title: 'Adecco Colombia — Tendencias del Mercado Laboral 2026',
    summary: 'El mercado laboral colombiano en 2026 está pasando del volumen de contratación al impacto del talento: las organizaciones priorizan perfiles de alto impacto en entornos tecnológicos, analíticos y comerciales, buscando profesionales que combinen competencias técnicas con capacidad de adaptación a contextos de transformación acelerada.',
    url: 'https://lanotaeconomica.com.co/movidas-empresarial/asi-cambiara-el-mercado-laboral-en-colombia-durante-el-2026/',
    source: 'Adecco Colombia, vía La Nota Económica',
  },
];

// ─── WEF domain detection (mirrors backend logic) ────────────────────────────
function detectDominio(nombre: string): 'datos_ia' | 'juridico_social' | 'salud_educacion' | 'otro' {
  const n = nombre.toLowerCase();
  if (/dato|analítica|analytics|inteligencia artificial|\bia\b|machine|big data/.test(n)) return 'datos_ia';
  if (/crimin|victimol|derecho|juridic|penal/.test(n)) return 'juridico_social';
  if (/neuropsicol|psicol|educaci|pedagog|clíni/.test(n)) return 'salud_educacion';
  return 'otro';
}

// ─── WEF Chart components ─────────────────────────────────────────────────────

const SRC_WEF = 'Fuente: WEF Future of Jobs Report 2025';

function WefSourceNote({ fig }: { fig: string }) {
  return (
    <p style={{ fontSize: 9, color: '#9CA3AF', margin: '8px 0 0', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
      {SRC_WEF} — {fig}
    </p>
  );
}

// G1: Disruption KPI cards (Colombia vs global)
function WefG1Disruption() {
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>
        Disrupción de habilidades: Colombia vs. mundo
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        {[
          { val: '41%', label: 'de las competencias laborales cambiarán', sub: 'Colombia 2025-2030', color: '#2563EB' },
          { val: '39%', label: 'de las competencias laborales cambiarán', sub: 'Promedio global',     color: '#7C3AED' },
          { val: '+2 pts', label: 'Colombia por encima del promedio mundial', sub: 'Diferencia',      color: '#DC2626' },
        ].map(k => (
          <div key={k.sub} style={{ textAlign: 'center', padding: '12px 8px', borderRadius: 10, background: `${k.color}08`, border: `1px solid ${k.color}22` }}>
            <p style={{ fontSize: 26, fontWeight: 900, color: k.color, margin: '0 0 4px', lineHeight: 1 }}>{k.val}</p>
            <p style={{ fontSize: 10, color: '#374151', margin: '0 0 4px', lineHeight: 1.4 }}>{k.label}</p>
            <span style={{ fontSize: 9, fontWeight: 700, color: k.color, textTransform: 'uppercase', letterSpacing: '0.05em' }}>{k.sub}</span>
          </div>
        ))}
      </div>
      <WefSourceNote fig="Figura 3.2" />
      <p style={{ fontSize: 9, color: '#F59E0B', margin: '6px 0 0' }}>⚠ Cifras Colombia (41 %, +2 pts) pendientes de verificación directa en el informe WEF 2025.</p>
    </div>
  );
}

// G2: Skills en auge vs. en declive (barras horizontales)
function WefG2SkillsTrends() {
  const items = [
    { label: 'IA y big data',                            val: 87  },
    { label: 'Redes y ciberseguridad',                   val: 70  },
    { label: 'Alfabetización tecnológica',               val: 68  },
    { label: 'Pensamiento creativo',                     val: 66  },
    { label: 'Resiliencia, flexibilidad y agilidad',     val: 66  },
    { label: 'Gestión del talento',                      val: 58  },
    { label: 'Pensamiento analítico',                    val: 55  },
    { label: 'Gestión ambiental',                        val: 53  },
    { label: 'Lectoescritura y matemáticas',             val:  -4 },
    { label: 'Destreza manual / resistencia / precisión',val: -24 },
  ];
  const data = {
    labels: items.map(i => i.label),
    datasets: [{
      data: items.map(i => i.val),
      backgroundColor: items.map(i => i.val >= 0 ? '#1D9E75' : '#D85A30'),
      borderRadius: 4,
    }],
  };
  const opts = {
    indexAxis: 'y' as const,
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, tooltip: { callbacks: {
      label: (ctx: { raw: unknown }) => ` ${ctx.raw}% aumento neto`,
    }}},
    scales: {
      x: { min: -30, max: 100, ticks: { font: { size: 10 }, callback: (v: unknown) => `${v}%` }, grid: { color: '#F1F5F9' } },
      y: { ticks: { font: { size: 10 }, color: '#374151' }, grid: { display: false } },
    },
  };
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>
        Qué habilidades están creciendo y cuáles están cayendo a nivel global
      </p>
      <div style={{ display: 'flex', gap: 12, fontSize: 9, fontWeight: 700, marginBottom: 8 }}>
        <span style={{ color: '#1D9E75' }}>▮ En auge</span>
        <span style={{ color: '#D85A30' }}>▮ En declive</span>
      </div>
      <div style={{ height: 270 }}>
        <Bar data={data} options={opts} />
      </div>
      <WefSourceNote fig="Figura 3.4" />
      <p style={{ fontSize: 9, color: '#F59E0B', margin: '6px 0 0' }}>⚠ Porcentajes de variación neta pendientes de verificación directa en Figura 3.4 del informe WEF 2025.</p>
    </div>
  );
}

// G3: Balance global de empleos
function WefG3JobBalance() {
  const created = 170, displaced = 92, total = created + displaced;
  const pctCreated = (created / total * 100).toFixed(1);
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 12px' }}>
        Empleos creados vs. desplazados a nivel global, 2025-2030
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3" style={{ marginBottom: 14 }}>
        {[
          { val: '170M', label: '14% del empleo formal actual', sub: 'Empleos creados',    color: '#1D9E75' },
          { val: '92M',  label: '8% del empleo formal actual',  sub: 'Empleos desplazados', color: '#D85A30' },
          { val: '+78M', label: '7% de crecimiento neto a 2030', sub: 'Crecimiento neto',  color: '#2563EB' },
        ].map(k => (
          <div key={k.sub} style={{ textAlign: 'center', padding: '10px 6px', borderRadius: 10, background: `${k.color}08`, border: `1px solid ${k.color}22` }}>
            <p style={{ fontSize: 22, fontWeight: 900, color: k.color, margin: '0 0 4px', lineHeight: 1 }}>{k.val}</p>
            <p style={{ fontSize: 10, color: '#374151', margin: '0 0 4px', lineHeight: 1.3 }}>{k.label}</p>
            <span style={{ fontSize: 9, fontWeight: 700, color: k.color, textTransform: 'uppercase', letterSpacing: '0.04em' }}>{k.sub}</span>
          </div>
        ))}
      </div>
      {/* Proportional bar */}
      <div style={{ height: 14, borderRadius: 7, overflow: 'hidden', display: 'flex', background: '#F1F5F9' }}>
        <div style={{ width: `${pctCreated}%`, background: '#1D9E75', transition: 'width 0.6s ease' }} />
        <div style={{ flex: 1, background: '#D85A30' }} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4 }}>
        <span style={{ fontSize: 9, color: '#1D9E75', fontWeight: 700 }}>Creados {pctCreated}%</span>
        <span style={{ fontSize: 9, color: '#D85A30', fontWeight: 700 }}>Desplazados {(100 - parseFloat(pctCreated)).toFixed(1)}%</span>
      </div>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '10px 0 0', lineHeight: 1.5, fontStyle: 'italic' }}>
        El 22% del empleo formal global (1,2 mil millones de puestos analizados) estará en movimiento hacia 2030.
      </p>
      <WefSourceNote fig="Figura 2.1 · OIT" />
    </div>
  );
}

// G4: Top skills crecimiento (dominio datos/IA) — resalta las tech en azul
function WefG4DatosIA() {
  const items = [
    { label: 'IA y big data',                        val: 87, tech: true  },
    { label: 'Redes y ciberseguridad',               val: 70, tech: true  },
    { label: 'Alfabetización tecnológica',           val: 68, tech: true  },
    { label: 'Pensamiento creativo',                 val: 66, tech: false },
    { label: 'Resiliencia y agilidad',               val: 66, tech: false },
    { label: 'Curiosidad y aprendizaje continuo',    val: 61, tech: false },
    { label: 'Liderazgo e influencia social',        val: 58, tech: false },
    { label: 'Gestión del talento',                  val: 58, tech: false },
    { label: 'Pensamiento analítico',                val: 55, tech: false },
    { label: 'Gestión ambiental',                    val: 53, tech: false },
  ];
  const data = {
    labels: items.map(i => i.label),
    datasets: [{
      data: items.map(i => i.val),
      backgroundColor: items.map(i => i.tech ? '#378ADD' : '#888780'),
      borderRadius: 4,
    }],
  };
  const opts = {
    indexAxis: 'y' as const,
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { display: false }, tooltip: { callbacks: {
      label: (ctx: { raw: unknown }) => ` ${ctx.raw}% aumento neto`,
    }}},
    scales: {
      x: { min: 0, max: 100, ticks: { font: { size: 10 }, callback: (v: unknown) => `${v}%` }, grid: { color: '#F1F5F9' } },
      y: { ticks: { font: { size: 10 }, color: '#374151' }, grid: { display: false } },
    },
  };
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 4px' }}>
        Habilidades de más rápido crecimiento global
      </p>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '0 0 10px' }}>Relevante para este programa — habilidades tecnológicas destacadas en azul</p>
      <div style={{ display: 'flex', gap: 12, fontSize: 9, fontWeight: 700, marginBottom: 8 }}>
        <span style={{ color: '#378ADD' }}>▮ Tecnológicas (relevantes para este programa)</span>
        <span style={{ color: '#888780' }}>▮ Transversales</span>
      </div>
      <div style={{ height: 260 }}>
        <Bar data={data} options={opts} />
      </div>
      <WefSourceNote fig="Figura 3.4" />
    </div>
  );
}

// G5: Empleos de cuidado y educación (dominio salud/educación) — barras cualitativas
function WefG5SaludEducacion() {
  const items = [
    { label: 'Profesionales de enfermería',                    color: '#5DCAA5' },
    { label: 'Trabajo social y consejería',                    color: '#5DCAA5' },
    { label: 'Docentes universitarios / educación superior',   color: '#7F77DD' },
    { label: 'Docentes de educación secundaria',               color: '#7F77DD' },
  ];
  const data = {
    labels: items.map(i => i.label),
    datasets: [{
      data: [100, 100, 100, 100],
      backgroundColor: items.map(i => i.color),
      borderRadius: 4,
    }],
  };
  const opts = {
    indexAxis: 'y' as const,
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: { label: () => ' Top 15 empleos de mayor crecimiento absoluto a 2030' } },
    },
    scales: {
      x: { display: false },
      y: { ticks: { font: { size: 11 }, color: '#374151' }, grid: { display: false } },
    },
  };
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 4px' }}>
        Empleos de cuidado y educación entre los de mayor crecimiento
      </p>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '0 0 10px' }}>Relevante para este programa</p>
      <div style={{ display: 'flex', gap: 12, fontSize: 9, fontWeight: 700, marginBottom: 8 }}>
        <span style={{ color: '#5DCAA5' }}>▮ Cuidado / salud</span>
        <span style={{ color: '#7F77DD' }}>▮ Educación</span>
      </div>
      <div style={{ height: 150 }}>
        <Bar data={data} options={opts} />
      </div>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '10px 0 0', lineHeight: 1.5, fontStyle: 'italic' }}>
        Las cuatro ocupaciones figuran dentro de los 15 empleos de mayor crecimiento absoluto proyectados para 2030 a nivel global.
      </p>
      <WefSourceNote fig="Figura 2.4" />
    </div>
  );
}

// G6: Roles de seguridad (dominio jurídico/social) — barras por posición en ranking
function WefG6SeguridadJuridico() {
  // Position in top-15 ranking → bar length = 15 - position + 1 (inverted so lower position = longer bar)
  const items = [
    { label: 'Security management specialists', pos: 5,  color: '#D85A30' },
    { label: 'Information security analysts',   pos: 13, color: '#F0997B' },
  ];
  const data = {
    labels: items.map(i => i.label),
    datasets: [{
      data: items.map(i => 16 - i.pos), // pos 5 → length 11, pos 13 → length 3
      backgroundColor: items.map(i => i.color),
      borderRadius: 4,
    }],
  };
  const opts = {
    indexAxis: 'y' as const,
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: false },
      tooltip: { callbacks: {
        label: (ctx: { dataIndex: number }) => ` Posición #${items[ctx.dataIndex].pos} de 15 en crecimiento porcentual global`,
      }},
    },
    scales: {
      x: { display: false, min: 0, max: 15 },
      y: { ticks: { font: { size: 11 }, color: '#374151' }, grid: { display: false } },
    },
  };
  return (
    <div style={{ background: '#fff', borderRadius: 12, border: `1px solid #E5E7EB`, padding: '16px 20px' }}>
      <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 4px' }}>
        Roles de seguridad entre los de mayor crecimiento porcentual
      </p>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '0 0 10px' }}>Relevante para este programa</p>
      <div style={{ display: 'flex', gap: 12, fontSize: 9, fontWeight: 700, marginBottom: 8 }}>
        <span style={{ color: '#D85A30' }}>▮ Mayor crecimiento</span>
        <span style={{ color: '#F0997B' }}>▮ Crecimiento significativo</span>
      </div>
      <div style={{ height: 110 }}>
        <Bar data={data} options={opts} />
      </div>
      <div style={{ display: 'flex', gap: 16, marginTop: 8 }}>
        {items.map(i => (
          <span key={i.label} style={{ fontSize: 10, color: i.color, fontWeight: 700 }}>
            {i.label}: #{i.pos}/15
          </span>
        ))}
      </div>
      <p style={{ fontSize: 10, color: '#6B7280', margin: '10px 0 0', lineHeight: 1.5, fontStyle: 'italic' }}>
        Ambos roles figuran en el top 15 global de empleos de más rápido crecimiento porcentual a 2030, impulsados por el aumento de tensiones geopolíticas y de fragmentación tecnológica.
      </p>
      <WefSourceNote fig="Figura 2.2" />
    </div>
  );
}

// ─── WEF Charts section (3 general + 1 conditional) ──────────────────────────
function WefChartsSection({ nombrePrograma }: { nombrePrograma: string }) {
  const dominio = detectDominio(nombrePrograma);
  return (
    <div className="flex flex-col gap-3">
      <p style={{ fontSize: 11, fontWeight: 700, color: '#6B7280', margin: 0, textTransform: 'uppercase', letterSpacing: '0.07em' }}>
        Visualizaciones WEF Future of Jobs Report 2025
      </p>
      {/* G1+G3 apilados a la izquierda, G2 a la derecha — en móvil todo apilado en 1 col */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div className="flex flex-col gap-3">
          <WefG1Disruption />
          <WefG3JobBalance />
        </div>
        <WefG2SkillsTrends />
      </div>
      {/* Gráfico condicional por dominio */}
      {dominio === 'datos_ia'          && <WefG4DatosIA />}
      {dominio === 'salud_educacion'   && <WefG5SaludEducacion />}
      {dominio === 'juridico_social'   && <WefG6SeguridadJuridico />}
    </div>
  );
}

function ViewContexto({ meta, programaId, coberturaPct, skills }: ViewProps) {
  const [analisis, setAnalisis]   = useState<string | null>(null);
  const [loading, setLoading]     = useState(false);
  const [generated, setGenerated] = useState<string | null>(null);
  const [aiError, setAiError]     = useState(false);
  const [estudios, setEstudios]   = useState<MarketStudiesData | null>(null);

  const hasBrechas = (skills?.brechas?.length ?? 0) > 0;

  useEffect(() => {
    if (!programaId) return;
    let cancelled = false;
    setEstudios(null);
    fetch(`${API}/api/dashboard/market-studies/${programaId}`)
      .then(r => r.ok ? r.json() : { hallazgos: [] })
      .then((d: MarketStudiesData) => { if (!cancelled) setEstudios(d); })
      .catch(() => { if (!cancelled) setEstudios({ hallazgos: [] }); });
    return () => { cancelled = true; };
  }, [programaId]);

  function generate() {
    setLoading(true); setAiError(false);
    fetch(`${API}/api/dashboard/market-context/${programaId}`, { method: 'POST' })
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then((d: { analisis: string; generado_en: string; error?: boolean }) => {
        setAnalisis(d.analisis);
        setGenerated(d.generado_en ? new Date(d.generado_en).toLocaleString('es-CO') : null);
        setAiError(!!d.error);
        setLoading(false);
      })
      .catch(() => { setAiError(true); setAnalisis('Error de conexión: no se pudo contactar el servidor. Verifica que el servicio esté disponible e inténtalo de nuevo.'); setLoading(false); });
  }

  return (
    <div className="flex flex-col gap-3 lg:h-full lg:overflow-y-auto" style={{ padding: '20px 24px' }}>
      <div style={{ flexShrink: 0 }}>
        <h1 style={{ fontSize: 17, fontWeight: 800, color: C.navy, margin: '0 0 2px' }}>Contexto de Mercado — Estudios de Referencia</h1>
        <p style={{ fontSize: 11, color: '#9CA3AF', margin: 0 }}>Hallazgos de informes externos + análisis personalizado por IA para {meta.label}</p>
      </div>

      {/* Parte A — 3 static study cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3" style={{ flexShrink: 0 }}>
        {MARKET_STUDIES.map(s => (
          <div key={s.title} style={{ background: '#fff', borderRadius: 12, border: `1px solid ${C.border}`, padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 20 }}>{s.icon}</span>
              <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: 0, lineHeight: 1.3 }}>{s.title}</p>
            </div>
            <p style={{ fontSize: 11, color: '#374151', fontStyle: 'italic', lineHeight: 1.7, margin: 0, flex: 1 }}>{s.summary}</p>
            <a href={s.url} target="_blank" rel="noopener noreferrer"
               style={{ fontSize: 9, fontWeight: 700, color: '#6B7280', textDecoration: 'none', textTransform: 'uppercase', letterSpacing: '0.06em', borderTop: `1px solid ${C.border}`, paddingTop: 8, marginTop: 4 }}>
              📎 {s.source}
            </a>
          </div>
        ))}
      </div>

      {/* WEF Charts — 3 generales + 1 condicional por dominio */}
      <WefChartsSection nombrePrograma={meta.nombre} />

      {/* Parte C — Hallazgos por programa (desde /api/dashboard/market-studies) */}
      {estudios && estudios.hallazgos.length > 0 && (
        <div style={{ flexShrink: 0 }}>
          <p style={{ fontSize: 11, fontWeight: 700, color: C.navy, margin: '0 0 8px', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
            Tendencias internacionales para {meta.nombre}
          </p>
          {estudios.resumen && (
            <p style={{ fontSize: 11, color: '#374151', lineHeight: 1.6, margin: '0 0 6px' }}>{estudios.resumen}</p>
          )}
          {estudios.evidencia && (
            <p style={{ fontSize: 9, fontWeight: 600, color: '#6B7280', margin: '0 0 10px', letterSpacing: '0.04em' }}>
              {estudios.evidencia === 'industria' && 'Evidencia de industria: encuestas con interés comercial'}
              {estudios.evidencia === 'academica' && 'Evidencia académica: literatura no verificada aquí'}
              {estudios.evidencia === 'mixta'     && 'Evidencia mixta: industria y literatura académica'}
            </p>
          )}
          <div className="flex flex-col gap-2">
            {estudios.hallazgos.map((h, i) => (
              <div key={i} style={{ background: '#fff', borderRadius: 10, border: `1px solid ${C.border}`, padding: '12px 14px' }}>
                <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
                  <span style={{
                    fontSize: 9, fontWeight: 700, padding: '2px 6px', borderRadius: 4, flexShrink: 0, marginTop: 2,
                    background: h.verificada ? '#D1FAE5' : '#FEF3C7',
                    color:      h.verificada ? '#065F46' : '#92400E',
                  }}>
                    {h.verificada ? '✓ Verificada' : '⚠ Por verificar'}
                  </span>
                  <p style={{ fontSize: 11, color: '#374151', lineHeight: 1.6, margin: 0, flex: 1 }}>{h.texto}</p>
                </div>
                <a href={h.url} target="_blank" rel="noopener noreferrer"
                   style={{ fontSize: 9, color: '#6B7280', textDecoration: 'none', display: 'block', marginTop: 6 }}>
                  📎 {h.fuente} · {h.fecha}
                </a>
              </div>
            ))}
          </div>

          {/* Habilidades en alza */}
          {estudios.habilidades_al_alza && estudios.habilidades_al_alza.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <p style={{ fontSize: 10, fontWeight: 700, color: '#059669', margin: '0 0 6px' }}>↑ Habilidades en alza para este perfil</p>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {estudios.habilidades_al_alza.map(skill => (
                  <span key={skill} style={{ fontSize: 10, background: '#D1FAE5', color: '#065F46', padding: '3px 10px', borderRadius: 20, fontWeight: 600 }}>
                    {skill}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Pierde peso */}
          {estudios.pierde_peso && (
            <div style={{ marginTop: 8, background: '#FEF2F2', borderRadius: 8, border: '1px solid #FECACA', padding: '10px 12px' }}>
              <p style={{ fontSize: 10, fontWeight: 700, color: '#B91C1C', margin: '0 0 4px' }}>↓ Pierde peso</p>
              <p style={{ fontSize: 11, color: '#374151', margin: 0, lineHeight: 1.5 }}>
                {estudios.pierde_peso.texto}
                {estudios.pierde_peso.lectura_propia && (
                  <span style={{ fontSize: 9, color: '#9CA3AF', marginLeft: 6 }}>(lectura propia)</span>
                )}
              </p>
            </div>
          )}
        </div>
      )}

      {/* Parte B — AI personalized analysis */}
      <div style={{ background: '#fff', borderRadius: 12, border: `1px solid ${C.border}`, padding: '18px 20px', flexShrink: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 12 }}>
          <div>
            <p style={{ fontSize: 12, fontWeight: 700, color: C.navy, margin: '0 0 2px' }}>
              Análisis personalizado IA — {meta.nombre}
            </p>
            <p style={{ fontSize: 10, color: '#9CA3AF', margin: 0 }}>
              Conecta los estudios anteriores con la situación específica de este programa (cobertura: {coberturaPct.toFixed(1)} %)
            </p>
          </div>
          {!loading && (
            <button
              onClick={generate}
              style={{ background: C.navy, color: '#fff', border: 'none', borderRadius: 8, padding: '8px 16px', fontSize: 12, fontWeight: 700, cursor: 'pointer', flexShrink: 0 }}>
              {analisis ? '↺ Regenerar' : '✨ Generar análisis'}
            </button>
          )}
        </div>

        {loading ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '16px 0' }}>
            <div className="w-6 h-6 rounded-full border-4 border-blue-200 border-t-blue-800 animate-spin flex-shrink-0" />
            <p style={{ fontSize: 12, color: '#6B7280', margin: 0, fontStyle: 'italic' }}>Consultando estudios y generando análisis…</p>
          </div>
        ) : analisis ? (
          <div>
            {aiError ? (
              <p style={{ fontSize: 12, color: '#B91C1C', margin: 0 }}>{analisis}</p>
            ) : (
              <div style={{ background: '#F8FAFC', borderRadius: 8, borderLeft: `4px solid ${C.navy}`, padding: '14px 16px' }}>
                <p style={{ fontSize: 13, color: '#1E293B', lineHeight: 1.8, margin: 0 }}>{analisis}</p>
              </div>
            )}
            {generated && <p style={{ fontSize: 9, color: '#9CA3AF', margin: '8px 0 0', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Generado: {generated}</p>}
          </div>
        ) : (
          <div style={{ background: '#F8FAFC', borderRadius: 8, border: `1px dashed ${C.border}`, padding: '24px', textAlign: 'center' }}>
            <p style={{ fontSize: 12, color: '#9CA3AF', margin: 0 }}>
              {hasBrechas
                ? `Haz clic en "Generar análisis" para obtener un diagnóstico personalizado basado en las ${skills!.brechas.length} brechas y ${skills!.fortalezas.length} fortalezas de este programa.`
                : 'Carga los datos del programa primero para habilitar el análisis personalizado.'}
            </p>
          </div>
        )}
      </div>

      {/* Quick reference bullets */}
      <DashPanel title="Indicadores clave de los estudios">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {[
            { label: '39%',   desc: 'de las habilidades laborales cambiarán a nivel global para 2030', color: '#2563EB', source: 'WEF 2025' },
            { label: '+78M',  desc: 'empleos netos proyectados para 2030 (170M creados − 92M desplazados)', color: '#059669', source: 'WEF 2025' },
            { label: '91,3%', desc: 'tasa de vinculación laboral de graduados de posgrado en Colombia (2023)', color: '#7C3AED', source: 'OLE MEN 2023 ⚠ por verificar' },
          ].map(kpi => (
            <div key={kpi.label} style={{ textAlign: 'center', padding: '12px 8px', borderRadius: 10, background: `${kpi.color}08`, border: `1px solid ${kpi.color}22` }}>
              <p style={{ fontSize: 28, fontWeight: 900, color: kpi.color, margin: '0 0 6px', lineHeight: 1 }}>{kpi.label}</p>
              <p style={{ fontSize: 11, color: '#374151', margin: '0 0 4px', lineHeight: 1.4 }}>{kpi.desc}</p>
              <span style={{ fontSize: 9, fontWeight: 700, color: kpi.color, textTransform: 'uppercase', letterSpacing: '0.06em' }}>{kpi.source}</span>
            </div>
          ))}
        </div>
      </DashPanel>
    </div>
  );
}

// ─── Main page ────────────────────────────────────────────────────────────────
export default function ObservatorioStorytelling() {
  // Dynamic program list — loaded from API, merged with PROGRAMS, falls back silently.
  // 'catalogStatus' tracks whether the catalog fetch has settled (loaded or timed-out).
  const [dynamicPrograms, setDynamicPrograms] = useState<ProgramEntry[]>(PROGRAMS);
  const [catalogStatus, setCatalogStatus]     = useState<'loading' | 'done'>('loading');

  useEffect(() => {
    if (!API) {
      setCatalogStatus('done');
      return;
    }
    // 5-second timeout: if the API hasn't responded, unblock deep-link resolution.
    const timeoutId = setTimeout(() => setCatalogStatus('done'), 5000);

    fetch(`${API}/api/programs/catalog`)
      .then(r => r.ok ? r.json() : Promise.reject(r))
      .then((data: Array<{ id: number; label: string; nombre: string; nivel: string; creditos: number | null; duracion: string | null; periodicidad: string | null }>) => {
        clearTimeout(timeoutId);
        const merged = mergeCatalog(data);
        if (merged.length > 0) setDynamicPrograms(merged);
        setCatalogStatus('done');
      })
      .catch(() => {
        clearTimeout(timeoutId);
        setCatalogStatus('done');
        /* silently keep static PROGRAMS */
      });

    return () => clearTimeout(timeoutId);
  }, []);

  // Raw URL param — read once; actual resolution waits for catalogStatus === 'done'.
  const urlParamId = (() => {
    const raw = new URLSearchParams(window.location.search).get('program');
    const n = raw ? parseInt(raw, 10) : NaN;
    return isNaN(n) ? null : n;
  })();

  // Resolved program and nivel — set once catalog has settled so deep links with
  // API-only program IDs work correctly.
  const [programaId, setProgramaId] = useState<number>(() => {
    // Safe initial value using static PROGRAMS only (catalog not yet loaded).
    const n = urlParamId;
    return n !== null && PROGRAMS.some(p => p.id === n) ? n : 13;
  });
  const [nivel, setNivel] = useState<NivelPrograma>(() => nivelForId(programaId));

  // Once the catalog has loaded, re-evaluate the URL param against the full list.
  const catalogResolvedRef = useRef(false);
  useEffect(() => {
    if (catalogStatus !== 'done' || catalogResolvedRef.current) return;
    catalogResolvedRef.current = true;
    if (urlParamId === null) return;
    // If the URL param resolves to a program in the full (merged) list, apply it.
    const found = dynamicPrograms.find(p => p.id === urlParamId);
    if (found) {
      setProgramaId(found.id);
      setNivel(found.nivel);
    } else {
      // Program not in catalog (e.g. removed or no microcurrículos yet).
      // Fall back to first available program of the guessed nivel.
      const guessedNivel = nivelForId(urlParamId) as NivelPrograma; // uses static PROGRAMS
      const fallbackId = firstProgramOfNivel(guessedNivel, dynamicPrograms);
      setProgramaId(fallbackId);
      setNivel(guessedNivel);
    }
  }, [catalogStatus, dynamicPrograms, urlParamId]);

  const [summary, setSummary]               = useState<Summary | null>(null);
  const [skills, setSkills]                 = useState<SkillsAnalysis | null>(null);
  const [univ, setUniv]                     = useState<UniversityData | null>(null);
  const [ofertaDemanda, setOfertaDemanda]   = useState<OfertaDemandaData | null>(null);
  const [ofertaDemandaError, setOfertaDemandaError] = useState(false);
  const [loading, setLoading]               = useState(true);
  const [isFallback, setIsFallback]         = useState(false);
  const [activeView, setActiveView]         = useState<ViewId>('resumen');
  const [pipelineLogOpen, setPipelineLogOpen] = useState(false);
  const [pipelineStatus, setPipelineStatus]   = useState<string>('idle');
  const [pipelineStep, setPipelineStep]       = useState<string | null>(null);
  const [redesignJob, setRedesignJob]         = useState<RediseniJob | null>(null);
  const [redesignDlError, setRedesignDlError] = useState(false);
  const [sidebarOpen, setSidebarOpen]         = useState(false);
  const [skillsFailed, setSkillsFailed]       = useState(false);
  const bp = useBreakpoint();
  const pollRef         = useRef<ReturnType<typeof setInterval> | null>(null);
  const redesignPollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Keep ?program= URL param in sync with selected program
  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.set('program', String(programaId));
    window.history.replaceState(null, '', url.toString());
  }, [programaId]);

  // Close sidebar on Escape key
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') setSidebarOpen(false); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  // Handler: change nivel segment — keep current program if it belongs to new nivel,
  // otherwise switch to the first program in the new nivel (using the dynamic list).
  function handleNivelChange(newNivel: NivelPrograma) {
    setNivel(newNivel);
    const currentStillValid = dynamicPrograms.find(p => p.id === programaId)?.nivel === newNivel;
    if (!currentStillValid) {
      setProgramaId(firstProgramOfNivel(newNivel, dynamicPrograms));
    }
  }

  // Filtered program list for the current nivel
  const programasDelNivel = dynamicPrograms.filter(p => p.nivel === nivel);

  // Fetch summary
  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true); setIsFallback(false);
    fetch(`${API}/api/dashboard/summary?program_id=${programaId}`, { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: Summary) => { setSummary(d); setLoading(false); })
      .catch(err => {
        if (err.name === 'AbortError') return;
        const fb = { ...FALLBACK, programas: FALLBACK.programas.filter(p => p.id === programaId) };
        const prog = fb.programas[0];
        if (prog) fb.totales = { matches: prog.matches_total, alta: prog.labels.high, media: prog.labels.medium, baja: prog.labels.low, empleos_compatibles: 0 };
        setSummary(fb); setIsFallback(true); setLoading(false);
      });
    return () => ctrl.abort();
  }, [programaId]);

  // Fetch skills
  useEffect(() => {
    const ctrl = new AbortController();
    setSkills(null); setSkillsFailed(false);
    fetch(`${API}/api/dashboard/skills-analysis/${programaId}`, { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: SkillsAnalysis) => setSkills(d))
      .catch(err => { if (err.name === 'AbortError') return; setSkillsFailed(true); setSkills(FALLBACK_SKILLS[programaId] ?? null); });
    return () => ctrl.abort();
  }, [programaId]);

  // Fetch universities
  useEffect(() => {
    const ctrl = new AbortController();
    setUniv(null);
    fetch(`${API}/api/programs/related-universities/${programaId}`, { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: UniversityData) => setUniv(d))
      .catch(err => { if (err.name === 'AbortError') return; setUniv(null); });
    return () => ctrl.abort();
  }, [programaId]);

  // Fetch oferta y demanda
  useEffect(() => {
    const ctrl = new AbortController();
    setOfertaDemanda(null);
    setOfertaDemandaError(false);
    fetch(`${API}/api/programs/oferta-demanda/${programaId}`, { signal: ctrl.signal })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: OfertaDemandaData) => setOfertaDemanda(d))
      .catch(err => { if (err.name === 'AbortError') return; setOfertaDemanda(null); setOfertaDemandaError(true); });
    return () => ctrl.abort();
  }, [programaId]);

  // Reset redesign on program change
  useEffect(() => {
    setRedesignJob(null); setRedesignDlError(false);
    if (redesignPollRef.current) { clearInterval(redesignPollRef.current); redesignPollRef.current = null; }
  }, [programaId]);

  useEffect(() => () => { if (redesignPollRef.current) clearInterval(redesignPollRef.current); }, []);

  function startRedesign() {
    setRedesignDlError(false);
    setRedesignJob({ job_id: '', status: 'queued', current_step: 'Iniciando análisis…' });
    fetch(`${API}/api/curriculum/redesign/${programaId}`, { method: 'POST' })
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: { job_id: string }) => {
        setRedesignJob({ job_id: d.job_id, status: 'queued', current_step: 'En cola…' });
        redesignPollRef.current = setInterval(() => pollRedesign(d.job_id), 3000);
      })
      .catch(() => setRedesignJob({ job_id: '', status: 'error', error: 'No se pudo iniciar el análisis.' }));
  }

  function pollRedesign(jobId: string) {
    fetch(`${API}/api/curriculum/redesign/status/${jobId}`)
      .then(r => { if (!r.ok) throw new Error(); return r.json(); })
      .then((d: RediseniJob) => {
        setRedesignJob(d);
        if (d.status === 'done' || d.status === 'error') {
          if (redesignPollRef.current) { clearInterval(redesignPollRef.current); redesignPollRef.current = null; }
        }
      }).catch(() => {});
  }

  async function downloadRedesign() {
    setRedesignDlError(false);
    try {
      const res = await fetch(`${API}/api/curriculum/redesign/${programaId}/download`);
      if (!res.ok) { setRedesignDlError(true); return; }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = `rediseno_curricular_${programaId}.docx`; a.click();
      URL.revokeObjectURL(url);
    } catch { setRedesignDlError(true); }
  }

  function startPipeline() {
    setPipelineStatus('launching');
    fetch(`${API}/api/pipeline/run`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ program_id: programaId, steps: ['microcurriculos', 'matching'] }),
    })
      .then(r => r.json())
      .then((d: { job_id: string }) => {
        setPipelineStatus('queued');
        pollRef.current = setInterval(() => {
          fetch(`${API}/api/pipeline/status/${d.job_id}`)
            .then(r => r.json())
            .then((s: { status: string; current_step: string | null }) => {
              setPipelineStatus(s.status); setPipelineStep(s.current_step);
              if (s.status === 'done' || s.status === 'error') {
                if (pollRef.current) clearInterval(pollRef.current);
                if (s.status === 'done') setTimeout(() => window.location.reload(), 1500);
              }
            }).catch(() => {});
        }, 3000);
      })
      .catch(() => setPipelineStatus('error'));
  }
  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current); }, []);

  if (loading) return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', background: C.bg }}>
      <div style={{ textAlign: 'center' }}>
        <div className="mx-auto w-14 h-14 rounded-full border-4 border-blue-200 border-t-blue-900 animate-spin" style={{ marginBottom: 16 }} />
        <p style={{ fontSize: 13, fontWeight: 500, color: C.navy }}>Cargando observatorio…</p>
      </div>
    </div>
  );

  const d = summary!;
  const { totales, programas, top_matches, skill_matches } = d;
  const prog  = programas.find(p => p.id === programaId) ?? programas[0];
  const meta  = dynamicPrograms.find(p => p.id === programaId) ?? dynamicPrograms[0];
  const coberturaPct   = skills?.cobertura_pct ?? 0;
  const brechaPct      = skills ? 100 - coberturaPct : 0;
  // Use the backend-aggregated count over ALL matches (not the truncated top-30 sample).
  const empCompatibles = totales.empleos_compatibles ?? top_matches.filter(m => m.skills_en_comun.length > 0).length;
  const dataPobre      = totales.matches < 10 || totales.empleos_compatibles < 3;
  // skillsFailed evaluated first: a failed fetch with no FALLBACK_SKILLS entry
  // leaves skills===null; without this order that would yield null permanently.
  const sinMicrocurriculos = skills !== null && !skillsFailed && (skills.skills_programa?.length ?? 0) === 0;
  const veredicto: VeredictoOutput | null = skillsFailed ? {
    label: 'Evidencia limitada', color: '#6B7280', bg: '#F3F4F6',
    rule: 'Sin datos en vivo',
    threshold: 'Sin datos en vivo',
  } : sinMicrocurriculos ? {
    label: 'Evidencia limitada', color: '#6B7280', bg: '#F3F4F6',
    rule: 'Sin contenido curricular cargado',
    threshold: 'Sin contenido curricular cargado',
  } : skills === null ? null : veredictoPrograma({
    cobertura:     coberturaPct,
    criticas:      skills.brechas_criticas?.length ?? 0,
    evidenciaBaja: skills.evidencia_baja ?? false,
    dataPobre,
  });

  // Deduplicated market skills
  const skillsMercadoDeduped: SkillMercado[] = (() => {
    if (!skills) return [];
    const seen = new Map<string, SkillMercado>();
    for (const s of skills.skills_mercado) {
      if (isNoiseSkill(s.skill)) continue;
      const norm = normalizeSkill(s.skill);
      if (seen.has(norm)) seen.get(norm)!.frecuencia += s.frecuencia;
      else seen.set(norm, { ...s, skill: norm });
    }
    return Array.from(seen.values()).sort((a, b) => b.frecuencia - a.frecuencia);
  })();

  const viewProps: ViewProps = {
    summary: d, prog, meta, veredicto, coberturaPct, brechaPct, empCompatibles,
    skills, skillsMercadoDeduped, univ, totales, top_matches, skill_matches, dataPobre, programaId,
    redesignJob, redesignDlError, bp,
    onStartRedesign: startRedesign,
    onDownloadRedesign: downloadRedesign,
    onClearRedesign: () => { setRedesignJob(null); setRedesignDlError(false); },
  };

  const viewMap: Record<ViewId, React.ReactNode> = {
    resumen:         <ViewResumen         {...viewProps} />,
    mercado:         <ViewMercadoLaboral   {...viewProps} />,
    programa:        <ViewPrograma        {...viewProps} />,
    cobertura:       <ViewOfertaDemanda   {...viewProps} ofertaDemanda={ofertaDemanda} ofertaDemandaError={ofertaDemandaError} />,
    recomendaciones: <ViewRecomendaciones {...viewProps} />,
    contexto:        <ViewContexto        {...viewProps} />,
  };

  return (
    <div className="flex min-h-screen lg:h-screen lg:overflow-hidden" style={{ fontFamily: 'system-ui, -apple-system, sans-serif' }}>

      {/* Mobile: hamburger button (fixed, only visible <lg) */}
      <button
        className="lg:hidden fixed top-4 left-4 z-50 flex items-center justify-center w-10 h-10 rounded-lg shadow-lg"
        style={{ background: '#0B1730', border: 'none', cursor: 'pointer', color: '#fff' }}
        onClick={() => setSidebarOpen(o => !o)}
        aria-label={sidebarOpen ? 'Cerrar menú' : 'Abrir menú'}
        aria-expanded={sidebarOpen}
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
          <line x1="3" y1="6" x2="21" y2="6" />
          <line x1="3" y1="12" x2="21" y2="12" />
          <line x1="3" y1="18" x2="21" y2="18" />
        </svg>
      </button>

      {/* Mobile: backdrop overlay */}
      {sidebarOpen && (
        <div
          className="lg:hidden fixed inset-0 z-40"
          style={{ background: 'rgba(0,0,0,0.55)' }}
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* ── SIDEBAR ── */}
      <aside
        className={[
          'fixed lg:static inset-y-0 left-0 z-50',
          'flex-shrink-0 flex flex-col',
          'transition-transform duration-300 ease-in-out',
          sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0',
        ].join(' ')}
        style={{ width: 200, background: '#0B1730' }}
      >

        {/* Logo */}
        <div style={{ padding: '20px 16px 14px', flexShrink: 0 }}>
          <img src={unirLogoPng} alt="UNIR – Fundación Universitaria Internacional de La Rioja" style={{ maxWidth: 100, height: 'auto', display: 'block', marginBottom: 4 }} />
          <div style={{ fontSize: 7, fontWeight: 700, letterSpacing: '0.16em', textTransform: 'uppercase' as const, color: '#7B8AAE', marginBottom: 14 }}>
            Observatorio
          </div>

          {/* Nivel segmented control */}
          <div
            role="group"
            aria-label="Nivel académico"
            style={{ display: 'flex', borderRadius: 6, overflow: 'hidden', border: '1px solid rgba(255,255,255,0.15)', marginBottom: 8 }}
          >
            {(['especializacion', 'pregrado'] as NivelPrograma[]).map(n => {
              const active = nivel === n;
              return (
                <button
                  key={n}
                  role="radio"
                  aria-checked={active}
                  aria-label={n === 'especializacion' ? 'Especialización' : 'Pregrado'}
                  onClick={() => handleNivelChange(n)}
                  style={{
                    flex: 1,
                    padding: '5px 4px',
                    fontSize: 9,
                    fontWeight: active ? 700 : 400,
                    letterSpacing: '0.04em',
                    background: active ? 'rgba(99,102,241,0.35)' : 'transparent',
                    color: active ? '#fff' : 'rgba(255,255,255,0.45)',
                    border: 'none',
                    cursor: 'pointer',
                    transition: 'background 0.12s, color 0.12s',
                  }}
                >
                  {n === 'especializacion' ? 'Especialización' : 'Pregrado'}
                </button>
              );
            })}
          </div>

          {/* Program selector */}
          <div style={{ background: 'rgba(255,255,255,0.07)', border: '1px solid rgba(255,255,255,0.12)', borderRadius: 7, padding: '7px 10px' }}>
            <div style={{ fontSize: 8, fontWeight: 700, letterSpacing: '0.10em', textTransform: 'uppercase' as const, color: 'rgba(255,255,255,0.35)', marginBottom: 4 }}>Programa</div>
            <select
              value={programaId}
              aria-label="Seleccionar programa"
              onChange={e => { const id = Number(e.target.value); setProgramaId(id); setNivel(nivelForId(id)); }}
              style={{ background: 'transparent', border: 'none', color: '#fff', fontSize: 11, fontWeight: 600, cursor: 'pointer', outline: 'none', width: '100%' }}>
              {programasDelNivel.map(p => (
                <option key={p.id} value={p.id} style={{ color: '#111', background: '#fff' }}>{p.label}</option>
              ))}
            </select>
          </div>
        </div>

        <div style={{ height: 1, background: 'rgba(255,255,255,0.07)', margin: '0 10px 6px' }} />

        {/* Nav — icon + label */}
        <nav style={{ flex: 1, padding: '4px 8px' }}>
          {NAV_ITEMS.map(({ id, label, Icon }) => {
            const isActive = activeView === id;
            return (
              <button
                key={id}
                onClick={() => { setActiveView(id); setSidebarOpen(false); }}
                style={{
                  display: 'flex', alignItems: 'center', gap: 9,
                  width: '100%', padding: '9px 10px', marginBottom: 2, minHeight: 40,
                  background: isActive ? 'rgba(255,255,255,0.12)' : 'transparent',
                  border: 'none',
                  borderLeft: isActive ? '2px solid #6366f1' : '2px solid transparent',
                  borderRadius: 8,
                  cursor: 'pointer',
                  transition: 'background 0.12s',
                  textAlign: 'left' as const,
                }}>
                <Icon size={17} color={isActive ? '#FFFFFF' : '#8B9AC0'} />
                <span style={{ fontSize: 12, fontWeight: isActive ? 600 : 400, color: isActive ? '#FFFFFF' : '#8B9AC0' }}>{label}</span>
              </button>
            );
          })}
        </nav>

        {/* Bottom */}
        <div style={{ padding: '10px 12px 16px', borderTop: '1px solid rgba(255,255,255,0.07)', flexShrink: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
            <span style={{ fontSize: 9, color: 'rgba(255,255,255,0.28)' }}>Run #{d.run_id} · {d.fecha}</span>
            <span style={{ fontSize: 8, fontWeight: 800, letterSpacing: '0.10em', textTransform: 'uppercase' as const, color: 'rgba(255,255,255,0.45)', border: '1px solid rgba(255,255,255,0.25)', borderRadius: 20, padding: '2px 6px' }}>Beta</span>
          </div>
          {isFallback && <p style={{ fontSize: 9, color: C.gold, margin: '0 0 8px', fontWeight: 600 }}>⚠ Datos de referencia</p>}
          <div style={{ position: 'relative' }}>
            <button
              onClick={() => setPipelineLogOpen(o => !o)}
              style={{ width: '100%', background: 'rgba(255,255,255,0.06)', border: '1px solid rgba(255,255,255,0.12)', borderRadius: 6, color: 'rgba(255,255,255,0.50)', fontSize: 10, fontWeight: 600, cursor: 'pointer', padding: '6px 8px', display: 'flex', alignItems: 'center', gap: 5 }}>
              <span style={{ fontSize: 12 }}>↻</span> Actualizar datos
            </button>
            {pipelineLogOpen && (
              <div style={{ position: 'absolute', bottom: 40, left: 0, right: 0, background: '#0a3d8f', border: '1px solid rgba(255,255,255,0.15)', borderRadius: 10, padding: '12px 14px', boxShadow: '0 -8px 24px rgba(0,0,0,0.35)', zIndex: 50 }}>
                <p style={{ fontSize: 11, color: '#86efac', marginBottom: 6, fontWeight: 700 }}>Último análisis: {d.fecha}</p>
                <p style={{ fontSize: 10, color: 'rgba(255,255,255,0.55)', lineHeight: 1.5, margin: '0 0 8px' }}>
                  Matching corre automáticamente cada noche vía GitHub Actions.
                </p>
                {pipelineStatus !== 'idle' && (
                  <p style={{ fontSize: 10, color: '#fff', margin: '0 0 8px' }}>
                    {pipelineStatus === 'queued'  && '⏳ Iniciando…'}
                    {pipelineStatus === 'running' && `⚙ ${pipelineStep ?? '…'}`}
                    {pipelineStatus === 'done'    && '✓ Listo'}
                    {pipelineStatus === 'error'   && '⚠ Error'}
                  </p>
                )}
                <button
                  onClick={() => { startPipeline(); setPipelineLogOpen(false); }}
                  disabled={pipelineStatus === 'running' || pipelineStatus === 'queued'}
                  style={{ width: '100%', background: 'rgba(255,255,255,0.12)', color: '#fff', border: '1px solid rgba(255,255,255,0.2)', borderRadius: 6, fontSize: 10, fontWeight: 700, cursor: 'pointer', padding: '5px' }}>
                  {pipelineStatus === 'running' || pipelineStatus === 'queued' ? 'En proceso…' : '▶ Ejecutar análisis'}
                </button>
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* ── MAIN ── */}
      <main className="flex-1 min-w-0 lg:overflow-y-auto pt-14 lg:pt-0" style={{ background: C.bg }}>
        {viewMap[activeView]}
      </main>
    </div>
  );
}
