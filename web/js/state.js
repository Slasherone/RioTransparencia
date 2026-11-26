/**
 * Estado global de filtros: competência e conjunto de folha.
 * Persistido em sessionStorage e refletido na URL (hash query).
 */

import { escapeHtml } from './utils.js';

const STORAGE_KEY = 'rio:filtros:v1';

export const CONJUNTOS = [
  {
    id: 'folha_mensal@1',
    label: 'Folha mensal',
    short: 'Folha mensal',
    descricao: 'Apenas TIPO_FOLHA = NORMAL',
    status: 'aprovado',
  },
  {
    id: 'complementos@1',
    label: 'Complementos e eventos',
    short: 'Complementos',
    descricao: 'TIPO_FOLHA ≠ NORMAL (partição por exclusão)',
    status: 'proposto',
  },
];

export const DEFAULT_CONJUNTO = CONJUNTOS[0].id;

let filtros = {
  competencia: '',
  conjunto: DEFAULT_CONJUNTO,
};

const listeners = new Set();

function safeParse(raw) {
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

function persist() {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(filtros));
  } catch {
    /* sessionStorage indisponível: a aplicação continua funcionando. */
  }
}

function load() {
  try {
    const saved = safeParse(sessionStorage.getItem(STORAGE_KEY));
    if (!saved) return;
    if (typeof saved.competencia === 'string') filtros.competencia = saved.competencia;
    if (CONJUNTOS.some((c) => c.id === saved.conjunto)) filtros.conjunto = saved.conjunto;
  } catch {
    /* ignora armazenamento indisponível */
  }
}
load();

export function getFilters() {
  return { ...filtros };
}

export function conjuntoInfo(id = filtros.conjunto) {
  return CONJUNTOS.find((item) => item.id === id) ?? CONJUNTOS[0];
}

export function subscribeFilters(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function notify() {
  const snapshot = getFilters();
  for (const fn of listeners) {
    try {
      fn(snapshot);
    } catch {
      /* um listener com defeito não deve derrubar a interface */
    }
  }
}

export function setFilters(patch, { persist: shouldPersist = true, notify: shouldNotify = true } = {}) {
  let changed = false;
  if (Object.prototype.hasOwnProperty.call(patch, 'competencia')) {
    const next = String(patch.competencia ?? '');
    if (next !== filtros.competencia) {
      filtros.competencia = next;
      changed = true;
    }
  }
  if (Object.prototype.hasOwnProperty.call(patch, 'conjunto')) {
    const next = CONJUNTOS.some((c) => c.id === patch.conjunto) ? patch.conjunto : DEFAULT_CONJUNTO;
    if (next !== filtros.conjunto) {
      filtros.conjunto = next;
      changed = true;
    }
  }
  if (changed && shouldPersist) persist();
  if (changed && shouldNotify) notify();
  return changed;
}

export function setDefaultCompetencia(competencia) {
  if (!competencia) return false;
  if (filtros.competencia) return false;
  return setFilters({ competencia });
}

export function resetFilters({ competencia = '' } = {}) {
  setFilters({ competencia, conjunto: DEFAULT_CONJUNTO });
}

function currentRoute() {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const path = raw.split('?')[0];
  return path || 'visao-geral';
}

export function filtersQuery() {
  const params = new URLSearchParams();
  if (filtros.competencia) params.set('competencia', filtros.competencia);
  params.set('conjunto', filtros.conjunto);
  return params.toString();
}

export function routeHref(route, extraQuery = '') {
  const base = `#/${route}`;
  const query = [filtersQuery(), extraQuery].filter(Boolean).join('&');
  return query ? `${base}?${query}` : base;
}

/** Atualiza a URL sem criar entrada no histórico (replaceState). */
export function syncUrl(route = currentRoute(), extraQuery = '') {
  const href = routeHref(route, extraQuery);
  const next = `${window.location.pathname}${window.location.search}${href}`;
  window.history.replaceState(null, '', next);
}

/**
 * Reflete parâmetros próprios de uma tela (ex.: método de anomalia) na URL,
 * preservando competência/conjunto, sem disparar nova renderização.
 * Nenhum identificador pessoal deve ser persistido por aqui.
 */
export function updateRouteQuery(route = currentRoute(), params = {}) {
  const extra = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === '') continue;
    extra.set(key, String(value));
  }
  const href = routeHref(route, extra.toString());
  const next = `${window.location.pathname}${window.location.search}${href}`;
  window.history.replaceState(null, '', next);
}

/**
 * Lê competência/conjunto da query do hash. Retorna o que mudou.
 * A URL é a fonte da verdade quando traz parâmetros explícitos.
 */
export function applyFiltersFromParams(params) {
  if (!params) return false;
  const patch = {};
  const competencia = params.get('competencia');
  const conjunto = params.get('conjunto');
  if (competencia && /^\d{6}$/.test(competencia)) patch.competencia = competencia;
  if (conjunto && CONJUNTOS.some((c) => c.id === conjunto)) patch.conjunto = conjunto;
  if (!Object.keys(patch).length) return false;
  return setFilters(patch);
}

export function activeFilterChips({ removable = true } = {}) {
  const chips = [];
  if (filtros.competencia) {
    chips.push({
      key: 'competencia',
      variant: 'accent',
      label: 'Competência',
      value: filtros.competencia,
    });
  }
  const conjunto = conjuntoInfo();
  chips.push({
    key: 'conjunto',
    variant: conjunto.status === 'aprovado' ? 'ok' : 'warn',
    label: 'Conjunto',
    value: conjunto.short,
  });

  return chips
    .map((chip) => {
      const remove = removable
        ? `<button type="button" data-remove-filter="${chip.key}" aria-label="Remover filtro ${escapeHtml(chip.label)}">
             <svg class="icon icon-xs" aria-hidden="true"><use href="#i-close"></use></svg>
           </button>`
        : '';
      return `<span class="chip chip-${chip.variant}" title="${escapeHtml(`${chip.label}: ${chip.value}`)}">
        <span>${escapeHtml(chip.label)}</span>
        <span class="mono">${escapeHtml(chip.value)}</span>
        ${remove}
      </span>`;
    })
    .join('');
}
