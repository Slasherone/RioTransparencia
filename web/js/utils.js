/**
 * Formatação e utilidades de apresentação.
 * Regra do projeto: o navegador apenas formata. Nenhum cálculo financeiro é
 * feito aqui — somas, médias, percentis e índices vêm prontos da API.
 */

const MONTHS = [
  'jan', 'fev', 'mar', 'abr', 'mai', 'jun',
  'jul', 'ago', 'set', 'out', 'nov', 'dez',
];

const nfInt = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf3 = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
const nfCur = new Intl.NumberFormat('pt-BR', {
  style: 'currency',
  currency: 'BRL',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});
const dateTimeFmt = new Intl.DateTimeFormat('pt-BR', {
  day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
});
const dateFmt = new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' });

export function nInt(value) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  return Number.isFinite(n) ? nfInt.format(n) : '—';
}

export function nDec(value, digits = 1) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (digits === 1) return nf1.format(n);
  if (digits === 2) return nf2.format(n);
  return nf3.format(n);
}

export function money(value) {
  if (value === null || value === undefined || value === '') return '—';
  const n = typeof value === 'string' ? Number(value.replace(',', '.')) : Number(value);
  return Number.isFinite(n) ? nfCur.format(n) : '—';
}

/** Percentual. Aceita fração (0–1) ou ponto percentual (>1). */
export function pct(value, digits = 1) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  const points = Math.abs(n) <= 1 ? n * 100 : n;
  return `${nDec(points, digits)}%`;
}

/** Percentual "puro", para valores já em pontos percentuais. */
export function pctPoints(value, digits = 2) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  return Number.isFinite(n) ? `${nDec(n, digits)}%` : '—';
}

export function gini(value) {
  if (value === null || value === undefined || value === '') return '—';
  const n = Number(value);
  return Number.isFinite(n) ? nf3.format(n) : '—';
}

export function bytes(value) {
  if (value === null || value === undefined) return '—';
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (n < 1024) return `${nInt(n)} B`;
  const units = [
    { limit: 1024 ** 4, label: 'TB' },
    { limit: 1024 ** 3, label: 'GB' },
    { limit: 1024 ** 2, label: 'MB' },
    { limit: 1024, label: 'KB' },
  ];
  for (const unit of units) {
    if (n >= unit.limit) return `${nDec(n / unit.limit, 1)} ${unit.label}`;
  }
  return `${nInt(n)} B`;
}

export function bytesDetailed(value) {
  if (value === null || value === undefined) return '—';
  return `${nInt(value)} bytes`;
}

function toDate(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function dateTime(value) {
  const d = toDate(value);
  return d ? dateTimeFmt.format(d) : '—';
}

export function dateOnly(value) {
  // Datas puras (AAAA-MM-DD) são formatadas sem passar por Date: o parser
  // interpreta como UTC e, em fusos negativos, exibiria o dia anterior.
  const raw = String(value ?? '');
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
  if (match) return `${match[3]}/${match[2]}/${match[1]}`;
  const d = toDate(value);
  return d ? dateFmt.format(d) : '—';
}

export function isoTitle(value) {
  if (!value) return '';
  return String(value);
}

/** Rótulo curto de competência: 202610 → out/2026 */
export function competenciaLabel(competencia) {
  const raw = String(competencia ?? '');
  if (!/^\d{6}$/.test(raw)) return raw || '—';
  const year = raw.slice(0, 4);
  const month = Number(raw.slice(4, 6));
  const name = MONTHS[month - 1] ?? '?';
  return `${name}/${year}`;
}

export function competenciaFull(competencia) {
  const raw = String(competencia ?? '');
  if (!/^\d{6}$/.test(raw)) return raw || '—';
  return `${competenciaLabel(raw)} · ${raw}`;
}

/** Desloca uma competência AAAAMM em `delta` meses (sem usar Date/timezone). */
export function shiftCompetencia(competencia, delta) {
  const raw = String(competencia ?? '');
  if (!/^\d{6}$/.test(raw)) return '';
  let year = Number(raw.slice(0, 4));
  let monthIndex = Number(raw.slice(4, 6)) - 1 + Number(delta);
  year += Math.floor(monthIndex / 12);
  monthIndex = ((monthIndex % 12) + 12) % 12;
  return `${year}${String(monthIndex + 1).padStart(2, '0')}`;
}

/** Converte fração (0–1) ou ponto percentual em número de eixo 0–100. */
export function toPercentPoints(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.abs(n) <= 1 ? n * 100 : n;
}

/** Competências disponíveis até `ate`, em ordem crescente (fallback de 25 meses). */
export function monthRangeOptions(competencias, ate) {
  const lista = [...new Set(
    (Array.isArray(competencias) ? competencias : [])
      .map((item) => (typeof item === 'string' ? item : item?.competencia))
      .filter((item) => /^\d{6}$/.test(String(item ?? ''))),
  )].sort();
  const filtradas = lista.filter((item) => item <= ate);
  if (filtradas.length) return filtradas;
  return Array.from({ length: 25 }, (_, index) => shiftCompetencia(ate, -index)).reverse();
}

export function competenciaRange(min, max) {
  if (!min || !max) return '—';
  if (min === max) return competenciaLabel(min);
  return `${competenciaLabel(min)} — ${competenciaLabel(max)}`;
}

export function duration(start, end) {
  const a = toDate(start);
  const b = toDate(end);
  if (!a || !b) return '—';
  const ms = b.getTime() - a.getTime();
  if (ms < 0) return '—';
  if (ms < 1000) return `${nInt(ms)} ms`;
  if (ms < 60_000) return `${nDec(ms / 1000, 1)} s`;
  const min = Math.floor(ms / 60_000);
  const sec = Math.round((ms % 60_000) / 1000);
  if (min < 60) return sec ? `${min} min ${sec} s` : `${min} min`;
  const hours = Math.floor(min / 60);
  return `${hours} h ${min % 60} min`;
}

export function truncate(text, max = 90) {
  const s = String(text ?? '');
  if (s.length <= max) return s;
  return `${s.slice(0, max - 1)}…`;
}

export function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

export function escapeAttr(value) {
  return escapeHtml(value).replaceAll('`', '&#96;');
}

export function plural(n, singular, pluralForm) {
  return Number(n) === 1 ? singular : pluralForm;
}

export function sortCompetenciasDesc(a, b) {
  return String(b?.competencia ?? b).localeCompare(String(a?.competencia ?? a));
}

export function debounce(fn, wait = 180) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

export function isReducedMotion() {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
}

/** Converte um valor monetário textual da API sem alterar o valor. */
export function asNumber(value) {
  if (typeof value === 'number') return value;
  if (typeof value !== 'string' || value.trim() === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}
