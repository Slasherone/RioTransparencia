import { api } from '../api.js';
import { routeHref, updateRouteQuery } from '../state.js';
import {
  createAsyncPanel,
  emptyStateHtml,
  errorStateHtml,
  filterContext,
  icon,
  kpi,
  loadingInlineHtml,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import {
  competenciaLabel,
  escapeAttr,
  escapeHtml,
  money,
  nDec,
  nInt,
  pct,
  truncate,
} from '../utils.js';
import { mountChart } from '../components/charts.js';
import { abrirPerfil } from '../handoff.js';
import {
  ORDENS_ANOMALIA,
  TAMANHOS_PAGINA,
  bindPager,
  destroyRegistrosTable,
  mountRegistrosTable,
  ordemOptionsHtml,
  pagerHtml,
  registroColumns,
  tamanhoOptionsHtml,
} from '../components/registros.js';

const METODOS = [
  { id: 'iqr', label: 'IQR (intervalo interquartil)', padrao: 1.5 },
  { id: 'zscore', label: 'Z-score (média e desvio-padrão)', padrao: 3 },
];

const CRITERIOS = {
  iqr_acima: 'IQR · acima do limite superior',
  iqr_abaixo: 'IQR · abaixo do limite inferior',
  zscore_acima: 'z-score · acima do limite superior',
  zscore_abaixo: 'z-score · abaixo do limite inferior',
};

function metodoInfo(id) {
  return METODOS.find((item) => item.id === id) ?? METODOS[0];
}

function metodoLabel(id) {
  return id === 'zscore' ? 'z-score' : 'IQR';
}

function criterioBadge(criterio) {
  const acima = String(criterio ?? '').endsWith('_acima');
  return `<span class="badge ${acima ? 'badge-warn' : 'badge-info'}">${escapeHtml(CRITERIOS[criterio] ?? criterio ?? '—')}</span>`;
}

export function render(ctx) {
  const { el, filters, params, navigate } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  const metodoParam = params?.get('metodo');
  const metodoInicial = METODOS.some((item) => item.id === metodoParam) ? metodoParam : 'iqr';
  const limiarParam = Number(params?.get('limiar'));
  const limiarInicial = Number.isFinite(limiarParam) && limiarParam > 0 && limiarParam <= 10
    ? limiarParam
    : metodoInfo(metodoInicial).padrao;

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Anomalias',
    description: 'Outliers estatísticos de valor bruto por IQR ou z-score, com a referência usada e a distinção entre as duas caudas. Outlier é sinal estatístico, nunca irregularidade comprovada.',
    iconName: 'activity',
    actions: `<a class="btn btn-sm" href="${routeHref('supersalarios')}">${icon('coins', 'icon icon-sm')} Supersalários</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}">${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'O método e o limiar alteram a referência; eles ficam na URL e nos filtros exibidos.',
  });

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A detecção de anomalias exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += `
    <section class="panel">
      <div class="panel-head">
        <div class="panel-title">${icon('sliders', 'icon icon-sm')} Parâmetros do método
          <span class="panel-sub">a referência é recalculada pelo backend</span>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="anomalia-metodo">Método</label>
          <select id="anomalia-metodo" data-metodo>
            ${METODOS.map((item) => `<option value="${item.id}" ${item.id === metodoInicial ? 'selected' : ''}>${item.label}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="anomalia-limiar">Limiar</label>
          <input id="anomalia-limiar" data-limiar type="number" inputmode="decimal"
                 min="0.1" max="10" step="0.1" value="${limiarInicial}"
                 aria-describedby="anomalia-limiar-help">
          <span id="anomalia-limiar-help" class="analytics-note">Padrão: 1,5 para IQR e 3 para z-score.</span>
        </div>
        <button type="button" class="btn btn-sm" data-aplicar>${icon('refresh', 'icon icon-sm')} Aplicar</button>
        <p class="analytics-note" style="margin-left:auto;max-width:420px">
          IQR marca valores fora de Q1 − k·IQR e Q3 + k·IQR. Z-score marca valores a mais de k desvios-padrão populacionais da média. As duas caudas são contadas.
        </p>
      </div>
      <div data-region="anomalias-resumo"></div>
    </section>

    <section class="panel" style="margin-top:14px">
      <div class="panel-head">
        <div class="panel-title">${icon('users', 'icon icon-sm')} Registros marcados
          <span class="panel-sub">porta detalhada · uso local e explícito</span>
        </div>
      </div>
      <div class="callout callout-warn" style="margin:14px 16px 0">
        ${icon('alert', 'icon icon-sm')}
        <span><strong>Dado pessoal local.</strong> Esta tabela expõe nome, matrícula e valores individuais (porta detalhada, D023). Os dados permanecem neste navegador, não são enviados a telemetria ou serviços externos e não alimentam logs. Um item é um <strong>registro de pagamento, não uma pessoa</strong>; a posição ordena distância além do limite, não pessoas.</span>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="anomalia-detalhe-limite">Tamanho da página</label>
          <select id="anomalia-detalhe-limite" data-detalhe-limite>
            ${tamanhoOptionsHtml(TAMANHOS_PAGINA, 50)}
          </select>
        </div>
        <div class="field">
          <label for="anomalia-detalhe-ordem">Ordenar por</label>
          <select id="anomalia-detalhe-ordem" data-detalhe-ordem>
            ${ordemOptionsHtml(ORDENS_ANOMALIA, 'desvio')}
          </select>
        </div>
        <button type="button" class="btn btn-primary btn-sm" data-carregar-detalhe>
          ${icon('download', 'icon icon-sm')} Carregar registros detalhados
        </button>
        <span class="analytics-note" data-detalhe-estado role="status" aria-live="polite">Nenhum registro individual foi carregado.</span>
      </div>
      <div data-region="anomalias-detalhe"></div>
    </section>`;

  const metodoSelect = el.querySelector('[data-metodo]');
  const limiarInput = el.querySelector('[data-limiar]');
  const aplicarButton = el.querySelector('[data-aplicar]');
  const detalheLimite = el.querySelector('[data-detalhe-limite]');
  const detalheOrdem = el.querySelector('[data-detalhe-ordem]');
  const detalheButton = el.querySelector('[data-carregar-detalhe]');
  const detalheEstado = el.querySelector('[data-detalhe-estado]');
  const detalheRegion = el.querySelector('[data-region="anomalias-detalhe"]');
  const resumoRegion = el.querySelector('[data-region="anomalias-resumo"]');

  let metodo = metodoInicial;
  let limiar = limiarInicial;
  let disposePanel = null;
  let chart = null;
  let detalheTable = null;
  let detalheRequest = 0;
  let detalheOffset = 0;
  let detalheOrdemAtual = 'desvio';

  const urlParams = () => updateRouteQuery('anomalias', { metodo, limiar });
  urlParams();

  const readControls = () => {
    const nextMetodo = METODOS.some((item) => item.id === metodoSelect?.value)
      ? metodoSelect.value
      : 'iqr';
    const parsed = Number(String(limiarInput?.value ?? '').replace(',', '.'));
    return {
      metodo: nextMetodo,
      limiar: Number.isFinite(parsed) && parsed > 0 && parsed <= 10
        ? parsed
        : metodoInfo(nextMetodo).padrao,
    };
  };

  const syncControlValues = () => {
    if (metodoSelect) metodoSelect.value = metodo;
    if (limiarInput) limiarInput.value = String(limiar);
  };

  const destroyDetail = () => {
    destroyRegistrosTable(detalheTable);
    detalheTable = null;
    detalheRequest += 1;
    detalheOffset = 0;
    detalheRegion?.removeAttribute('aria-busy');
    if (detalheEstado) detalheEstado.textContent = 'Nenhum registro individual foi carregado.';
  };

  const mountResumo = () => {
    disposePanel?.();
    chart?.dispose();
    chart = null;
    disposePanel = createAsyncPanel(resumoRegion, {
      skeleton: 'cards',
      delay: 1000,
      unavailableOn404: true,
      loadingText: `Calculando outliers por ${metodoLabel(metodo)}…`,
      load: () => api.getAnalyticsAnomalias({ competencia, conjunto, metodo, limiar }),
      render: (target, data) => {
        const referencia = data.referencia && typeof data.referencia === 'object' ? data.referencia : {};
        const porTipo = Array.isArray(data.por_tipo) ? data.por_tipo : [];
        const faixas = Array.isArray(data.faixas_valor) ? data.faixas_valor : [];
        const isIqr = (data.metodo ?? metodo) === 'iqr';

        target.innerHTML = `
          <div class="panel-body">
            <div class="grid grid-kpi">
              ${kpi({
                label: 'Outliers',
                iconName: 'activity',
                value: nInt(data.outliers),
                sub: `${pct(data.taxa, 2)} de ${nInt(data.total_registros)} registros`,
                foot: '<span class="chip chip-warn">sinal estatístico</span>',
              })}
              ${kpi({
                label: 'Acima do limite superior',
                iconName: 'trending',
                value: nInt(data.outliers_superiores),
                sub: `Limite ${money(referencia.limite_superior)}`,
                foot: '<span class="chip chip-muted">cauda superior</span>',
              })}
              ${kpi({
                label: 'Abaixo do limite inferior',
                iconName: 'trending',
                value: nInt(data.outliers_inferiores),
                sub: `Limite ${money(referencia.limite_inferior)}`,
                foot: '<span class="chip chip-muted">cauda inferior</span>',
              })}
              ${kpi({
                label: 'Referência',
                iconName: 'scale',
                value: nInt(referencia.n),
                sub: `${metodoLabel(data.metodo ?? metodo)} · limiar ${nDec(data.limiar, 1)}`,
                foot: `<span class="chip chip-info">${isIqr ? 'quartis' : 'média e desvio'}</span>`,
              })}
            </div>

            <div class="callout callout-warn" style="margin-top:14px">
              ${icon('alert', 'icon icon-sm')}
              <span><strong>Outlier não é irregularidade.</strong> O método marca distância estatística em relação à distribuição de valor bruto; não avalia vínculo, jornada, acúmulos legais nem composição remuneratória. Toda marcação exige leitura humana contextualizada.</span>
            </div>

            <div class="grid grid-2" style="margin-top:14px">
              <section class="panel">
                <div class="panel-head">
                  <div class="panel-title">${icon('scale', 'icon icon-sm')} Referência estatística</div>
                </div>
                <div class="panel-body">
                  <dl class="metric-list">
                    <div class="metric-item"><dt>Método</dt><dd>${escapeHtml(metodoLabel(data.metodo ?? metodo))}</dd></div>
                    <div class="metric-item"><dt>Limiar (k)</dt><dd>${nDec(data.limiar, 1)}</dd></div>
                    <div class="metric-item"><dt>Registros na base</dt><dd>${nInt(referencia.n)}</dd></div>
                    <div class="metric-item"><dt>Limite inferior</dt><dd>${money(referencia.limite_inferior)}</dd></div>
                    <div class="metric-item"><dt>Limite superior</dt><dd>${money(referencia.limite_superior)}</dd></div>
                    ${isIqr ? `
                      <div class="metric-item"><dt>Q1</dt><dd>${money(referencia.q1)}</dd></div>
                      <div class="metric-item"><dt>Q3</dt><dd>${money(referencia.q3)}</dd></div>
                      <div class="metric-item"><dt>IQR (Q3 − Q1)</dt><dd>${money(referencia.iqr)}</dd></div>
                    ` : `
                      <div class="metric-item"><dt>Média</dt><dd>${money(referencia.media)}</dd></div>
                      <div class="metric-item"><dt>Desvio-padrão</dt><dd>${money(referencia.desvio_padrao)}</dd></div>
                      <div class="metric-item"><dt>Tipo de desvio</dt><dd>${escapeHtml(referencia.desvio_tipo ?? 'populacional')}</dd></div>
                    `}
                  </dl>
                  <p class="analytics-note" style="margin-top:10px">
                    ${isIqr
                      ? 'IQR = Q3 − Q1. Os limites usam Q1 − k·IQR e Q3 + k·IQR, com quartis por interpolação linear.'
                      : 'Z-score usa média e desvio-padrão populacional: limites em média ± k·desvio.'}
                  </p>
                </div>
              </section>

              <section class="panel">
                <div class="panel-head">
                  <div class="panel-title">${icon('bars', 'icon icon-sm')} Outliers por faixa de valor
                    <span class="panel-sub">faixas analíticas fixas</span>
                  </div>
                </div>
                <div class="panel-body">
                  <div class="chart" id="chart-anomalias-faixas" style="height:300px" role="img"
                       aria-label="Quantidade de outliers por faixa de valor bruto"></div>
                </div>
              </section>
            </div>

            <div class="grid grid-2" style="margin-top:14px">
              <section class="panel">
                <div class="panel-head">
                  <div class="panel-title">${icon('layers', 'icon icon-sm')} Por tipo de folha</div>
                </div>
                <div class="table-wrap">
                  <table class="data-table">
                    <thead><tr><th scope="col">Tipo de folha</th><th scope="col" class="num">Registros</th><th scope="col" class="num">Outliers</th></tr></thead>
                    <tbody>
                      ${porTipo.length ? porTipo.map((tipo) => `<tr>
                        <td class="mono strong" title="${escapeAttr(tipo.tipo_folha ?? '')}">${escapeHtml(truncate(tipo.tipo_folha ?? '—', 42))}</td>
                        <td class="num">${nInt(tipo.registros)}</td>
                        <td class="num">${nInt(tipo.outliers)}</td>
                      </tr>`).join('') : `<tr><td colspan="3" style="padding:16px;color:var(--text-mute)">Nenhum tipo retornado.</td></tr>`}
                    </tbody>
                  </table>
                </div>
              </section>

              <section class="panel">
                <div class="panel-head">
                  <div class="panel-title">${icon('bars', 'icon icon-sm')} Por faixa de valor</div>
                </div>
                <div class="table-wrap">
                  <table class="data-table">
                    <thead><tr><th scope="col">Faixa</th><th scope="col" class="num">Registros</th><th scope="col" class="num">Outliers</th></tr></thead>
                    <tbody>
                      ${faixas.length ? faixas.map((faixa) => `<tr>
                        <td class="mono strong">${escapeHtml(faixa.rotulo ?? '—')}</td>
                        <td class="num">${nInt(faixa.registros)}</td>
                        <td class="num">${nInt(faixa.outliers)}</td>
                      </tr>`).join('') : `<tr><td colspan="3" style="padding:16px;color:var(--text-mute)">Nenhuma faixa retornada.</td></tr>`}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>

            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
            <p class="analytics-note" style="margin-top:10px">
              Faixas de valor são recortes fixos para leitura e <strong>não são o critério de outlier</strong>. Registros, e não pessoas: duplicidades preservadas e múltiplos vínculos podem inflar contagens.
            </p>
          </div>
          <div class="panel-foot">
            <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${nInt(data.total_registros)} registros analisados</span>
            <span class="mono">GET /api/analytics/anomalias</span>
          </div>`;

        const chartEl = document.getElementById('chart-anomalias-faixas');
        if (chartEl && faixas.length) {
          chart = mountChart(chartEl, {
            grid: { left: 8, right: 22, top: 10, bottom: 6, containLabel: true },
            tooltip: {
              trigger: 'axis',
              axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
              formatter(pointParams) {
                const point = pointParams?.[0];
                if (!point) return '';
                const faixa = faixas[point.dataIndex];
                return `<strong>${escapeHtml(faixa?.rotulo ?? '')}</strong><br>
                  Outliers: ${nInt(faixa?.outliers)}<br>
                  Registros na faixa: ${nInt(faixa?.registros)}`;
              },
            },
            xAxis: {
              type: 'value',
              axisLine: { show: false },
              axisTick: { show: false },
              axisLabel: { color: '#71869e', fontSize: 10, formatter: (value) => nInt(value) },
              splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
            },
            yAxis: {
              type: 'category',
              inverse: true,
              data: faixas.map((faixa) => faixa.rotulo ?? '—'),
              axisLine: { lineStyle: { color: '#24344a' } },
              axisTick: { show: false },
              axisLabel: { color: '#a9bacd', fontSize: 10 },
            },
            series: [{
              type: 'bar',
              data: faixas.map((faixa) => Number(faixa.outliers ?? 0)),
              barMaxWidth: 20,
              itemStyle: {
                borderRadius: [0, 4, 4, 0],
                color: {
                  type: 'linear', x: 0, y: 0, x2: 1, y2: 0,
                  colorStops: [
                    { offset: 0, color: 'rgba(161, 98, 7, 0.55)' },
                    { offset: 1, color: '#fbbf24' },
                  ],
                },
              },
              label: { show: true, position: 'right', color: '#a9bacd', fontSize: 10, formatter: (p) => nInt(p.value) },
            }],
            aria: { enabled: true, description: 'Outliers por faixa de valor bruto.' },
          });
        } else if (chartEl) {
          chartEl.innerHTML = '<div class="chart-empty">A API não retornou faixas de valor.</div>';
        }
      },
    });
  };

  const loadDetail = () => {
    if (!detalheRegion) return;
    const limite = Number(detalheLimite?.value ?? 50);
    const requestId = ++detalheRequest;
    destroyRegistrosTable(detalheTable);
    detalheTable = null;
    detalheRegion.innerHTML = loadingInlineHtml('Consultando registros individuais…');
    detalheRegion.setAttribute('aria-busy', 'true');
    if (detalheEstado) detalheEstado.textContent = 'Consultando a porta detalhada…';

    api.getAnalyticsAnomaliasRegistros({
      competencia,
      conjunto,
      metodo,
      limiar,
      limite,
      offset: detalheOffset,
      ordem: detalheOrdemAtual,
    })
      .then((data) => {
        if (requestId !== detalheRequest) return;
        detalheRegion.removeAttribute('aria-busy');
        const itens = Array.isArray(data.itens) ? data.itens : [];
        const total = Math.max(0, Number(data.total_outliers ?? itens.length));
        const off = Math.max(0, Number(data.offset ?? detalheOffset));
        const lim = Math.max(1, Number(data.limite ?? limite));
        if (!itens.length) {
          detalheRegion.innerHTML = `${emptyStateHtml({
            title: 'Nenhum outlier individual',
            detail: 'A consulta não retornou registros para esta página, método, limiar e competência.',
            iconName: 'activity',
            hint: 'O resumo agregado continua válido; ajuste o limiar ou a página.',
          })}
          ${total > 0 ? pagerHtml({ offset: off, limite: lim, total, unidade: 'outliers' }) : ''}
          <div class="panel-body" style="padding-top:0">${provenanceDetails(data.envelope, data.avisos)}</div>`;
          if (total > 0) {
            bindPager(detalheRegion, {
              offset: off,
              limite: lim,
              total,
              onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetail(); },
            });
          }
          if (detalheEstado) detalheEstado.textContent = '0 registros individuais retornados.';
          return;
        }

        detalheRegion.innerHTML = `
          <div class="table-host" data-detalhe-table role="region" aria-label="Registros individuais marcados como outliers"></div>
          ${pagerHtml({ offset: off, limite: lim, total, unidade: 'outliers' })}
          <div class="panel-foot">
            <span>${nInt(data.retornados)} registros nesta página de ${nInt(total)} outliers · página de ${nInt(lim)}</span>
            <span class="mono">GET /api/analytics/anomalias/registros</span>
          </div>
          <div class="panel-body" style="padding-top:12px">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              Cada linha é um <strong>registro de pagamento</strong>, não uma pessoa. Clique em uma linha para abrir o <strong>Perfil individual</strong>.
            </p>
          </div>`;

        bindPager(detalheRegion, {
          offset: off,
          limite: lim,
          total,
          onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetail(); },
        });

        const host = detalheRegion.querySelector('[data-detalhe-table]');
        if (!host) return;
        detalheTable = mountRegistrosTable(host, {
          itens,
          ariaLabel: 'Registros individuais marcados como outliers',
          columns: registroColumns({
            extras: [
              { title: 'Limite aplicado', field: 'limite_aplicado', width: 132, hozAlign: 'right', headerHozAlign: 'right', headerSort: false, formatter: (cell) => money(cell.getValue()) },
              { title: 'Desvio', field: 'desvio', width: 112, hozAlign: 'right', headerHozAlign: 'right', headerSort: false, formatter: (cell) => money(cell.getValue()) },
              { title: 'Critério', field: 'criterio', minWidth: 190, headerSort: false, formatter: (cell) => criterioBadge(cell.getValue()) },
            ],
          }),
          onSelect: (item) => abrirPerfil(navigate, item.matricula),
        });
        if (detalheEstado) {
          detalheEstado.textContent = `${nInt(data.retornados)} de ${nInt(total)} registros individuais carregados.`;
        }
      })
      .catch((error) => {
        if (requestId !== detalheRequest) return;
        detalheRegion.removeAttribute('aria-busy');
        detalheRegion.innerHTML = errorStateHtml(error, { retry: true, unavailable: true });
        detalheRegion.querySelector('[data-retry]')?.addEventListener('click', loadDetail);
        if (detalheEstado) detalheEstado.textContent = 'Falha ao carregar a porta detalhada.';
      });
  };

  const aplicar = () => {
    const next = readControls();
    metodo = next.metodo;
    limiar = next.limiar;
    syncControlValues();
    urlParams();
    destroyDetail();
    detalheRegion.innerHTML = '';
    mountResumo();
  };

  metodoSelect?.addEventListener('change', () => {
    const nextMetodo = metodoSelect.value;
    const anteriorPadrao = metodoInfo(metodo).padrao;
    const atual = Number(String(limiarInput?.value ?? '').replace(',', '.'));
    if (!Number.isFinite(atual) || atual === anteriorPadrao) {
      limiarInput.value = String(metodoInfo(nextMetodo).padrao);
    }
    aplicar();
  });

  limiarInput?.addEventListener('change', aplicar);
  aplicarButton?.addEventListener('click', aplicar);
  limiarInput?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      aplicar();
    }
  });
  detalheButton?.addEventListener('click', () => {
    detalheOffset = 0;
    loadDetail();
  });
  detalheLimite?.addEventListener('change', () => {
    detalheOffset = 0;
    if (detalheTable) loadDetail();
  });
  detalheOrdem?.addEventListener('change', () => {
    detalheOrdemAtual = detalheOrdem?.value || 'desvio';
    detalheOffset = 0;
    if (detalheTable) loadDetail();
  });

  syncControlValues();
  mountResumo();

  return () => {
    disposePanel?.();
    chart?.dispose();
    chart = null;
    destroyRegistrosTable(detalheTable);
    detalheTable = null;
    detalheRequest += 1;
    detalheRegion?.removeAttribute('aria-busy');
  };
}
