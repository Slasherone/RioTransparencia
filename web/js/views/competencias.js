import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  badgeHttp,
  badgeIntegrity,
  badgeOrigem,
  badgeStatusArquivo,
  checkList,
  createAsyncPanel,
  errorStateHtml,
  icon,
  loadingInlineHtml,
  openDrawer,
  pageHeader,
} from '../ui.js';
import {
  bytes,
  bytesDetailed,
  competenciaLabel,
  dateTime,
  debounce,
  escapeHtml,
  nInt,
} from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

function detailHtml(detail) {
  const insp = detail.inspecao ?? null;
  const hist = detail.historico ?? {};
  const checks = insp?.integrity_checks ?? {};
  const structure = insp?.structure ?? null;
  const dup = insp?.duplicidades ?? null;

  const estruturaRows = structure
    ? [
      ['Linhas físicas', nInt(structure.physical_lines)],
      ['Linhas em branco', nInt(structure.blank_lines)],
      ['Linhas não vazias', nInt(structure.non_empty_lines)],
      ['Contagens de campos', structure.field_count_distribution
        ? Object.entries(structure.field_count_distribution).map(([k, v]) => `${k} campos: ${nInt(v)}`).join(' · ')
        : '—'],
      ['Linhas irregulares', structure.ragged ? 'sim' : 'não'],
      ['Aspas duplas literais', nInt(structure.double_quote_chars)],
    ]
    : [];

  return `
    <div class="drawer-section">
      <h3>Arquivo</h3>
      <dl class="kv">
        <div class="kv-row"><dt>Status</dt><dd>${badgeStatusArquivo(detail.status)}</dd></div>
        <div class="kv-row"><dt>Origem</dt><dd>${badgeOrigem(detail.origem)}</dd></div>
        <div class="kv-row"><dt>Tamanho</dt><dd>${bytes(detail.size_bytes)} <span class="mono" style="color:var(--text-faint)">(${bytesDetailed(detail.size_bytes)})</span></dd></div>
        <div class="kv-row"><dt>Coletado em</dt><dd>${dateTime(detail.collected_at)}</dd></div>
        <div class="kv-row"><dt>SHA-256</dt><dd class="mono">${escapeHtml(detail.sha256 ?? '—')}</dd></div>
        <div class="kv-row"><dt>ETag</dt><dd class="mono">${escapeHtml(detail.etag ?? '—')}</dd></div>
        <div class="kv-row"><dt>Last-Modified</dt><dd>${escapeHtml(detail.last_modified ?? '—')}</dd></div>
        <div class="kv-row"><dt>URL oficial</dt><dd class="mono">${escapeHtml(detail.url ?? '—')}</dd></div>
      </dl>
    </div>

    <div class="drawer-section">
      <h3>Inspeção</h3>
      ${insp ? `
        <dl class="kv">
          <div class="kv-row"><dt>Registros</dt><dd>${nInt(insp.rows)} <span style="color:var(--text-faint)">/ esperado ${nInt(insp.rows_expected)}</span></dd></div>
          <div class="kv-row"><dt>Integridade</dt><dd>${badgeIntegrity({ integrity_ok: insp.integrity_ok, checks_falhos: insp.checks_falhos })}</dd></div>
          <div class="kv-row"><dt>Versão da inspeção</dt><dd>${escapeHtml(insp.versao ?? '—')}</dd></div>
          <div class="kv-row"><dt>Gerada em</dt><dd>${dateTime(insp.gerado_em)}</dd></div>
        </dl>
        <div style="margin-top:12px">${checkList(checks)}</div>
        ${Array.isArray(insp.notes) && insp.notes.length ? `<ul class="limitation-list" style="margin-top:10px">${insp.notes.map((note) => `<li>${escapeHtml(note)}</li>`).join('')}</ul>` : ''}
        ${estruturaRows.length ? `<dl class="kv" style="margin-top:12px">
          ${estruturaRows.map(([k, v]) => `<div class="kv-row"><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(v)}</dd></div>`).join('')}
        </dl>` : ''}
        ${dup ? `<dl class="kv" style="margin-top:12px">
          <div class="kv-row"><dt>Grupos duplicados</dt><dd>${nInt(dup.groups)}</dd></div>
          <div class="kv-row"><dt>Linhas envolvidas</dt><dd>${nInt(dup.rows_involved)}</dd></div>
          <div class="kv-row"><dt>Linhas redundantes</dt><dd>${nInt(dup.redundant_rows)}</dd></div>
        </dl>` : ''}
      ` : '<p class="state-hint">Esta competência ainda não possui inspeção registrada. Nenhum dado é presumido.</p>'}
    </div>

    <div class="drawer-section">
      <h3>Histórico de coleta</h3>
      <dl class="kv">
        <div class="kv-row"><dt>Tentativas</dt><dd>${nInt(hist.tentativas)}</dd></div>
        <div class="kv-row"><dt>Sucessos / falhas</dt><dd>${nInt(hist.sucessos)} / ${nInt(hist.falhas)}</dd></div>
        <div class="kv-row"><dt>Bytes baixados</dt><dd>${bytes(hist.bytes_baixados)}</dd></div>
        <div class="kv-row"><dt>Status HTTP</dt><dd>${Object.entries(hist.por_status_http ?? {}).map(([code, qtd]) => `${badgeHttp(code)} <span class="mono">×${nInt(qtd)}</span>`).join(' ') || '—'}</dd></div>
        <div class="kv-row"><dt>Primeira tentativa</dt><dd>${dateTime(hist.primeira_tentativa_em)}</dd></div>
        <div class="kv-row"><dt>Última tentativa</dt><dd>${dateTime(hist.ultima_tentativa_em)}</dd></div>
        <div class="kv-row"><dt>Última falha</dt><dd>${dateTime(hist.ultima_falha_em)}</dd></div>
      </dl>
    </div>

    ${Array.isArray(detail.avisos) && detail.avisos.length ? `<div class="drawer-section">
      <h3>Avisos</h3>
      ${detail.avisos.map((aviso) => `<div class="aviso">${icon('alert', 'icon icon-sm')}<span>${escapeHtml(aviso)}</span></div>`).join('')}
    </div>` : ''}

    <div class="drawer-section">
      <div class="callout callout-neutral">
        ${icon('info', 'icon icon-sm')}
        <span>Os valores são agregados e metadados do arquivo. Nenhum nome, matrícula ou valor individual é retornado por esta rota.</span>
      </div>
    </div>`;
}

function openDetalhe(competencia, trigger) {
  const drawer = openDrawer({
    eyebrow: 'Detalhe da competência',
    title: `${competenciaLabel(competencia)} · ${competencia}`,
    sub: 'Metadados de coleta e inspeção do arquivo oficial',
    body: loadingInlineHtml('Carregando inspeção completa…'),
    trigger,
  });

  let active = true;
  const load = () => {
    drawer.setContent(loadingInlineHtml('Carregando inspeção completa…'));
    api.getCompetencia(competencia)
      .then((detail) => {
        if (!active) return;
        drawer.setContent(detailHtml(detail));
      })
      .catch((error) => {
        if (!active) return;
        drawer.setContent(errorStateHtml(error, { retry: true }));
        drawer.element.querySelector('[data-retry]')?.addEventListener('click', load);
      });
  };
  load();
  return () => { active = false; };
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Panorama da base',
    title: 'Competências',
    description: 'As competências oficiais preservadas localmente, com tamanho, hash, origem e resultado da inspeção. Clique em uma linha para ver o detalhe completo.',
    iconName: 'database',
    actions: `<a class="btn btn-sm" href="${routeHref('atualizacoes')}" data-nav>${icon('refresh', 'icon icon-sm')} Histórico de coletas</a>`,
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let table = null;
  let disposePanel = null;
  let disposeDrawer = null;
  let allRows = 0;

  const dispose = () => {
    disposePanel?.();
    disposeDrawer?.();
    destroyTable(table);
    table = null;
  };

  disposePanel = createAsyncPanel(region, {
    skeleton: 'table',
    delay: 1000,
    loadingText: 'Carregando competências e inspeções…',
    load: () => api.getCompetencias(),
    render: (target, response) => {
      const lista = Array.isArray(response?.competencias) ? [...response.competencias] : [];
      allRows = lista.length;

      if (!lista.length) {
        target.innerHTML = `<div class="panel"><div class="empty-state">
          <span class="state-icon">${icon('database')}</span>
          <p class="state-title">Nenhuma competência registrada</p>
          <p class="state-detail">Execute a coleta oficial para popular a base local.</p>
        </div></div>`;
        return;
      }

      const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
      target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
        <section class="panel">
          <div class="table-toolbar">
            <label class="search-field">
              ${icon('search', 'icon icon-sm')}
              <span class="sr-only">Buscar competência, origem ou hash</span>
              <input type="search" data-search placeholder="Buscar por competência, origem ou SHA…" autocomplete="off" spellcheck="false">
            </label>
            <div class="table-toolbar-meta" data-count aria-live="polite">${nInt(allRows)} competências</div>
          </div>
          <div class="table-host" data-table role="region" aria-label="Tabela de competências oficiais"></div>
          <div class="panel-foot">
            <span>${icon('info', 'icon icon-xs')} Clique em uma linha (ou pressione Enter) para abrir a inspeção.</span>
            <span class="mono">GET /api/competencias</span>
          </div>
        </section>`;

      const host = target.querySelector('[data-table]');
      table = new window.Tabulator(host, {
        ...baseTableOptions(),
        data: lista,
        height: '58vh',
        initialSort: [{ column: 'competencia', dir: 'desc' }],
        columns: [
          { title: 'Competência', field: 'competencia', width: 142, sorter: 'string', formatter: (cell) => {
            const value = cell.getValue();
            return `<span class="cell-main mono">${escapeHtml(value)}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
          } },
          { title: 'Integridade', field: 'inspecao', width: 126, headerSort: false, formatter: (cell) => badgeIntegrity(cell.getValue()) },
          { title: 'Origem', field: 'origem', width: 142, formatter: (cell) => badgeOrigem(cell.getValue()) },
          { title: 'Registros', field: 'inspecao.rows', width: 140, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          { title: 'Tamanho', field: 'size_bytes', width: 130, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => bytes(cell.getValue()) },
          { title: 'Coletado em', field: 'collected_at', width: 158, formatter: (cell) => dateTime(cell.getValue()) },
          { title: 'SHA-256', field: 'sha256', width: 112, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(cell.getValue() ?? '—')}</span>` },
          { title: 'Status', field: 'status', width: 120, formatter: (cell) => badgeStatusArquivo(cell.getValue()) },
        ],
      });

      table.on('rowClick', (event, row) => {
        const data = row.getData();
        disposeDrawer?.();
        disposeDrawer = openDetalhe(data.competencia, row.getElement());
      });
      keyboardRows(table);

      const countEl = target.querySelector('[data-count]');
      const updateCount = (rows) => {
        const n = rows.length;
        countEl.textContent = n === allRows
          ? `${nInt(n)} competências`
          : `${nInt(n)} de ${nInt(allRows)} competências`;
      };
      table.on('dataFiltered', (_filters, rows) => updateCount(rows));

      const search = target.querySelector('[data-search]');
      const applyFilter = debounce((term) => {
        const q = term.trim().toLowerCase();
        if (!q) {
          table.clearFilter(true);
          updateCount(table.getRows('active'));
          return;
        }
        table.setFilter((data) => {
          const haystack = [
            data.competencia,
            competenciaLabel(data.competencia),
            data.origem,
            data.sha256,
            data.status,
          ].join(' ').toLowerCase();
          return haystack.includes(q);
        });
      }, 160);
      search?.addEventListener('input', (event) => applyFilter(event.target.value));
    },
  });

  return () => {
    disposePanel?.();
    disposeDrawer?.();
    destroyTable(table);
    table = null;
  };
}
