import { api } from '../api.js';
import { areaApiValue, areaChipHtml, areaInfo, routeHref, updateRouteQuery } from '../state.js';
import {
  avisosHtml,
  createAsyncPanel,
  errorStateHtml,
  filterContext,
  icon,
  kpi,
  loadingInlineHtml,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import { abrirPerfil } from '../handoff.js';
import {
  gini as fmtGini,
  competenciaLabel,
  escapeHtml,
  money,
  nInt,
  pct,
  toPercentPoints,
} from '../utils.js';
import { mountChart } from '../components/charts.js';
import {
  ORDENS_DETALHE,
  TAMANHOS_PAGINA,
  bindPager,
  destroyRegistrosTable,
  mountRegistrosTable,
  ordemOptionsHtml,
  pagerHtml,
  registroColumns,
  tamanhoOptionsHtml,
} from '../components/registros.js';

const RECORTES = [
  { id: 'top1', label: '1% mais bem remunerado', short: '1%' },
  { id: 'top5', label: '5% mais bem remunerado', short: '5%' },
  { id: 'top10', label: '10% mais bem remunerado', short: '10%' },
];

function recorteInfo(id) {
  return RECORTES.find((item) => item.id === id) ?? null;
}

/** Percentual de um valor individual; casas configuráveis para não zerar 0,0153%. */
function pctIndividual(value, digits = 3) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  const points = Math.abs(n) <= 1 ? n * 100 : n;
  return `${points.toLocaleString('pt-BR', { minimumFractionDigits: digits, maximumFractionDigits: digits })}%`;
}

export function render(ctx) {
  const { el, filters, params, navigate } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const area = areaApiValue(filters?.area);
  const areaSelecionada = areaInfo(filters?.area);
  const recorteParam = params?.get('recorte');
  const recorteInicial = RECORTES.some((item) => item.id === recorteParam) ? recorteParam : null;

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Concentração',
    description: 'Participação dos 1%, 5% e 10% mais bem remunerados e dos maiores pagamentos individuais, com curva de Lorenz. A unidade é registro de pagamento, não pessoa; concentração não é, por si, desigualdade entre pessoas nem irregularidade.',
    iconName: 'scale',
    actions: `<a class="btn btn-sm" href="${routeHref('distribuicao')}">${icon('bars', 'icon icon-sm')} Distribuição</a>`,
  }) + filterContext(filters, {
    extra: areaChipHtml(filters?.area),
    note: 'Percentuais populacionais usam os limiares p99/p95/p90; maiores registros individuais são uma leitura separada.',
  }) + `<div class="callout callout-neutral" style="margin-bottom:14px">
      ${icon('info', 'icon icon-sm')}
      <span>${area
    ? `Recorte de área <strong>${escapeHtml(areaSelecionada.label)}</strong>${areaSelecionada.inferida ? ' — inclui classificação inferida (S/E)' : ''}. O backend recalcula percentis, Gini, Lorenz e a lista de registros sobre essa área.`
    : 'Análise sobre todas as áreas da Prefeitura.'}</span>
    </div>`;

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A análise de concentração exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += '<div data-region="concentracao"></div><div data-region="concentracao-detalhe" class="concentracao-detalhe"></div>';

  const region = el.querySelector('[data-region="concentracao"]');
  const detalheRegion = el.querySelector('[data-region="concentracao-detalhe"]');
  let disposePanel = null;
  let chart = null;
  let detalheTable = null;
  let detalheToken = 0;
  let recorteAtivo = null;
  let detalheOffset = 0;
  let detalheLimite = 50;
  let detalheOrdem = 'bruto';
  let destroyed = false;

  const destroyDetalheTable = () => {
    destroyRegistrosTable(detalheTable);
    detalheTable = null;
  };

  const syncUrlRecorte = () => {
    updateRouteQuery('concentracao', recorteAtivo ? { recorte: recorteAtivo } : {});
  };

  const loadDetalheRows = () => {
    if (!recorteAtivo || destroyed) return;
    const corpo = detalheRegion.querySelector('[data-detalhe-corpo]');
    const resumo = detalheRegion.querySelector('[data-detalhe-resumo]');
    if (!corpo) return;
    const token = ++detalheToken;
    destroyDetalheTable();
    corpo.innerHTML = loadingInlineHtml('Consultando registros do recorte…');
    corpo.setAttribute('aria-busy', 'true');
    api.getAnalyticsConcentracaoRegistros({
      competencia,
      conjunto,
      recorte: recorteAtivo,
      area,
      limite: detalheLimite,
      offset: detalheOffset,
      ordem: detalheOrdem,
    })
      .then((data) => {
        if (token !== detalheToken || destroyed) return;
        corpo.removeAttribute('aria-busy');
        const itens = Array.isArray(data.itens) ? data.itens : [];
        const total = Math.max(0, Number(data.total ?? itens.length));
        const off = Math.max(0, Number(data.offset ?? detalheOffset));
        const lim = Math.max(1, Number(data.limite ?? detalheLimite));
        const percentil = Number(data.percentil ?? 0);
        const limiar = data.limiar ?? null;
        const nBase = Number(data.n_registros_base ?? 0);
        const info = recorteInfo(recorteAtivo);
        if (resumo) {
          resumo.textContent = `${info?.label ?? recorteAtivo} · p${percentil}${limiar ? ` = ${money(limiar)}` : ' indisponível'} · ${nInt(total)} de ${nInt(nBase)} registros`;
        }

        if (!itens.length) {
          corpo.innerHTML = `<div class="empty-state" style="padding:28px">
            <span class="state-icon">${icon('users')}</span>
            <p class="state-title">Nenhum registro no recorte</p>
            <p class="state-detail">A API não retornou registros para ${escapeHtml(info?.label ?? recorteAtivo)} nesta competência${area ? ` e área ${escapeHtml(areaSelecionada.label)}` : ''}.</p>
            ${total > 0 ? pagerHtml({ offset: off, limite: lim, total }) : ''}
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>`;
          if (total > 0) {
            bindPager(corpo, {
              offset: off,
              limite: lim,
              total,
              onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetalheRows(); },
            });
          }
          return;
        }

        corpo.innerHTML = `${avisosHtml(data.avisos)}
          <div class="callout callout-neutral" style="margin:0 16px 12px">
            ${icon('info', 'icon icon-sm')}
            <span>Recorte definido pelo limiar <strong>p${nInt(percentil)}</strong> (${limiar ? money(limiar) : '—'}) sobre valor bruto: todos os registros <strong>≥ limiar</strong> entram, inclusive empates. Clique em uma linha para abrir o <strong>Perfil individual</strong>.</span>
          </div>
          <div class="table-host" data-detalhe-table role="region" aria-label="Registros do ${escapeHtml(info?.label ?? recorteAtivo)}"></div>
          ${pagerHtml({ offset: off, limite: lim, total })}
          <div class="panel-foot">
            <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${nInt(total)} registros no recorte</span>
            <span class="mono">GET /api/analytics/concentracao/registros</span>
          </div>
          <div class="panel-body" style="padding-top:12px">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              Cada linha é um <strong>registro de pagamento</strong>, não uma pessoa: a mesma matrícula pode aparecer em mais de uma posição.
              Concentração de registros não implica irregularidade.
            </p>
          </div>`;

        bindPager(corpo, {
          offset: off,
          limite: lim,
          total,
          onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetalheRows(); },
        });

        const host = corpo.querySelector('[data-detalhe-table]');
        if (host) {
          detalheTable = mountRegistrosTable(host, {
            itens,
            columns: registroColumns(),
            ariaLabel: `Registros do ${info?.label ?? recorteAtivo}`,
            onSelect: (item) => abrirPerfil(navigate, item.matricula),
          });
        }
      })
      .catch((error) => {
        if (token !== detalheToken || destroyed) return;
        corpo.removeAttribute('aria-busy');
        corpo.innerHTML = errorStateHtml(error, { retry: true, unavailable: true });
        corpo.querySelector('[data-retry]')?.addEventListener('click', loadDetalheRows);
      });
  };

  const renderDetalheShell = () => {
    if (!recorteAtivo) {
      destroyDetalheTable();
      detalheRegion.innerHTML = '';
      return;
    }
    const info = recorteInfo(recorteAtivo);
    detalheRegion.innerHTML = `<section class="panel detail-panel" data-detail-panel>
      <div class="panel-head">
        <div class="panel-title">${icon('users', 'icon icon-sm')} Quem compõe o recorte
          <span class="panel-sub" data-detalhe-resumo>${escapeHtml(info?.label ?? recorteAtivo)}</span>
        </div>
        <div class="detail-tabs" role="group" aria-label="Recortes populacionais">
          ${RECORTES.map((item) => `<button type="button" class="btn btn-sm${item.id === recorteAtivo ? ' btn-primary' : ' btn-ghost'}" data-recorte-detalhe="${item.id}" aria-pressed="${item.id === recorteAtivo}">${escapeHtml(item.short)}</button>`).join('')}
          <button type="button" class="btn btn-ghost btn-sm" data-fechar-detalhe>${icon('close', 'icon icon-xs')} Fechar</button>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="conc-det-ordem">Ordenar por</label>
          <select id="conc-det-ordem" data-det-ordem>
            ${ordemOptionsHtml(ORDENS_DETALHE, detalheOrdem)}
          </select>
        </div>
        <div class="field">
          <label for="conc-det-limite">Tamanho da página</label>
          <select id="conc-det-limite" data-det-limite>
            ${tamanhoOptionsHtml(TAMANHOS_PAGINA, detalheLimite)}
          </select>
        </div>
        <p class="analytics-note" style="margin-left:auto;max-width:380px">
          Dados individuais locais (porta detalhada). Nome e matrícula não entram na URL, no armazenamento do navegador nem em logs.
        </p>
      </div>
      <div data-detalhe-corpo></div>
    </section>`;

    detalheRegion.querySelectorAll('[data-recorte-detalhe]').forEach((button) => {
      button.addEventListener('click', () => abrirRecorte(button.dataset.recorteDetalhe, { scroll: false }));
    });
    detalheRegion.querySelector('[data-fechar-detalhe]')?.addEventListener('click', () => {
      recorteAtivo = null;
      detalheToken += 1;
      syncUrlRecorte();
      renderDetalheShell();
    });
    detalheRegion.querySelector('[data-det-ordem]')?.addEventListener('change', (event) => {
      detalheOrdem = event.target.value || 'bruto';
      detalheOffset = 0;
      loadDetalheRows();
    });
    detalheRegion.querySelector('[data-det-limite]')?.addEventListener('change', (event) => {
      const size = Number(event.target.value);
      detalheLimite = TAMANHOS_PAGINA.includes(size) ? size : 50;
      detalheOffset = 0;
      loadDetalheRows();
    });
  };

  function abrirRecorte(recorte, { scroll = true } = {}) {
    if (!RECORTES.some((item) => item.id === recorte)) return;
    recorteAtivo = recorte;
    detalheOffset = 0;
    syncUrlRecorte();
    renderDetalheShell();
    loadDetalheRows();
    if (scroll) {
      detalheRegion.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
  }

  disposePanel = createAsyncPanel(region, {
    skeleton: 'cards',
    delay: 1000,
    unavailableOn404: true,
    loadingText: 'Consultando concentração e curva de Lorenz…',
    load: () => api.getAnalyticsConcentracao({ competencia, conjunto, area }),
    render: (target, data) => {
      chart?.dispose();
      chart = null;
      const lorenz = Array.isArray(data.lorenz) ? [...data.lorenz] : [];
      const botaoRecorte = (recorte) => `<button type="button" class="btn btn-ghost btn-sm" data-recorte="${recorte}">${icon('users', 'icon icon-xs')} Ver registros</button>`;

      target.innerHTML = `${avisosHtml(data.avisos)}
        <div class="grid grid-kpi">
          ${kpi({
    label: '1% mais bem remunerado',
    iconName: 'percent',
    value: pct(data.top1_pct, 2),
    sub: `Registros ≥ p99 · ${nInt(data.n_registros_top1)} registros`,
    foot: `<span class="chip chip-info">participação populacional</span>${botaoRecorte('top1')}`,
  })}
          ${kpi({
    label: '5% mais bem remunerado',
    iconName: 'percent',
    value: pct(data.top5_pct, 2),
    sub: `Registros ≥ p95 · ${nInt(data.n_registros_top5)} registros`,
    foot: `<span class="chip chip-info">participação populacional</span>${botaoRecorte('top5')}`,
  })}
          ${kpi({
    label: '10% mais bem remunerado',
    iconName: 'percent',
    value: pct(data.top10_pct, 2),
    sub: `Registros ≥ p90 · ${nInt(data.n_registros_top10)} registros`,
    foot: `<span class="chip chip-info">participação populacional</span>${botaoRecorte('top10')}`,
  })}
          ${kpi({
    label: 'Índice de Gini',
    iconName: 'scale',
    value: fmtGini(data.gini),
    sub: `Calculado sobre ${nInt(data.n_registros_base ?? data.n)} registros de pagamento`,
  })}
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

      target.querySelectorAll('[data-recorte]').forEach((button) => {
        button.addEventListener('click', () => abrirRecorte(button.dataset.recorte));
      });

      if (lorenz.length) {
        const points = lorenz
          .map((point) => [toPercentPoints(point.fracao_populacao), toPercentPoints(point.fracao_renda)])
          .sort((a, b) => a[0] - b[0]);
        const diagonal = [[0, 0], [100, 100]];
        chart = mountChart(document.getElementById('chart-lorenz'), {
          grid: { left: 18, right: 24, top: 38, bottom: 16, containLabel: true },
          tooltip: {
            trigger: 'axis',
            formatter(paramsTooltip) {
              const point = paramsTooltip?.find((p) => p.seriesName === 'Lorenz') ?? paramsTooltip?.[0];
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

  if (recorteInicial) {
    recorteAtivo = recorteInicial;
    renderDetalheShell();
    loadDetalheRows();
  }

  return () => {
    destroyed = true;
    detalheToken += 1;
    disposePanel?.();
    chart?.dispose();
    chart = null;
    destroyDetalheTable();
  };
}
