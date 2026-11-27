/**
 * Linha do tempo de uma matrícula.
 *
 * - Eventos são factos observados na base (primeira/última observação,
 *   mudanças de unidade ou tipo de folha, lacunas, variações).
 * - Ausência de registro não confirma desligamento: o aviso é sempre exibido.
 * - Valores e variações chegam da API; a interface apenas formata.
 */

import { api } from '../api.js';
import {
  avisosHtml,
  createAsyncPanel,
  emptyStateHtml,
  icon,
  infoStateHtml,
  provenanceDetails,
} from '../ui.js';
import { competenciaLabel, escapeHtml, money, nInt, pctPoints } from '../utils.js';

const TIPOS = {
  primeira_observacao: { icon: 'arrow-up-right', tone: 'ok', label: 'Primeira observação' },
  ultima_observacao: { icon: 'clock', tone: 'neutral', label: 'Última observação' },
  mudanca_unidade: { icon: 'layers', tone: 'info', label: 'Mudança de unidade' },
  mudanca_tipo_folha: { icon: 'file', tone: 'info', label: 'Mudança de tipo de folha' },
  lacuna: { icon: 'alert', tone: 'warn', label: 'Lacuna de registro' },
  variacao_remuneratoria: { icon: 'trending', tone: 'accent', label: 'Variação remuneratória' },
  multiplos_vinculos: { icon: 'users', tone: 'warn', label: 'Múltiplos vínculos na competência' },
};

function tipoInfo(tipo) {
  return TIPOS[tipo] ?? { icon: 'info', tone: 'neutral', label: String(tipo ?? 'Evento').replaceAll('_', ' ') };
}

function variacaoHtml(valor) {
  if (valor === null || valor === undefined || valor === '') return '';
  const n = Number(valor);
  if (!Number.isFinite(n)) return '';
  const sinal = n > 0 ? '▲ ' : n < 0 ? '▼ ' : '';
  const classe = n > 0 ? 'timeline-var-pos' : n < 0 ? 'timeline-var-neg' : '';
  return `<span class="timeline-value"><span class="timeline-label">Variação</span>
    <strong class="mono ${classe}">${sinal}${pctPoints(n, 1)}</strong></span>`;
}

function listaCompetencias(valores) {
  const lista = Array.isArray(valores) ? valores.filter(Boolean) : [];
  if (!lista.length) return '';
  return `<span class="timeline-ausentes">${icon('clock', 'icon icon-xs')}
    ${lista.map((comp) => `<span class="mono" title="${escapeHtml(comp)}">${escapeHtml(competenciaLabel(comp))}</span>`).join(', ')}</span>`;
}

function listaUnidades(valores) {
  const lista = Array.isArray(valores) ? valores.filter(Boolean) : [];
  if (!lista.length) return '';
  return lista
    .map((unidade) => `<span class="chip chip-muted mono" title="${escapeHtml(unidade)}">${escapeHtml(String(unidade).length > 34 ? `${String(unidade).slice(0, 33)}…` : unidade)}</span>`)
    .join('');
}

function eventoHtml(evento) {
  const info = tipoInfo(evento?.tipo);
  const competencia = evento?.competencia;
  const temBruto = evento?.valor_bruto !== null && evento?.valor_bruto !== undefined;
  const temLiquido = evento?.valor_liquido !== null && evento?.valor_liquido !== undefined;
  const temRegistros = evento?.registros !== null && evento?.registros !== undefined;

  const unidades = listaUnidades(evento?.unidades);
  const tiposFolha = Array.isArray(evento?.tipos_folha) && evento.tipos_folha.length
    ? evento.tipos_folha.map((tipo) => `<span class="chip chip-muted mono">${escapeHtml(tipo)}</span>`).join('')
    : '';

  const mudancaUnidade = evento?.tipo === 'mudanca_unidade'
    ? `<div class="timeline-mudanca">
        <span class="timeline-label">Unidade</span>
        ${listaUnidades(evento?.unidades_anteriores) || '<span class="state-hint">anterior não informada</span>'}
        <span class="timeline-arrow" aria-hidden="true">→</span>
        ${listaUnidades(evento?.unidades_atuais) || listaUnidades(evento?.unidades) || '<span class="state-hint">atual não informada</span>'}
      </div>`
    : '';

  const mudancaTipo = evento?.tipo === 'mudanca_tipo_folha'
    ? `<div class="timeline-mudanca">
        <span class="timeline-label">Tipo de folha</span>
        ${listaUnidades(evento?.tipos_folha_anteriores ?? evento?.tipos_anteriores) || '<span class="state-hint">anterior não informado</span>'}
        <span class="timeline-arrow" aria-hidden="true">→</span>
        ${listaUnidades(evento?.tipos_folha_atuais ?? evento?.tipos_atuais) || listaUnidades(evento?.tipos_folha) || '<span class="state-hint">atual não informado</span>'}
      </div>`
    : '';

  const ausentes = Array.isArray(evento?.ausentes) ? evento.ausentes.filter(Boolean) : [];
  const lacuna = evento?.tipo === 'lacuna'
    ? `<div class="timeline-lacuna">
        ${icon('alert', 'icon icon-xs')}
        <span>Primeira competência ausente: <strong class="mono">${escapeHtml(competencia ?? '—')}</strong> ·
          ${nInt(ausentes.length)} ${ausentes.length === 1 ? 'competência ausente' : 'competências ausentes'}${ausentes.length ? ':' : '.'}</span>
        ${listaCompetencias(ausentes)}
      </div>`
    : '';

  const valores = evento?.tipo === 'lacuna' ? [] : [
    temBruto ? `<span class="timeline-value"><span class="timeline-label">Bruto</span> <strong class="mono">${money(evento.valor_bruto)}</strong></span>` : '',
    temLiquido ? `<span class="timeline-value"><span class="timeline-label">Líquido</span> <strong class="mono">${money(evento.valor_liquido)}</strong></span>` : '',
    temRegistros ? `<span class="timeline-value"><span class="timeline-label">Registros</span> <strong class="mono">${nInt(evento.registros)}</strong></span>` : '',
    variacaoHtml(evento?.variacao_pct),
  ].filter(Boolean);

  return `<div class="timeline-item timeline-tone-${info.tone}" role="listitem">
    <span class="timeline-node" aria-hidden="true"><span class="timeline-dot"></span></span>
    <div class="timeline-main">
      <div class="timeline-head">
        <span class="timeline-title">${icon(info.icon, 'icon icon-sm')} ${escapeHtml(info.label)}</span>
        <span class="timeline-competencia mono" title="${escapeHtml(competencia ?? '')}">${escapeHtml(competencia ?? '—')}</span>
        <span class="timeline-competencia-label">${escapeHtml(competenciaLabel(competencia))}</span>
      </div>
      ${valores.length ? `<div class="timeline-values">${valores.join('')}</div>` : ''}
      ${mudancaUnidade}
      ${mudancaTipo}
      ${lacuna}
      ${!mudancaUnidade && !mudancaTipo && !lacuna && (unidades || tiposFolha)
    ? `<div class="timeline-extra">${unidades}${tiposFolha}</div>`
    : ''}
    </div>
  </div>`;
}

function janelaHtml(janela) {
  if (!janela || typeof janela !== 'object') return '';
  const ausentes = Number(janela.meses_ausentes);
  const chipAusentes = janela.meses_ausentes === null || janela.meses_ausentes === undefined
    ? ''
    : ausentes > 0
      ? `<span class="chip chip-warn">${nInt(ausentes)} ${ausentes === 1 ? 'mês ausente' : 'meses ausentes'}</span>`
      : '<span class="chip chip-ok">sem meses ausentes no intervalo</span>';
  const chips = [
    janela.primeira
      ? `<span class="chip chip-muted">Primeira <span class="mono">${escapeHtml(janela.primeira)}</span>
          <span class="timeline-competencia-label">${escapeHtml(competenciaLabel(janela.primeira))}</span></span>`
      : '',
    janela.ultima
      ? `<span class="chip chip-muted">Última <span class="mono">${escapeHtml(janela.ultima)}</span>
          <span class="timeline-competencia-label">${escapeHtml(competenciaLabel(janela.ultima))}</span></span>`
      : '',
    `<span class="chip chip-muted">${nInt(janela.competencias_observadas)} competências observadas</span>`,
    chipAusentes,
    janela.limite_competencias ? `<span class="chip chip-muted">limite ${nInt(janela.limite_competencias)} competências</span>` : '',
  ].filter(Boolean);
  return `<div class="timeline-janela">${chips.join('')}</div>`;
}

function resumoHtml(resumo, limiar) {
  if (!resumo || typeof resumo !== 'object') return '';
  const itens = [
    ['Mudanças de unidade', resumo.mudancas_unidade],
    ['Mudanças de tipo de folha', resumo.mudancas_tipo_folha],
    ['Lacunas', resumo.lacunas],
    [`Variações > ${nInt(limiar)}%`, resumo.variacoes_acima_limiar],
    ['Competências com múltiplos vínculos', resumo.competencias_com_multiplos_vinculos],
  ];
  return `<div class="timeline-resumo" role="group" aria-label="Resumo da linha do tempo">
    ${itens.map(([label, valor]) => `<div class="timeline-stat">
      <div class="timeline-stat-label">${escapeHtml(label)}</div>
      <div class="timeline-stat-value">${nInt(valor)}</div>
    </div>`).join('')}
  </div>`;
}

function timelineHtml(data, { limiar }) {
  const eventos = Array.isArray(data?.eventos) ? data.eventos : [];
  const ordenados = [...eventos].sort((a, b) => String(a?.competencia ?? '').localeCompare(String(b?.competencia ?? '')));
  const janela = janelaHtml(data?.janela);

  if (!ordenados.length) {
    return `${avisosHtml(data?.avisos)}
      <div class="panel-body">
        ${janela}
        ${emptyStateHtml({
    title: 'Nenhum evento na janela',
    detail: 'A API não retornou eventos para este conjunto e limite de competências.',
    hint: 'Ausência de evento não confirma desligamento.',
    iconName: 'activity',
  })}
        <div style="margin-top:12px">${provenanceDetails(data?.envelope, data?.avisos)}</div>
      </div>`;
  }

  return `${avisosHtml(data?.avisos)}
    ${janela}
    ${resumoHtml(data?.resumo, limiar)}
    <div class="timeline-list" role="list" aria-label="Eventos da linha do tempo">
      ${ordenados.map((evento) => eventoHtml(evento)).join('')}
    </div>
    <div class="panel-body" style="padding-top:12px">
      <p class="analytics-note">
        Eventos derivados das competências em que a matrícula aparece. Lacunas e variações são
        observações da base, não conclusões sobre vínculo, cargo ou situação funcional.
        Os valores por competência somam os registros da matrícula naquele mês, incluindo múltiplos
        vínculos, conforme calculado pelo backend. A janela usa até
        ${nInt(data?.janela?.limite_competencias ?? 70)} competências.
      </p>
      <div style="margin-top:10px">${provenanceDetails(data?.envelope, data?.avisos)}</div>
    </div>`;
}

/**
 * Monta o painel de linha do tempo dentro de `host`.
 * Retorna um handle com `destroy()`.
 */
export function mountTimelinePanel(host, {
  matricula,
  conjunto,
  limiteCompetencias = 70,
  limiarVariacao = 30,
} = {}) {
  if (!host) return { destroy() {} };

  host.innerHTML = `<section class="panel timeline-panel">
    <div class="panel-head">
      <div class="panel-title">${icon('activity', 'icon icon-sm')} Linha do tempo
        <span class="panel-sub">eventos observados na base, em ordem cronológica</span>
      </div>
      <span class="badge badge-neutral">limiar de variação ${escapeHtml(limiarVariacao)}%</span>
    </div>
    <div data-timeline-corpo></div>
    <div class="panel-body timeline-callout">
      <div class="callout callout-warn">
        ${icon('alert', 'icon icon-sm')}
        <span><strong>Ausência de registro não confirma desligamento.</strong> A fonte não traz
        situação funcional, admissão ou exoneração; uma competência sem registro pode ter outras
        causas. Mudanças de unidade refletem <code>SIGLA_UA</code> (lotação), não necessariamente
        mudança de vínculo.</span>
      </div>
    </div>
  </section>`;

  const bodyEl = host.querySelector('[data-timeline-corpo]');

  if (!matricula) {
    if (bodyEl) {
      bodyEl.innerHTML = infoStateHtml({
        title: 'Linha do tempo indisponível',
        detail: 'Informe uma matrícula para consultar os eventos observados.',
        iconName: 'activity',
      });
    }
    return { destroy() {} };
  }

  const dispose = createAsyncPanel(bodyEl, {
    skeleton: 'panel',
    delay: 900,
    loadingText: 'Consultando a linha do tempo da matrícula…',
    load: () => api.getAnalyticsTimeline({
      matricula,
      conjunto,
      limite_competencias: limiteCompetencias,
      limiar_variacao: limiarVariacao,
    }),
    render: (target, data) => {
      target.innerHTML = timelineHtml(data, { limiar: limiarVariacao });
    },
  });

  return {
    destroy() {
      dispose?.();
    },
  };
}
