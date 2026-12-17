/**
 * Preferências visuais locais (não pessoais).
 *
 * Guarda apenas estado de interface (sidebar/filtros recolhidos, grupos
 * fechados e tamanho de página do Ranking). Nunca armazena matrícula, nome,
 * valores ou qualquer dado pessoal.
 */

const STORAGE_KEY = 'rio:ui:v1';

export const GRUPOS_PADRAO_RECOLHIDOS = Object.freeze(['panorama', 'investigacao', 'referencia']);
export const TAMANHOS_PAGINA = Object.freeze([25, 50, 100, 200, 500]);

function padrao() {
  return {
    sidebarCollapsed: false,
    filtersCollapsed: false,
    collapsedGroups: [...GRUPOS_PADRAO_RECOLHIDOS],
    rankingPageSize: 50,
  };
}

function normalizar(raw) {
  const base = padrao();
  if (!raw || typeof raw !== 'object') return base;
  if (typeof raw.sidebarCollapsed === 'boolean') base.sidebarCollapsed = raw.sidebarCollapsed;
  if (typeof raw.filtersCollapsed === 'boolean') base.filtersCollapsed = raw.filtersCollapsed;
  if (Array.isArray(raw.collapsedGroups)) {
    base.collapsedGroups = [...new Set(
      raw.collapsedGroups.filter((item) => typeof item === 'string' && item.length <= 40),
    )];
  }
  const size = Number(raw.rankingPageSize);
  if (TAMANHOS_PAGINA.includes(size)) base.rankingPageSize = size;
  return base;
}

function carregar() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORAGE_KEY));
    return normalizar(raw);
  } catch {
    return padrao();
  }
}

let prefs = carregar();

function persistir() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    /* armazenamento indisponível: preferências valem só na sessão atual */
  }
}

export function getUiPrefs() {
  return { ...prefs, collapsedGroups: [...prefs.collapsedGroups] };
}

export function setUiPrefs(patch = {}) {
  const next = { ...prefs, ...patch };
  prefs = normalizar(next);
  persistir();
  return getUiPrefs();
}

export function grupoRecolhido(id) {
  return prefs.collapsedGroups.includes(id);
}

export function definirGrupoRecolhido(id, recolhido) {
  const set = new Set(prefs.collapsedGroups);
  if (recolhido) set.add(id);
  else set.delete(id);
  return setUiPrefs({ collapsedGroups: [...set] }).collapsedGroups.includes(id);
}

export function alternarGrupo(id) {
  return definirGrupoRecolhido(id, !grupoRecolhido(id));
}
