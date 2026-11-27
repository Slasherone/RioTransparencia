import { api } from '../api.js';
import { areaApiValue, areaChipHtml, areaInfo, routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  kpi,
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
  shiftCompetencia,
} from '../utils.js';
import { mountChart, valueAxis, categoryAxis } from '../components/charts.js';

function metricsList(data) {
  const items = [
    ['Média bruta', money(data.media_bruta)],
    ['Mediana bruta', money(data.mediana_bruta)],
    ['P75', money(data.p75_bruta)],
    ['P90', money(data.p90_bruta)],
    ['P95', money(data.p95_bruta)],
    ['P99', money(data.p99_bruta)],
    ['Mínimo bruto', money(data.minimo_bruto)],
    ['Máximo bruto', money(data.maximo_bruto)],
  ];
  return `<dl class="metric-list">
    ${items.map(([label, value]) => `<div class="metric-item"><dt>${label}</dt><dd>${value}</dd></div>`).join('')}
  </dl>`;
}

const METRICAS = [
  { id: 'soma_bruto', label: 'Soma bruta', moeda: true },
  { id: 'soma_liquido', label: 'Soma líquida', moeda: true },
  { id: 'media_bruta', label: 'Média bruta', moeda: true },
  { id: 'mediana_bruta', label: 'Mediana bruta', moeda: true },
  { id: 'registros', label: 'Registros', moeda: false },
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

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const area = areaApiValue(filters?.area);
  const areaSelecionada = areaInfo(filters?.area);
  const areaNote = area
    ? `Recorte de área <strong>${escapeHtml(areaSelecionada.label)}</strong>${areaSelecionada.inferida ? ' — inclui classificação inferida (S/E)' : ''}. Aplicado pelo backend no resumo e na série.`
    : 'Todas as áreas da Prefeitura.';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Remunerações',
    description: 'Totais, médias e percentis calculados pelo backend para a competência e o conjunto selecionados. Valores monetários chegam como texto decimal e são apenas formatados na tela.',
    iconName: 'wallet',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    extra: areaChipHtml(filters?.area),
    note: 'Cálculos determinísticos no backend; a interface não soma nem infere valores.',
  }) + `<div class="callout callout-neutral" style="margin-bottom:14px">
      ${icon('info', 'icon icon-sm')}
      <span>${areaNote}</span>
    </div>`;

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">O filtro global de competência é obrigatório para os indicadores de remuneração.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += `
    <div data-region="resumo"></div>

    <section class="panel" style="margin-top:14px">
      <div class="panel-head">
        <div class="panel-title">${icon('trending', 'icon icon-sm')} Série histórica
          <span class="panel-sub">métrica calculada pelo backend no intervalo escolhido</span>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="serie-metrica">Métrica</label>
          <select id="serie-metrica" data-metrica>
            ${METRICAS.map((m) => `<option value="${m.id}">${m.label}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="serie-de">De</label>
          <select id="serie-de" data-de></select>
        </div>
        <div class="field">
          <label for="serie-ate">Até</label>
          <select id="serie-ate" data-ate></select>
        </div>
        <div class="field">
          <label for="serie-precos">Preços</label>
          <select id="serie-precos" data-precos>
            <option value="nominal">Nominal</option>
            <option value="real">Corrigido (IPCA)</option>
          </select>
        </div>
        <div class="field" data-referencia-field>
          <label for="serie-referencia">Mês de referência</label>
          <select id="serie-referencia" data-referencia></select>
        </div>
        <p class="analytics-note" data-precos-note style="margin-left:auto;max-width:320px"></p>
      </div>
      <div data-region="serie"></div>
    </section>`;

  const competenciasDisponiveis = monthRangeOptions(ctx.competencias, competencia);
  const deSelect = el.querySelector('[data-de]');
  const ateSelect = el.querySelector('[data-ate]');
  const metricSelect = el.querySelector('[data-metrica]');
  const precosSelect = el.querySelector('[data-precos]');
  const referenciaSelect = el.querySelector('[data-referencia]');
  const referenciaField = el.querySelector('[data-referencia-field]');
  const precosNote = el.querySelector('[data-precos-note]');
  let referenciaTouched = false;

  const optionsHtml = [...competenciasDisponiveis]
    .reverse()
    .map((comp) => `<option value="${comp}">${comp} · ${competenciaLabel(comp)}</option>`)
    .join('');
  const deDesejado = shiftCompetencia(competencia, -12);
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
          ? 'Correção pelo IPCA aplicada aos valores monetários. Registros e contagens não são corrigidos.'
          : 'Valores nominais, sem correção monetária.';
    }
  };
  syncPrecosUi();

  let disposeResumo = null;
  let disposeSerie = null;
  let serieChart = null;

  const mountResumo = () => {
    disposeResumo?.();
    disposeResumo = createAsyncPanel(el.querySelector('[data-region="resumo"]'), {
      skeleton: 'cards',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando resumo de remunerações…',
      load: () => api.getAnalyticsResumo({ competencia, conjunto, area }),
      render: (target, data) => {
        target.innerHTML = `
          <div class="grid grid-kpi">
            ${kpi({ label: 'Registros no conjunto', iconName: 'layers', value: nInt(data.registros), sub: 'Linhas de pagamento consideradas' })}
            ${kpi({ label: 'Matrículas distintas', iconName: 'users', value: nInt(data.matriculas_distintas), sub: 'Identificadores funcionais distintos' })}
            ${kpi({ label: 'Soma bruta', iconName: 'wallet', value: money(data.soma_bruto), sub: 'Soma oficial reportada' })}
            ${kpi({ label: 'Soma líquida', iconName: 'coins', value: money(data.soma_liquido), sub: 'Inclui líquidos negativos preservados' })}
          </div>

          <div class="grid grid-2" style="margin-top:14px">
            <section class="panel">
              <div class="panel-head">
                <div class="panel-title">${icon('percent', 'icon icon-sm')} Distribuição por registro</div>
              </div>
              <div class="panel-body">${metricsList(data)}</div>
              <div class="panel-foot">
                <span>Percentis calculados sobre registros, não sobre pessoas.</span>
                <span class="mono">${escapeHtml(competencia)} · ${escapeHtml(conjunto)}</span>
              </div>
            </section>

            <section class="panel">
              <div class="panel-head">
                <div class="panel-title">${icon('alert', 'icon icon-sm')} Diagnósticos da competência</div>
              </div>
              <div class="panel-body">
                <dl class="metric-list">
                  <div class="metric-item"><dt>Registros com líquido negativo</dt><dd>${nInt(data.registros_liquido_negativo)}</dd></div>
                  <div class="metric-item"><dt>Registros em chave múltipla</dt><dd>${nInt(data.registros_chave_multipla)}</dd></div>
                </dl>
                <div class="callout callout-neutral" style="margin-top:12px">
                  ${icon('info', 'icon icon-sm')}
                  <span><strong>Líquido negativo</strong> é valor válido, preservado e contabilizado (D048), não erro. <strong>Chave múltipla</strong> significa mais de um registro para a mesma chave natural: os registros <em>não</em> são consolidados automaticamente.</span>
                </div>
                <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
              </div>
            </section>
          </div>`;
      },
    });
  };

  const mountSerie = () => {
    serieChart?.dispose();
    serieChart = null;
    disposeSerie?.();
    const de = deSelect?.value ?? shiftCompetencia(competencia, -12);
    const ate = ateSelect?.value ?? competencia;
    const metrica = metricSelect?.value ?? METRICAS[0].id;
    const meta = METRICAS.find((item) => item.id === metrica) ?? METRICAS[0];
    const precosEfetivo = meta.moeda && precosSelect?.value === 'real' ? 'real' : 'nominal';
    const referencia = precosEfetivo === 'real' ? (referenciaSelect?.value || ate) : '';
    if (de > ate) {
      el.querySelector('[data-region="serie"]').innerHTML = `<div class="empty-state" style="padding:24px">
        <span class="state-icon">${icon('alert')}</span>
        <p class="state-title">Intervalo inválido</p>
        <p class="state-detail">A competência inicial deve ser anterior ou igual à final.</p>
      </div>`;
      return;
    }
    const target = el.querySelector('[data-region="serie"]');
    disposeSerie = createAsyncPanel(target, {
      skeleton: 'panel',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando série histórica…',
      load: () => api.getAnalyticsSerie({ conjunto, metrica, de, ate, area, precos: precosEfetivo, referencia }),
      render: (region, data) => {
        const pontos = Array.isArray(data.pontos) ? data.pontos : [];
        if (!pontos.length) {
          region.innerHTML = `<div class="empty-state" style="padding:28px">
            <span class="state-icon">${icon('trending')}</span>
            <p class="state-title">Série vazia</p>
            <p class="state-detail">A API não retornou pontos para o intervalo e a métrica selecionados.</p>
          </div>`;
          return;
        }
        const label = METRICAS.find((m) => m.id === (data.metrica ?? metrica))?.label ?? metrica;
        const moeda = METRICAS.find((m) => m.id === (data.metrica ?? metrica))?.moeda ?? true;
        const formatar = (valor) => (moeda ? money(valor) : nInt(valor));
        region.innerHTML = `<div class="panel-body">
          <div class="chart" id="chart-serie" style="height:280px" role="img"
               aria-label="Série histórica de ${escapeHtml(label)}"></div>
          ${correcaoHtml(data.correcao, { solicitadoReal: precosEfetivo === 'real' })}
          <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
        </div>`;
        serieChart = mountChart(document.getElementById('chart-serie'), {
          grid: { left: 8, right: 18, top: 24, bottom: 6, containLabel: true },
          tooltip: {
            trigger: 'axis',
            formatter(params) {
              const point = params?.[0];
              if (!point) return '';
              return `<strong>${escapeHtml(point.axisValueLabel)}</strong><br>${escapeHtml(label)}: ${formatar(point.value)}`;
            },
          },
          xAxis: categoryAxis(pontos.map((p) => p.competencia), {
            axisLabel: { color: '#71869e', fontSize: 10, formatter: (value) => competenciaLabel(value), hideOverlap: true },
          }),
          yAxis: valueAxis({
            axisLabel: {
              color: '#71869e',
              fontSize: 10,
              formatter(value) {
                if (!moeda) return nInt(value);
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
          series: [{
            name: label,
            type: 'line',
            smooth: false,
            symbol: 'circle',
            symbolSize: 4,
            showSymbol: pontos.length <= 30,
            data: pontos.map((p) => (p.valor === null || p.valor === undefined ? null : Number(p.valor))),
            lineStyle: { width: 2.2, color: '#38bdf8' },
            itemStyle: { color: '#38bdf8' },
            areaStyle: {
              color: {
                type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
                colorStops: [
                  { offset: 0, color: 'rgba(56, 189, 248, 0.28)' },
                  { offset: 1, color: 'rgba(56, 189, 248, 0)' },
                ],
              },
            },
          }],
          aria: { enabled: true, description: `Série histórica de ${label}.` },
        });
      },
    });
  };

  metricSelect?.addEventListener('change', () => {
    syncPrecosUi();
    mountSerie();
  });
  deSelect?.addEventListener('change', mountSerie);
  ateSelect?.addEventListener('change', () => {
    if (!referenciaTouched && referenciaSelect && ateSelect?.value) {
      referenciaSelect.value = ateSelect.value;
    }
    mountSerie();
  });
  precosSelect?.addEventListener('change', () => {
    syncPrecosUi();
    mountSerie();
  });
  referenciaSelect?.addEventListener('change', () => {
    referenciaTouched = true;
    mountSerie();
  });

  mountResumo();
  mountSerie();

  return () => {
    disposeResumo?.();
    disposeSerie?.();
    serieChart?.dispose();
    serieChart = null;
  };
}
