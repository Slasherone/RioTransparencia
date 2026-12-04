import { api } from './api.js';
import {
  activeFilterChips,
  applyFiltersFromParams,
  AREAS,
  areaInfo,
  areaNoticeHtml,
  CONJUNTOS,
  getFilters,
  resetFilters,
  routeHref,
  routeSupportsArea,
  setFilters,
  subscribeFilters,
  syncUrl,
} from './state.js';
import {
  closeDrawer,
  errorStateHtml,
  icon,
  loadingInlineHtml,
  pageHeader,
  showToast,
} from './ui.js';
import { competenciaLabel, dateTime, escapeHtml, nInt } from './utils.js';

const ROUTES = {
  'visao-geral': {
    label: 'Visão geral',
    group: 'Panorama da base',
    icon: 'grid',
    load: () => import('./views/visao-geral.js'),
  },
  competencias: {
    label: 'Competências',
    group: 'Panorama da base',
    icon: 'database',
    load: () => import('./views/competencias.js'),
  },
  atualizacoes: {
    label: 'Atualizações',
    group: 'Panorama da base',
    icon: 'refresh',
    load: () => import('./views/atualizacoes.js'),
  },
  qualidade: {
    label: 'Qualidade',
    group: 'Panorama da base',
    icon: 'shield',
    load: () => import('./views/qualidade.js'),
  },
  etl: {
    label: 'Auditoria ETL',
    group: 'Panorama da base',
    icon: 'activity',
    load: () => import('./views/etl.js'),
  },
  remuneracoes: {
    label: 'Remunerações',
    group: 'Análise',
    icon: 'wallet',
    beta: true,
    load: () => import('./views/remuneracoes.js'),
  },
  orgaos: {
    label: 'Órgãos e áreas',
    group: 'Análise',
    icon: 'layers',
    beta: true,
    load: () => import('./views/orgaos.js'),
  },
  rankings: {
    label: 'Rankings',
    group: 'Análise',
    icon: 'trophy',
    beta: true,
    load: () => import('./views/rankings.js'),
  },
  distribuicao: {
    label: 'Distribuição',
    group: 'Análise',
    icon: 'bars',
    beta: true,
    load: () => import('./views/distribuicao.js'),
  },
  concentracao: {
    label: 'Concentração',
    group: 'Análise',
    icon: 'scale',
    beta: true,
    load: () => import('./views/concentracao.js'),
  },
  composicao: {
    label: 'Composição',
    group: 'Análise',
    icon: 'pie',
    beta: true,
    load: () => import('./views/composicao.js'),
  },
  supersalarios: {
    label: 'Supersalários',
    group: 'Análise',
    icon: 'coins',
    beta: true,
    load: () => import('./views/supersalarios.js'),
  },
  anomalias: {
    label: 'Anomalias',
    group: 'Análise',
    icon: 'activity',
    beta: true,
    load: () => import('./views/anomalias.js'),
  },
  teto: {
    label: 'Teto constitucional',
    group: 'Análise',
    icon: 'shield',
    beta: true,
    load: () => import('./views/teto.js'),
  },
  perfil: {
    label: 'Perfil individual',
    group: 'Indivíduo',
    icon: 'users',
    beta: true,
    load: () => import('./views/perfil.js'),
  },
  comparacoes: {
    label: 'Comparações',
    group: 'Indivíduo',
    icon: 'scale',
    beta: true,
    load: () => import('./views/comparacoes.js'),
  },
  investigacoes: {
    label: 'Investigações',
    group: 'Investigação',
    icon: 'shield',
    load: () => import('./views/investigacoes.js'),
  },
  monitoramento: {
    label: 'Monitoramento',
    group: 'Investigação',
    icon: 'activity',
    load: () => import('./views/monitoramento.js'),
  },
  central: {
    label: 'Central de Inteligência',
    group: 'Investigação',
    icon: 'shield',
    load: () => import('./views/central.js'),
  },
  copilot: {
    label: 'Rio Copilot',
    group: 'Investigação',
    icon: 'activity',
    load: () => import('./views/copilot.js'),
  },
  metodologia: {
    label: 'Metodologia',
    group: 'Referência',
    icon: 'book',
    load: () => import('./views/metodologia.js'),
  },
  indicadores: {
    label: 'Indicadores',
    group: 'Referência',
    icon: 'book',
    load: () => import('./views/indicadores.js'),
  },
  dicionario: {
    label: 'Dicionário de dados',
    group: 'Referência',
    icon: 'layers',
    load: () => import('./views/dicionario.js'),
  },
  linhagem: {
    label: 'Linhagem',
    group: 'Referência',
    icon: 'layers',
    load: () => import('./views/linhagem.js'),
  },
  exportacoes: {
    label: 'Exportações',
    group: 'Referência',
    icon: 'download',
    load: () => import('./views/exportacoes.js'),
  },
};

const NAV_GROUPS = [
  { label: 'Panorama da base', items: ['visao-geral', 'competencias', 'atualizacoes', 'qualidade', 'etl'] },
  {
    label: 'Análise',
    items: [
      'remuneracoes',
      'orgaos',
      'rankings',
      'distribuicao',
      'concentracao',
      'composicao',
      'supersalarios',
      'anomalias',
      'teto',
    ],
  },
  { label: 'Indivíduo', items: ['perfil', 'comparacoes'] },
  { label: 'Investigação', items: ['monitoramento', 'central', 'investigacoes', 'copilot'] },
  { label: 'Referência', items: ['metodologia', 'indicadores', 'dicionario', 'linhagem', 'exportacoes'] },
];

const main = document.getElementById('main');
const nav = document.getElementById('nav');
const menuToggle = document.getElementById('menu-toggle');
const scrim = document.getElementById('scrim');
const baseStateEl = document.getElementById('base-state');
const lastUpdateEl = document.getElementById('last-update');
const crumbPage = document.getElementById('crumb-page');
const crumbGroup = document.querySelector('.crumb-group');
const competenciaSelect = document.getElementById('filtro-competencia');
const conjuntoSelect = document.getElementById('filtro-conjunto');
const areaSelect = document.getElementById('filtro-area');
const areaHelp = document.getElementById('filtro-area-help');
const areaBadgeSlot = document.getElementById('filtro-area-badge');
const resetButton = document.getElementById('filtro-reset');
const activeFiltersEl = document.getElementById('active-filters');

let cleanupView = null;
let renderToken = 0;
let competenciasCache = [];
let startupToastShown = false;

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [pathPart, queryPart = ''] = raw.split('?');
  return {
    route: pathPart || 'visao-geral',
    params: new URLSearchParams(queryPart),
  };
}

function currentRouteId() {
  return parseHash().route;
}

/** Parâmetros próprios da tela (ex.: método/limiar) que não são filtros globais. */
function currentExtraQuery() {
  const { params } = parseHash();
  const extra = new URLSearchParams(params);
  extra.delete('competencia');
  extra.delete('conjunto');
  extra.delete('area');
  return extra.toString();
}

function latestCompetencia() {
  if (!competenciasCache.length) return '';
  return competenciasCache
    .map((item) => item.competencia)
    .filter(Boolean)
    .sort()
    .at(-1) ?? '';
}

/** Corrige competência inexistente (URL/sessão) para a mais recente disponível. */
function ensureValidCompetencia() {
  const filters = getFilters();
  if (!filters.competencia || !competenciasCache.length) return false;
  if (competenciasCache.some((item) => item.competencia === filters.competencia)) return false;
  const latest = latestCompetencia();
  if (!latest) return false;
  setFilters({ competencia: latest });
  showToast(
    `Competência ${filters.competencia} não está na base local. Aplicando ${latest}.`,
    { type: 'warn', timeout: 6000 },
  );
  return true;
}

/* --------------------------------------------------------------------------
   Navegação
   -------------------------------------------------------------------------- */
function buildNav() {
  if (!nav) return;
  nav.innerHTML = NAV_GROUPS.map((group) => `<div class="nav-group">
    <div class="nav-group-label">${escapeHtml(group.label)}</div>
    ${group.items.map((id) => {
      const route = ROUTES[id];
      if (!route) return '';
      const beta = route.beta ? '<span class="nav-tag">beta</span>' : '';
      return `<a class="nav-link" href="${routeHref(id)}" data-nav="${id}">
        ${icon(route.icon)}
        <span>${escapeHtml(route.label)}</span>
        ${beta}
      </a>`;
    }).join('')}
  </div>`).join('');
}

function updateNav(activeId) {
  document.querySelectorAll('.nav-link[data-nav]').forEach((link) => {
    if (link.dataset.nav === activeId) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
}

function navigate(routeId) {
  closeSidebar();
  const href = routeHref(routeId);
  if (window.location.hash === href) {
    renderRoute({ focus: true });
    return;
  }
  window.location.hash = href;
}

/* --------------------------------------------------------------------------
   Sidebar móvel
   -------------------------------------------------------------------------- */
function setSidebar(open) {
  document.body.classList.toggle('sidebar-open', open);
  if (menuToggle) menuToggle.setAttribute('aria-expanded', String(open));
  if (scrim) {
    if (open) {
      scrim.hidden = false;
      requestAnimationFrame(() => scrim.classList.add('is-open'));
    } else {
      scrim.classList.remove('is-open');
      setTimeout(() => {
        if (!document.body.classList.contains('sidebar-open')) scrim.hidden = true;
      }, 220);
    }
  }
  if (open) {
    const firstLink = nav?.querySelector('.nav-link');
    setTimeout(() => firstLink?.focus({ preventScroll: true }), 120);
  }
}

function closeSidebar() {
  if (document.body.classList.contains('sidebar-open')) setSidebar(false);
}

/* --------------------------------------------------------------------------
   Filtros globais
   -------------------------------------------------------------------------- */
function buildConjuntoOptions() {
  if (!conjuntoSelect) return;
  conjuntoSelect.innerHTML = CONJUNTOS.map((conjunto) => {
    const short = conjunto.id === 'folha_mensal@1' ? 'Folha mensal · NORMAL' : 'Complementos · ≠ NORMAL';
    const suffix = conjunto.status === 'aprovado' ? '' : ' (proposto)';
    return `<option value="${conjunto.id}" title="${conjunto.label} — ${conjunto.descricao}">${short}${suffix}</option>`;
  }).join('');
}

function buildCompetenciaOptions() {
  if (!competenciaSelect) return;
  if (!competenciasCache.length) {
    competenciaSelect.innerHTML = '<option value="">Indisponível</option>';
    competenciaSelect.disabled = true;
    return;
  }
  const ordered = [...competenciasCache].sort((a, b) => String(b.competencia).localeCompare(String(a.competencia)));
  competenciaSelect.innerHTML = ordered
    .map((item) => `<option value="${item.competencia}">${item.competencia} · ${competenciaLabel(item.competencia)}</option>`)
    .join('');
  competenciaSelect.disabled = false;
}

function buildAreaOptions() {
  if (!areaSelect) return;
  areaSelect.innerHTML = AREAS.map((area) => {
    const suffix = area.inferida ? ' (inclui inferência)' : '';
    return `<option value="${area.id}" title="${escapeHtml(area.nota ?? area.label)}">${escapeHtml(area.label + suffix)}</option>`;
  }).join('');
}

/**
 * Habilita o seletor apenas onde o recorte de área é efetivamente consultado.
 * Nas demais telas o valor permanece visível, porém desabilitado e explicado.
 */
function syncAreaControl(route = currentRouteId()) {
  if (!areaSelect) return;
  const filters = getFilters();
  const info = areaInfo(filters.area);
  const supported = routeSupportsArea(route);
  areaSelect.value = filters.area;
  areaSelect.disabled = !supported;
  areaSelect.setAttribute('aria-disabled', String(!supported));

  if (areaHelp) {
    if (supported) {
      areaHelp.textContent = info.id === 'todas'
        ? 'Disponível para os módulos de remuneração, ranking, supersalários e visão geral.'
        : `${info.nota ?? 'Recorte definido pelo mapeamento_ua@1.'} Aplicado apenas onde o endpoint aceita área.`;
      areaHelp.classList.remove('field-help-muted');
    } else {
      const extra = route === 'orgaos'
        ? ' A tela Órgãos e áreas já apresenta o detalhamento de todas as áreas.'
        : '';
      areaHelp.textContent = `Não se aplica a esta tela: disponível para os módulos de remuneração, ranking e supersalários.${extra}`;
      areaHelp.classList.add('field-help-muted');
    }
  }

  if (areaBadgeSlot) {
    const notice = supported ? areaNoticeHtml(filters.area) : '';
    areaBadgeSlot.innerHTML = notice;
  }
}

function syncFilterUi() {
  const filters = getFilters();
  if (competenciaSelect && filters.competencia) competenciaSelect.value = filters.competencia;
  if (conjuntoSelect) conjuntoSelect.value = filters.conjunto;
  syncAreaControl();
  if (activeFiltersEl) activeFiltersEl.innerHTML = activeFilterChips({ removable: false });
}

function applyFilterChange(patch, { message = '' } = {}) {
  const changed = setFilters(patch);
  if (!changed) {
    syncFilterUi();
    return;
  }
  syncUrl(currentRouteId(), currentExtraQuery());
  syncFilterUi();
  if (message) showToast(message, { type: 'ok', timeout: 3500 });
  renderRoute({ focus: false });
}

async function loadCompetencias() {
  try {
    const response = await api.getCompetencias();
    competenciasCache = Array.isArray(response?.competencias) ? response.competencias : [];
    buildCompetenciaOptions();

    const filters = getFilters();
    const latest = latestCompetencia();
    if (!latest) return;

    const exists = competenciasCache.some((item) => item.competencia === filters.competencia);
    if (!exists && filters.competencia) {
      setFilters({ competencia: latest });
      showToast(
        `Competência ${filters.competencia} não está na base local. Aplicando ${latest}.`,
        { type: 'warn', timeout: 6000 },
      );
    } else if (!filters.competencia) {
      setFilters({ competencia: latest });
    }
  } catch (error) {
    competenciasCache = [];
    buildCompetenciaOptions();
    if (!startupToastShown) {
      startupToastShown = true;
      showToast(error.message, { type: 'danger', timeout: 10000 });
    }
  }
}

/* --------------------------------------------------------------------------
   Estado da base no cabeçalho
   -------------------------------------------------------------------------- */
async function refreshBaseState() {
  if (!baseStateEl) return;
  try {
    const base = await api.getBaseResumo();
    const falhas = Number(base.n_competencias_integridade_falha ?? 0);
    const dotClass = falhas > 0 ? 'dot-warn' : 'dot-ok';
    const texto = falhas > 0
      ? `${nInt(falhas)} ${falhas === 1 ? 'falha de integridade' : 'falhas de integridade'}`
      : 'Base íntegra';
    baseStateEl.innerHTML = `<span class="dot ${dotClass}" aria-hidden="true"></span>
      <span class="base-state-text">${escapeHtml(texto)}</span>
      <span class="base-state-detail">· ${nInt(base.n_competencias)} competências</span>`;
    if (lastUpdateEl) {
      lastUpdateEl.title = base.ultima_coleta_sucesso
        ? `Última coleta bem-sucedida: ${base.ultima_coleta_sucesso}`
        : 'Nenhuma coleta bem-sucedida registrada';
      lastUpdateEl.innerHTML = `${icon('clock', 'icon icon-sm')}
        <span>Última coleta ${dateTime(base.ultima_coleta_sucesso)}</span>`;
    }
    const avisos = Array.isArray(base.avisos) ? base.avisos : [];
    if (avisos.length) {
      showToast(`A API retornou ${avisos.length} aviso(s) sobre a base. Veja em Qualidade.`, { type: 'warn' });
    }
  } catch (error) {
    baseStateEl.innerHTML = `<span class="dot dot-danger" aria-hidden="true"></span>
      <span class="base-state-text">API indisponível</span>`;
    if (lastUpdateEl) {
      lastUpdateEl.title = 'Não foi possível consultar a API local';
      lastUpdateEl.innerHTML = `${icon('alert', 'icon icon-sm')}<span>Sem conexão</span>`;
    }
    if (!startupToastShown) {
      startupToastShown = true;
      showToast(error.message, { type: 'danger', timeout: 10000 });
    }
  }
}

/* --------------------------------------------------------------------------
   Roteamento
   -------------------------------------------------------------------------- */
function notFoundView(routeId) {
  const modules = Object.entries(ROUTES)
    .map(([id, route]) => `<a class="shortcut" href="${routeHref(id)}" data-nav="${id}">
      <span class="shortcut-icon">${icon(route.icon)}</span>
      <span class="shortcut-text">
        <span class="shortcut-title">${escapeHtml(route.label)} ${icon('chevron-right', 'icon icon-xs')}</span>
        <span class="shortcut-desc">${escapeHtml(route.group)}</span>
      </span>
    </a>`)
    .join('');
  main.innerHTML = pageHeader({
    eyebrow: '404',
    title: 'Página não encontrada',
    description: `A rota “${routeId}” não existe nesta aplicação. Escolha um módulo abaixo; os filtros globais serão preservados.`,
    iconName: 'alert',
  }) + `<section class="panel"><div class="panel-body">
    <div class="shortcut-grid">${modules}</div>
    <div class="state-actions" style="justify-content:flex-start;margin-top:16px">
      <a class="btn btn-primary" href="${routeHref('visao-geral')}" data-nav="visao-geral">${icon('grid', 'icon icon-sm')} Voltar à visão geral</a>
    </div>
  </div></section>`;
  crumbPage.textContent = 'Não encontrada';
  crumbGroup.textContent = 'Navegação';
  document.title = 'Página não encontrada · Rio Transparência';
  updateNav('');
}

function updateCrumb(routeId) {
  const route = ROUTES[routeId];
  if (crumbPage) crumbPage.textContent = route?.label ?? '—';
  if (crumbGroup) crumbGroup.textContent = route?.group ?? '—';
}

async function renderRoute({ focus = false } = {}) {
  const token = ++renderToken;
  const { route, params } = parseHash();
  applyFiltersFromParams(params);
  ensureValidCompetencia();
  syncFilterUi();
  syncUrl(route, currentExtraQuery());

  closeDrawer();

  const definition = ROUTES[route];
  if (!definition) {
    if (cleanupView) {
      try { cleanupView(); } catch { /* ignore */ }
      cleanupView = null;
    }
    notFoundView(route);
    return;
  }

  if (cleanupView) {
    try { cleanupView(); } catch { /* ignore */ }
    cleanupView = null;
  }

  updateCrumb(route);
  updateNav(route);
  document.title = `${definition.label} · Rio Transparência`;
  main.setAttribute('aria-busy', 'true');
  main.innerHTML = loadingInlineHtml('Carregando módulo…');

  try {
    const module = await definition.load();
    if (token !== renderToken) return;

    main.innerHTML = '';
    const maybeCleanup = await module.render({
      el: main,
      filters: getFilters(),
      competencias: competenciasCache,
      params,
      navigate,
    });

    if (token !== renderToken) {
      if (typeof maybeCleanup === 'function') {
        try { maybeCleanup(); } catch { /* ignore */ }
      }
      return;
    }

    cleanupView = typeof maybeCleanup === 'function' ? maybeCleanup : null;
    main.dataset.route = route;
    main.removeAttribute('aria-busy');
    if (focus) {
      try { main.focus({ preventScroll: true }); } catch { /* ignore */ }
    }
    window.scrollTo(0, 0);
  } catch (error) {
    if (token !== renderToken) return;
    main.removeAttribute('aria-busy');
    main.innerHTML = pageHeader({
      eyebrow: 'Erro',
      title: 'Não foi possível abrir o módulo',
      description: 'A interface encontrou um erro ao carregar esta tela. Nenhum dado foi alterado.',
      iconName: 'alert',
    }) + `<section class="panel">${errorStateHtml(error, { retry: true })}</section>`;
    main.querySelector('[data-retry]')?.addEventListener('click', () => renderRoute({ focus: true }));
    document.title = 'Erro · Rio Transparência';
  }
}

/* --------------------------------------------------------------------------
   Inicialização
   -------------------------------------------------------------------------- */
function bindEvents() {
  menuToggle?.addEventListener('click', () => {
    setSidebar(!document.body.classList.contains('sidebar-open'));
  });

  scrim?.addEventListener('click', closeSidebar);

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeSidebar();
  });

  window.addEventListener('hashchange', () => {
    renderRoute({ focus: true });
  });

  document.addEventListener('click', (event) => {
    const link = event.target.closest?.('a[data-nav]');
    if (!link) return;
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(link.dataset.nav);
  });

  competenciaSelect?.addEventListener('change', (event) => {
    applyFilterChange({ competencia: event.target.value });
  });

  conjuntoSelect?.addEventListener('change', (event) => {
    const value = event.target.value;
    const label = CONJUNTOS.find((c) => c.id === value)?.label ?? value;
    applyFilterChange({ conjunto: value }, { message: `Conjunto aplicado: ${label}` });
  });

  areaSelect?.addEventListener('change', (event) => {
    if (!routeSupportsArea(currentRouteId())) {
      syncFilterUi();
      return;
    }
    const info = areaInfo(event.target.value);
    applyFilterChange(
      { area: info.id },
      { message: info.id === 'todas' ? 'Área: todas as áreas.' : `Área aplicada: ${info.label}.` },
    );
  });

  resetButton?.addEventListener('click', () => {
    const latest = latestCompetencia();
    resetFilters({ competencia: latest });
    syncUrl(currentRouteId(), currentExtraQuery());
    syncFilterUi();
    showToast('Filtros restaurados para o padrão.', { type: 'ok', timeout: 3500 });
    renderRoute({ focus: false });
  });

  subscribeFilters(() => syncFilterUi());

  window.addEventListener('rio:base-refresh', refreshBaseState);

  const mobileQuery = window.matchMedia('(max-width: 960px)');
  mobileQuery.addEventListener?.('change', (event) => {
    if (!event.matches) closeSidebar();
  });
}

async function init() {
  buildNav();
  buildConjuntoOptions();
  buildAreaOptions();
  bindEvents();

  applyFiltersFromParams(parseHash().params);
  syncFilterUi();

  refreshBaseState();
  await loadCompetencias();

  // Garante que a URL carregue os filtros efetivamente aplicados.
  const { route } = parseHash();
  syncUrl(route, currentExtraQuery());
  syncFilterUi();

  await renderRoute({ focus: false });
}

init();

// Exposto apenas para depuração local consciente (sem dados pessoais).
window.__RIO_APP__ = { version: '0.1.0', routes: Object.keys(ROUTES) };
