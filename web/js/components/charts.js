/**
 * Integração com Apache ECharts (vendorizado, sem CDN).
 * Todos os gráficos são alimentados por respostas da API; nenhum dado local
 * é inventado. Em caso de ausência de dados, o chamador exibe estado vazio.
 */

import { isReducedMotion, nInt } from '../utils.js';

export const PALETTE = ['#38bdf8', '#2dd4bf', '#818cf8', '#fbbf24', '#f472b6', '#34d399', '#60a5fa', '#f97316'];

const FONT_FAMILY = '"Segoe UI", system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif';

export function chartBase() {
  return {
    backgroundColor: 'transparent',
    color: PALETTE,
    animation: !isReducedMotion(),
    animationDuration: 380,
    textStyle: { fontFamily: FONT_FAMILY, color: '#a9bacd', fontSize: 11 },
    tooltip: {
      backgroundColor: 'rgba(10, 16, 24, 0.96)',
      borderColor: '#31455f',
      borderWidth: 1,
      textStyle: { color: '#e9f0f8', fontFamily: FONT_FAMILY, fontSize: 12 },
      extraCssText: 'box-shadow: 0 18px 40px -24px rgba(0,0,0,.9); border-radius: 8px;',
      confine: true,
    },
    legend: {
      textStyle: { color: '#a9bacd', fontFamily: FONT_FAMILY, fontSize: 11 },
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
    },
  };
}

export function valueAxis(extra = {}) {
  return {
    type: 'value',
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: {
      color: '#71869e',
      fontSize: 10,
      formatter: (value) => nInt(value),
    },
    splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
    ...extra,
  };
}

export function categoryAxis(data, extra = {}) {
  return {
    type: 'category',
    data,
    axisLine: { lineStyle: { color: '#24344a' } },
    axisTick: { show: false },
    axisLabel: { color: '#71869e', fontSize: 10, hideOverlap: true },
    ...extra,
  };
}

export function mountChart(el, option) {
  if (!el) return { dispose() {} };
  if (!window.echarts) {
    el.innerHTML = '<div class="chart-empty">Biblioteca de gráficos indisponível (vendor não carregado).</div>';
    return { dispose() {}, setOption() {} };
  }
  const chart = window.echarts.init(el, null, { renderer: 'canvas' });
  chart.setOption({ ...chartBase(), ...option }, true);

  let frame = 0;
  const resize = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => chart.resize());
  };
  let observer = null;
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(resize);
    observer.observe(el);
  } else {
    window.addEventListener('resize', resize);
  }

  return {
    chart,
    setOption(next) {
      chart.setOption(next, true);
    },
    dispose() {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener('resize', resize);
      chart.dispose();
    },
  };
}

/** Componente de gráfico com título e nota de rodapé. */
export function chartPanel({ title, sub = '', iconName = 'trending', bodyId, height = '260px', note = '' }) {
  return `<section class="panel">
    <div class="panel-head">
      <div class="panel-title">
        <svg class="icon icon-sm" aria-hidden="true"><use href="#i-${iconName}"></use></svg>
        ${title}
        ${sub ? `<span class="panel-sub">${sub}</span>` : ''}
      </div>
    </div>
    <div class="panel-body">
      <div class="chart" id="${bodyId}" style="height:${height}" role="img"></div>
      ${note ? `<p class="analytics-note" style="margin-top:10px">${note}</p>` : ''}
    </div>
  </section>`;
}
