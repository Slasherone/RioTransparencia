/**
 * Estado global de filtros: competência, conjunto de folha e área.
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

/**
 * Recortes de área disponíveis. `api` é o valor aceito pelos endpoints
 * analíticos (rótulo definido pelo backend); `todas` significa "sem filtro"
 * e nunca é enviado. `inferida` marca recortes que dependem de classificação
 * inferida (D053) e precisam de sinalização explícita na interface.
 */
export const AREAS = [
  { id: 'todas', label: 'Todas as áreas', api: null, variant: 'muted' },
  {
    id: 'saude',
    label: 'Saúde',
    api: 'Saúde',
    variant: 'warn',
    inferida: true,
    nota: 'Inclui classificação inferida dos prefixos S e FUNPREVI não nominados.',
  },
  {
    id: 'educacao',
    label: 'Educação',
    api: 'Educação',
    variant: 'warn',
    inferida: true,
    nota: 'Inclui classificação inferida do prefixo E (rede escolar).',
  },
  { id: 'administracao', label: 'Administração', api: 'Administração', variant: 'info' },
  { id: 'outros', label: 'Outros', api: 'Outros', variant: 'neutral' },
  {
    id: 'nao_classificado',
    label: 'Não classificado',
    api: 'Não classificado',
    variant: 'danger',
    nota: 'Unidades sem evidência documental suficiente para atribuir área. Não é uma área oficial.',
  },
];

export const DEFAULT_AREA = AREAS[0].id;

/**
 * Rotas em que o recorte de área tem efeito real: todas consultam endpoints
 * que aceitam `area` (resumo, série, ranking ou supersalários). Nas demais, o
 * seletor é desabilitado com explicação — nunca ignorado em silêncio.
 */
export const AREA_ROUTES = new Set([
  'visao-geral',
  'remuneracoes',
  'rankings',
  'concentracao',
  'supersalarios',
]);

let filtros = {
  competencia: '',
  conjunto: DEFAULT_CONJUNTO,
  area: DEFAULT_AREA,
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
    if (AREAS.some((a) => a.id === saved.area)) filtros.area = saved.area;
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

export function areaInfo(id = filtros.area) {
  return AREAS.find((item) => item.id === id) ?? AREAS[0];
}

/** Valor enviado à API; string vazia quando o recorte é "todas as áreas". */
export function areaApiValue(id = filtros.area) {
  return areaInfo(id).api ?? '';
}

/** Normaliza slug, rótulo acentuado ou vazio para o id interno da área. */
export function normalizeArea(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return DEFAULT_AREA;
  const lower = raw.toLowerCase();
  const found = AREAS.find(
    (item) => item.id === lower || item.label.toLowerCase() === lower || (item.api && item.api.toLowerCase() === lower),
  );
  return found?.id ?? DEFAULT_AREA;
}

export function routeSupportsArea(route) {
  return AREA_ROUTES.has(route);
}

/** Chip do recorte ativo, com variante que distingue fato, inferência e não classificado. */
export function areaChipHtml(id = filtros.area) {
  const info = areaInfo(id);
  if (info.id === DEFAULT_AREA) return '';
  const icon = info.inferida ? '~' : info.id === 'nao_classificado' ? '?' : '';
  const title = info.nota ?? `${info.label} — recorte definido pelo mapeamento_ua@1, não oficial.`;
  return `<span class="chip chip-${info.variant}" title="${escapeHtml(title)}">
    <span>Área</span>
    <span class="mono">${escapeHtml(info.label)}${icon ? ` ${icon}` : ''}</span>
  </span>`;
}

/** Badge de inferência ou explicação do não classificado, ao lado do filtro. */
export function areaNoticeHtml(id = filtros.area) {
  const info = areaInfo(id);
  if (info.inferida) {
    return `<span class="area-notice area-notice-warn" data-area-notice>
      ${escapeHtml('inclui classificação inferida (S/E)')}
    </span>`;
  }
  if (info.id === 'nao_classificado') {
    return `<span class="area-notice area-notice-danger" data-area-notice>
      ${escapeHtml('unidades sem evidência documental')}
    </span>`;
  }
  return '';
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
  if (Object.prototype.hasOwnProperty.call(patch, 'area')) {
    const next = normalizeArea(patch.area);
    if (next !== filtros.area) {
      filtros.area = next;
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
  setFilters({ competencia, conjunto: DEFAULT_CONJUNTO, area: DEFAULT_AREA });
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
  if (filtros.area !== DEFAULT_AREA) params.set('area', filtros.area);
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
  const area = params.get('area');
  if (competencia && /^\d{6}$/.test(competencia)) patch.competencia = competencia;
  if (conjunto && CONJUNTOS.some((c) => c.id === conjunto)) patch.conjunto = conjunto;
  if (area) patch.area = normalizeArea(area);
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
  const area = areaInfo();
  if (area.id !== DEFAULT_AREA) {
    const aplicavel = AREA_ROUTES.has(currentRoute());
    chips.push({
      key: 'area',
      variant: aplicavel ? area.variant : 'muted',
      label: 'Área',
      value: `${area.inferida ? `${area.label} (inferida)` : area.label}${aplicavel ? '' : ' (inativo nesta tela)'}`,
    });
  }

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
