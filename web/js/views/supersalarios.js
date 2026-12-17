import { api } from '../api.js';
import { areaApiValue, areaChipHtml, areaInfo, routeHref } from '../state.js';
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
import { competenciaLabel, escapeAttr, escapeHtml, money, nInt, pct, truncate } from '../utils.js';
import { mountChart } from '../components/charts.js';
import {
  faixasBarHtml,
  faixasParam,
  normalizarConfig,
  openFaixasEditor,
} from '../components/faixas.js';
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

const DESTAQUE_RECORRENCIA = 70;

function faixaTitulo(faixa) {
  return `A partir de ${money(faixa?.limite)}`;
}

export function render(ctx) {
  const { el, filters, navigate } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const area = areaApiValue(filters?.area);
  const areaSelecionada = areaInfo(filters?.area);

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Supersalários',
    description: 'Registros de pagamento acima de faixas absolutas de valor bruto, distribuição por tipo de folha e recorrência na série do conjunto. Faixas são filtros analíticos, não limites jurídicos.',
    iconName: 'coins',
    actions: `<a class="btn btn-sm" href="${routeHref('anomalias')}">${icon('activity', 'icon icon-sm')} Anomalias</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}">${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    extra: areaChipHtml(filters?.area),
    note: 'Faixas cumulativas: quem está acima de R$ 50 mil também está acima de R$ 20/30/40 mil. Não some as faixas.',
  }) + `<div class="callout callout-neutral" style="margin-bottom:14px">
      ${icon('info', 'icon icon-sm')}
      <span>${area
    ? `Recorte de área <strong>${escapeHtml(areaSelecionada.label)}</strong>${areaSelecionada.inferida ? ' — inclui classificação inferida (S/E)' : ''}, aplicado pelo backend nas faixas e na recorrência.`
    : 'Todas as áreas da Prefeitura.'}</span>
    </div>

    <div data-region="faixas-config"></div>`;

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">A análise de supersalários exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += '<div data-region="supersalarios"></div><div data-region="supersalarios-detalhe" class="supersalarios-detalhe"></div>';
  const region = el.querySelector('[data-region="supersalarios"]');
  const faixasRegion = el.querySelector('[data-region="faixas-config"]');
  const detalheRegion = el.querySelector('[data-region="supersalarios-detalhe"]');
  let configFaixas = normalizarConfig(null);
  let faixasIndisponiveis = false;
  let disposePanel = null;
  let chartTipo = null;
  let chartRecorrencia = null;
  let destroyed = false;
  let ultimoPorTipo = [];
  let detalheAberto = false;
  let detalhePiso = '';
  let detalheTipo = '';
  let detalheBusca = '';
  let detalheOrdem = 'bruto';
  let detalheOffset = 0;
  let detalheLimite = 50;
  let detalheTable = null;
  let detalheToken = 0;

  const renderFaixasBar = () => {
    if (!faixasRegion) return;
    faixasRegion.innerHTML = faixasBarHtml(configFaixas, { indisponivel: faixasIndisponiveis });
    faixasRegion.querySelector('[data-editar-faixas]')?.addEventListener('click', () => {
      openFaixasEditor({
        config: configFaixas,
        onSaved: (config) => {
          configFaixas = normalizarConfig(config);
          faixasIndisponiveis = false;
          if (detalheAberto) fecharDetalhe();
          renderFaixasBar();
          mountPanel();
        },
      });
    });
  };

  const panelOptions = () => ({
    skeleton: 'cards',
    delay: 1000,
    unavailableOn404: true,
    loadingText: 'Consultando faixas de valor e recorrência…',
    load: () => api.getAnalyticsSupersalarios({
      competencia,
      conjunto,
      faixas: faixasParam(configFaixas),
      area,
    }),
    render: (target, data) => {
      chartTipo?.dispose();
      chartTipo = null;
      chartRecorrencia?.dispose();
      chartRecorrencia = null;

      const faixas = Array.isArray(data.faixas) ? data.faixas : [];
      const porTipo = Array.isArray(data.por_tipo) ? data.por_tipo : [];
      ultimoPorTipo = porTipo;
      const recorrencia = data.recorrencia && typeof data.recorrencia === 'object' ? data.recorrencia : null;
      const distribuicao = Array.isArray(recorrencia?.distribuicao) ? recorrencia.distribuicao : [];
      const totalRecorrencia = Number(recorrencia?.matriculas_acima_alguma_vez ?? 0);
      const maximo = Number(recorrencia?.maximo ?? 0);
      const tipoChartHeight = Math.max(200, Math.min(320, porTipo.length * 54 + 110));

      if (!faixas.length) {
        target.innerHTML = `<section class="panel"><div class="empty-state">
          <span class="state-icon">${icon('coins')}</span>
          <p class="state-title">Sem faixas para exibir</p>
          <p class="state-detail">A API não retornou faixas para esta competência e conjunto.</p>
          <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
        </div></section>`;
        return;
      }

      target.innerHTML = `
        <div class="grid grid-kpi">
          ${faixas.map((faixa) => kpi({
            label: faixaTitulo(faixa),
            iconName: 'coins',
            value: nInt(faixa.registros),
            sub: `${nInt(faixa.matriculas_distintas)} matrículas distintas · ${pct(faixa.participacao_registros, 2)} dos registros`,
            foot: `<span class="chip chip-muted">Soma ${money(faixa.soma_bruto)}</span>
              <span class="chip chip-info">${pct(faixa.participacao_soma, 2)} da soma bruta</span>
              <button type="button" class="btn btn-ghost btn-sm" data-faixa-detalhe="${escapeAttr(faixa.limite)}">${icon('users', 'icon icon-xs')} Ver registros</button>`,
          })).join('')}
        </div>

        <div class="callout callout-warn" style="margin-top:14px">
          ${icon('alert', 'icon icon-sm')}
          <span><strong>Faixas analíticas, não limites jurídicos.</strong> Os pisos atuais são
          ${configFaixas.faixas.map((faixa) => `<strong>${escapeHtml(money(faixa))}</strong>`).join(' · ')}
          (usa a configuração vigente, editável na barra acima). Não correspondem ao teto constitucional,
          a nenhuma norma e não indicam, por si, irregularidade. As faixas são cumulativas: não devem
          ser somadas entre si.</span>
        </div>

        <div class="grid grid-2" style="margin-top:14px">
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('layers', 'icon icon-sm')} Por tipo de folha
                <span class="panel-sub">recorte da menor faixa (${escapeHtml(recorrencia?.faixa_base ? money(recorrencia.faixa_base) : '—')})</span>
              </div>
            </div>
            <div class="panel-body">
              <div class="chart" id="chart-supersalarios-tipo" style="height:${tipoChartHeight}px" role="img"
                   aria-label="Soma bruta acima da menor faixa por tipo de folha"></div>
              <p class="analytics-note" style="margin-top:10px">
                O gráfico usa a menor faixa como piso para não contar o mesmo registro várias vezes. Cada barra é um tipo de folha; a soma entre tipos não é consolidada por natureza.
              </p>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('activity', 'icon icon-sm')} Recorrência na série
                <span class="panel-sub">competências distintas por matrícula</span>
              </div>
            </div>
            <div class="panel-body">
              <div class="chart" id="chart-supersalarios-recorrencia" style="height:320px" role="img"
                   aria-label="Quantidade de matrículas acima da faixa base por número de competências"></div>
              <p class="analytics-note" style="margin-top:10px">
                Conta apenas matrículas que ficaram acima da faixa base em ao menos uma competência. O eixo X vai de 1 a ${nInt(maximo || 1)}; a coluna de ${nInt(DESTAQUE_RECORRENCIA)} competências é destacada. A distribuição é agregada e não expõe matrícula.
              </p>
            </div>
          </section>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('coins', 'icon icon-sm')} Detalhe por tipo de folha
              <span class="panel-sub">acima da menor faixa</span>
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Tipo de folha</th>
                  <th scope="col" class="num">Registros</th>
                  <th scope="col" class="num">Matrículas distintas</th>
                  <th scope="col" class="num">Soma bruta</th>
                </tr>
              </thead>
              <tbody>
                ${porTipo.length ? porTipo.map((tipo) => `<tr>
                  <td class="mono strong" title="${escapeAttr(tipo.tipo_folha ?? '')}">${escapeHtml(truncate(tipo.tipo_folha ?? '—', 48))}</td>
                  <td class="num">${nInt(tipo.registros)}</td>
                  <td class="num">${nInt(tipo.matriculas_distintas)}</td>
                  <td class="num">${money(tipo.soma_bruto)}</td>
                </tr>`).join('') : `<tr><td colspan="4" style="color:var(--text-mute);padding:16px">Nenhum tipo de folha acima da menor faixa.</td></tr>`}
              </tbody>
            </table>
          </div>
          <div class="panel-foot">
            <span>${escapeHtml(competencia)} · ${escapeHtml(competenciaLabel(competencia))} · ${nInt(totalRecorrencia)} matrículas acima da faixa base em alguma competência</span>
            <span class="mono">GET /api/analytics/supersalarios</span>
          </div>
        </section>

        <section class="panel" style="margin-top:14px">
          <div class="panel-body">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              <strong>Registro ≠ pessoa.</strong> Cada linha é um registro de pagamento; a mesma matrícula pode aparecer em mais de um tipo ou unidade. Matrícula distinta não confirma pessoa distinta, e múltiplos vínculos não são consolidados. Remuneração elevada não é irregularidade.
            </p>
          </div>
        </section>`;

      target.querySelectorAll('[data-faixa-detalhe]').forEach((button) => {
        button.addEventListener('click', () => abrirDetalhe(button.dataset.faixaDetalhe));
      });

      // Gráfico por tipo de folha (soma bruta acima da menor faixa).
      const tipoOrdenado = [...porTipo].sort((a, b) => Number(b.soma_bruto ?? 0) - Number(a.soma_bruto ?? 0));
      if (tipoOrdenado.length) {
        chartTipo = mountChart(document.getElementById('chart-supersalarios-tipo'), {
          grid: { left: 8, right: 28, top: 12, bottom: 8, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
            formatter(params) {
              const point = params?.[0];
              if (!point) return '';
              const tipo = tipoOrdenado[point.dataIndex];
              return `<strong>${escapeHtml(tipo?.tipo_folha ?? '')}</strong><br>
                Soma bruta: ${money(tipo?.soma_bruto)}<br>
                Registros: ${nInt(tipo?.registros)}<br>
                Matrículas distintas: ${nInt(tipo?.matriculas_distintas)}`;
            },
          },
          xAxis: {
            type: 'value',
            axisLine: { show: false },
            axisTick: { show: false },
            splitNumber: window.innerWidth < 520 ? 3 : 5,
            interval: window.innerWidth < 520 ? 50_000_000 : undefined,
            axisLabel: {
              color: '#71869e',
              fontSize: 10,
              hideOverlap: true,
              formatter(value) {
                if (window.innerWidth < 520) {
                  return value === 0 ? 'R$ 0' : `R$ ${nInt(value / 1_000_000)} mi`;
                }
                try {
                  return new Intl.NumberFormat('pt-BR', {
                    style: 'currency', currency: 'BRL', notation: 'compact', maximumFractionDigits: 1,
                  }).format(value);
                } catch {
                  return nInt(value);
                }
              },
            },
            splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
          },
          yAxis: {
            type: 'category',
            inverse: true,
            data: tipoOrdenado.map((tipo) => truncate(tipo.tipo_folha ?? '—', 26)),
            axisLine: { lineStyle: { color: '#24344a' } },
            axisTick: { show: false },
            axisLabel: { color: '#a9bacd', fontSize: 10 },
          },
          series: [{
            type: 'bar',
            data: tipoOrdenado.map((tipo) => Number(tipo.soma_bruto ?? 0)),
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
          }],
          aria: { enabled: true, description: 'Soma bruta por tipo de folha acima da menor faixa.' },
        });
      } else {
        const chartEl = document.getElementById('chart-supersalarios-tipo');
        if (chartEl) chartEl.innerHTML = '<div class="chart-empty">Nenhum tipo de folha acima da menor faixa.</div>';
      }

      // Gráfico de recorrência (vezes → matrículas), eixo X 1..maximo.
      if (maximo > 0 && distribuicao.length) {
        const byVezes = new Map(distribuicao.map((item) => [Number(item.vezes), Number(item.matriculas)]));
        const eixo = Array.from({ length: maximo }, (_, index) => index + 1);
        const valores = eixo.map((vezes) => byVezes.get(vezes) ?? 0);
        chartRecorrencia = mountChart(document.getElementById('chart-supersalarios-recorrencia'), {
          grid: { left: 8, right: 38, top: 20, bottom: 10, containLabel: true },
          tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
            formatter(params) {
              const point = params?.[0];
              if (!point) return '';
              const vezes = Number(point.axisValue);
              return `<strong>${nInt(vezes)} ${vezes === 1 ? 'competência' : 'competências'}</strong><br>
                Matrículas: ${nInt(point.value)}`;
            },
          },
          xAxis: {
            type: 'category',
            data: eixo.map(String),
            name: 'Competências acima da faixa base',
            nameLocation: 'middle',
            nameGap: 26,
            nameTextStyle: { color: '#71869e', fontSize: 10 },
            axisLine: { lineStyle: { color: '#24344a' } },
            axisTick: { show: false },
            axisLabel: {
              color: '#71869e',
              fontSize: 9.5,
              interval: (index) => maximo <= 14
                || index % (window.innerWidth < 520 ? 10 : 5) === 0
                || index === maximo - 1,
            },
          },
          yAxis: {
            type: 'value',
            axisLine: { show: false },
            axisTick: { show: false },
            axisLabel: { color: '#71869e', fontSize: 10, formatter: (value) => nInt(value) },
            splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
          },
          series: [{
            type: 'bar',
            data: valores.map((valor, index) => ({
              value: valor,
              itemStyle: {
                color: eixo[index] === DESTAQUE_RECORRENCIA
                  ? '#fbbf24'
                  : { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [
                    { offset: 0, color: '#38bdf8' },
                    { offset: 1, color: 'rgba(14, 116, 144, 0.45)' },
                  ] },
                borderRadius: [2, 2, 0, 0],
              },
            })),
            barMaxWidth: 16,
            markLine: eixo.includes(DESTAQUE_RECORRENCIA) ? {
              silent: true,
              symbol: 'none',
              lineStyle: { color: 'rgba(251, 191, 36, 0.55)', type: 'dashed' },
              label: { color: '#fbbf24', fontSize: 10, formatter: `${DESTAQUE_RECORRENCIA}`, position: 'insideEndTop' },
              data: [{ xAxis: String(DESTAQUE_RECORRENCIA) }],
            } : undefined,
          }],
          aria: { enabled: true, description: 'Matrículas acima da faixa base por número de competências.' },
        });
      } else {
        const chartEl = document.getElementById('chart-supersalarios-recorrencia');
        if (chartEl) chartEl.innerHTML = '<div class="chart-empty">A API não retornou recorrência acima da faixa base.</div>';
      }
    },
  });

  const mountPanel = () => {
    disposePanel?.();
    disposePanel = createAsyncPanel(region, panelOptions());
  };

  function destroyDetalheTable() {
    destroyRegistrosTable(detalheTable);
    detalheTable = null;
  }

  function fecharDetalhe() {
    detalheAberto = false;
    detalheToken += 1;
    destroyDetalheTable();
    if (detalheRegion) detalheRegion.innerHTML = '';
  }

  function loadDetalhe() {
    if (!detalheAberto || destroyed || !detalheRegion) return;
    const corpo = detalheRegion.querySelector('[data-sup-corpo]');
    const resumo = detalheRegion.querySelector('[data-sup-resumo]');
    const foot = detalheRegion.querySelector('[data-sup-foot]');
    if (!corpo) return;
    const token = ++detalheToken;
    destroyDetalheTable();
    corpo.innerHTML = loadingInlineHtml('Consultando registros acima do piso…');
    corpo.setAttribute('aria-busy', 'true');
    api.postAnalyticsSupersalariosRegistros({
      competencia,
      conjunto,
      piso: detalhePiso,
      area,
      tipo_folha: detalheTipo || null,
      busca: detalheBusca || null,
      ordem: detalheOrdem,
      offset: detalheOffset,
      limite: detalheLimite,
    })
      .then((data) => {
        if (token !== detalheToken || destroyed) return;
        corpo.removeAttribute('aria-busy');
        const itens = Array.isArray(data.itens) ? data.itens : [];
        const total = Math.max(0, Number(data.total ?? itens.length));
        const totalMatriculas = Math.max(0, Number(data.total_matriculas_distintas ?? 0));
        const off = Math.max(0, Number(data.offset ?? detalheOffset));
        const lim = Math.max(1, Number(data.limite ?? detalheLimite));
        const pisoTexto = data.piso ?? detalhePiso;
        if (resumo) {
          resumo.textContent = `A partir de ${money(pisoTexto)} · ${nInt(total)} registros · ${nInt(totalMatriculas)} matrículas distintas`
            + `${area ? ` · ${areaSelecionada.label}` : ''}`
            + `${detalheTipo ? ` · tipo ${detalheTipo}` : ''}`
            + `${detalheBusca ? ' · busca ativa' : ''}`;
        }
        if (foot) {
          foot.textContent = `${competencia} · ${competenciaLabel(competencia)} · piso ${money(pisoTexto)}${area ? ` · área ${areaSelecionada.label}` : ''}`;
        }

        if (!itens.length) {
          corpo.innerHTML = `<div class="empty-state" style="padding:28px">
            <span class="state-icon">${icon('users')}</span>
            <p class="state-title">Nenhum registro encontrado</p>
            <p class="state-detail">Nenhum registro atende ao piso${area ? `, à área ${escapeHtml(areaSelecionada.label)}` : ''}${detalheTipo ? `, ao tipo ${escapeHtml(detalheTipo)}` : ''}${detalheBusca ? ' e à busca informada' : ''} nesta página.</p>
            ${total > 0 ? pagerHtml({ offset: off, limite: lim, total }) : ''}
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>`;
          if (total > 0) {
            bindPager(corpo, {
              offset: off,
              limite: lim,
              total,
              onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetalhe(); },
            });
          }
          return;
        }

        corpo.innerHTML = `${avisosHtml(data.avisos)}
          <div class="callout callout-neutral" style="margin:0 16px 12px">
            ${icon('info', 'icon icon-sm')}
            <span>Piso analítico inclusivo <strong>valor bruto ≥ ${money(pisoTexto)}</strong>${area ? ` no recorte de área <strong>${escapeHtml(areaSelecionada.label)}</strong>` : ''}. Não é teto constitucional nem limite jurídico. Clique em uma linha para abrir o <strong>Perfil individual</strong>.</span>
          </div>
          <div class="table-host" data-sup-table role="region" aria-label="Registros acima do piso"></div>
          ${pagerHtml({ offset: off, limite: lim, total })}
          <div class="panel-body" style="padding-top:12px">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              Cada linha é um <strong>registro de pagamento</strong>, não uma pessoa; a mesma matrícula pode aparecer mais de uma vez.
              O termo de busca fica apenas na memória desta página e não é gravado em URL, armazenamento do navegador ou logs.
            </p>
          </div>`;

        bindPager(corpo, {
          offset: off,
          limite: lim,
          total,
          onChange: (novoOffset) => { detalheOffset = novoOffset; loadDetalhe(); },
        });

        const host = corpo.querySelector('[data-sup-table]');
        if (host) {
          detalheTable = mountRegistrosTable(host, {
            itens,
            columns: registroColumns(),
            ariaLabel: 'Registros acima do piso',
            onSelect: (item) => abrirPerfil(navigate, item.matricula),
          });
        }
      })
      .catch((error) => {
        if (token !== detalheToken || destroyed) return;
        corpo.removeAttribute('aria-busy');
        corpo.innerHTML = errorStateHtml(error, { retry: true, unavailable: true });
        corpo.querySelector('[data-retry]')?.addEventListener('click', loadDetalhe);
      });
  }

  function renderDetalheShell() {
    if (!detalheRegion || !detalheAberto) return;
    const faixas = [...(configFaixas.faixas.length ? configFaixas.faixas : [detalhePiso])];
    if (detalhePiso && !faixas.some((f) => Number(f) === Number(detalhePiso))) {
      faixas.push(detalhePiso);
    }
    const tipos = ultimoPorTipo.map((item) => item.tipo_folha).filter(Boolean);
    if (detalheTipo && !tipos.includes(detalheTipo)) tipos.unshift(detalheTipo);
    detalheRegion.innerHTML = `<section class="panel detail-panel" data-sup-panel>
      <div class="panel-head">
        <div class="panel-title">${icon('users', 'icon icon-sm')} Quem compõe a faixa
          <span class="panel-sub" data-sup-resumo>${escapeHtml(money(detalhePiso))}</span>
        </div>
        <div class="detail-tabs">
          <button type="button" class="btn btn-ghost btn-sm" data-fechar-detalhe>${icon('close', 'icon icon-xs')} Fechar</button>
        </div>
      </div>
      <div class="analytics-controls">
        <div class="field">
          <label for="sup-det-faixa">Faixa</label>
          <select id="sup-det-faixa" data-sup-faixa>
            ${faixas.map((faixa) => `<option value="${escapeAttr(faixa)}"${Number(faixa) === Number(detalhePiso) ? ' selected' : ''}>A partir de ${escapeHtml(money(faixa))}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="sup-det-tipo">Tipo de folha</label>
          <select id="sup-det-tipo" data-sup-tipo>
            <option value="">Todos os tipos</option>
            ${tipos.map((tipo) => `<option value="${escapeAttr(tipo)}"${tipo === detalheTipo ? ' selected' : ''}>${escapeHtml(tipo)}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="sup-det-ordem">Ordenar por</label>
          <select id="sup-det-ordem" data-sup-ordem>
            ${ordemOptionsHtml(ORDENS_DETALHE, detalheOrdem)}
          </select>
        </div>
        <div class="field">
          <label for="sup-det-limite">Tamanho da página</label>
          <select id="sup-det-limite" data-sup-limite>
            ${tamanhoOptionsHtml(TAMANHOS_PAGINA, detalheLimite)}
          </select>
        </div>
      </div>
      <form class="profile-search-form sup-busca" data-sup-busca novalidate>
        <div class="profile-search-field">
          <label class="sr-only" for="sup-busca">Buscar por nome, matrícula ou unidade</label>
          ${icon('search', 'icon icon-sm')}
          <input id="sup-busca" data-sup-busca-input type="search" maxlength="120"
                 autocomplete="off" autocapitalize="off" spellcheck="false"
                 placeholder="Buscar por nome, matrícula ou unidade (opcional)">
        </div>
        <button type="submit" class="btn btn-primary btn-sm">${icon('search', 'icon icon-sm')} Buscar</button>
        <button type="button" class="btn btn-ghost btn-sm" data-sup-limpar>${icon('close', 'icon icon-sm')} Limpar busca</button>
      </form>
      <p class="analytics-note sup-busca-note">A busca é local e opcional. O termo não vai para a URL, para o armazenamento do navegador nem para logs; ele é enviado somente no corpo da requisição local.</p>
      <div data-sup-corpo></div>
      <div class="panel-foot">
        <span data-sup-foot>${escapeHtml(competencia)} · piso ${escapeHtml(money(detalhePiso))}</span>
        <span class="mono">POST /api/analytics/supersalarios/registros</span>
      </div>
    </section>`;

    detalheRegion.querySelector('[data-fechar-detalhe]')?.addEventListener('click', fecharDetalhe);
    detalheRegion.querySelector('[data-sup-faixa]')?.addEventListener('change', (event) => {
      detalhePiso = event.target.value;
      detalheOffset = 0;
      loadDetalhe();
    });
    detalheRegion.querySelector('[data-sup-tipo]')?.addEventListener('change', (event) => {
      detalheTipo = event.target.value || '';
      detalheOffset = 0;
      loadDetalhe();
    });
    detalheRegion.querySelector('[data-sup-ordem]')?.addEventListener('change', (event) => {
      detalheOrdem = event.target.value || 'bruto';
      detalheOffset = 0;
      loadDetalhe();
    });
    detalheRegion.querySelector('[data-sup-limite]')?.addEventListener('change', (event) => {
      const size = Number(event.target.value);
      detalheLimite = TAMANHOS_PAGINA.includes(size) ? size : 50;
      detalheOffset = 0;
      loadDetalhe();
    });
    const form = detalheRegion.querySelector('[data-sup-busca]');
    const input = detalheRegion.querySelector('[data-sup-busca-input]');
    form?.addEventListener('submit', (event) => {
      event.preventDefault();
      detalheBusca = String(input?.value ?? '').trim();
      detalheOffset = 0;
      loadDetalhe();
    });
    detalheRegion.querySelector('[data-sup-limpar]')?.addEventListener('click', () => {
      if (input) input.value = '';
      detalheBusca = '';
      detalheOffset = 0;
      loadDetalhe();
    });
  }

  function abrirDetalhe(piso) {
    if (!detalheRegion) return;
    detalheAberto = true;
    detalhePiso = String(piso ?? '');
    detalheTipo = '';
    detalheBusca = '';
    detalheOrdem = 'bruto';
    detalheOffset = 0;
    detalheLimite = 50;
    renderDetalheShell();
    loadDetalhe();
    detalheRegion.scrollIntoView({ block: 'start' });
  }

  renderFaixasBar();
  mountPanel();

  // Carrega a configuração salva sem bloquear a tela; se mudar, refaz a consulta.
  api.getConfigFaixas()
    .then((raw) => {
      if (destroyed) return;
      const proxima = normalizarConfig(raw);
      const mudou = faixasParam(proxima) !== faixasParam(configFaixas);
      configFaixas = proxima;
      faixasIndisponiveis = false;
      renderFaixasBar();
      if (mudou) {
        if (detalheAberto) fecharDetalhe();
        mountPanel();
      }
    })
    .catch(() => {
      if (destroyed) return;
      faixasIndisponiveis = true;
      renderFaixasBar();
    });

  return () => {
    destroyed = true;
    detalheToken += 1;
    disposePanel?.();
    destroyDetalheTable();
    chartTipo?.dispose();
    chartRecorrencia?.dispose();
    chartTipo = null;
    chartRecorrencia = null;
  };
}
