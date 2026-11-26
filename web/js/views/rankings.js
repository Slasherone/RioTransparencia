import { api } from '../api.js';
import { areaApiValue, areaChipHtml, areaInfo, routeHref } from '../state.js';
import {
  createAsyncPanel,
  filterContext,
  icon,
  pageHeader,
  provenanceDetails,
} from '../ui.js';
import { competenciaLabel, escapeAttr, escapeHtml, money, nInt, truncate } from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

const LIMITES = [10, 25, 50, 100, 500];
const ORDENS = [
  { id: 'bruto', label: 'Maiores valores brutos' },
  { id: 'bruto_menor', label: 'Menores valores brutos' },
];

function rankCardHtml(item) {
  return `<article class="rank-card">
    <span class="rank-pos" aria-hidden="true">${nInt(item.posicao)}</span>
    <div>
      <div class="rank-name">${escapeHtml(item.nome ?? '—')}</div>
      <div class="rank-meta">
        <span class="mono">Matrícula ${escapeHtml(item.matricula ?? '—')}</span>
        <span>${escapeHtml(item.sigla_ua ?? '—')}</span>
        <span class="mono">${escapeHtml(item.tipo_folha ?? '—')}</span>
      </div>
      <div class="rank-values">
        <span class="rank-value"><span class="rank-label">Bruto</span><span class="rank-amount">${money(item.valor_bruto)}</span></span>
        <span class="rank-value"><span class="rank-label">Líquido</span><span class="rank-amount">${money(item.valor_liquido)}</span></span>
      </div>
      <div class="rank-note">Registros na chave: ${nInt(item.registros_na_chave)}</div>
    </div>
  </article>`;
}

export function render(ctx) {
  const { el, filters } = ctx;
  const competencia = filters?.competencia ?? '';
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const area = areaApiValue(filters?.area);
  const areaSelecionada = areaInfo(filters?.area);

  el.innerHTML = pageHeader({
    eyebrow: 'Análise',
    title: 'Rankings',
    description: 'Maiores ou menores valores brutos do conjunto selecionado. A posição é uma ordenação descritiva: não classifica conduta nem comprova irregularidade.',
    iconName: 'trophy',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    extra: areaChipHtml(filters?.area),
    note: 'Ranking é ordenação por valor bruto, não conclusão. Valores elevados podem ter explicações legítimas.',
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
        <span class="panel-sub">dados individualizados sob demanda</span>
      </div>
    </div>
    <div class="analytics-controls">
      <div class="field">
        <label for="ranking-limite">Quantidade</label>
        <select id="ranking-limite" data-limite>
          ${LIMITES.map((n) => `<option value="${n}" ${n === 50 ? 'selected' : ''}>Top ${n}</option>`).join('')}
        </select>
      </div>
      <div class="field">
        <label for="ranking-ordem">Ordenar por</label>
        <select id="ranking-ordem" data-ordem>
          ${ORDENS.map((o) => `<option value="${o.id}">${o.label}</option>`).join('')}
        </select>
      </div>
      <p class="analytics-note" style="margin-left:auto;max-width:360px">
        Exibição local da porta detalhada. Nome e matrícula não são enviados a serviços externos nem registrados em log.
      </p>
    </div>
    <div data-region="ranking"></div>
  </section>`;

  const limitSelect = el.querySelector('[data-limite]');
  const orderSelect = el.querySelector('[data-ordem]');
  const region = el.querySelector('[data-region="ranking"]');
  let table = null;
  let disposePanel = null;

  const mount = () => {
    destroyTable(table);
    table = null;
    disposePanel?.();
    const limite = Number(limitSelect?.value ?? 50);
    const ordem = orderSelect?.value ?? 'bruto';

    disposePanel = createAsyncPanel(region, {
      skeleton: 'table',
      delay: 1000,
      unavailableOn404: true,
      loadingText: 'Consultando ranking…',
      load: () => api.getAnalyticsRanking({ competencia, conjunto, limite, ordem, area }),
      render: (target, data) => {
        destroyTable(table);
        table = null;
        const itens = Array.isArray(data.itens) ? data.itens : [];

        if (!itens.length) {
          target.innerHTML = `<div class="empty-state" style="padding:30px">
            <span class="state-icon">${icon('trophy')}</span>
            <p class="state-title">Ranking vazio</p>
            <p class="state-detail">A API não retornou registros para esta competência e conjunto.</p>
            <div style="margin-top:14px">${provenanceDetails(data.envelope, data.avisos)}</div>
          </div>`;
          return;
        }

        const mobile = window.matchMedia('(max-width: 700px)').matches;
        const listado = mobile
          ? `<div class="rank-list" data-rank-list role="region" aria-label="Ranking de remunerações em cartões">${itens.slice(0, 10).map(rankCardHtml).join('')}</div>
             <div class="rank-more" data-rank-more>
               ${itens.length > 10 ? `<button type="button" class="btn btn-sm" data-mais>Mostrar mais ${Math.min(10, itens.length - 10)}</button>` : ''}
               <span class="analytics-note" data-rank-count>Exibindo ${Math.min(10, itens.length)} de ${nInt(itens.length)} registros</span>
             </div>`
          : '<div class="table-host" data-table role="region" aria-label="Ranking de remunerações"></div>';

        target.innerHTML = `
          <div class="callout callout-warn" style="margin:14px 16px 0">
            ${icon('alert', 'icon icon-sm')}
            <span><strong>Leitura responsável:</strong> um valor bruto elevado (ou baixo) não é, isoladamente, indício de irregularidade. Considere vínculo, jornada, acúmulos legais e demais parcelas — campos que a fonte não oferece.</span>
          </div>
          ${listado}
          <div class="panel-foot">
            <span>Top ${nInt(limite)} · ${nInt(itens.length)} registros exibidos · ${escapeHtml(data.competencia ?? competencia)} (${escapeHtml(competenciaLabel(data.competencia ?? competencia))})</span>
            <span class="mono">GET /api/analytics/ranking</span>
          </div>
          <div class="panel-body" style="padding-top:12px">
            ${provenanceDetails(data.envelope, data.avisos)}
            <p class="analytics-note" style="margin-top:10px">
              Cada linha é um <strong>registro de pagamento</strong>, não uma pessoa: a mesma matrícula pode aparecer em mais de uma posição.
              "Registros na chave" indica quantos registros compartilham a mesma chave natural; a API não os consolida automaticamente.
            </p>
          </div>`;

        if (mobile) {
          let visiveis = 10;
          const list = target.querySelector('[data-rank-list]');
          const moreBox = target.querySelector('[data-rank-more]');
          const count = target.querySelector('[data-rank-count]');
          const updateCards = () => {
            if (list) list.innerHTML = itens.slice(0, visiveis).map(rankCardHtml).join('');
            if (count) count.textContent = `Exibindo ${Math.min(visiveis, itens.length)} de ${nInt(itens.length)} registros`;
            if (moreBox) {
              const restante = itens.length - visiveis;
              const button = moreBox.querySelector('[data-mais]');
              if (restante <= 0) {
                button?.remove();
              } else if (button) {
                button.textContent = `Mostrar mais ${Math.min(10, restante)}`;
              }
            }
          };
          moreBox?.addEventListener('click', (event) => {
            if (!event.target.closest('[data-mais]')) return;
            visiveis = Math.min(itens.length, visiveis + 10);
            updateCards();
          });
          return;
        }

        const host = target.querySelector('[data-table]');        table = new window.Tabulator(host, {
          ...baseTableOptions(),
          data: itens,
          height: '54vh',
          initialSort: [{ column: 'posicao', dir: 'asc' }],
          columns: [
            { title: '#', field: 'posicao', width: 58, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${nInt(cell.getValue())}</span>` },
            {
              title: 'Nome',
              field: 'nome',
              minWidth: 190,
              formatter: (cell) => `<span class="cell-main">${escapeHtml(cell.getValue() ?? '—')}</span>`,
            },
            { title: 'Bruto', field: 'valor_bruto', width: 128, hozAlign: 'right', headerHozAlign: 'right', formatter: (cell) => money(cell.getValue()) },
            { title: 'Líquido', field: 'valor_liquido', width: 128, hozAlign: 'right', headerHozAlign: 'right', formatter: (cell) => money(cell.getValue()) },
            {
              title: 'Matrícula',
              field: 'matricula',
              width: 124,
              formatter: (cell) => `<span class="mono">${escapeHtml(cell.getValue() ?? '—')}</span>`,
            },
            {
              title: 'Unidade',
              field: 'sigla_ua',
              minWidth: 150,
              formatter: (cell) => {
                const value = cell.getValue();
                if (!value) return '—';
                return `<span title="${escapeAttr(value)}">${escapeHtml(truncate(value, 40))}</span>`;
              },
            },
            {
              title: 'Tipo de folha',
              field: 'tipo_folha',
              minWidth: 148,
              formatter: (cell) => `<span class="mono" style="font-size:11px">${escapeHtml(cell.getValue() ?? '—')}</span>`,
            },
            { title: 'Reg. na chave', field: 'registros_na_chave', width: 142, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          ],
        });
        keyboardRows(table);
      },
    });
  };

  limitSelect?.addEventListener('change', mount);
  orderSelect?.addEventListener('change', mount);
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
    destroyTable(table);
    table = null;
  };
}
