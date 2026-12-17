import { api } from '../api.js';
import { areaApiValue, areaChipHtml, areaInfo, routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import { abrirPerfil } from '../handoff.js';
import { getUiPrefs, setUiPrefs, TAMANHOS_PAGINA } from '../preferences.js';
import { competenciaLabel, escapeAttr, escapeHtml, money, nInt, truncate } from '../utils.js';
import {
  ORDENS_DETALHE,
  bindPager,
  destroyRegistrosTable,
  mountRegistrosTable,
  ordemOptionsHtml,
  pagerHtml,
  registroColumns,
  tamanhoOptionsHtml,
} from '../components/registros.js';

function rankCardHtml(item) {
  return `<button type="button" class="rank-card rank-card-clickable" data-perfil="${escapeAttr(item.matricula)}"
      title="Abrir perfil individual">
    <span class="rank-pos" aria-hidden="true">${nInt(item.posicao)}</span>
    <span class="rank-card-body">
      <span class="rank-name">${escapeHtml(item.nome ?? '—')}</span>
      <span class="rank-meta">
        <span class="mono">Matrícula ${escapeHtml(item.matricula ?? '—')}</span>
        <span>${escapeHtml(item.sigla_ua ?? '—')}</span>
        <span class="mono">${escapeHtml(item.tipo_folha ?? '—')}</span>
      </span>
      <span class="rank-values">
        <span class="rank-value"><span class="rank-label">Bruto</span><span class="rank-amount">${money(item.valor_bruto)}</span></span>
        <span class="rank-value"><span class="rank-label">Líquido</span><span class="rank-amount">${money(item.valor_liquido)}</span></span>
      </span>
      <span class="rank-note">Registros na chave: ${nInt(item.registros_na_chave)} · clique para abrir o perfil</span>
    </span>
  </button>`;
}

export function render(ctx) {
  const { el, filters, navigate } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const area = areaApiValue(filters?.area);
  const areaSelecionada = areaInfo(filters?.area);
  const tamanhoInicial = TAMANHOS_PAGINA.includes(Number(getUiPrefs().rankingPageSize))
    ? Number(getUiPrefs().rankingPageSize)
    : 50;

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Rankings',
    description: 'Todos os registros do conjunto selecionado, paginados no servidor e ordenáveis por valor bruto, líquido, nome, unidade ou tipo de folha. A posição é uma ordenação descritiva: não classifica conduta nem comprova irregularidade.',
    iconName: 'trophy',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}">${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    extra: areaChipHtml(filters?.area),
    note: 'Ranking é ordenação por registro, não conclusão. Clique em uma linha para abrir o perfil individual.',
  }) + `<div class="callout callout-neutral" style="margin-bottom:14px">
      ${icon('info', 'icon icon-sm')}
      <span>${area
    ? `Ranking restrito ao recorte de área <strong>${escapeHtml(areaSelecionada.label)}</strong>${areaSelecionada.inferida ? ' — inclui classificação inferida (S/E)' : ''}.`
    : 'Ranking sobre todas as áreas da Prefeitura.'}</span>
    </div>`;

  if (!competencia) {
    el.innerHTML += `<section class="panel"><div class="empty-state">
      <span class="state-icon">${icon('clock')}</span>
      <p class="state-title">Selecione uma competência</p>
      <p class="state-detail">O ranking exige uma competência e um conjunto de folha.</p>
    </div></section>`;
    return undefined;
  }

  el.innerHTML += `<section class="panel">
    <div class="panel-head">
      <div class="panel-title">${icon('trophy', 'icon icon-sm')} Registros do ranking
        <span class="panel-sub">dados individualizados sob demanda · paginação no servidor</span>
      </div>
    </div>
    <div class="analytics-controls">
      <div class="field">
        <label for="ranking-limite">Tamanho da página</label>
        <select id="ranking-limite" data-limite>
          ${tamanhoOptionsHtml(TAMANHOS_PAGINA, tamanhoInicial)}
        </select>
      </div>
      <div class="field">
        <label for="ranking-ordem">Ordenar por</label>
        <select id="ranking-ordem" data-ordem>
          ${ordemOptionsHtml(ORDENS_DETALHE, 'bruto')}
        </select>
      </div>
      <p class="analytics-note" style="margin-left:auto;max-width:380px">
        Exibição local da porta detalhada. Nome e matrícula não são enviados a serviços externos nem registrados em log; o identificador não entra na URL.
      </p>
    </div>
    <div data-region="ranking"></div>
  </section>`;

  const limitSelect = el.querySelector('[data-limite]');
  const orderSelect = el.querySelector('[data-ordem]');
  const region = el.querySelector('[data-region="ranking"]');
  let table = null;
  let disposePanel = null;
  let offset = 0;
  let limite = tamanhoInicial;
  let ordem = 'bruto';

  const mount = () => {
    destroyRegistrosTable(table);
    table = null;
    disposePanel?.();
    disposePanel = createAsyncPanel(region, {
      skeleton: 'table',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando ranking…',
      load: () => api.getAnalyticsRanking({ competencia, conjunto, limite, offset, ordem, area }),
      render: (target, data) => {
        destroyRegistrosTable(table);
        table = null;
        const itens = Array.isArray(data.itens) ? data.itens : [];
        const total = Math.max(0, Number(data.total ?? itens.length));
        const off = Math.max(0, Number(data.offset ?? offset));
        const lim = Math.max(1, Number(data.limite ?? limite));

        if (!itens.length) {
          target.innerHTML = `<div class="empty-state" style="padding:30px">
            <span class="state-icon">${icon('trophy')}</span>
            <p class="state-title">Ranking vazio</p>
            <p class="state-detail">A API não retornou registros para esta página, competência e conjunto.</p>
            ${total > 0 ? pagerHtml({ offset: off, limite: lim, total }) : ''}
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>`;
          if (total > 0) {
            bindPager(target, {
              offset: off,
              limite: lim,
              total,
              onChange: (novoOffset) => { offset = novoOffset; mount(); },
            });
          }
          return;
        }

        const mobile = window.matchMedia('(max-width: 700px)').matches;
        const listado = mobile
          ? `<div class="rank-list" data-rank-list role="region" aria-label="Ranking de remunerações em cartões">
              ${itens.map(rankCardHtml).join('')}
            </div>`
          : '<div class="table-host" data-table role="region" aria-label="Ranking de remunerações"></div>';

        target.innerHTML = `
          <div class="callout callout-warn" style="margin:14px 16px 0">
            ${icon('alert', 'icon icon-sm')}
            <span><strong>Leitura responsável:</strong> um valor bruto elevado (ou baixo) não é, isoladamente, indício de irregularidade. Considere vínculo, jornada, acúmulos legais e demais parcelas — campos que a fonte não oferece.</span>
          </div>
          ${listado}
          ${pagerHtml({ offset: off, limite: lim, total })}
          <div class="panel-foot">
            <span>${escapeHtml(data.competencia ?? competencia)} (${escapeHtml(competenciaLabel(data.competencia ?? competencia))}) · ${nInt(total)} registros no total</span>
            <span class="mono">GET /api/analytics/ranking</span>
          </div>
          <div class="panel-body" style="padding-top:12px">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              Cada linha é um <strong>registro de pagamento</strong>, não uma pessoa: a mesma matrícula pode aparecer em mais de uma posição.
              “Registros na chave” indica quantos registros compartilham a mesma chave natural; a API não os consolida automaticamente.
              Clique em uma linha ou pressione Enter para abrir o <strong>Perfil individual</strong> da matrícula (a matrícula não é colocada na URL).
            </p>
          </div>`;

        bindPager(target, {
          offset: off,
          limite: lim,
          total,
          onChange: (novoOffset) => { offset = novoOffset; mount(); },
        });

        if (mobile) {
          target.querySelector('[data-rank-list]')?.addEventListener('click', (event) => {
            const card = event.target.closest?.('[data-perfil]');
            if (!card) return;
            abrirPerfil(navigate, card.dataset.perfil);
          });
          return;
        }

        const host = target.querySelector('[data-table]');
        if (!host) return;
        table = mountRegistrosTable(host, {
          itens,
          columns: registroColumns(),
          ariaLabel: 'Ranking de remunerações',
          onSelect: (item) => abrirPerfil(navigate, item.matricula),
        });
      },
    });
  };

  limitSelect?.addEventListener('change', () => {
    const size = Number(limitSelect.value);
    limite = TAMANHOS_PAGINA.includes(size) ? size : 50;
    setUiPrefs({ rankingPageSize: limite });
    offset = 0;
    mount();
  });
  orderSelect?.addEventListener('change', () => {
    ordem = orderSelect.value || 'bruto';
    offset = 0;
    mount();
  });

  const mobileQuery = window.matchMedia('(max-width: 700px)');
  let eraMobile = mobileQuery.matches;
  const aoMudarLargura = () => {
    if (mobileQuery.matches !== eraMobile) {
      eraMobile = mobileQuery.matches;
      mount();
    }
  };
  mobileQuery.addEventListener?.('change', aoMudarLargura);
  mount();

  return () => {
    mobileQuery.removeEventListener?.('change', aoMudarLargura);
    disposePanel?.();
    destroyRegistrosTable(table);
    table = null;
  };
}
