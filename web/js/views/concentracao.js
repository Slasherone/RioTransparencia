import { api } from '../api.js';
import { routeHref } from '../state.js';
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
  escapeHtml,
  gini as fmtGini,
  pct,
  toPercentPoints,
} from '../utils.js';
import { mountChart } from '../components/charts.js';

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Concentração',
    description: 'Participação dos maiores valores individuais e curva de Lorenz do conjunto selecionado. Concentração de remuneração não é, por si, desigualdade entre pessoas nem irregularidade.',
    iconName: 'scale',
    actions: `<a class="btn btn-sm" href="${routeHref('distribuicao')}" data-nav>${icon('bars', 'icon icon-sm')} Distribuição</a>`,
  }) + filterContext(filters, { note: 'Top 1/5/10 = maiores registros individuais; nível de agregação consta no envelope.' });

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A análise de concentração exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += '<div data-region="concentracao"></div>';

  const region = el.querySelector('[data-region="concentracao"]');
  let disposePanel = null;
  let chart = null;

  disposePanel = createAsyncPanel(region, {
    skeleton: 'cards',
    delay: 1000,
    unavailableOn404: true,
    loadingText: 'Consultando concentração e curva de Lorenz…',
    load: () => api.getAnalyticsConcentracao({ competencia, conjunto }),
    render: (target, data) => {
      chart?.dispose();
      chart = null;
      const lorenz = Array.isArray(data.lorenz) ? [...data.lorenz] : [];

      target.innerHTML = `
        <div class="grid grid-kpi">
          ${kpi({ label: 'Maior registro', iconName: 'percent', value: pct(data.top1_pct, 3), sub: 'Participação do maior valor na soma do conjunto' })}
          ${kpi({ label: 'Top 5 registros', iconName: 'percent', value: pct(data.top5_pct, 3), sub: 'Participação dos 5 maiores valores' })}
          ${kpi({ label: 'Top 10 registros', iconName: 'percent', value: pct(data.top10_pct, 3), sub: 'Participação dos 10 maiores valores' })}
          ${kpi({ label: 'Índice de Gini', iconName: 'scale', value: fmtGini(data.gini), sub: 'Calculado sobre registros, no nível declarado no envelope' })}
        </div>

        <div class="grid grid-chart-side" style="margin-top:14px">
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('trending', 'icon icon-sm')} Curva de Lorenz</div>
            </div>
            <div class="panel-body">
              <div class="chart chart-tall" id="chart-lorenz" style="height:330px" role="img"
                   aria-label="Curva de Lorenz: fração acumulada da população e da renda"></div>
              <p class="analytics-note" style="margin-top:10px">A diagonal representa igualdade perfeita. Quanto mais distante a curva, maior a concentração no recorte.</p>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('info', 'icon icon-sm')} Leitura</div>
            </div>
            <div class="panel-body">
              <dl class="metric-list">
                <div class="metric-item"><dt>Maior registro</dt><dd>${pct(data.top1_pct, 3)}</dd></div>
                <div class="metric-item"><dt>Top 5 registros</dt><dd>${pct(data.top5_pct, 3)}</dd></div>
                <div class="metric-item"><dt>Top 10 registros</dt><dd>${pct(data.top10_pct, 3)}</dd></div>
                <div class="metric-item"><dt>Gini</dt><dd>${fmtGini(data.gini)}</dd></div>
                <div class="metric-item"><dt>Pontos na curva</dt><dd>${lorenz.length}</dd></div>
              </dl>
              <div class="callout callout-warn" style="margin-top:12px">
                ${icon('alert', 'icon icon-sm')}
                <span>Concentração elevada não prova irregularidade. O índice depende do nível analisado (registros, vínculos ou matrículas) e deve ser lido junto ao envelope.</span>
              </div>
              <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
            </div>
          </section>
        </div>

        <div class="panel-foot" style="margin-top:14px;border:1px solid var(--line-soft);border-radius:10px">
          <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${escapeHtml(conjunto)}</span>
          <span class="mono">GET /api/analytics/concentracao</span>
        </div>`;

      if (lorenz.length) {
        const points = lorenz
          .map((point) => [toPercentPoints(point.fracao_populacao), toPercentPoints(point.fracao_renda)])
          .sort((a, b) => a[0] - b[0]);
        const diagonal = [[0, 0], [100, 100]];
        chart = mountChart(document.getElementById('chart-lorenz'), {
          grid: { left: 18, right: 24, top: 38, bottom: 16, containLabel: true },
          tooltip: {
            trigger: 'axis',
            formatter(params) {
              const point = params?.find((p) => p.seriesName === 'Lorenz') ?? params?.[0];
              if (!point) return '';
              return `População acumulada: ${point.value?.[0]?.toFixed(1)}%<br>Renda acumulada: ${point.value?.[1]?.toFixed(1)}%`;
            },
          },
          legend: { top: 0, right: 0 },
          xAxis: {
            type: 'value',
            min: 0,
            max: 100,
            name: 'População acumulada',
            nameLocation: 'middle',
            nameGap: 28,
            nameTextStyle: { color: '#71869e', fontSize: 10 },
            axisLine: { lineStyle: { color: '#24344a' } },
            axisTick: { show: false },
            axisLabel: { color: '#71869e', fontSize: 10, formatter: '{value}%' },
            splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
          },
          yAxis: {
            type: 'value',
            min: 0,
            max: 100,
            name: 'Renda acumulada',
            nameLocation: 'middle',
            nameGap: 38,
            nameRotate: 90,
            nameTextStyle: { color: '#71869e', fontSize: 10 },
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: { color: '#71869e', fontSize: 10, formatter: '{value}%' },
            splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
          },
          series: [
            {
              name: 'Igualdade',
              type: 'line',
              data: diagonal,
              showSymbol: false,
              lineStyle: { type: 'dashed', color: 'rgba(169, 186, 205, 0.45)', width: 1 },
              itemStyle: { color: 'rgba(169, 186, 205, 0.45)' },
              silent: true,
            },
            {
              name: 'Lorenz',
              type: 'line',
              data: points,
              showSymbol: false,
              smooth: false,
              lineStyle: { color: '#2dd4bf', width: 2.4 },
              itemStyle: { color: '#2dd4bf' },
              areaStyle: {
                color: {
                  type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
                  colorStops: [
                    { offset: 0, color: 'rgba(45, 212, 191, 0.22)' },
                    { offset: 1, color: 'rgba(45, 212, 191, 0)' },
                  ],
                },
              },
            },
          ],
          aria: { enabled: true, description: 'Curva de Lorenz com diagonal de igualdade.' },
        });
      } else {
        const chartEl = document.getElementById('chart-lorenz');
        if (chartEl) chartEl.innerHTML = '<div class="chart-empty">A API não retornou pontos para a curva de Lorenz.</div>';
      }
    },
  });

  return () => {
    disposePanel?.();
    chart?.dispose();
    chart = null;
  };
}
