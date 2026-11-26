/**
 * Cliente HTTP único da aplicação.
 *
 * - Mesma origem por padrão (`/api`), servida pelo FastAPI.
 * - Timeout por requisição, cancelamento e mensagens de erro em português.
 * - Nunca registra em console o corpo de respostas (poderia conter dados pessoais).
 */

const BASE = (typeof window !== 'undefined' && window.__RIO_API_BASE__
  ? String(window.__RIO_API_BASE__)
  : '').replace(/\/+$/, '');

const DEFAULT_TIMEOUT = 15_000;

export class ApiError extends Error {
  constructor(message, { status = 0, detail = '', path = '', kind = 'http' } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.path = path;
    this.kind = kind; // http | network | timeout | parse
  }
}

function buildUrl(path, params) {
  const url = new URL(`${BASE}/api${path}`, window.location.origin);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value === null || value === undefined || value === '') continue;
      url.searchParams.set(key, String(value));
    }
  }
  return url;
}

function problemMessage(body, status) {
  if (body && typeof body === 'object') {
    if (typeof body.detalhe === 'string' && body.detalhe.trim()) return body.detalhe;
    if (typeof body.detail === 'string' && body.detail.trim()) return body.detail;
    if (Array.isArray(body.detail) && body.detail.length) {
      return body.detail
        .map((item) => (typeof item === 'string' ? item : item?.msg))
        .filter(Boolean)
        .join('; ');
    }
  }
  return `HTTP ${status}`;
}

async function request(path, { params = null, timeout = DEFAULT_TIMEOUT, signal = null } = {}) {
  const controller = new AbortController();
  const abortExternal = () => controller.abort('cancelado');
  if (signal) {
    if (signal.aborted) abortExternal();
    else signal.addEventListener('abort', abortExternal, { once: true });
  }
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort('timeout');
  }, timeout);

  const url = buildUrl(path, params);
  try {
    const response = await fetch(url, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
      cache: 'no-store',
      credentials: 'omit',
    });

    const contentType = response.headers.get('content-type') ?? '';
    let body = null;
    if (contentType.includes('json')) {
      try {
        body = await response.json();
      } catch {
        body = null;
      }
    }

    if (!response.ok) {
      const detail = problemMessage(body, response.status);
      const message = response.status === 404
        ? `Recurso não encontrado nesta API local (${detail}).`
        : `A API local respondeu ${response.status}: ${detail}`;
      throw new ApiError(message, {
        status: response.status,
        detail,
        path,
        kind: 'http',
      });
    }

    if (body === null) {
      throw new ApiError('A API local devolveu uma resposta que não é JSON válido.', {
        status: response.status,
        path,
        kind: 'parse',
      });
    }
    return body;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (error?.name === 'AbortError') {
      if (timedOut) {
        throw new ApiError(
          `A API local não respondeu em ${Math.round(timeout / 1000)} s. Verifique se o servidor está em execução.`,
          { path, kind: 'timeout' },
        );
      }
      throw new ApiError('Consulta cancelada.', { path, kind: 'network' });
    }
    throw new ApiError(
      'Não foi possível conectar à API local. Confirme que o servidor FastAPI está em execução em 127.0.0.1.',
      { path, kind: 'network', detail: error?.message ?? '' },
    );
  } finally {
    clearTimeout(timer);
    if (signal) signal.removeEventListener('abort', abortExternal);
  }
}

export const api = {
  getBaseResumo: () => request('/base/resumo'),
  getCompetencias: () => request('/competencias'),
  getCompetencia: (competencia) => request(`/competencias/${encodeURIComponent(competencia)}`),
  getAtualizacoes: ({ limit = 50, offset = 0 } = {}) => request('/atualizacoes', { params: { limit, offset } }),
  getQualidade: () => request('/qualidade'),

  // Contratos analíticos (podem ainda não estar publicados pelo backend).
  getAnalyticsResumo: ({ competencia, conjunto, area }) =>
    request('/analytics/resumo', { params: { competencia, conjunto, area } }),
  getAnalyticsSerie: ({ conjunto, metrica, de, ate, area }) =>
    request('/analytics/serie', { params: { conjunto, metrica, de, ate, area } }),
  getAnalyticsDistribuicao: ({ competencia, conjunto, faixas }) =>
    request('/analytics/distribuicao', { params: { competencia, conjunto, faixas } }),
  getAnalyticsRanking: ({ competencia, conjunto, limite, ordem, area }) =>
    request('/analytics/ranking', { params: { competencia, conjunto, limite, ordem, area } }),
  getAnalyticsConcentracao: ({ competencia, conjunto }) =>
    request('/analytics/concentracao', { params: { competencia, conjunto } }),
  getAnalyticsComposicao: ({ competencia }) =>
    request('/analytics/composicao', { params: { competencia } }),
  getAnalyticsEvolucaoTipo: ({ de, ate, tipos, metrica }) =>
    request('/analytics/evolucao-tipo', { params: { de, ate, tipos, metrica } }),

  // Recorte por órgão/área (mapeamento_ua@1, D053).
  getAnalyticsOrgaos: ({ competencia, conjunto }) =>
    request('/analytics/orgaos', { params: { competencia, conjunto } }),
  getAnalyticsEvolucaoOrgao: ({ de, ate, conjunto, metrica, orgaos }) =>
    request('/analytics/evolucao-orgao', { params: { de, ate, conjunto, metrica, orgaos } }),

  // Fase 6 — supersalários, anomalias, teto e perfil (D023/D046).
  getAnalyticsSupersalarios: ({ competencia, conjunto, faixas, area }) =>
    request('/analytics/supersalarios', { params: { competencia, conjunto, faixas, area } }),
  getAnalyticsAnomalias: ({ competencia, conjunto, metodo, limiar }) =>
    request('/analytics/anomalias', { params: { competencia, conjunto, metodo, limiar } }),
  getAnalyticsAnomaliasRegistros: ({ competencia, conjunto, metodo, limiar, limite }) =>
    request('/analytics/anomalias/registros', {
      params: { competencia, conjunto, metodo, limiar, limite },
    }),
  getAnalyticsTeto: ({ competencia, conjunto }) =>
    request('/analytics/teto', { params: { competencia, conjunto } }),
  getAnalyticsPerfil: ({ matricula, conjunto, limite_competencias }) =>
    request('/analytics/perfil', { params: { matricula, conjunto, limite_competencias } }),
};

export const API_TIMEOUT = DEFAULT_TIMEOUT;
