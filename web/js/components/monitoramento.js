/**
 * Apresentação do módulo de monitoramento (Fase 7).
 *
 * Apenas formatação: nenhuma variação, soma ou indicador é calculado aqui.
 * Severidade, status e confiança são rótulos visuais; não são juízo de
 * irregularidade. Matrículas favoritas são mascaradas na interface e nunca
 * são gravadas em URL, storage, logs ou console.
 */

import { escapeAttr, escapeHtml, pctPoints } from '../utils.js';

export const SEVERIDADE_META = {
  info: { label: 'Informação', variant: 'info' },
  atencao: { label: 'Atenção', variant: 'warn' },
  alta: { label: 'Alta', variant: 'danger' },
};

export const ALERTA_STATUS_META = {
  novo: { label: 'Novo', variant: 'info' },
  lido: { label: 'Lido', variant: 'neutral' },
  arquivado: { label: 'Arquivado', variant: 'neutral' },
};

export const CONFIANCA_META = {
  alta: { label: 'Confiança alta', variant: 'ok' },
  media: { label: 'Confiança média', variant: 'warn' },
  baixa: { label: 'Confiança baixa', variant: 'neutral' },
};

export const FAVORITO_TIPO_META = {
  matricula: { label: 'Matrícula', iconName: 'users', variant: 'warn' },
  orgao: { label: 'Órgão', iconName: 'layers', variant: 'info' },
};

export function severidadeMeta(severidade) {
  return SEVERIDADE_META[severidade] ?? { label: String(severidade ?? '—'), variant: 'neutral' };
}

export function statusAlertaMeta(status) {
  return ALERTA_STATUS_META[status] ?? { label: String(status ?? '—'), variant: 'neutral' };
}

export function confiancaMeta(confianca) {
  return CONFIANCA_META[confianca] ?? { label: String(confianca ?? '—'), variant: 'neutral' };
}

export function favoritoTipoMeta(tipo) {
  return FAVORITO_TIPO_META[tipo] ?? {
    label: String(tipo ?? '—'),
    iconName: 'file',
    variant: 'neutral',
  };
}

export function severidadeBadgeHtml(severidade) {
  const meta = severidadeMeta(severidade);
  return `<span class="badge badge-${meta.variant}">Severidade: ${escapeHtml(meta.label)}</span>`;
}

export function statusAlertaBadgeHtml(status) {
  const meta = statusAlertaMeta(status);
  return `<span class="badge badge-${meta.variant}">Status: ${escapeHtml(meta.label)}</span>`;
}

export function confiancaBadgeHtml(confianca) {
  const meta = confiancaMeta(confianca);
  return `<span class="badge badge-${meta.variant}">${escapeHtml(meta.label)}</span>`;
}

export function favoritoTipoBadgeHtml(tipo) {
  const meta = favoritoTipoMeta(tipo);
  return `<span class="badge badge-${meta.variant}">${escapeHtml(meta.label)}</span>`;
}

/**
 * Matrícula é identificador pessoal: a interface mostra apenas um recorte.
 * Órgão é identificador institucional e permanece legível.
 */
export function maskAlvo(tipo, alvo) {
  const raw = String(alvo ?? '');
  if (!raw) return '—';
  if (tipo !== 'matricula') return raw;
  if (raw.length <= 4) return '•'.repeat(raw.length);
  const miolo = Math.max(1, raw.length - 4);
  return `${raw.slice(0, 2)}${'•'.repeat(Math.min(6, miolo))}${raw.slice(-2)}`;
}

/** Variação percentual já vem em pontos percentuais do backend. */
export function variacaoBadgeHtml(value, { vazio = 'sem base anterior' } = {}) {
  if (value === null || value === undefined || value === '') {
    return `<span class="badge badge-neutral">${escapeHtml(vazio)}</span>`;
  }
  const n = Number(value);
  if (!Number.isFinite(n)) {
    return `<span class="badge badge-neutral">${escapeHtml(vazio)}</span>`;
  }
  const arredondado = Math.round(n * 100) / 100;
  const variant = arredondado > 0 ? 'warn' : arredondado < 0 ? 'info' : 'neutral';
  const seta = arredondado > 0 ? '↑' : arredondado < 0 ? '↓' : '=';
  return `<span class="badge badge-${variant}" title="Variação contra a competência anterior; não é irregularidade">${seta} ${escapeHtml(pctPoints(arredondado, 2))}</span>`;
}

export const REGRA_CAMPOS = {
  variacao_orgao: [
    {
      name: 'limiar_pct',
      label: 'Limiar de variação (%)',
      tipo: 'number',
      min: 0,
      max: 1000,
      step: 0.1,
      ajuda: 'Variação absoluta mínima para gerar alerta (0 a 1000).',
    },
    {
      name: 'min_registros',
      label: 'Mínimo de registros',
      tipo: 'number',
      min: 1,
      max: 10_000_000,
      step: 1,
      ajuda: 'Órgãos com menos registros no período não geram alerta.',
    },
  ],
  falha_coleta: [
    {
      name: 'janela_dias',
      label: 'Janela de análise (dias)',
      tipo: 'number',
      min: 1,
      max: 365,
      step: 1,
      ajuda: 'Considera falhas de coleta registradas nos últimos N dias.',
    },
  ],
  falha_etl: [
    {
      name: 'janela_dias',
      label: 'Janela de análise (dias)',
      tipo: 'number',
      min: 1,
      max: 365,
      step: 1,
      ajuda: 'Considera competências com ETL fora de publicado/inalterado nos últimos N dias.',
    },
  ],
  qualidade_integridade: [],
};

export function regraCampos(chave) {
  return Array.isArray(REGRA_CAMPOS[chave]) ? REGRA_CAMPOS[chave] : [];
}

export function camposRegraHtml(chave, parametros = {}) {
  const campos = regraCampos(chave);
  if (!campos.length) {
    return '<p class="mon-regra-sem-parametros">Esta regra não tem parâmetros numéricos: o botão ativo/inativo é o único ajuste.</p>';
  }
  return `<div class="mon-regra-campos">
    ${campos.map((campo) => {
    const valor = parametros?.[campo.name];
    const exibicao = valor === null || valor === undefined ? '' : String(valor);
    return `<label class="mon-regra-campo">
      <span>${escapeHtml(campo.label)}</span>
      <input type="${campo.tipo}" name="${escapeAttr(campo.name)}"
             min="${escapeAttr(campo.min)}" max="${escapeAttr(campo.max)}"
             step="${escapeAttr(campo.step)}" inputmode="decimal"
             value="${escapeAttr(exibicao)}" aria-describedby="mon-ajuda-${escapeAttr(chave)}-${escapeAttr(campo.name)}">
      <small id="mon-ajuda-${escapeAttr(chave)}-${escapeAttr(campo.name)}">${escapeHtml(campo.ajuda)}</small>
    </label>`;
  }).join('')}
  </div>`;
}
