import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  avisosHtml,
  createAsyncPanel,
  emptyStateHtml,
  icon,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import {
  competenciaLabel,
  dateTime,
  escapeAttr,
  escapeHtml,
  money,
  monthRangeOptions,
  nInt,
  pct,
  shiftCompetencia,
} from '../utils.js';
import { PALETTE, categoryAxis, mountChart, valueAxis } from '../components/charts.js';

const METRICAS = [
  { id: 'registros', label: 'Registros', moeda: false },
  { id: 'soma_bruto', label: 'Soma bruta', moeda: true },
];

/** Bloco de proveniência da correção monetária (objeto `correcao` da API). */
function correcaoHtml(correcao, { solicitadoReal = false } = {}) {
  const c = correcao && typeof correcao === 'object' ? correcao : null;
  if (!c) return '';
  const real = c.tipo === 'real';
  const fallback = solicitadoReal && !real;
  const referencia = c.referencia ? `${c.referencia} · ${competenciaLabel(c.referencia)}` : '—';
  return `<div class="correcao-box${fallback ? ' correcao-box-warn' : ''}">
    <div class="correcao-head">${icon('coins', 'icon icon-sm')} Correção monetária
      <span class="badge badge-${real ? 'ok' : 'neutral'}">${real ? 'real' : 'nominal'}</span>
    </div>
    <dl class="correcao-list">
      <div><dt>Preços</dt><dd>${real ? 'Corrigidos (IPCA)' : 'Nominais'}</dd></div>
      <div><dt>Série</dt><dd class="mono">${escapeHtml(c.serie ?? '—')}</dd></div>
      <div><dt>Mês de referência</dt><dd class="mono">${escapeHtml(referencia)}</dd></div>
      <div><dt>Fonte</dt><dd>${escapeHtml(c.fonte ?? '—')}</dd></div>
      ${c.sha256 ? `<div><dt>Hash da série</dt><dd class="mono" title="${escapeAttr(c.sha256)}">${escapeHtml(String(c.sha256).slice(0, 16))}…</dd></div>` : ''}
      <div><dt>Obtida em</dt><dd>${escapeHtml(dateTime(c.obtido_em))}</dd></div>
    </dl>
    ${fallback ? `<div class="callout callout-warn" style="margin-top:10px">
      ${icon('alert', 'icon icon-sm')}
      <span><strong>Série do IPCA indisponível.</strong> O backend respondeu com valores nominais${c.observacao ? ` (aviso <span class="mono">${escapeHtml(c.observacao)}</span>)` : ''}. Nenhum índice foi estimado pela interface.</span>
    </div>` : (c.observacao ? `<p class="analytics-note" style="margin-top:8px">${escapeHtml(c.observacao)}</p>` : '')}
  </div>`;
}

const CONFIANCA = {
  alta: ['ok', 'Alta'],
  media: ['info', 'Média'],
  baixa: ['warn', 'Baixa'],
};

const MAX_SELECAO = 5;

/** Percentual de cobertura derivado das contagens devolvidas pela API (não é cálculo financeiro). */
function coveragePoints(value, total) {
  const n = Number(value);
  const t = Number(total);
  if (!Number.isFinite(n) || !Number.isFinite(t) || t <= 0) return null;
  return (n / t) * 100;
}

function coverageText(value, total, digits = 2) {
  const points = coveragePoints(value, total);
  return points === null ? '—' : `${points.toLocaleString('pt-BR', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}%`;
}

function coverageWidth(value, total) {
  const points = coveragePoints(value, total);
  if (points === null) return 0;
  return Math.max(0, Math.min(100, points));
}

function firstDefined(...values) {
  return values.find((value) => value !== undefined && value !== null && value !== '');
}

function areaBadge(area, inferida) {
  const label = String(area ?? '—');
  const normalized = label.toLowerCase();
  let variant = 'neutral';
  if (normalized === 'saúde') variant = 'info';
  else if (normalized === 'educação') variant = 'info';
  else if (normalized === 'administração') variant = 'neutral';
  else if (normalized === 'não classificado') variant = 'danger';
  const inference = inferida
    ? '<span class="badge badge-warn org-area-badge" title="Classificação inferida por prefixo de SIGLA_UA (D053); não é fato da fonte.">inferida</span>'
    : '';
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>${inference}`;
}

function confidenceBadge(confianca, inferida) {
  if (!confianca) return '<span class="badge badge-neutral">—</span>';
  const [variant, label] = CONFIANCA[String(confianca).toLowerCase()] ?? ['neutral', confianca];
  const title = inferida
    ? 'Confiança baixa: área atribuída por inferência de prefixo.'
    : 'Confiança do mapeamento próprio, não oficial.';
  return `<span class="badge badge-${variant}" title="${escapeAttr(title)}">${escapeHtml(label)}</span>`;
}

function mappingLabel(data) {
  const mapeamento = data?.mapeamento ?? data?.envelope?.mapeamento;
  if (!mapeamento) return '';
  const id = typeof mapeamento === 'object' ? mapeamento.id : String(mapeamento);
  const versao = typeof mapeamento === 'object' ? mapeamento.versao : '';
  if (!id) return '';
  return `${id}${versao ? `@${versao}` : ''}`;
}

function areaShareHtml(rows, total) {
  if (!Array.isArray(rows) || !rows.length || !Number.isFinite(total) || total <= 0) return '';
  const ordem = ['Saúde', 'Educação', 'Administração', 'Outros', 'Não classificado'];
  const grupos = new Map(ordem.map((area) => [area, 0]));
  for (const row of rows) {
    const area = String(row.area ?? 'Não classificado');
    grupos.set(area, (grupos.get(area) ?? 0) + Number(row.registros ?? 0));
  }
  const itens = ordem
    .filter((area) => (grupos.get(area) ?? 0) > 0)
    .map((area) => {
      const registros = grupos.get(area) ?? 0;
      return `<span class="area-share">
        <span class="area-share-name">${escapeHtml(area)}</span>
        <strong>${coverageText(registros, total)}</strong>
        <span class="area-share-count">${nInt(registros)}</span>
      </span>`;
    });
  if (!itens.length) return '';
  return `<div class="area-share-list" role="group" aria-label="Distribuição de registros por área">
    <span class="area-share-title">Por área (registros):</span>
    ${itens.join('')}
  </div>`;
}

function coverageHtml(data, rows) {
  const cob = data.cobertura && typeof data.cobertura === 'object' ? data.cobertura : {};
  const total = Number(cob.registros_total ?? 0);
  const unidades = firstDefined(
    cob.unidades_nao_mapeadas,
    data.unidades_nao_mapeadas,
    cob.unidades_sem_evidencia,
  );
  const mapeamento = mappingLabel(data);
  const itens = [
    {
      key: 'alta',
      label: 'Confiança alta',
      value: cob.mapeado_alta,
      detail: 'Prefixos com evidência documental (ex.: SMS, FUNPREVI (SMS/SME), RS).',
    },
    {
      key: 'media',
      label: 'Confiança média',
      value: cob.mapeado_media,
      detail: 'Correspondência parcial entre sigla da folha e estrutura pública.',
    },
    {
      key: 'inferida',
      label: 'Inferida',
      value: cob.inferido,
      detail: 'Prefixos S e E: rede de saúde e escolar, sem confirmação documental.',
    },
    {
      key: 'nao',
      label: 'Não classificado',
      value: cob.nao_mapeado,
      detail: 'Unidades sem evidência suficiente; não é uma área oficial.',
    },
  ];

  const semCobertura = total <= 0 || itens.every((item) => coveragePoints(item.value, total) === null);
  if (semCobertura) {
    return `<section class="panel"><div class="panel-body">
      <div class="callout callout-warn">
        ${icon('alert', 'icon icon-sm')}
        <span>A API não retornou contagens de cobertura para esta competência e conjunto. O mapeamento não foi presumido pela interface.</span>
      </div>
    </div></section>`;
  }

  return `<section class="panel">
    <div class="panel-head">
      <div class="panel-title">${icon('layers', 'icon icon-sm')} Cobertura do mapeamento
        <span class="panel-sub">${nInt(total)} registros classificados</span>
      </div>
      ${mapeamento ? `<span class="badge badge-warn mono">${escapeHtml(mapeamento)} · próprio</span>` : ''}
    </div>
    <div class="panel-body">
      <div class="coverage-grid">
        ${itens.map((item) => `<div class="coverage-card coverage-card-${item.key}">
          <div class="coverage-label">${escapeHtml(item.label)}</div>
          <div class="coverage-value">${coverageText(item.value, total)}</div>
          <div class="coverage-detail">${nInt(item.value)} registros · ${escapeHtml(item.detail)}</div>
        </div>`).join('')}
      </div>

      <div class="coverage-bar" role="img" aria-label="Composição da cobertura do mapeamento por registro">
        <span class="coverage-bar-alta" style="width:${coverageWidth(cob.mapeado_alta, total)}%"></span>
        <span class="coverage-bar-media" style="width:${coverageWidth(cob.mapeado_media, total)}%"></span>
        <span class="coverage-bar-inferida" style="width:${coverageWidth(cob.inferido, total)}%"></span>
        <span class="coverage-bar-nao" style="width:${coverageWidth(cob.nao_mapeado, total)}%"></span>
      </div>
      <div class="coverage-legend">
        <span><i class="coverage-swatch coverage-bar-alta" aria-hidden="true"></i> Alta ${coverageText(cob.mapeado_alta, total)}</span>
        <span><i class="coverage-swatch coverage-bar-media" aria-hidden="true"></i> Média ${coverageText(cob.mapeado_media, total)}</span>
        <span><i class="coverage-swatch coverage-bar-inferida" aria-hidden="true"></i> Inferida ${coverageText(cob.inferido, total)}</span>
        <span><i class="coverage-swatch coverage-bar-nao" aria-hidden="true"></i> Não classificado ${coverageText(cob.nao_mapeado, total)}</span>
      </div>
      ${areaShareHtml(rows, total)}

      <div class="callout callout-neutral" style="margin-top:12px">
        ${icon('info', 'icon icon-sm')}
        <span><strong>Não classificado:</strong> ${nInt(cob.nao_mapeado)} registros
          ${unidades === undefined
    ? ' — o contrato deste recorte não expõe a contagem de unidades por competência; na base inteira, o mapeamento documenta 3.983 unidades sem evidência (DATA_SOURCES §6.5). O recorte desta tela é por registro.'
    : ` e ${nInt(unidades)} unidades sem evidência documental.`}
          Os percentuais são calculados a partir das contagens do backend sobre <strong>registros</strong>, não sobre pessoas.
          A distribuição por área apenas agrupa as contagens da tabela, sem somar valores financeiros.</span>
      </div>
    </div>
  </section>`;
}

const COLUNAS = [
  { key: 'orgao', label: 'Órgão', type: 'text', format: (row) => `<span class="cell-main strong">${escapeHtml(row.orgao ?? row.orgao_id ?? '—')}</span>${row.orgao_id && row.orgao_id !== row.orgao ? `<span class="cell-sub mono">${escapeHtml(row.orgao_id)}</span>` : ''}` },
  { key: 'area', label: 'Área', type: 'text', format: (row) => areaBadge(row.area, row.inferida) },
  { key: 'confianca', label: 'Confiança', type: 'text', format: (row) => confidenceBadge(row.confianca, row.inferida) },
  { key: 'registros', label: 'Registros', type: 'number', align: 'num', format: (row) => nInt(row.registros) },
  { key: 'matriculas_distintas', label: 'Matrículas distintas', type: 'number', align: 'num', format: (row) => nInt(row.matriculas_distintas) },
  { key: 'soma_bruto', label: 'Soma bruta', type: 'number', align: 'num', format: (row) => money(row.soma_bruto) },
  { key: 'participacao', label: 'Participação', type: 'number', align: 'num', format: (row) => pct(row.participacao, 2) },
];

function sortValue(row, column) {
  const value = row?.[column.key];
  if (column.type === 'number') {
    const n = Number(value);
    return Number.isFinite(n) ? n : null;
  }
  return String(value ?? '').toLocaleLowerCase('pt-BR');
}

function sortRows(rows, key, dir) {
  const column = COLUNAS.find((item) => item.key === key) ?? COLUNAS[0];
  const factor = dir === 'ascending' ? 1 : -1;
  return [...rows].sort((a, b) => {
    const va = sortValue(a, column);
    const vb = sortValue(b, column);
    if (va === null && vb === null) return 0;
    if (va === null) return 1;
    if (vb === null) return -1;
    if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * factor;
    return String(va).localeCompare(String(vb), 'pt-BR') * factor;
  });
}

function totalRowHtml(data, rows, resumo) {
  const cob = data.cobertura && typeof data.cobertura === 'object' ? data.cobertura : {};
  const totalRegistros = firstDefined(cob.registros_total, data.registros_total, resumo?.registros);
  const totalSoma = firstDefined(
    cob.soma_bruto_total,
    data.soma_bruto_total,
    data.total?.soma_bruto,
    resumo?.soma_bruto,
  );

  return `<tfoot><tr>
    <td></td>
    <td class="strong">Total</td>
    <td>Todas as áreas</td>
    <td></td>
    <td class="num strong">${totalRegistros === undefined ? '—' : nInt(totalRegistros)}</td>
    <td class="num" title="Matrículas distintas não são somáveis entre órgãos">não somável</td>
    <td class="num strong" title="${totalSoma === undefined ? 'A API não informou o total financeiro; a interface não soma valores por conta própria.' : 'Total do conjunto fornecido pelo backend em /api/analytics/resumo.'}">${totalSoma === undefined ? '—' : money(totalSoma)}</td>
    <td class="num strong">${totalSoma === undefined ? '—' : '100,00%'}</td>
  </tr></tfoot>`;
}

function tableHtml(rows, state) {
  return `<div class="table-wrap">
    <table class="data-table org-table">
      <caption class="sr-only">Órgãos classificados pelo mapeamento_ua@1, com registros, matrículas distintas, soma bruta e participação</caption>
      <thead><tr>
        <th scope="col" class="check-col"><span class="sr-only">Selecionar para o gráfico</span></th>
        ${COLUNAS.map((column) => {
    const active = state.sortKey === column.key;
    const direction = active ? state.sortDir : 'none';
    const ariaSort = active ? state.sortDir : 'none';
    return `<th scope="col" class="${column.align === 'num' ? 'num' : ''}" aria-sort="${ariaSort}">
          <button type="button" class="sort-btn" data-sort="${column.key}" title="Ordenar por ${escapeAttr(column.label)}">
            ${escapeHtml(column.label)}
            <span class="sort-mark" aria-hidden="true">${active ? (direction === 'ascending' ? '▲' : '▼') : '↕'}</span>
          </button>
        </th>`;
  }).join('')}
      </tr></thead>
      <tbody>
        ${rows.map((row) => {
    const id = String(row.orgao_id ?? '');
    const selected = state.selected.has(id);
    return `<tr data-orgao-id="${escapeAttr(id)}" class="${selected ? 'org-selected' : ''}">
          <td class="check-col">
            <input type="checkbox" data-select-orgao="${escapeAttr(id)}"
              aria-label="Incluir ${escapeAttr(row.orgao ?? id)} no gráfico de evolução"
              ${selected ? 'checked' : ''}
              ${!selected && state.selected.size >= MAX_SELECAO ? 'disabled' : ''}>
          </td>
          ${COLUNAS.map((column) => `<td class="${column.align === 'num' ? 'num' : ''}">${column.format(row)}</td>`).join('')}
        </tr>`;
  }).join('')}
      </tbody>
      ${totalRowHtml(state.data, rows, state.resumo)}
    </table>
  </div>`;
}

export function render(ctx) {
  const { el, filters, competencias } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Órgãos e áreas',
    description: 'Classificação das unidades administrativas (SIGLA_UA) por órgão e área, com cobertura, confiança e sinalização de inferência. O mapeamento é próprio e não substitui a estrutura oficial.',
    iconName: 'layers',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>
      <a class="btn btn-sm" href="${routeHref('qualidade')}" data-nav>${icon('shield', 'icon icon-sm')} Qualidade</a>`,
  });

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A cobertura do mapeamento e a tabela por órgão exigem uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += `
    <div data-region="orgaos"></div>

    <section class="panel" style="margin-top:14px">
      <div class="panel-head">
        <div class="panel-title">${icon('trending', 'icon icon-sm')} Evolução por órgão
          <span class="panel-sub">até ${MAX_SELECAO} órgãos selecionados na tabela</span>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="org-metrica">Métrica</label>
          <select id="org-metrica" data-metrica>
            ${METRICAS.map((m) => `<option value="${m.id}">${m.label}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="org-de">De</label>
          <select id="org-de" data-de></select>
        </div>
        <div class="field">
          <label for="org-ate">Até</label>
          <select id="org-ate" data-ate></select>
        </div>
        <div class="field">
          <label for="org-precos">Preços</label>
          <select id="org-precos" data-precos>
            <option value="nominal">Nominal</option>
            <option value="real">Corrigido (IPCA)</option>
          </select>
        </div>
        <div class="field" data-referencia-field>
          <label for="org-referencia">Mês de referência</label>
          <select id="org-referencia" data-referencia></select>
        </div>
        <p class="analytics-note" style="margin-left:auto;max-width:360px">
          A série é calculada pelo backend para os órgãos escolhidos. Órgãos com classificação inferida aparecem marcados na legenda.
        </p>
        <p class="analytics-note" data-precos-note style="flex-basis:100%"></p>
      </div>
      <div data-region="evolucao"></div>
    </section>`;

  const region = el.querySelector('[data-region="orgaos"]');
  const evolutionRegion = el.querySelector('[data-region="evolucao"]');
  const metricSelect = el.querySelector('[data-metrica]');
  const deSelect = el.querySelector('[data-de]');
  const ateSelect = el.querySelector('[data-ate]');
  const precosSelect = el.querySelector('[data-precos]');
  const referenciaSelect = el.querySelector('[data-referencia]');
  const referenciaField = el.querySelector('[data-referencia-field]');
  const precosNote = el.querySelector('[data-precos-note]');
  let referenciaTouched = false;

  const competenciasDisponiveis = monthRangeOptions(competencias, competencia);
  const optionsHtml = [...competenciasDisponiveis]
    .reverse()
    .map((comp) => `<option value="${comp}">${comp} · ${competenciaLabel(comp)}</option>`)
    .join('');
  const deDesejado = shiftCompetencia(competencia, -11);
  const dePadrao = competenciasDisponiveis.includes(deDesejado)
    ? deDesejado
    : (competenciasDisponiveis[0] ?? competencia);
  if (deSelect) {
    deSelect.innerHTML = optionsHtml;
    deSelect.value = dePadrao;
  }
  if (ateSelect) {
    ateSelect.innerHTML = optionsHtml;
    ateSelect.value = competencia;
  }
  if (referenciaSelect) {
    referenciaSelect.innerHTML = optionsHtml;
    referenciaSelect.value = competencia;
  }

  const syncPrecosUi = () => {
    const meta = METRICAS.find((item) => item.id === (metricSelect?.value ?? METRICAS[0].id)) ?? METRICAS[0];
    if (precosSelect) {
      if (!meta.moeda) precosSelect.value = 'nominal';
      precosSelect.disabled = !meta.moeda;
    }
    const real = meta.moeda && precosSelect?.value === 'real';
    if (referenciaSelect) referenciaSelect.disabled = !real;
    if (referenciaField) referenciaField.hidden = !real;
    if (precosNote) {
      precosNote.textContent = !meta.moeda
        ? 'A métrica Registros é uma contagem e não é corrigida: o IPCA se aplica apenas a valores monetários.'
        : real
          ? 'Correção pelo IPCA aplicada aos valores monetários. Registros não são corrigidos.'
          : 'Valores nominais, sem correção monetária.';
    }
  };
  syncPrecosUi();

  let disposeOrgaos = null;
  let disposeEvolucao = null;
  let chart = null;
  const state = {
    data: null,
    resumo: null,
    rows: [],
    selected: new Set(),
    sortKey: 'soma_bruto',
    sortDir: 'descending',
  };

  const renderTable = () => {
    const host = region.querySelector('[data-table-host]');
    if (!host) return;
    state.rows = sortRows(state.rows, state.sortKey, state.sortDir);
    host.innerHTML = tableHtml(state.rows, state);
    bindTable(host);
  };

  const updateSelectionUi = () => {
    const host = region.querySelector('[data-table-host]');
    if (!host) return;
    host.querySelectorAll('tr[data-orgao-id]').forEach((tr) => {
      const id = tr.dataset.orgaoId;
      tr.classList.toggle('org-selected', state.selected.has(id));
      const input = tr.querySelector('input[data-select-orgao]');
      if (input) {
        input.checked = state.selected.has(id);
        input.disabled = !state.selected.has(id) && state.selected.size >= MAX_SELECAO;
      }
    });
    const counter = region.querySelector('[data-selected-count]');
    if (counter) counter.textContent = `${state.selected.size} de ${MAX_SELECAO} selecionados`;
  };

  const bindTable = (host) => {
    host.querySelectorAll('[data-sort]').forEach((button) => {
      button.addEventListener('click', () => {
        const key = button.dataset.sort;
        if (state.sortKey === key) {
          state.sortDir = state.sortDir === 'ascending' ? 'descending' : 'ascending';
        } else {
          state.sortKey = key;
          state.sortDir = key === 'orgao' || key === 'area' || key === 'confianca' ? 'ascending' : 'descending';
        }
        renderTable();
      });
    });

    host.querySelectorAll('input[data-select-orgao]').forEach((input) => {
      input.addEventListener('change', () => {
        const id = input.dataset.selectOrgao;
        if (!id) return;
        if (input.checked) {
          if (state.selected.size >= MAX_SELECAO) {
            input.checked = false;
            return;
          }
          state.selected.add(id);
        } else {
          state.selected.delete(id);
        }
        updateSelectionUi();
        mountEvolution();
      });
    });
  };

  const renderOrgaos = (target, payload) => {
    const data = payload.orgaos ?? payload;
    state.data = data;
    state.resumo = payload.resumo ?? null;
    state.rows = Array.isArray(data.orgaos) ? data.orgaos : [];

    if (!state.rows.length) {
      target.innerHTML = `${avisosHtml(data.avisos)}
        <section class="panel">
          ${emptyStateHtml({
    title: 'Nenhum órgão retornado',
    detail: 'A API não devolveu órgãos para esta competência e conjunto. O mapeamento não foi presumido pela interface.',
    iconName: 'layers',
  })}
          <div class="panel-body">${provenanceDetails(data.envelope, data.avisos)}</div>
        </section>`;
      return;
    }

    const ordered = sortRows(state.rows, 'soma_bruto', 'descending');
    state.selected = new Set(ordered.slice(0, Math.min(3, MAX_SELECAO)).map((row) => String(row.orgao_id ?? '')).filter(Boolean));

    target.innerHTML = `${avisosHtml(data.avisos)}
      <div class="callout callout-warn">
        ${icon('alert', 'icon icon-sm')}
        <span><strong>Mapeamento próprio, não oficial.</strong> A classificação usa <span class="mono">${escapeHtml(mappingLabel(data) || 'mapeamento_ua@1')}</span> e é derivada do prefixo de <code>SIGLA_UA</code>.
          <code>SIGLA_UA</code> mede <strong>lotação em unidade administrativa</strong>, não a força de trabalho do órgão, e a estrutura mudou ao menos três vezes no período coberto (D053).</span>
      </div>

      <div style="margin-top:14px">${coverageHtml(data, state.rows)}</div>

      <section class="panel" style="margin-top:14px">
        <div class="panel-head">
          <div class="panel-title">${icon('database', 'icon icon-sm')} Órgãos classificados
            <span class="panel-sub">${nInt(state.rows.length)} órgãos · ordenável</span>
          </div>
          <span class="badge badge-neutral" data-selected-count>${Math.min(3, state.rows.length)} de ${MAX_SELECAO} selecionados</span>
        </div>
        <div class="org-select-hint">
          ${icon('info', 'icon icon-sm')}
          <span>Marque até <strong>${MAX_SELECAO} órgãos</strong> para comparar no gráfico abaixo. A seleção não altera os números da tabela.</span>
        </div>
        <div data-table-host></div>
        <div class="panel-foot">
          <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${escapeHtml(conjunto)}</span>
          <span class="mono">GET /api/analytics/orgaos</span>
        </div>
        <div class="panel-body" style="padding-top:10px">
          <p class="analytics-note">
            <strong>Registro ≠ pessoa.</strong> “Matrículas distintas” conta identificadores, não pessoas. A soma bruta agrega registros do conjunto declarado e a participação é calculada pelo backend.
            A linha de total usa a soma bruta de <span class="mono">/api/analytics/resumo</span>; a interface não soma valores por conta própria.
          </p>
          ${provenanceDetails(data.envelope, data.avisos)}
        </div>
      </section>`;

    renderTable();
    updateSelectionUi();
    mountEvolution();
  };

  const mountEvolution = () => {
    chart?.dispose();
    chart = null;
    disposeEvolucao?.();
    const de = deSelect?.value ?? dePadrao;
    const ate = ateSelect?.value ?? competencia;
    const ids = [...state.selected];
    const metrica = metricSelect?.value ?? METRICAS[0].id;
    const meta = METRICAS.find((item) => item.id === metrica) ?? METRICAS[0];
    const precosEfetivo = meta.moeda && precosSelect?.value === 'real' ? 'real' : 'nominal';
    const referencia = precosEfetivo === 'real' ? (referenciaSelect?.value || ate) : '';

    if (!ids.length) {
      evolutionRegion.innerHTML = `<div class="org-chart-empty">${icon('activity', 'icon icon-sm')} Selecione ao menos um órgão na tabela para montar a série.</div>`;
      return;
    }
    if (de > ate) {
      evolutionRegion.innerHTML = `<div class="org-chart-empty">${icon('alert', 'icon icon-sm')} A competência inicial deve ser anterior ou igual à final.</div>`;
      return;
    }

    disposeEvolucao = createAsyncPanel(evolutionRegion, {
      skeleton: 'panel',
      delay: 900,
      loadingText: 'Consultando evolução dos órgãos selecionados…',
      load: () => api.getAnalyticsEvolucaoOrgao({
        de,
        ate,
        conjunto,
        metrica,
        orgaos: ids.join(','),
        precos: precosEfetivo,
        referencia,
      }),
      render: (target, data) => {
        const series = Array.isArray(data.series) ? data.series : [];
        const temPontos = series.some((serie) => Array.isArray(serie.pontos) && serie.pontos.length);
        if (!series.length || !temPontos) {
          target.innerHTML = `${emptyStateHtml({
    title: 'Série vazia',
    detail: 'A API não retornou pontos para os órgãos, o intervalo e a métrica selecionados. Nenhum zero foi inventado.',
    iconName: 'trending',
  })}
            <div class="panel-body">${provenanceDetails(data.envelope, data.avisos)}</div>`;
          return;
        }

        const meta = METRICAS.find((m) => m.id === (data.metrica ?? metrica)) ?? METRICAS[0];
        const formatar = (valor) => (meta.moeda ? money(valor) : nInt(valor));
        const competenciasEixo = [...new Set(series.flatMap((s) => (Array.isArray(s.pontos) ? s.pontos.map((p) => p.competencia) : [])))].sort();

        target.innerHTML = `<div class="panel-body">
          <div class="chart" id="chart-orgaos-evolucao" style="height:320px" role="img"
               aria-label="Evolução de ${escapeAttr(meta.label)} por órgão"></div>
          <p class="analytics-note" style="margin-top:10px">
            ${escapeHtml(meta.label)} por competência, calculada no backend. Série agregada; nenhum registro individual é exibido.
          </p>
          ${correcaoHtml(data.correcao, { solicitadoReal: precosEfetivo === 'real' })}
          <div style="margin-top:10px">${provenanceDetails(data.envelope, data.avisos)}</div>
        </div>`;

        chart = mountChart(document.getElementById('chart-orgaos-evolucao'), {
          grid: { left: 8, right: 18, top: 40, bottom: 8, containLabel: true },
          legend: {
            type: 'scroll',
            top: 2,
            textStyle: { color: '#a9bacd', fontSize: 10.5 },
          },
          tooltip: {
            trigger: 'axis',
            formatter(params) {
              if (!Array.isArray(params) || !params.length) return '';
              const competence = params[0].axisValue;
              return `<strong>${escapeHtml(competence)} · ${escapeHtml(competenciaLabel(competence))}</strong><br>
                ${params.map((point) => `${point.marker}${escapeHtml(point.seriesName)}: ${formatar(point.value)}`).join('<br>')}`;
            },
          },
          xAxis: categoryAxis(competenciasEixo, {
            axisLabel: {
              color: '#71869e',
              fontSize: 10,
              formatter: (value) => competenciaLabel(value),
              hideOverlap: true,
            },
          }),
          yAxis: valueAxis({
            axisLabel: {
              color: '#71869e',
              fontSize: 10,
              formatter(value) {
                if (!meta.moeda) return nInt(value);
                try {
                  return new Intl.NumberFormat('pt-BR', {
                    style: 'currency', currency: 'BRL', notation: 'compact', maximumFractionDigits: 1,
                  }).format(value);
                } catch {
                  return nInt(value);
                }
              },
            },
          }),
          series: series.map((serie, index) => {
            const porCompetencia = new Map(
              (Array.isArray(serie.pontos) ? serie.pontos : []).map((ponto) => [ponto.competencia, ponto.valor]),
            );
            const nome = `${serie.orgao ?? serie.orgao_id ?? '—'}${serie.inferida ? ' (inferida)' : ''}`;
            return {
              name: nome,
              type: 'line',
              smooth: false,
              symbol: 'circle',
              symbolSize: 4,
              showSymbol: competenciasEixo.length <= 24,
              connectNulls: false,
              data: competenciasEixo.map((comp) => {
                const value = porCompetencia.get(comp);
                return value === null || value === undefined ? null : Number(value);
              }),
              lineStyle: { width: 2, color: PALETTE[index % PALETTE.length] },
              itemStyle: { color: PALETTE[index % PALETTE.length] },
              emphasis: { focus: 'series' },
            };
          }),
          aria: {
            enabled: true,
            description: `Evolução de ${meta.label} dos órgãos selecionados no período.`,
          },
        });
      },
    });
  };

  const mountOrgaos = () => {
    disposeOrgaos?.();
    disposeOrgaos = createAsyncPanel(region, {
      skeleton: 'cards',
      delay: 1000,
      loadingText: 'Consultando cobertura, órgãos e total do conjunto…',
      load: async () => {
        const [orgaos, resumo] = await Promise.all([
          api.getAnalyticsOrgaos({ competencia, conjunto }),
          api.getAnalyticsResumo({ competencia, conjunto }),
        ]);
        return { orgaos, resumo };
      },
      render: renderOrgaos,
    });
  };

  metricSelect?.addEventListener('change', () => {
    syncPrecosUi();
    mountEvolution();
  });
  deSelect?.addEventListener('change', mountEvolution);
  ateSelect?.addEventListener('change', () => {
    if (!referenciaTouched && referenciaSelect && ateSelect?.value) {
      referenciaSelect.value = ateSelect.value;
    }
    mountEvolution();
  });
  precosSelect?.addEventListener('change', () => {
    syncPrecosUi();
    mountEvolution();
  });
  referenciaSelect?.addEventListener('change', () => {
    referenciaTouched = true;
    mountEvolution();
  });

  mountOrgaos();

  return () => {
    disposeOrgaos?.();
    disposeEvolucao?.();
    chart?.dispose();
    chart = null;
  };
}
