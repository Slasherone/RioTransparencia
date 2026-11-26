import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  avisosHtml,
  badgeHttp,
  badgeStatusArquivo,
  createAsyncPanel,
  icon,
  kpi,
  pageHeader,
} from '../ui.js';
import { dateTime, bytes, competenciaLabel, competenciaRange, escapeHtml, nInt, pct } from '../utils.js';
import { mountChart } from '../components/charts.js';

const SHORTCUTS = [
  {
    route: 'competencias',
    icon: 'database',
    title: 'Competências',
    desc: '70 arquivos oficiais, integridade e detalhe da inspeção.',
  },
  {
    route: 'qualidade',
    icon: 'shield',
    title: 'Qualidade dos dados',
    desc: 'Cobertura, ausentes, duplicidades e checagens por competência.',
  },
  {
    route: 'remuneracoes',
    icon: 'wallet',
    title: 'Remunerações',
    desc: 'Totais, médias e percentis por competência e conjunto.',
  },
  {
    route: 'concentracao',
    icon: 'scale',
    title: 'Concentração',
    desc: 'Participação dos maiores rendimentos e curva de Lorenz.',
  },
  {
    route: 'rankings',
    icon: 'trophy',
    title: 'Rankings',
    desc: 'Maiores valores por bruto ou líquido, com contexto.',
  },
  {
    route: 'supersalarios',
    icon: 'coins',
    title: 'Supersalários',
    desc: 'Faixas de R$ 20/30/40/50 mil, por tipo e recorrência.',
  },
  {
    route: 'anomalias',
    icon: 'activity',
    title: 'Anomalias',
    desc: 'Outliers por IQR ou z-score, com referência explícita.',
  },
  {
    route: 'teto',
    icon: 'shield',
    title: 'Teto constitucional',
    desc: 'Subsídio do Prefeito por vigência e classificação indicativa.',
  },
  {
    route: 'perfil',
    icon: 'users',
    title: 'Perfil individual',
    desc: 'Histórico por matrícula, vínculos observados e posição.',
  },
  {
    route: 'metodologia',
    icon: 'book',
    title: 'Metodologia',
    desc: 'Conjuntos de folha, limitações e o que a fonte não entrega.',
  },
];

function renderEvents(atualizacoes) {
  const itens = Array.isArray(atualizacoes?.itens) ? atualizacoes.itens : [];
  if (!itens.length) {
    return `<div class="empty-state">
      <span class="state-icon">${icon('refresh')}</span>
      <p class="state-title">Nenhuma coleta registrada</p>
      <p class="state-detail">O histórico aparecerá aqui após a primeira execução do coletor.</p>
    </div>`;
  }
  return `<div class="event-list">
    ${itens.map((item) => `<div class="event">
      <span class="event-icon">${icon(item.status_arquivo === 'failed' ? 'alert' : 'download')}</span>
      <div class="event-main">
        <div class="event-title">
          <span class="mono">${escapeHtml(item.competencia ?? '—')}</span>
          <span style="color:var(--text-mute);font-weight:400"> · ${escapeHtml(competenciaLabel(item.competencia))}</span>
        </div>
        <div class="event-meta">
          ${badgeStatusArquivo(item.status_arquivo)}
          ${badgeHttp(item.http_status)}
          <span>${nInt(item.bytes_downloaded)} bytes</span>
          <span>${nInt(item.attempts)} ${Number(item.attempts) === 1 ? 'tentativa' : 'tentativas'}</span>
        </div>
      </div>
      <div class="event-side">
        <div>${dateTime(item.finished_at ?? item.started_at)}</div>
        <div class="mono" style="color:var(--text-faint)">#${item.id}</div>
      </div>
    </div>`).join('')}
  </div>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Panorama da base',
    title: 'Visão geral',
    description: 'Estado da base local, integridade dos arquivos oficiais e atalhos para os módulos de análise. Todos os números vêm da API local em 127.0.0.1.',
    iconName: 'grid',
    actions: `<button type="button" class="btn btn-sm" data-refresh>${icon('refresh', 'icon icon-sm')} Recarregar</button>`,
  }) + '<div data-region="content"></div>';

  const content = el.querySelector('[data-region="content"]');
  let chartHandle = null;
  let disposePanel = null;

  const load = () => Promise.all([
    api.getBaseResumo(),
    api.getCompetencias(),
    api.getAtualizacoes({ limit: 5, offset: 0 }),
  ]);

  const renderContent = (target, [base, competencias, atualizacoes]) => {
    chartHandle?.dispose();
    chartHandle = null;

    const lista = Array.isArray(competencias?.competencias) ? competencias.competencias : [];
    const ultima = base?.ultima_coleta_sucesso;
    const qualidade = base?.qualidade ?? {};
    const falhas = Number(base?.n_competencias_integridade_falha ?? 0);
    const taxa = qualidade.taxa_integridade;

    const avisos = [
      ...(base?.avisos ?? []),
      ...(competencias?.avisos ?? []),
      ...(atualizacoes?.avisos ?? []),
    ];

    const integridadeFoot = falhas > 0
      ? `<span class="chip chip-danger">${nInt(falhas)} ${falhas === 1 ? 'competência com falha' : 'competências com falha'}</span>`
      : `<span class="chip chip-ok">${icon('check', 'icon icon-xs')} Nenhuma falha de integridade</span>`;

    target.innerHTML = `${avisosHtml(avisos)}
      <div class="grid grid-kpi">
        ${kpi({
          label: 'Competências',
          iconName: 'database',
          value: nInt(base?.n_competencias),
          sub: `Período: ${competenciaRange(base?.periodo?.minimo, base?.periodo?.maximo)}`,
          foot: `<span class="chip chip-muted">${nInt(qualidade.competencias_com_inspecao)} com inspeção</span>`,
        })}
        ${kpi({
          label: 'Registros oficiais',
          iconName: 'layers',
          value: nInt(base?.n_registros),
          sub: 'Linhas preservadas nos arquivos da fonte',
          foot: '<span class="chip chip-muted">1 linha = 1 registro de pagamento</span>',
        })}
        ${kpi({
          label: 'Volume em disco',
          iconName: 'file',
          value: bytes(base?.bytes_totais_disco),
          sub: `${nInt(base?.bytes_totais_disco)} bytes`,
          foot: '<span class="chip chip-muted">CSVs originais imutáveis</span>',
        })}
        ${kpi({
          label: 'Integridade',
          iconName: 'shield',
          value: pct(taxa, 1),
          sub: `${nInt(qualidade.competencias_integras)} íntegras de ${nInt(qualidade.competencias_com_inspecao)} inspecionadas`,
          foot: integridadeFoot,
        })}
      </div>

      <div class="grid grid-chart-side" style="margin-top:14px">
        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('bars', 'icon icon-sm')} Registros por competência
              <span class="panel-sub">${lista.length ? `${lista.length} competências` : ''}</span>
            </div>
          </div>
          <div class="panel-body">
            <div class="chart" id="chart-registros" style="height:264px" role="img"
                 aria-label="Quantidade de registros inspecionados por competência"></div>
            <p class="analytics-note" style="margin-top:10px">
              Contagem de linhas inspecionadas em cada arquivo oficial. Não representa soma financeira nem quantidade de pessoas.
            </p>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('shield', 'icon icon-sm')} Saúde da base</div>
          </div>
          <div class="panel-body">
            <dl class="metric-list">
              <div class="metric-item"><dt>Competências conhecidas</dt><dd>${nInt(base?.n_competencias)}</dd></div>
              <div class="metric-item"><dt>Inspeções disponíveis</dt><dd>${nInt(qualidade.competencias_com_inspecao)}</dd></div>
              <div class="metric-item"><dt>Competências íntegras</dt><dd>${nInt(qualidade.competencias_integras)}</dd></div>
              <div class="metric-item"><dt>Sem inspeção</dt><dd>${nInt(qualidade.competencias_sem_inspecao)}</dd></div>
              <div class="metric-item"><dt>Falhas de integridade</dt><dd>${nInt(falhas)}</dd></div>
              <div class="metric-item"><dt>Última coleta bem-sucedida</dt><dd>${dateTime(ultima)}</dd></div>
            </dl>
            <div class="callout" style="margin-top:14px">
              ${icon('info', 'icon icon-sm')}
              <span>Integridade do arquivo não é o mesmo que qualidade do dado. Duplicidades, chave não única e o desvio contábil são diagnósticos relatados em <strong>Qualidade</strong>.</span>
            </div>
          </div>
        </section>
      </div>

      <div class="grid grid-main-side" style="margin-top:14px">
        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('activity', 'icon icon-sm')} Últimas coletas
              <span class="panel-sub">5 eventos mais recentes</span>
            </div>
            <a class="btn btn-ghost btn-sm" href="${routeHref('atualizacoes')}" data-nav>Ver histórico ${icon('arrow-right', 'icon icon-sm')}</a>
          </div>
          <div class="panel-body-flush">${renderEvents(atualizacoes)}</div>
          <div class="panel-foot">
            <span>${nInt(atualizacoes?.total)} tentativas registradas</span>
            <span class="mono">GET /api/atualizacoes</span>
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('arrow-up-right', 'icon icon-sm')} Atalhos</div>
          </div>
          <div class="panel-body">
            <div class="shortcut-grid">
              ${SHORTCUTS.map((item) => `<a class="shortcut" href="${routeHref(item.route)}" data-nav>
                <span class="shortcut-icon">${icon(item.icon)}</span>
                <span class="shortcut-text">
                  <span class="shortcut-title">${item.title} ${icon('chevron-right', 'icon icon-xs')}</span>
                  <span class="shortcut-desc">${item.desc}</span>
                </span>
              </a>`).join('')}
            </div>
            <p class="analytics-note" style="margin-top:12px">
              Módulos analíticos exibem apenas dados reais da API. Quando um endpoint ainda não está publicado, a tela informa a indisponibilidade em vez de simular números.
            </p>
          </div>
        </section>
      </div>`;

    if (lista.length) {
      const ordered = [...lista].sort((a, b) => String(a.competencia).localeCompare(String(b.competencia)));
      const valores = ordered.map((item) => item.inspecao?.rows ?? null);
      chartHandle = mountChart(document.getElementById('chart-registros'), {
        grid: { left: 8, right: 14, top: 18, bottom: 6, containLabel: true },
        tooltip: {
          trigger: 'axis',
          axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(56,189,248,.06)' } },
          formatter(params) {
            const point = params?.[0];
            if (!point) return '';
            const comp = ordered[point.dataIndex];
            const rows = comp?.inspecao?.rows;
            return `<strong>${comp.competencia} · ${competenciaLabel(comp.competencia)}</strong><br>
              Registros: ${rows === null || rows === undefined ? 'sem inspeção' : nInt(rows)}`;
          },
        },
        xAxis: {
          type: 'category',
          data: ordered.map((item) => item.competencia),
          axisLine: { lineStyle: { color: '#24344a' } },
          axisTick: { show: false },
          axisLabel: {
            color: '#71869e',
            fontSize: 9.5,
            interval: (index) => index % (window.innerWidth < 520 ? 12 : window.innerWidth < 1000 ? 8 : 6) === 0,
            formatter: (value) => competenciaLabel(value),
          },
        },
        yAxis: {
          type: 'value',
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { color: '#71869e', fontSize: 10, formatter: (v) => nInt(v) },
          splitLine: { lineStyle: { color: 'rgba(36, 52, 74, 0.55)' } },
        },
        series: [{
          type: 'bar',
          data: valores,
          barMaxWidth: 12,
          itemStyle: {
            borderRadius: [2, 2, 0, 0],
            color: {
              type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
              colorStops: [
                { offset: 0, color: '#38bdf8' },
                { offset: 1, color: 'rgba(14, 116, 144, 0.55)' },
              ],
            },
          },
          emphasis: { itemStyle: { color: '#7dd3fc' } },
        }],
        aria: {
          enabled: true,
          description: 'Gráfico de barras com a quantidade de registros por competência.',
        },
      });
    } else {
      const chartEl = document.getElementById('chart-registros');
      if (chartEl) {
        chartEl.innerHTML = '<div class="chart-empty">Nenhuma competência retornada pela API.</div>';
      }
    }

    target.querySelector('[data-goto-atualizacoes]')?.addEventListener('click', (event) => {
      event.preventDefault();
      window.location.hash = routeHref('atualizacoes');
    });
  };

  const init = () => {
    disposePanel?.();
    chartHandle?.dispose();
    chartHandle = null;
    disposePanel = createAsyncPanel(content, {
      skeleton: 'cards',
      delay: 1000,
      load,
      render: renderContent,
      loadingText: 'Lendo resumo da base, competências e coletas…',
    });
  };

  el.querySelector('[data-refresh]')?.addEventListener('click', () => {
    init();
    window.dispatchEvent(new CustomEvent('rio:base-refresh'));
    showToast('Consulta recarregada.', { type: 'ok', timeout: 2500 });
  });
  init();

  return () => {
    disposePanel?.();
    chartHandle?.dispose();
  };
}
