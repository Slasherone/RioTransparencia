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

async function request(path, {
  params = null,
  timeout = DEFAULT_TIMEOUT,
  signal = null,
  method = 'GET',
  body = null,
} = {}) {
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
  const headers = { Accept: 'application/json' };
  const init = {
    method,
    headers,
    signal: controller.signal,
    cache: 'no-store',
    credentials: 'omit',
  };
  // O corpo enviado nunca é registrado em console nem anexado a mensagens de erro.
  if (body !== null && body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }

  try {
    const response = await fetch(url, init);

    const contentType = response.headers.get('content-type') ?? '';
    let payload = null;
    if (contentType.includes('json')) {
      try {
        payload = await response.json();
      } catch {
        payload = null;
      }
    }

    if (!response.ok) {
      const detail = problemMessage(payload, response.status);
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

    // 204/205 são respostas de sucesso sem corpo (ex.: DELETE de favorito).
    if (payload === null && (response.status === 204 || response.status === 205)) {
      return null;
    }

    if (payload === null) {
      throw new ApiError('A API local devolveu uma resposta que não é JSON válido.', {
        status: response.status,
        path,
        kind: 'parse',
      });
    }
    return payload;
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
  getAnalyticsSerie: ({ conjunto, metrica, de, ate, area, precos, referencia }) =>
    request('/analytics/serie', { params: { conjunto, metrica, de, ate, area, precos, referencia } }),
  getAnalyticsDistribuicao: ({ competencia, conjunto, faixas }) =>
    request('/analytics/distribuicao', { params: { competencia, conjunto, faixas } }),
  getAnalyticsRanking: ({ competencia, conjunto, limite, offset, ordem, area }) =>
    request('/analytics/ranking', { params: { competencia, conjunto, limite, offset, ordem, area } }),
  getAnalyticsConcentracao: ({ competencia, conjunto, area }) =>
    request('/analytics/concentracao', { params: { competencia, conjunto, area } }),
  getAnalyticsConcentracaoRegistros: ({ competencia, conjunto, recorte, area, limite, offset, ordem }) =>
    request('/analytics/concentracao/registros', {
      params: { competencia, conjunto, recorte, area, limite, offset, ordem },
    }),
  getAnalyticsComposicao: ({ competencia }) =>
    request('/analytics/composicao', { params: { competencia } }),
  getAnalyticsEvolucaoTipo: ({ de, ate, tipos, metrica, precos, referencia }) =>
    request('/analytics/evolucao-tipo', { params: { de, ate, tipos, metrica, precos, referencia } }),

  // Recorte por órgão/área (mapeamento_ua@1, D053).
  getAnalyticsOrgaos: ({ competencia, conjunto }) =>
    request('/analytics/orgaos', { params: { competencia, conjunto } }),
  getAnalyticsEvolucaoOrgao: ({ de, ate, conjunto, metrica, orgaos, precos, referencia }) =>
    request('/analytics/evolucao-orgao', { params: { de, ate, conjunto, metrica, orgaos, precos, referencia } }),

  // Fase 6 — supersalários, anomalias, teto e perfil (D023/D046).
  getAnalyticsSupersalarios: ({ competencia, conjunto, faixas, area }) =>
    request('/analytics/supersalarios', { params: { competencia, conjunto, faixas, area } }),
  postAnalyticsSupersalariosRegistros: ({
    competencia, conjunto, piso, area, tipo_folha, busca, ordem, offset, limite,
  }) =>
    request('/analytics/supersalarios/registros', {
      method: 'POST',
      timeout: 30_000,
      body: {
        competencia,
        conjunto: conjunto || null,
        piso,
        area: area || null,
        tipo_folha: tipo_folha || null,
        busca: busca || null,
        ordem,
        offset,
        limite,
      },
    }),
  getAnalyticsAnomalias: ({ competencia, conjunto, metodo, limiar }) =>
    request('/analytics/anomalias', { params: { competencia, conjunto, metodo, limiar } }),
  getAnalyticsAnomaliasRegistros: ({ competencia, conjunto, metodo, limiar, limite, offset, ordem }) =>
    request('/analytics/anomalias/registros', {
      params: { competencia, conjunto, metodo, limiar, limite, offset, ordem },
    }),
  getAnalyticsTeto: ({ competencia, conjunto }) =>
    request('/analytics/teto', { params: { competencia, conjunto } }),
  getAnalyticsPerfil: ({ matricula, conjunto, limite_competencias }) =>
    request('/analytics/perfil', { params: { matricula, conjunto, limite_competencias } }),

  // Fase 6 / Bloco A — comparação contextual, linha do tempo e faixas configuráveis.
  getAnalyticsComparacao: ({ matricula, competencia, conjunto, grupo, metrica, k_minimo }) =>
    request('/analytics/comparacao', {
      params: { matricula, competencia, conjunto, grupo, metrica, k_minimo },
    }),
  getAnalyticsTimeline: ({ matricula, conjunto, limite_competencias, limiar_variacao }) =>
    request('/analytics/timeline', {
      params: { matricula, conjunto, limite_competencias, limiar_variacao },
    }),
  getConfigFaixas: () => request('/configuracoes/faixas'),
  putConfigFaixas: ({ faixas }) =>
    request('/configuracoes/faixas', { method: 'PUT', body: { faixas } }),

  // Fase 7 — investigações persistentes, evidências e revalidação.
  // Conteúdo é trabalho humano local: nunca é registrado em console nem
  // colocado na URL/armazenamento do navegador.
  getInvestigacoes: ({ status, prioridade, categoria, busca, limit = 50, offset = 0 } = {}) =>
    request('/investigacoes', { params: { status, prioridade, categoria, busca, limit, offset } }),
  getInvestigacao: (id) => request(`/investigacoes/${encodeURIComponent(id)}`),
  criarInvestigacao: (dados) =>
    request('/investigacoes', { method: 'POST', body: dados }),
  atualizarInvestigacao: (id, dados, { autor = null } = {}) =>
    request(`/investigacoes/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      params: { autor },
      body: dados,
    }),
  comentarInvestigacao: (id, { texto, autor = null }) =>
    request(`/investigacoes/${encodeURIComponent(id)}/comentarios`, {
      method: 'POST',
      body: { texto, autor },
    }),
  adicionarEvidencia: (id, dados, { autor = null } = {}) =>
    request(`/investigacoes/${encodeURIComponent(id)}/evidencias`, {
      method: 'POST',
      params: { autor },
      body: dados,
    }),
  revalidarEvidencia: (id, evidenciaId, { autor = null } = {}) =>
    request(
      `/investigacoes/${encodeURIComponent(id)}/evidencias/${encodeURIComponent(evidenciaId)}/revalidar`,
      { method: 'POST', params: { autor } },
    ),
  adicionarDocumento: (id, dados) =>
    request(`/investigacoes/${encodeURIComponent(id)}/documentos`, {
      method: 'POST',
      body: dados,
    }),
  getImpactosInvestigacoes: () => request('/investigacoes/impactos'),
  getInvestigacaoShaAtual: (competencia) =>
    request('/investigacoes/sha-atual', { params: { competencia } }),

  // Fase 7 — monitoramento da fonte/institucional, favoritos locais, regras
  // versionadas, alertas e Central de Inteligência. Todas as rotas operam
  // localmente e respondem com Cache-Control: no-store.
  getMonitoramentoFonte: () => request('/monitoramento/fonte'),
  getMonitoramentoInstitucional: ({ competencia } = {}) =>
    request('/monitoramento/institucional', { params: { competencia } }),
  getFavoritosMonitoramento: () => request('/monitoramento/favoritos'),
  criarFavoritoMonitoramento: ({ tipo, alvo, rotulo = null }) =>
    request('/monitoramento/favoritos', {
      method: 'POST',
      body: { tipo, alvo, rotulo: rotulo || null },
    }),
  removerFavoritoMonitoramento: (id) =>
    request(`/monitoramento/favoritos/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getMonitoramentoIndividual: () => request('/monitoramento/individual'),
  getRegrasMonitoramento: () => request('/monitoramento/regras'),
  atualizarRegraMonitoramento: (chave, dados) =>
    request(`/monitoramento/regras/${encodeURIComponent(chave)}`, {
      method: 'PUT',
      body: dados,
    }),
  avaliarAlertas: ({ competencia } = {}) =>
    request('/monitoramento/alertas/avaliar', { method: 'POST', params: { competencia } }),
  getAlertasMonitoramento: ({ status, competencia, limit = 100, offset = 0 } = {}) =>
    request('/monitoramento/alertas', { params: { status, competencia, limit, offset } }),
  atualizarAlertaMonitoramento: (id, { status }) =>
    request(`/monitoramento/alertas/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: { status },
    }),
  getCentral: ({ competencia } = {}) =>
    request('/monitoramento/central', { params: { competencia } }),

  // Fase 8 — qualidade completa, auditoria ETL, dicionário, linhagem e
  // registro versionado de indicadores. Tudo metadado/agregado.
  getEtlAuditoria: ({ limit = 50, offset = 0 } = {}) =>
    request('/etl/auditoria', { params: { limit, offset } }),
  getEtlRun: (runId) => request(`/etl/auditoria/${encodeURIComponent(runId)}`),
  getDicionario: () => request('/dicionario'),
  getLinhagem: ({ competencia }) => request('/linhagem', { params: { competencia } }),
  getIndicadores: () => request('/indicadores'),
  getIndicador: (id) => request(`/indicadores/${encodeURIComponent(id)}`),

  // Fase 9 — Rio Copilot local (opcional). A configuração não devolve o
  // segredo; o chat não é persistido no navegador.
  getCopilotStatus: () => request('/copilot/status'),
  getCopilotConfig: () => request('/copilot/config'),
  putCopilotConfig: (dados) => request('/copilot/config', { method: 'PUT', body: dados }),
  copilotChat: ({ mensagem, historico = [], competencia = null, conjunto = null }) =>
    request('/copilot/chat', {
      method: 'POST',
      timeout: 120_000,
      body: { mensagem, historico, competencia, conjunto },
    }),
  getCopilotFerramentas: () => request('/copilot/ferramentas'),
};

/**
 * URL direta de exportação do dossiê (download pelo navegador).
 * Usa apenas o ID interno; título e assunto nunca entram na URL.
 */
export function investigacaoDossieHref(id, formato = 'html') {
  const params = new URLSearchParams({ formato });
  return `${BASE}/api/investigacoes/${encodeURIComponent(id)}/dossie?${params.toString()}`;
}

/**
 * Exportação binária (CSV/XLSX/PDF). O arquivo é baixado pelo navegador; o
 * conteúdo não é registrado em console nem em storage.
 */
export async function exportarIndicador({ indicador, formato, parametros = {} }) {
  const url = new URL(`${BASE}/api/exportacoes`, window.location.origin);
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: '*/*' },
    body: JSON.stringify({ indicador, formato, parametros }),
    cache: 'no-store',
    credentials: 'omit',
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const corpo = await response.json();
      detail = corpo?.detalhe || corpo?.detail || detail;
    } catch {
      /* resposta não JSON */
    }
    throw new ApiError(`Não foi possível exportar: ${detail}`, {
      status: response.status,
      detail,
      path: '/exportacoes',
    });
  }
  const disposicao = response.headers.get('content-disposition') ?? '';
  const casamento = /filename="([^"]+)"/i.exec(disposicao);
  const nome = casamento?.[1] ?? `rio_exportacao.${formato}`;
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = nome;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
  return nome;
}

export const API_TIMEOUT = DEFAULT_TIMEOUT;
