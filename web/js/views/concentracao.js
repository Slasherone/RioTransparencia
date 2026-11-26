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
  gini as fmtGini,
  nInt,
  pct,
  toPercentPoints,
} from '../utils.js';
import { mountChart } from '../components/charts.js';

/** Percentual de um valor individual; casas configuráveis para não zerar 0,0153%. */
function pctIndividual(value, digits = 3) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  const points = Math.abs(n) <= 1 ? n * 100 : n;
  return `${points.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Concentração',
    description: 'Participação dos 1%, 5% e 10% mais bem remunerados e dos maiores pagamentos individuais, com curva de Lorenz. A unidade é registro de pagamento, não pessoa; concentração não é, por si, desigualdade entre pessoas nem irregularidade.',
    iconName: 'scale',
    actions: `<a class="btn btn-sm" href="${routeHref('distribuicao')}" data-nav>${icon('bars', 'icon icon-sm')} Distribuição</a>`,
  }) + filterContext(filters, { note: 'Percentuais populacionais usam os limiares p99/p95/p90; maiores registros individuais são uma leitura separada.' });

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
          ${kpi({ label: '1% mais bem remunerado', iconName: 'percent', value: pct(data.top1_pct, 2), sub: `Registros ≥ p99 · ${nInt(data.n_registros_top1)} registros`, foot: '<span class="chip chip-info">participação populacional</span>' })}
          ${kpi({ label: '5% mais bem remunerado', iconName: 'percent', value: pct(data.top5_pct, 2), sub: `Registros ≥ p95 · ${nInt(data.n_registros_top5)} registros`, foot: '<span class="chip chip-info">participação populacional</span>' })}
          ${kpi({ label: '10% mais bem remunerado', iconName: 'percent', value: pct(data.top10_pct, 2), sub: `Registros ≥ p90 · ${nInt(data.n_registros_top10)} registros`, foot: '<span class="chip chip-info">participação populacional</span>' })}
          ${kpi({ label: 'Índice de Gini', iconName: 'scale', value: fmtGini(data.gini), sub: `Calculado sobre ${nInt(data.n_registros_base ?? data.n)} registros de pagamento` })}
        </div>

        <div class="grid grid-chart-side" style="margin-top:14px">
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('trending', 'icon icon-sm')} Curva de Lorenz de registros
                <span class="panel-sub">unidade: registro de pagamento</span>
              </div>
            </div>
            <div class="panel-body">
              <div class="chart chart-tall" id="chart-lorenz" style="height:330px" role="img"
                   aria-label="Curva de Lorenz de registros de pagamento: registros acumulados e soma bruta acumulada"></div>
              <p class="analytics-note" style="margin-top:10px">
                A diagonal representa igualdade perfeita. A curva ordena registros de pagamento, não pessoas, e descreve a distribuição dos valores individuais; não é a mesma leitura dos percentuais populacionais acima.
              </p>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('info', 'icon icon-sm')} Leitura</div>
            </div>
            <div class="panel-body">
              <dl class="metric-list">
                <div class="metric-item"><dt>1% mais bem remunerado (≥ p99)</dt><dd>${pct(data.top1_pct, 2)} <span style="color:var(--text-faint)">· ${nInt(data.n_registros_top1)} reg.</span></dd></div>
                <div class="metric-item"><dt>5% mais bem remunerado (≥ p95)</dt><dd>${pct(data.top5_pct, 2)} <span style="color:var(--text-faint)">· ${nInt(data.n_registros_top5)} reg.</span></dd></div>
                <div class="metric-item"><dt>10% mais bem remunerado (≥ p90)</dt><dd>${pct(data.top10_pct, 2)} <span style="color:var(--text-faint)">· ${nInt(data.n_registros_top10)} reg.</span></dd></div>
                <div class="metric-item"><dt>Gini</dt><dd>${fmtGini(data.gini)}</dd></div>
                <div class="metric-item"><dt>Registros na base</dt><dd>${nInt(data.n_registros_base ?? data.n)}</dd></div>
                <div class="metric-item"><dt>Pontos na curva</dt><dd>${lorenz.length}</dd></div>
              </dl>
              <div class="callout callout-warn" style="margin-top:12px">
                ${icon('alert', 'icon icon-sm')}
                <span><strong>Leitura responsável:</strong> concentração elevada não prova irregularidade. A unidade é <strong>registro de pagamento, não pessoa</strong>; empates no limiar entram inteiros, então a fração de registros incluída pode não ser exatamente 1%/5%/10%.</span>
              </div>
              <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
            </div>
          </section>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('coins', 'icon icon-sm')} Maiores pagamentos individuais
              <span class="panel-sub">valores individuais, não fatias da população</span>
            </div>
          </div>
          <div class="panel-body">
            <dl class="metric-list">
              <div class="metric-item"><dt>Maior registro individual</dt><dd>${pctIndividual(data.maior_registro_pct, 4)}</dd></div>
              <div class="metric-item"><dt>5 maiores registros individuais</dt><dd>${pctIndividual(data.top5_registros_pct, 3)}</dd></div>
              <div class="metric-item"><dt>10 maiores registros individuais</dt><dd>${pctIndividual(data.top10_registros_pct, 3)}</dd></div>
            </dl>
            <div class="callout callout-neutral" style="margin-top:12px">
              ${icon('info', 'icon icon-sm')}
              <span>Participação do maior pagamento, dos 5 maiores e dos 10 maiores registros na soma bruta do conjunto. <strong>Não são 1%, 5% ou 10% da população</strong> — são valores individuais destacados apenas para leitura complementar.</span>
            </div>
          </div>
          <div class="panel-foot">
            <span>${nInt(data.n_registros_base ?? data.n)} registros de pagamento na base</span>
            <span class="mono">GET /api/analytics/concentracao</span>
          </div>
        </section>`;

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
              return `Registros acumulados: ${point.value?.[0]?.toFixed(1)}%<br>Soma bruta acumulada: ${point.value?.[1]?.toFixed(1)}%`;
            },
          },
          legend: { top: 0, right: 0 },
          xAxis: {
            type: 'value',
            min: 0,
            max: 100,
            name: 'Registros acumulados',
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
            name: 'Soma bruta acumulada',
            nameLocation: 'middle',
            nameGap: 42,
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
