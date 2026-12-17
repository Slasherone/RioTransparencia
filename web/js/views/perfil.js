import { api } from '../api.js';
import { routeHref } from '../state.js';
import { consumirPerfilAlvo } from '../handoff.js';
import {
  avisosHtml,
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
  nInt,
  truncate,
} from '../utils.js';
import { mountChart, PALETTE } from '../components/charts.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';
import { mountComparacaoPanel, validateMatricula } from '../components/comparacao.js';
import { mountTimelinePanel } from '../components/timeline.js';

const ESTADO_INICIAL = `<div class="profile-intro">
  <div class="profile-intro-icon">${icon('users')}</div>
  <div>
    <h2 class="profile-intro-title">Consulte o histórico de uma matrícula</h2>
    <p class="profile-intro-text">
      A matrícula é um identificador funcional em texto: zeros à esquerda são preservados.
      A busca é exata, local e opcional — nenhum identificador é enviado a serviços externos.
    </p>
    <div class="limit-grid" style="margin-top:14px">
      <div class="limit-card">
        <h3>${icon('info', 'icon icon-sm')} Matrícula igual ≠ mesma pessoa</h3>
        <p>O histórico é da matrícula, não de uma pessoa consolidada. Vínculos são agrupamentos observados por unidade e não são somados como se fossem uma única relação.</p>
      </div>
      <div class="limit-card">
        <h3>${icon('info', 'icon icon-sm')} Ausência ≠ desligamento</h3>
        <p>Uma competência sem registro não confirma desligamento. A fonte não traz situação funcional, admissão ou exoneração.</p>
      </div>
      <div class="limit-card">
        <h3>${icon('alert', 'icon icon-sm')} Porta detalhada</h3>
        <p>Nome, matrícula e valores individuais são dados pessoais locais (D023). A tela não alimenta logs, telemetria ou exportações agregadas.</p>
      </div>
    </div>
  </div>
</div>`;

function resumoCards(resumo) {
  return `<div class="grid grid-kpi">
    ${kpi({ label: 'Registros', iconName: 'layers', value: nInt(resumo.registros), sub: 'linhas de pagamento na janela' })}
    ${kpi({ label: 'Competências presentes', iconName: 'clock', value: nInt(resumo.competencias_presentes), sub: `${escapeHtml(resumo.primeira)} — ${escapeHtml(resumo.ultima)}` })}
    ${kpi({ label: 'Bruto total', iconName: 'wallet', value: money(resumo.bruto_total), sub: 'soma dos registros selecionados' })}
    ${kpi({ label: 'Líquido total', iconName: 'wallet', value: money(resumo.liquido_total), sub: 'valor oficial independente do bruto' })}
    ${kpi({ label: 'Média bruta', iconName: 'trending', value: money(resumo.media_bruta), sub: 'média dos registros da janela' })}
    ${kpi({ label: 'Mediana bruta', iconName: 'scale', value: money(resumo.mediana_bruta), sub: 'medida de posição' })}
    ${kpi({ label: 'Máximo bruto', iconName: 'arrow-up-right', value: money(resumo.maximo_bruto), sub: 'maior registro da matrícula' })}
  </div>`;
}

function vinculosTable(vinculos) {
  return `<div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th scope="col">Unidade observada (SIGLA_UA)</th>
          <th scope="col">Primeira</th>
          <th scope="col">Última</th>
          <th scope="col" class="num">Competências</th>
          <th scope="col">Tipos de folha</th>
        </tr>
      </thead>
      <tbody>
        ${vinculos.length ? vinculos.map((vinculo) => `<tr>
          <td class="mono strong" title="${escapeAttr(vinculo.sigla_ua ?? '')}">${escapeHtml(truncate(vinculo.sigla_ua ?? '—', 56))}</td>
          <td class="mono">${escapeHtml(vinculo.primeira ?? '—')}</td>
          <td class="mono">${escapeHtml(vinculo.ultima ?? '—')}</td>
          <td class="num">${nInt(vinculo.competencias)}</td>
          <td>${(vinculo.tipos ?? []).map((tipo) => `<span class="chip chip-muted mono">${escapeHtml(tipo)}</span>`).join(' ') || '—'}</td>
        </tr>`).join('') : `<tr><td colspan="5" style="padding:16px;color:var(--text-mute)">Nenhum vínculo retornado.</td></tr>`}
      </tbody>
    </table>
  </div>`;
}

export function render(ctx) {
  const { el, filters } = ctx;
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';

  el.innerHTML = pageHeader({
    eyebrow: 'Indivíduo',
    title: 'Perfil individual',
    description: 'Histórico de pagamentos de uma matrícula, com vínculos observados, série de bruto e líquido, resumo e posição por registro. Porta detalhada de uso estritamente local.',
    iconName: 'users',
    actions: `<a class="btn btn-sm" href="${routeHref('rankings')}">${icon('trophy', 'icon icon-sm')} Rankings</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}">${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'A competência global não recorta o histórico; o endpoint usa as competências em que a matrícula aparece. O conjunto de folha é aplicado.',
  });

  el.innerHTML += `
    <section class="panel profile-search-panel">
      <div class="panel-head">
        <div class="panel-title">${icon('search', 'icon icon-sm')} Buscar matrícula
          <span class="panel-sub">texto exato · zeros à esquerda preservados</span>
        </div>
      </div>
      <div class="panel-body">
        <form class="profile-search-form" data-search-form novalidate>
          <div class="profile-search-field">
            <label class="sr-only" for="perfil-matricula">Matrícula</label>
            ${icon('search', 'icon icon-sm')}
            <input id="perfil-matricula" data-matricula type="text" inputmode="text"
                   autocomplete="off" autocapitalize="off" spellcheck="false"
                   maxlength="32" placeholder="Digite a matrícula exata (ex.: 0001234)"
                   aria-describedby="perfil-matricula-help">
          </div>
          <button type="submit" class="btn btn-primary" data-buscar>${icon('search', 'icon icon-sm')} Buscar</button>
        </form>
        <p id="perfil-matricula-help" class="analytics-note" style="margin-top:8px">
          Somente dígitos, letras, ponto, hífen ou sublinhado (1 a 32 caracteres). A matrícula não é convertida em número e não é gravada na URL.
        </p>
        <p class="profile-form-error" data-form-error role="alert" hidden></p>
      </div>
    </section>

    <div data-region="perfil-resultado" style="margin-top:14px"></div>`;

  const form = el.querySelector('[data-search-form]');
  const input = el.querySelector('[data-matricula]');
  const formError = el.querySelector('[data-form-error]');
  const result = el.querySelector('[data-region="perfil-resultado"]');
  let requestToken = 0;
  let chart = null;
  let table = null;
  let comparacaoPanel = null;
  let timelinePanel = null;

  const setFormError = (message) => {
    if (!formError) return;
    if (message) {
      formError.textContent = message;
      formError.hidden = false;
    } else {
      formError.textContent = '';
      formError.hidden = true;
    }
  };

  const cleanupResult = () => {
    chart?.dispose();
    chart = null;
    destroyTable(table);
    table = null;
    comparacaoPanel?.destroy();
    comparacaoPanel = null;
    timelinePanel?.destroy();
    timelinePanel = null;
  };

  const mostrarInicial = () => {
    cleanupResult();
    result.innerHTML = `<section class="panel">${ESTADO_INICIAL}</section>`;
  };

  const renderErro = (error) => {
    cleanupResult();
    if (error?.status === 404) {
      result.innerHTML = `<section class="panel"><div class="empty-state">
        <span class="state-icon">${icon('search')}</span>
        <p class="state-title">Matrícula não encontrada</p>
        <p class="state-detail">Nenhum registro dessa matrícula foi localizado no conjunto <span class="mono">${escapeHtml(conjunto)}</span>. Confira os dígitos (zeros à esquerda fazem parte do identificador) e o conjunto de folha selecionado.</p>
        <p class="state-hint">A API respondeu 404. Ausência de registro não é desligamento confirmado.</p>
        <div class="state-actions">
          <button type="button" class="btn btn-sm" data-limpar>${icon('refresh', 'icon icon-sm')} Limpar busca</button>
        </div>
      </div></section>`;
      result.querySelector('[data-limpar]')?.addEventListener('click', () => {
        if (input) input.value = '';
        setFormError('');
        mostrarInicial();
        input?.focus();
      });
      return;
    }

    if (error?.status === 422) {
      result.innerHTML = `<section class="panel">
        ${errorStateHtml(error, { retry: false })}
        <div class="panel-body" style="padding-top:0">
          <p class="analytics-note">A matrícula deve ser texto de 1 a 32 caracteres, usando dígitos, letras, ponto, hífen ou sublinhado. Zeros à esquerda são preservados.</p>
        </div>
      </section>`;
      return;
    }

    result.innerHTML = `<section class="panel">${errorStateHtml(error, { retry: true })}</section>`;
    result.querySelector('[data-retry]')?.addEventListener('click', () => buscar(input?.value ?? ''));
  };

  const renderPerfil = (data) => {
    cleanupResult();
    const resumo = data.resumo && typeof data.resumo === 'object' ? data.resumo : {};
    const posicao = data.posicao && typeof data.posicao === 'object' ? data.posicao : null;
    const vinculos = Array.isArray(data.vinculos) ? data.vinculos : [];
    const serie = Array.isArray(data.serie) ? data.serie : [];
    const nomesObservados = Array.isArray(data.nomes_observados) ? data.nomes_observados : [];
    const nomeExibido = data.nome ?? 'Nome não informado';

    result.innerHTML = `
      ${avisosHtml(data.avisos)}
      <section class="panel">
        <div class="panel-head">
          <div class="panel-title">${icon('users', 'icon icon-sm')} ${escapeHtml(nomeExibido)}
            <span class="panel-sub">matrícula ${escapeHtml(data.matricula ?? '—')} · ${nInt(resumo.registros)} registros · ${nInt(resumo.competencias_presentes)} competências</span>
          </div>
          <span class="badge badge-neutral mono">${escapeHtml(data.matricula ?? '—')}</span>
        </div>
        <div class="panel-body">
          ${resumoCards(resumo)}
          ${nomesObservados.length > 1 ? `<p class="analytics-note" style="margin-top:10px">
            Nomes observados na janela: ${nomesObservados.map((nome) => escapeHtml(nome)).join(' · ')}. O nome exibido é o mais recente e pode variar entre competências; ele não identifica pessoa nem consolida vínculos.
          </p>` : `<p class="analytics-note" style="margin-top:10px">
            Nome observado mais recente na janela; pode variar entre competências e não identifica pessoa nem consolida vínculos.
          </p>`}
          <div class="callout callout-warn" style="margin-top:14px">
            ${icon('alert', 'icon icon-sm')}
            <span><strong>Matrícula igual não prova mesma pessoa.</strong> O histórico pertence a este identificador funcional. Pessoas podem ter mais de uma matrícula e vínculos podem mudar de unidade; nada é consolidado automaticamente. <strong>Ausência de registro em uma competência não é desligamento confirmado.</strong></span>
          </div>
          <div class="callout callout-neutral" style="margin-top:10px">
            ${icon('info', 'icon icon-sm')}
            <span>Bruto e líquido são valores oficiais independentes; a soma dos descontos não reproduz necessariamente o líquido. Nenhum valor é recalculado pela interface.</span>
          </div>
        </div>
      </section>

      <div class="grid grid-main-side" style="margin-top:14px">
        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('trending', 'icon icon-sm')} Série de bruto e líquido
              <span class="panel-sub">cada ponto é um registro de pagamento</span>
            </div>
          </div>
          <div class="panel-body">
            <div class="chart" id="chart-perfil-serie" style="height:340px" role="img"
                 aria-label="Série de valores brutos e líquidos da matrícula por competência"></div>
            <p class="analytics-note" style="margin-top:10px">
              O eixo X usa as competências em que a matrícula aparece. Se houver mais de um registro na mesma competência (por tipo ou unidade), os pontos ficam sobrepostos e ambos aparecem no tooltip.
            </p>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('trophy', 'icon icon-sm')} Posição do maior registro</div>
          </div>
          <div class="panel-body">
            ${posicao ? `<dl class="metric-list">
              <div class="metric-item"><dt>Competência</dt><dd>${escapeHtml(posicao.competencia ?? '—')} · ${escapeHtml(competenciaLabel(posicao.competencia))}</dd></div>
              <div class="metric-item"><dt>Posição</dt><dd>${nInt(posicao.posicao)} de ${nInt(posicao.total)}</dd></div>
              <div class="metric-item"><dt>Valor do registro</dt><dd>${money(posicao.valor)}</dd></div>
            </dl>
            <p class="analytics-note" style="margin-top:10px">
              A posição é por <strong>registro de pagamento</strong> de valor bruto na última competência observada, não por pessoa. Empates compartilham a posição.
            </p>` : '<p class="state-hint">Posição não retornada pela API.</p>'}
            <div style="margin-top:12px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>
        </section>
      </div>

      <section class="panel" style="margin-top:14px">
        <div class="panel-head">
          <div class="panel-title">${icon('layers', 'icon icon-sm')} Vínculos observados
            <span class="panel-sub">${nInt(vinculos.length)} unidades · não consolidados</span>
          </div>
        </div>
        ${vinculosTable(vinculos)}
        <div class="panel-foot">
          <span>Agrupamento por SIGLA_UA no conjunto ${escapeHtml(conjunto)}</span>
          <span class="mono">GET /api/analytics/perfil</span>
        </div>
      </section>

      <section class="panel" style="margin-top:14px">
        <div class="panel-head">
          <div class="panel-title">${icon('file', 'icon icon-sm')} Série detalhada
            <span class="panel-sub">${nInt(serie.length)} registros</span>
          </div>
        </div>
        <div class="table-host" data-serie-table role="region" aria-label="Série detalhada da matrícula"></div>
        <div class="panel-foot">
          <span>Janela: últimas competências em que a matrícula aparece</span>
          <span class="mono">GET /api/analytics/perfil</span>
        </div>
      </section>

      <div data-region="perfil-comparacao" style="margin-top:14px"></div>
      <div data-region="perfil-timeline" style="margin-top:14px"></div>`;

    // Gráfico: eixo X = competências distintas; cada ponto é um registro.
    const competencias = [...new Set(serie.map((item) => item.competencia).filter(Boolean))].sort();
    const indice = new Map(competencias.map((comp, index) => [comp, index]));
    const chartEl = document.getElementById('chart-perfil-serie');
    if (chartEl && competencias.length) {
      const bruto = serie
        .filter((item) => indice.has(item.competencia))
        .map((item) => ({
          value: [indice.get(item.competencia), Number(item.valor_bruto ?? 0)],
          raw: item,
        }));
      const liquido = serie
        .filter((item) => indice.has(item.competencia))
        .map((item) => ({
          value: [indice.get(item.competencia), Number(item.valor_liquido ?? 0)],
          raw: item,
        }));

      const labelCompetencia = (value) => {
        const index = Math.round(Number(value));
        return competencias[index] ? competenciaLabel(competencias[index]) : '';
      };

      chart = mountChart(chartEl, {
        grid: { left: 8, right: 18, top: 40, bottom: 12, containLabel: true },
        legend: { top: 0, right: 0 },
        tooltip: {
          trigger: 'item',
          formatter(params) {
            const item = params?.data?.raw;
            if (!item) return '';
            const linhas = [
              `<strong>${escapeHtml(item.competencia ?? '')} · ${escapeHtml(competenciaLabel(item.competencia))}</strong>`,
              `Tipo de folha: ${escapeHtml(item.tipo_folha ?? '—')}`,
              `Unidade: ${escapeHtml(truncate(item.sigla_ua ?? '—', 46))}`,
              `Bruto: ${money(item.valor_bruto)}`,
              `Líquido: ${money(item.valor_liquido)}`,
              `Registros na chave: ${nInt(item.registros_na_chave)}`,
            ];
            return linhas.join('<br>');
          },
        },
        xAxis: {
          type: 'value',
          min: 0,
          max: Math.max(0, competencias.length - 1),
          splitNumber: Math.min(8, Math.max(1, competencias.length - 1)),
          axisLine: { lineStyle: { color: '#24344a' } },
          axisTick: { show: false },
          axisLabel: {
            color: '#71869e',
            fontSize: 9.5,
            hideOverlap: true,
            formatter: labelCompetencia,
          },
          splitLine: { show: false },
        },
        yAxis: {
          type: 'value',
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: {
            color: '#71869e',
            fontSize: 10,
            formatter(value) {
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
        series: [
          {
            name: 'Bruto',
            type: 'line',
            data: bruto,
            showSymbol: true,
            symbolSize: 4,
            lineStyle: { color: PALETTE[0], width: 1.8 },
            itemStyle: { color: PALETTE[0] },
            connectNulls: false,
          },
          {
            name: 'Líquido',
            type: 'line',
            data: liquido,
            showSymbol: true,
            symbolSize: 4,
            lineStyle: { color: PALETTE[1], width: 1.8, type: 'dashed' },
            itemStyle: { color: PALETTE[1] },
            connectNulls: false,
          },
        ],
        aria: { enabled: true, description: 'Série de valores brutos e líquidos por competência.' },
      });
    } else if (chartEl) {
      chartEl.innerHTML = '<div class="chart-empty">A API não retornou pontos para a série.</div>';
    }

    // Tabela da série (Tabulator), sem cálculo.
    const host = result.querySelector('[data-serie-table]');
    if (host && serie.length) {
      table = new window.Tabulator(host, {
        ...baseTableOptions({ ariaLabel: 'Série detalhada da matrícula' }),
        layout: 'fitData',
        data: serie,
        initialSort: [{ column: 'competencia', dir: 'desc' }],
        columns: [
          {
            title: 'Competência',
            field: 'competencia',
            width: 130,
            sorter: 'string',
            formatter: (cell) => {
              const value = cell.getValue();
              return `<span class="cell-main mono">${escapeHtml(value ?? '—')}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
            },
          },
          { title: 'Tipo de folha', field: 'tipo_folha', minWidth: 148, formatter: (cell) => `<span class="mono" style="font-size:11px">${escapeHtml(cell.getValue() ?? '—')}</span>` },
          {
            title: 'Unidade',
            field: 'sigla_ua',
            minWidth: 180,
            formatter: (cell) => {
              const value = cell.getValue();
              return value ? `<span title="${escapeAttr(value)}">${escapeHtml(truncate(value, 48))}</span>` : '—';
            },
          },
          { title: 'Bruto', field: 'valor_bruto', width: 124, hozAlign: 'right', headerHozAlign: 'right', formatter: (cell) => money(cell.getValue()) },
          { title: 'Líquido', field: 'valor_liquido', width: 124, hozAlign: 'right', headerHozAlign: 'right', formatter: (cell) => money(cell.getValue()) },
          { title: 'Reg. na chave', field: 'registros_na_chave', width: 118, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
        ],
      });
      keyboardRows(table);
    } else if (host) {
      host.innerHTML = '<div class="table-empty">Nenhum registro na série.</div>';
    }

    // Bloco A: comparação contextual e linha do tempo da mesma matrícula.
    // A comparação usa a última competência observada (ou a global, como fallback).
    const competenciaComparacao = posicao?.competencia || resumo?.ultima || filters?.competencia || '';
    comparacaoPanel = mountComparacaoPanel(result.querySelector('[data-region="perfil-comparacao"]'), {
      matricula: data.matricula,
      competencia: competenciaComparacao,
      conjunto,
    });
    timelinePanel = mountTimelinePanel(result.querySelector('[data-region="perfil-timeline"]'), {
      matricula: data.matricula,
      conjunto,
      limiteCompetencias: 70,
      limiarVariacao: 30,
    });
  };

  const buscar = (raw) => {
    const validacao = validateMatricula(raw);
    setFormError('');
    if (!validacao.ok) {
      setFormError(validacao.error);
      input?.focus();
      return;
    }
    const { matricula } = validacao;

    const token = ++requestToken;
    cleanupResult();
    result.innerHTML = `<section class="panel">${loadingInlineHtml('Consultando histórico da matrícula…')}</section>`;

    api.getAnalyticsPerfil({ matricula, conjunto, limite_competencias: 70 })
      .then((data) => {
        if (token !== requestToken) return;
        renderPerfil(data);
      })
      .catch((error) => {
        if (token !== requestToken) return;
        renderErro(error);
      });
  };

  form?.addEventListener('submit', (event) => {
    event.preventDefault();
    buscar(input?.value);
  });

  // Handoff em memória (sem URL/storage): abrir direto no perfil ao clicar
  // em uma linha das listas detalhadas.
  const alvoInicial = consumirPerfilAlvo();
  if (alvoInicial) {
    if (input) input.value = alvoInicial;
    buscar(alvoInicial);
  } else {
    mostrarInicial();
    input?.focus();
  }

  return () => {
    requestToken += 1;
    cleanupResult();
  };
}
