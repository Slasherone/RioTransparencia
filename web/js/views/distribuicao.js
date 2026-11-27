import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import {
  competenciaLabel,
  escapeHtml,
  money,
  nInt,
  pct,
} from '../utils.js';
import { mountChart } from '../components/charts.js';
import {
  faixasBarHtml,
  faixasParam,
  faixasRanges,
  normalizarConfig,
  openFaixasEditor,
} from '../components/faixas.js';

function faixaRange(faixa) {
  const min = faixa?.minimo === null || faixa?.minimo === undefined ? 'sem limite' : money(faixa.minimo);
  const max = faixa?.maximo === null || faixa?.maximo === undefined ? 'sem limite' : money(faixa.maximo);
  return `${min} — ${max}`;
}

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Distribuição',
    description: 'Quantidade de registros por faixa de remuneração e percentis do conjunto selecionado. As faixas são recortes analíticos, não limites legais ou normativos.',
    iconName: 'bars',
    actions: `<a class="btn btn-sm" href="${routeHref('concentracao')}" data-nav>${icon('scale', 'icon icon-sm')} Concentração</a>`,
  }) + filterContext(filters, { note: 'Faixas calculadas pelo backend; a interface não reclassifica registros.' })
    + '<div data-region="faixas-config"></div>'
    + `<p class="analytics-note faixas-range-note">A Distribuição converte os limites configurados em intervalos
        (0 até o primeiro limite, entre limites consecutivos e a partir do último). O backend calcula as faixas.</p>`;

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A distribuição exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += '<div data-region="distribuicao"></div>';

  const region = el.querySelector('[data-region="distribuicao"]');
  const faixasRegion = el.querySelector('[data-region="faixas-config"]');
  let configFaixas = normalizarConfig(null);
  let faixasIndisponiveis = false;
  let disposePanel = null;
  let chart = null;
  let destroyed = false;

  const renderFaixasBar = () => {
    if (!faixasRegion) return;
    faixasRegion.innerHTML = faixasBarHtml(configFaixas, {
      indisponivel: faixasIndisponiveis,
      label: 'Limites em uso',
    });
    faixasRegion.querySelector('[data-editar-faixas]')?.addEventListener('click', () => {
      openFaixasEditor({
        config: configFaixas,
        onSaved: (config) => {
          configFaixas = normalizarConfig(config);
          faixasIndisponiveis = false;
          renderFaixasBar();
          mountPanel();
        },
      });
    });
  };

  const panelOptions = () => ({
    skeleton: 'panel',
    delay: 1000,
    unavailableOn404: true,
    loadingText: 'Consultando distribuição por faixa…',
    load: () => api.getAnalyticsDistribuicao({
      competencia,
      conjunto,
      faixas: faixasRanges(configFaixas),
    }),
    render: (target, data) => {
      chart?.dispose();
      chart = null;
      const faixas = Array.isArray(data.faixas) ? data.faixas : [];
      const percentis = data.percentis && typeof data.percentis === 'object' ? Object.entries(data.percentis) : [];

      if (!faixas.length && !percentis.length) {
        target.innerHTML = `<section class="panel"><div class="empty-state">
          <span class="state-icon">${icon('bars')}</span>
          <p class="state-title">Distribuição vazia</p>
          <p class="state-detail">A API não retornou faixas nem percentis para este recorte.</p>
          <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
        </div></section>`;
        return;
      }

      target.innerHTML = `
        <div class="grid grid-chart-side">
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('bars', 'icon icon-sm')} Registros por faixa
                <span class="panel-sub">${nInt(faixas.length)} faixas</span>
              </div>
            </div>
            <div class="panel-body">
              <div class="chart chart-tall" id="chart-faixas" style="height:330px" role="img"
                   aria-label="Quantidade de registros por faixa de remuneração"></div>
              <p class="analytics-note" style="margin-top:10px">Contagem de registros, não de pessoas. A mesma matrícula pode aparecer em mais de um registro.</p>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('percent', 'icon icon-sm')} Percentis</div>
            </div>
            <div class="panel-body">
              ${percentis.length ? `<dl class="metric-list">
                ${percentis.map(([key, value]) => `<div class="metric-item"><dt>${escapeHtml(key)}</dt><dd>${money(value)}</dd></div>`).join('')}
              </dl>` : '<p class="state-hint">Percentis não retornados pela API.</p>'}
              <div class="callout callout-neutral" style="margin-top:12px">
                ${icon('info', 'icon icon-sm')}
                <span>Percentis são medidas de posição. Não rotulam registros como anômalos ou irregulares.</span>
              </div>
              <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
            </div>
          </section>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Composição das faixas</div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Faixa</th>
                  <th scope="col">Intervalo</th>
                  <th scope="col" class="num">Registros</th>
                  <th scope="col" class="num">Participação</th>
                </tr>
              </thead>
              <tbody>
                ${faixas.map((faixa) => `<tr>
                  <td class="strong">${escapeHtml(faixa.rotulo ?? '—')}</td>
                  <td class="mono" style="color:var(--text-mute)">${escapeHtml(faixaRange(faixa))}</td>
                  <td class="num">${nInt(faixa.registros)}</td>
                  <td class="num">${pct(faixa.participacao, 2)}</td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>
          <div class="panel-foot">
            <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${escapeHtml(conjunto)}</span>
            <span class="mono">GET /api/analytics/distribuicao</span>
          </div>
        </section>`;

      if (faixas.length) {
        const ordered = [...faixas].sort((a, b) => Number(a.minimo ?? 0) - Number(b.minimo ?? 0));
        chart = mountChart(document.getElementById('chart-faixas'), {
          grid: { left: 8, right: 26, top: 10, bottom: 6, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
            formatter(params) {
              const point = params?.[0];
              if (!point) return '';
              const faixa = ordered[point.dataIndex];
              return `<strong>${escapeHtml(faixa.rotulo ?? '')}</strong><br>
                ${escapeHtml(faixaRange(faixa))}<br>
                Registros: ${nInt(faixa.registros)}<br>
                Participação: ${pct(faixa.participacao, 2)}`;
            },
          },
          xAxis: {
            type: 'value',
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: { color: '#71869e', fontSize: 10, formatter: (v) => nInt(v) },
            splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: ordered.map((faixa) => faixa.rotulo ?? '—'),
            axisLine: { lineStyle: { color: '#24344a' } },
            axisTick: { show: false },
            axisLabel: { color: '#a9bacd', fontSize: 10.5 },
          },
          series: [{
            type: 'bar',
            data: ordered.map((faixa) => Number(faixa.registros ?? 0)),
            barMaxWidth: 20,
            itemStyle: {
              borderRadius: [0, 4, 4, 0],
              color: {
                type: 'linear', x: 0, y: 0, x2: 1, y2: 0,
                colorStops: [
                  { offset: 0, color: 'rgba(14, 116, 144, 0.65)' },
                  { offset: 1, color: '#38bdf8' },
                ],
              },
            },
            label: {
              show: true,
              position: 'right',
              color: '#a9bacd',
              fontSize: 10,
              formatter: (params) => nInt(params.value),
            },
          }],
          aria: { enabled: true, description: 'Barras horizontais com registros por faixa de remuneração.' },
        });
      } else {
        const chartEl = document.getElementById('chart-faixas');
        if (chartEl) chartEl.innerHTML = '<div class="chart-empty">Sem faixas retornadas.</div>';
      }
    },
  });

  const mountPanel = () => {
    disposePanel?.();
    disposePanel = createAsyncPanel(region, panelOptions());
  };

  renderFaixasBar();
  mountPanel();

  api.getConfigFaixas()
    .then((raw) => {
      if (destroyed) return;
      const proxima = normalizarConfig(raw);
      const mudou = faixasParam(proxima) !== faixasParam(configFaixas);
      configFaixas = proxima;
      faixasIndisponiveis = false;
      renderFaixasBar();
      if (mudou) mountPanel();
    })
    .catch(() => {
      if (destroyed) return;
      faixasIndisponiveis = true;
      renderFaixasBar();
    });

  return () => {
    destroyed = true;
    disposePanel?.();
    chart?.dispose();
    chart = null;
  };
}
