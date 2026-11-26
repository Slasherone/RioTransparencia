import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  pageHeader,
  provenanceDetails,
  showToast,
} from '../ui.js';
import {
  competenciaLabel,
  escapeAttr,
  escapeHtml,
  money,
  monthRangeOptions,
  nInt,
  pct,
  shiftCompetencia,
  truncate,
} from '../utils.js';
import { mountChart, PALETTE, valueAxis, categoryAxis } from '../components/charts.js';

const METRICAS = [
  { id: 'soma_bruto', label: 'Soma bruta', moeda: true },
  { id: 'registros', label: 'Registros', moeda: false },
];

function ordenarTipos(tipos) {
  return [...tipos].sort((a, b) => Number(b.soma_bruto ?? 0) - Number(a.soma_bruto ?? 0));
}

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Composição',
    description: 'Distribuição da folha por TIPO_FOLHA na competência selecionada. O domínio é aberto e não possui dicionário oficial: os rótulos são exibidos como vieram da fonte.',
    iconName: 'pie',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Conjuntos de folha</a>`,
  }) + filterContext(filters, { note: 'A composição não usa o filtro de conjunto: compara todos os tipos declarados na competência.' });

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A composição exige uma competência.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += `
    <div data-region="composicao"></div>
    <section class="panel" style="margin-top:14px">
      <div class="panel-head">
        <div class="panel-title">${icon('trending', 'icon icon-sm')} Evolução por tipo de folha
          <span class="panel-sub">série calculada pelo backend</span>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="evolucao-metrica">Métrica</label>
          <select id="evolucao-metrica" data-metrica>
            ${METRICAS.map((m) => `<option value="${m.id}">${m.label}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="evolucao-de">De</label>
          <select id="evolucao-de" data-de></select>
        </div>
        <div class="field">
          <label for="evolucao-ate">Até</label>
          <select id="evolucao-ate" data-ate></select>
        </div>
        <div class="field">
          <label for="evolucao-tipos">Tipos de folha (até 5)</label>
          <select id="evolucao-tipos" data-tipos multiple size="5"
                  aria-describedby="evolucao-tipos-help"></select>
          <span id="evolucao-tipos-help" class="sr-only">Selecione até cinco tipos de folha. A lista vem da composição da competência.</span>
        </div>
        <p class="analytics-note" style="margin-left:auto;max-width:300px">
          Selecione até <strong>5 tipos</strong> na lista ao lado. Domínio aberto: rótulos truncados na origem são preservados e não completados por inferência.
        </p>
      </div>
      <div data-region="evolucao"></div>
    </section>`;

  const deSelect = el.querySelector('[data-de]');
  const ateSelect = el.querySelector('[data-ate]');
  const metricSelect = el.querySelector('[data-metrica]');
  const tiposSelect = el.querySelector('[data-tipos]');
  let tiposCarregados = false;

  const populateTipos = (tipos) => {
    if (!tiposSelect || tiposCarregados) return;
    const ordenados = ordenarTipos(tipos).filter((tipo) => tipo.tipo_folha);
    if (!ordenados.length) return;
    tiposSelect.innerHTML = ordenados.map((tipo) => {
      const nome = tipo.tipo_folha;
      return `<option value="${escapeAttr(nome)}" title="${escapeAttr(nome)}">${escapeHtml(truncate(nome, 40))}</option>`;
    }).join('');

    const padrao = [];
    const normal = ordenados.find((tipo) => tipo.tipo_folha === 'NORMAL');
    if (normal) padrao.push('NORMAL');
    for (const tipo of ordenados) {
      if (padrao.length >= 5) break;
      if (!padrao.includes(tipo.tipo_folha)) padrao.push(tipo.tipo_folha);
    }
    [...tiposSelect.options].forEach((option) => {
      option.selected = padrao.includes(option.value);
    });
    tiposCarregados = true;
    mountEvolucao();
  };
  const months = monthRangeOptions(ctx.competencias, competencia);
  const optionsHtml = [...months]
    .reverse()
    .map((comp) => `<option value="${comp}">${comp} · ${competenciaLabel(comp)}</option>`)
    .join('');
  if (deSelect) {
    deSelect.innerHTML = optionsHtml;
    deSelect.value = months.includes(shiftCompetencia(competencia, -11))
      ? shiftCompetencia(competencia, -11)
      : (months[0] ?? competencia);
  }
  if (ateSelect) {
    ateSelect.innerHTML = optionsHtml;
    ateSelect.value = competencia;
  }

  let disposeComposicao = null;
  let disposeEvolucao = null;
  let chartComposicao = null;
  let chartEvolucao = null;

  const mountComposicao = () => {
    disposeComposicao?.();
    disposeComposicao = createAsyncPanel(el.querySelector('[data-region="composicao"]'), {
      skeleton: 'table',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando composição por tipo de folha…',
      load: () => api.getAnalyticsComposicao({ competencia }),
      render: (target, data) => {
        chartComposicao?.dispose();
        chartComposicao = null;
        const tipos = Array.isArray(data.tipos) ? ordenarTipos(data.tipos) : [];
        if (tipos.length) populateTipos(tipos);

        if (!tipos.length) {
          target.innerHTML = `<section class="panel"><div class="empty-state">
            <span class="state-icon">${icon('pie')}</span>
            <p class="state-title">Composição vazia</p>
            <p class="state-detail">A API não retornou tipos de folha para esta competência.</p>
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div></section>`;
          return;
        }

        target.innerHTML = `
          <div class="grid grid-chart-side">
            <section class="panel">
              <div class="panel-head">
                <div class="panel-title">${icon('pie', 'icon icon-sm')} Soma bruta por tipo
                  <span class="panel-sub">${nInt(tipos.length)} tipos</span>
                </div>
              </div>
              <div class="panel-body">
                <div class="chart" id="chart-composicao" style="height:${Math.max(360, Math.min(900, tipos.length * 24))}px" role="img"
                     aria-label="Soma bruta por tipo de folha"></div>
                <p class="analytics-note" style="margin-top:10px">Somar tipos diferentes pode sobrepor populações. Compare sempre dentro de um conjunto declarado.</p>
              </div>
            </section>

            <section class="panel">
              <div class="panel-head">
                <div class="panel-title">${icon('info', 'icon icon-sm')} Contexto</div>
              </div>
              <div class="panel-body">
                <dl class="metric-list">
                  <div class="metric-item"><dt>Competência</dt><dd>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))}</dd></div>
                  <div class="metric-item"><dt>Tipos de folha</dt><dd>${nInt(tipos.length)}</dd></div>
                  <div class="metric-item"><dt>Conjunto padrão</dt><dd>folha_mensal@1 = NORMAL</dd></div>
                </dl>
                <div class="callout callout-neutral" style="margin-top:12px">
                  ${icon('info', 'icon icon-sm')}
                  <span>O conjunto <span class="mono">folha_mensal@1</span> contém apenas NORMAL. <span class="mono">complementos@1</span> é a partição por exclusão e permanece <strong>proposta</strong>. Nenhuma natureza de tipo é afirmada sem dicionário oficial.</span>
                </div>
                <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
              </div>
            </section>
          </div>

          <section class="panel" style="margin-top:14px">
            <div class="panel-head">
              <div class="panel-title">${icon('layers', 'icon icon-sm')} Detalhe por tipo</div>
            </div>
            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th scope="col">Tipo de folha</th>
                    <th scope="col" class="num">Registros</th>
                    <th scope="col" class="num">Soma bruta</th>
                    <th scope="col" class="num">Participação</th>
                    <th scope="col">Conjunto</th>
                  </tr>
                </thead>
                <tbody>
                  ${tipos.map((tipo) => `<tr>
                    <td class="mono strong" title="${escapeAttr(tipo.tipo_folha ?? '')}">${escapeHtml(truncate(tipo.tipo_folha ?? '—', 44))}</td>
                    <td class="num">${nInt(tipo.registros)}</td>
                    <td class="num">${money(tipo.soma_bruto)}</td>
                    <td class="num">${pct(tipo.participacao, 2)}</td>
                    <td>${tipo.conjunto_id === 'folha_mensal' ? '<span class="badge badge-ok">folha_mensal@1</span>' : tipo.conjunto_id === 'complementos' ? '<span class="badge badge-warn">complementos@1</span>' : `<span class="badge badge-neutral">${escapeHtml(tipo.conjunto_id ?? '—')}</span>`}</td>
                  </tr>`).join('')}
                </tbody>
              </table>
            </div>
            <div class="panel-foot">
              <span>${nInt(tipos.length)} tipos · todos os conjuntos da competência</span>
              <span class="mono">GET /api/analytics/composicao</span>
            </div>
          </section>`;

        chartComposicao = mountChart(document.getElementById('chart-composicao'), {
          grid: { left: 8, right: 20, top: 10, bottom: 6, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
            formatter(params) {
              const point = params?.[0];
              if (!point) return '';
              const tipo = tipos[point.dataIndex];
              return `<strong>${escapeHtml(tipo.tipo_folha ?? '')}</strong><br>
                Registros: ${nInt(tipo.registros)}<br>
                Soma bruta: ${money(tipo.soma_bruto)}<br>
                Participação: ${pct(tipo.participacao, 2)}<br>
                Conjunto: ${escapeHtml(tipo.conjunto_id ?? '—')}`;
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
            data: tipos.map((tipo) => truncate(tipo.tipo_folha ?? '—', 24)),
            axisLine: { lineStyle: { color: '#24344a' } },
            axisTick: { show: false },
            axisLabel: { color: '#a9bacd', fontSize: 10 },
          },
          series: [{
            name: 'Soma bruta',
            type: 'bar',
            data: tipos.map((tipo) => Number(tipo.soma_bruto ?? 0)),
            barMaxWidth: 18,
            itemStyle: {
              borderRadius: [0, 4, 4, 0],
              color: (params) => PALETTE[params.dataIndex % PALETTE.length],
            },
          }],
          aria: { enabled: true, description: 'Soma bruta por tipo de folha.' },
        });
      },
    });
  };

  const mountEvolucao = () => {
    chartEvolucao?.dispose();
    chartEvolucao = null;
    disposeEvolucao?.();
    const de = deSelect?.value ?? shiftCompetencia(competencia, -11);
    const ate = ateSelect?.value ?? competencia;
    const metrica = metricSelect?.value ?? METRICAS[0].id;
    const tiposSelecionados = tiposSelect
      ? [...tiposSelect.selectedOptions].map((option) => option.value).slice(0, 5)
      : [];
    const target = el.querySelector('[data-region="evolucao"]');

    if (!tiposSelecionados.length) {
      target.innerHTML = `<div class="empty-state" style="padding:28px">
        <span class="state-icon">${icon('layers')}</span>
        <p class="state-title">Selecione ao menos um tipo de folha</p>
        <p class="state-detail">A lista de tipos vem da composição da competência. Se ela não estiver disponível, esta série não pode ser consultada.</p>
      </div>`;
      return;
    }

    if (de > ate) {
      target.innerHTML = `<div class="empty-state" style="padding:24px">
        <span class="state-icon">${icon('alert')}</span>
        <p class="state-title">Intervalo inválido</p>
        <p class="state-detail">A competência inicial deve ser anterior ou igual à final.</p>
      </div>`;
      return;
    }

    disposeEvolucao = createAsyncPanel(target, {
      skeleton: 'panel',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando evolução por tipo…',
      load: () => api.getAnalyticsEvolucaoTipo({
        de,
        ate,
        tipos: tiposSelecionados.join(','),
        metrica,
      }),
      render: (region, data) => {
        const series = Array.isArray(data.series) ? data.series : [];
        const competencias = [...new Set(
          series.flatMap((serie) => (Array.isArray(serie.pontos) ? serie.pontos.map((p) => p.competencia) : [])),
        )].sort();

        if (!series.length || !competencias.length) {
          region.innerHTML = `<div class="empty-state" style="padding:28px">
            <span class="state-icon">${icon('trending')}</span>
            <p class="state-title">Série vazia</p>
            <p class="state-detail">A API não retornou séries para o intervalo e a métrica selecionados.</p>
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>`;
          return;
        }

        const metricaLabel = METRICAS.find((m) => m.id === (data.metrica ?? metrica))?.label ?? metrica;
        const moeda = METRICAS.find((m) => m.id === (data.metrica ?? metrica))?.moeda ?? true;
        const formatar = (valor) => (moeda ? money(valor) : nInt(valor));
        region.innerHTML = `<div class="panel-body">
          <div class="chart" id="chart-evolucao" style="height:360px" role="img"
               aria-label="Evolução por tipo de folha"></div>
          <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
        </div>`;

        chartEvolucao = mountChart(document.getElementById('chart-evolucao'), {
          grid: { left: 8, right: 18, top: 38, bottom: 34, containLabel: true },
          legend: { type: 'scroll', top: 0, textStyle: { color: '#a9bacd', fontSize: 10 } },
          tooltip: {
            trigger: 'axis',
            formatter(params) {
              if (!params?.length) return '';
              const lines = params
                .filter((p) => p.value !== null && p.value !== undefined)
                .map((p) => `${p.marker} ${escapeHtml(p.seriesName)}: ${formatar(p.value)}`);
              return `<strong>${escapeHtml(params[0].axisValueLabel)}</strong><br>${lines.join('<br>')}`;
            },
          },
          xAxis: categoryAxis(competencias, {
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
          series: series.map((serie, index) => {
            const byCompetencia = new Map(
              (serie.pontos ?? []).map((ponto) => [ponto.competencia, ponto.valor]),
            );
            return {
              name: serie.tipo_folha ?? `Tipo ${index + 1}`,
              type: 'line',
              showSymbol: false,
              data: competencias.map((comp) => {
                const valor = byCompetencia.get(comp);
                return valor === null || valor === undefined ? null : Number(valor);
              }),
              lineStyle: { width: 1.8, color: PALETTE[index % PALETTE.length] },
              itemStyle: { color: PALETTE[index % PALETTE.length] },
              connectNulls: false,
            };
          }),
          aria: { enabled: true, description: `${metricaLabel} por tipo de folha no intervalo selecionado.` },
        });
      },
    });
  };

  metricSelect?.addEventListener('change', mountEvolucao);
  deSelect?.addEventListener('change', mountEvolucao);
  ateSelect?.addEventListener('change', mountEvolucao);
  tiposSelect?.addEventListener('change', () => {
    const selecionados = [...tiposSelect.selectedOptions];
    if (selecionados.length > 5) {
      selecionados.slice(5).forEach((option) => { option.selected = false; });
      showToast('Selecione no máximo 5 tipos de folha.', { type: 'warn', timeout: 5000 });
    }
    mountEvolucao();
  });

  mountComposicao();
  mountEvolucao();

  return () => {
    disposeComposicao?.();
    disposeEvolucao?.();
    chartComposicao?.dispose();
    chartEvolucao?.dispose();
    chartComposicao = null;
    chartEvolucao = null;
  };
}
