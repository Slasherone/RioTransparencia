/**
 * Comparação contextual de um registro com um grupo (órgão, área ou Prefeitura).
 *
 * Regras do projeto:
 * - Nenhum cálculo estatístico no cliente: posição, percentil, mediana e
 *   diferenças vêm prontos da API e são apenas formatados.
 * - Grupo com menos de k registros e de k matrículas distintas tem as estatísticas suprimidas; a tela
 *   nunca exibe média/mediana/percentis nesse caso.
 * - A comparação usa registro de pagamento, não pessoa.
 */

import { api } from '../api.js';
import {
  avisosHtml,
  createAsyncPanel,
  icon,
  infoStateHtml,
  metricList,
  provenanceDetails,
} from '../ui.js';
import { competenciaLabel, escapeHtml, money, nInt, pctPoints } from '../utils.js';

export const K_MINIMO_COMPARACAO = 5;

export const GRUPOS_COMPARACAO = [
  { id: 'orgao', label: 'Órgão' },
  { id: 'area', label: 'Área' },
  { id: 'geral', label: 'Conjunto inteiro' },
];

export const METRICAS_COMPARACAO = [
  { id: 'bruto', label: 'Bruto' },
  { id: 'liquido', label: 'Líquido' },
];

/** Validação comum da matrícula (texto, zeros à esquerda preservados). */
export function validateMatricula(raw) {
  const matricula = String(raw ?? '').trim();
  if (!matricula) {
    return { ok: false, error: 'Informe a matrícula para consultar o histórico.' };
  }
  if (matricula.length > 32) {
    return { ok: false, error: 'A matrícula deve ter no máximo 32 caracteres.' };
  }
  if (!/^[0-9A-Za-z._-]+$/.test(matricula)) {
    return {
      ok: false,
      error: 'Use apenas dígitos, letras, ponto, hífen ou sublinhado. Zeros à esquerda são preservados.',
    };
  }
  return { ok: true, matricula };
}

function grupoTipoLabel(tipo) {
  if (tipo === 'geral') return 'Conjunto';
  if (tipo === 'area') return 'Área';
  if (tipo === 'orgao') return 'Órgão';
  return 'Grupo';
}

function grupoOrigemNota(grupo) {
  const tipo = grupo?.tipo;
  if (tipo === 'geral') {
    return 'Todos os registros do conjunto selecionado (não é a Prefeitura completa).';
  }
  return 'Agrupamento do mapeamento_ua@1, próprio e não oficial. SIGLA_UA mede lotação em unidade administrativa, não força de trabalho.';
}

function agregacaoLabel(agregacao) {
  if (agregacao === 'maior_registro_da_matricula') return 'maior registro da matrícula';
  return String(agregacao ?? '—').replaceAll('_', ' ');
}

function stat({ label, value, sub = '', tone = '' }) {
  return `<div class="comparacao-stat${tone ? ` comparacao-stat-${tone}` : ''}">
    <div class="comparacao-stat-label">${escapeHtml(label)}</div>
    <div class="comparacao-stat-value">${value}</div>
    ${sub ? `<div class="comparacao-stat-sub">${sub}</div>` : ''}
  </div>`;
}

function cabecalhoGrupo(grupo) {
  const rotulo = grupo?.rotulo ?? '—';
  const id = grupo?.id && String(grupo.id).trim() && grupo?.tipo !== 'geral'
    ? `<span class="chip chip-muted mono" title="Identificador do grupo no mapeamento">${escapeHtml(grupo.id)}</span>`
    : '';
  const unidade = grupo?.unidade === 'registro_pagamento' || !grupo?.unidade
    ? 'registro de pagamento'
    : String(grupo.unidade);
  return `<div class="comparacao-group-line">
    ${icon('layers', 'icon icon-sm')}
    <span>${escapeHtml(grupoTipoLabel(grupo?.tipo))}: <strong>${escapeHtml(rotulo)}</strong></span>
    ${id}
    <span class="analytics-note">${escapeHtml(grupoOrigemNota(grupo))} · contagem em ${escapeHtml(unidade)}, não em pessoas.</span>
  </div>`;
}

function supressaoHtml(grupo, { k, motivo }) {
  const registros = nInt(grupo?.n_registros);
  const matriculas = nInt(grupo?.n_matriculas);
  return `<div class="comparacao-suppressed" role="note">
    <span class="comparacao-suppressed-icon">${icon('shield')}</span>
    <div>
      <strong>Estatísticas suprimidas por k mínimo</strong>
      <p>
        O grupo tem ${registros} ${Number(grupo?.n_registros) === 1 ? 'registro' : 'registros'} e
        ${matriculas} ${Number(grupo?.n_matriculas) === 1 ? 'matrícula distinta' : 'matrículas distintas'},
        abaixo do mínimo de ${escapeHtml(k)}. Média, mediana, percentis e posição não são exibidos
        para reduzir o risco de reidentificação. Nenhum valor foi estimado pela interface.
      </p>
      ${motivo ? `<p class="analytics-note mono">${escapeHtml(motivo)}</p>` : ''}
    </div>
  </div>`;
}

function comparacaoHtml(data) {
  const alvo = data?.alvo && typeof data.alvo === 'object' ? data.alvo : {};
  const grupo = data?.grupo && typeof data.grupo === 'object' ? data.grupo : {};
  const diferencas = data?.diferencas && typeof data.diferencas === 'object' ? data.diferencas : null;
  const suficiente = data?.suficiente === true;
  const k = Number(data?.k_minimo ?? K_MINIMO_COMPARACAO);
  const metrica = data?.metrica === 'liquido' ? 'Líquido' : 'Bruto';

  const estatisticas = suficiente ? metricList([
    [`Mediana (referência)`, money(grupo.mediana)],
    ['Média', money(grupo.media)],
    ['P25', money(grupo.p25)],
    ['P75', money(grupo.p75)],
    ['P90', money(grupo.p90)],
    ['P95', money(grupo.p95)],
    ['Mínimo', money(grupo.minimo)],
    ['Máximo', money(grupo.maximo)],
    ['Soma do grupo', money(grupo.soma)],
    ['Registros no grupo', nInt(grupo.n_registros)],
    ['Matrículas distintas', nInt(grupo.n_matriculas)],
  ]) : '';

  const kpis = suficiente
    ? `<div class="comparacao-grid">
        ${stat({
          label: 'Posição no grupo',
          value: `${nInt(alvo.posicao)}º <span class="comparacao-de">de ${nInt(alvo.total)}</span>`,
          sub: 'empates compartilham a posição',
        })}
        ${stat({
          label: 'Percentil',
          value: pctPoints(alvo.percentil, 1),
          sub: 'registros do grupo com valor ≤ alvo',
        })}
        ${stat({
          label: `Valor ${metrica.toLowerCase()}`,
          value: money(alvo.valor),
          sub: escapeHtml(agregacaoLabel(alvo.agregacao)),
        })}
        ${stat({
          label: 'Diferença vs mediana',
          value: money(diferencas?.absoluta),
          sub: `${pctPoints(diferencas?.percentual, 2)} em relação à mediana`,
          tone: Number(diferencas?.absoluta) < 0 ? 'down' : Number(diferencas?.absoluta) > 0 ? 'up' : '',
        })}
      </div>`
    : `<div class="comparacao-grid">
        ${stat({
          label: `Valor ${metrica.toLowerCase()}`,
          value: money(alvo.valor),
          sub: escapeHtml(agregacaoLabel(alvo.agregacao)),
        })}
        ${stat({
          label: 'Registros no grupo',
          value: nInt(grupo.n_registros),
          sub: 'estatísticas suprimidas',
        })}
        ${stat({
          label: 'Matrículas distintas',
          value: nInt(grupo.n_matriculas),
          sub: 'sem consolidação de vínculos',
        })}
      </div>`;

  const avisos = avisosHtml(data?.avisos);

  return `${avisos}
    <div class="panel-body">
      ${cabecalhoGrupo(grupo)}
      ${kpis}
      ${suficiente ? `<div class="comparacao-metrics">${estatisticas}</div>` : supressaoHtml(grupo, { k, motivo: data?.motivo_insuficiencia })}
      <p class="analytics-note" style="margin-top:12px">
        O alvo é o ${escapeHtml(agregacaoLabel(alvo.agregacao))} na competência
        <span class="mono">${escapeHtml(data?.competencia ?? '—')}</span>
        (${escapeHtml(competenciaLabel(data?.competencia))}), comparado ao grupo em
        <strong>registros de pagamento</strong>. A referência declarada é a
        <strong>${escapeHtml(data?.referencia ?? 'mediana')}</strong>.
        Posição elevada ou valor acima da mediana, isoladamente, não comprova irregularidade.
      </p>
      <div style="margin-top:10px">${provenanceDetails(data?.envelope, data?.avisos)}</div>
    </div>`;
}

/**
 * Monta o painel de comparação dentro de `host` (o conteúdo do host é substituído).
 * Retorna um handle com `destroy()` para cancelar a consulta pendente.
 */
export function mountComparacaoPanel(host, { matricula, competencia, conjunto } = {}) {
  if (!host) return { destroy() {} };

  const competenciaBadge = competencia
    ? `<span class="badge badge-neutral mono" title="Competência usada na comparação">${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))}</span>`
    : '<span class="badge badge-warn">sem competência</span>';

  host.innerHTML = `<section class="panel comparacao-panel">
    <div class="panel-head">
      <div class="panel-title">${icon('scale', 'icon icon-sm')} Comparação contextual
        <span class="panel-sub">posição do registro no grupo, calculada pelo backend</span>
      </div>
      <span class="badge badge-neutral mono">k ≥ ${K_MINIMO_COMPARACAO}</span>
    </div>
    <div class="analytics-controls comparacao-controls">
      <div class="field">
        <label for="comparacao-grupo">Grupo</label>
        <select id="comparacao-grupo" data-grupo>
          ${GRUPOS_COMPARACAO.map((item) => `<option value="${item.id}">${escapeHtml(item.label)}</option>`).join('')}
        </select>
      </div>
      <div class="field">
        <label for="comparacao-metrica">Métrica</label>
        <select id="comparacao-metrica" data-metrica>
          ${METRICAS_COMPARACAO.map((item) => `<option value="${item.id}">${escapeHtml(item.label)}</option>`).join('')}
        </select>
      </div>
      <div class="comparacao-competencia">${competenciaBadge}</div>
      <p class="analytics-note" style="margin-left:auto;max-width:360px">
        Grupos com menos de ${K_MINIMO_COMPARACAO} registros e de ${K_MINIMO_COMPARACAO} matrículas distintas têm média, mediana e percentis suprimidos.
        A comparação é por registro de pagamento, não por pessoa.
      </p>
    </div>
    <div data-comparacao-corpo></div>
  </section>`;

  const bodyEl = host.querySelector('[data-comparacao-corpo]');
  const grupoSelect = host.querySelector('[data-grupo]');
  const metricaSelect = host.querySelector('[data-metrica]');

  if (!matricula || !competencia) {
    if (bodyEl) {
      bodyEl.innerHTML = infoStateHtml({
        title: 'Comparação indisponível',
        detail: matricula
          ? 'Selecione uma competência no filtro global para comparar o registro com um grupo.'
          : 'Informe uma matrícula para consultar a comparação contextual.',
        hint: 'Nenhum dado é presumido pela interface.',
        iconName: 'scale',
      });
    }
    return { destroy() {} };
  }

  let dispose = null;

  const consultar = () => {
    dispose?.();
    dispose = createAsyncPanel(bodyEl, {
      skeleton: 'panel',
      delay: 900,
      loadingText: 'Comparando o registro com o grupo…',
      load: () => api.getAnalyticsComparacao({
        matricula,
        competencia,
        conjunto,
        grupo: grupoSelect?.value ?? GRUPOS_COMPARACAO[0].id,
        metrica: metricaSelect?.value ?? METRICAS_COMPARACAO[0].id,
        k_minimo: K_MINIMO_COMPARACAO,
      }),
      render: (target, data) => {
        target.innerHTML = comparacaoHtml(data);
      },
    });
  };

  grupoSelect?.addEventListener('change', consultar);
  metricaSelect?.addEventListener('change', consultar);
  consultar();

  return {
    destroy() {
      dispose?.();
      dispose = null;
    },
  };
}
