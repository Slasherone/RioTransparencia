import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  badgeHttp,
  badgeStatusArquivo,
  createAsyncPanel,
  icon,
  pageHeader,
} from '../ui.js';
import {
  bytes,
  bytesDetailed,
  competenciaLabel,
  dateTime,
  duration,
  escapeAttr,
  escapeHtml,
  nInt,
  truncate,
} from '../utils.js';
import { baseTableOptions, cellTitle, destroyTable, keyboardRows } from '../components/tables.js';

const LIMIT = 50;

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Panorama da base',
    title: 'Atualizações',
    description: 'Histórico de tentativas de coleta na fonte oficial: status HTTP, bytes transferidos, tentativas, arquivo resultante e erro, quando houver. Mais recente primeiro.',
    iconName: 'refresh',
    actions: `<a class="btn btn-sm" href="${routeHref('competencias')}" data-nav>${icon('database', 'icon icon-sm')} Ver competências</a>`,
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let offset = 0;
  let total = 0;
  let table = null;
  let disposePanel = null;

  const mountPage = (nextOffset) => {
    offset = Math.max(0, nextOffset);
    destroyTable(table);
    table = null;
    disposePanel?.();
    disposePanel = createAsyncPanel(region, {
      skeleton: 'table',
      delay: 1000,
      loadingText: 'Carregando histórico de coletas…',
      load: () => api.getAtualizacoes({ limit: LIMIT, offset }),
      render: (target, response) => {
        total = Number(response?.total ?? 0);
        const itens = Array.isArray(response?.itens) ? response.itens : [];
        const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
        const pages = Math.max(1, Math.ceil(total / LIMIT));
        const page = Math.floor(offset / LIMIT) + 1;

        if (!itens.length) {
          target.innerHTML = `<section class="panel"><div class="empty-state">
            <span class="state-icon">${icon('refresh')}</span>
            <p class="state-title">Nenhuma tentativa de coleta registrada</p>
            <p class="state-detail">Execute o coletor para gerar histórico. Nenhum registro é simulado nesta tela.</p>
          </div></section>`;
          return;
        }

        target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
          <section class="panel">
            <div class="table-toolbar">
              <div class="table-toolbar-meta">
                <strong style="color:var(--text)">${nInt(total)}</strong> tentativas registradas
                <span style="color:var(--text-faint)"> · ${nInt(response?.limit ?? LIMIT)} por página</span>
              </div>
              <div class="table-toolbar-meta mono">GET /api/atualizacoes?limit=${LIMIT}&amp;offset=${offset}</div>
            </div>
            <div class="table-host" data-table role="region" aria-label="Histórico de tentativas de coleta"></div>
            <div class="pager">
              <div class="pager-info">Página ${nInt(page)} de ${nInt(pages)} · exibindo ${nInt(itens.length)} de ${nInt(total)}</div>
              <div class="pager-buttons">
                <button type="button" class="btn btn-sm" data-prev ${page <= 1 ? 'disabled' : ''}>
                  ${icon('chevron-left', 'icon icon-sm')} Anterior
                </button>
                <span class="pager-page mono" aria-hidden="true">${nInt(page)}</span>
                <button type="button" class="btn btn-sm" data-next ${page >= pages ? 'disabled' : ''}>
                  Próxima ${icon('chevron-right', 'icon icon-sm')}
                </button>
              </div>
            </div>
          </section>`;

        const host = target.querySelector('[data-table]');
        table = new window.Tabulator(host, {
          ...baseTableOptions(),
          data: itens,
          height: '56vh',
          initialSort: [{ column: 'id', dir: 'desc' }],
          columns: [
            { title: '#', field: 'id', width: 62, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${nInt(cell.getValue())}</span>` },
            { title: 'Competência', field: 'competencia', width: 146, formatter: (cell) => {
                const value = cell.getValue();
                if (!value) return '—';
                return `<span class="cell-main mono">${escapeHtml(value)}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
              },
            },
            { title: 'Resultado', field: 'status_arquivo', width: 118, formatter: (cell) => badgeStatusArquivo(cell.getValue()) },
            { title: 'HTTP', field: 'http_status', width: 90, headerHozAlign: 'center', hozAlign: 'center', formatter: (cell) => badgeHttp(cell.getValue()) },
            { title: 'Início', field: 'started_at', width: 168, formatter: (cell) => dateTime(cell.getValue()) },
            {
              title: 'Duração',
              field: 'finished_at',
              width: 112,
              formatter: (cell) => {
                const row = cell.getRow().getData();
                return `<span class="mono" style="color:var(--text-mute)">${escapeHtml(duration(row.started_at, row.finished_at))}</span>`;
              },
            },
            {
              title: 'Bytes',
              field: 'bytes_downloaded',
              width: 132,
              hozAlign: 'right',
              headerHozAlign: 'right',
              sorter: 'number',
              formatter: (cell) => {
                const row = cell.getRow().getData();
                const partial = Number(row.bytes_partial ?? 0);
                const main = bytes(cell.getValue());
                const detail = partial > 0 ? `<span class="cell-sub">${bytes(partial)} parciais</span>` : '';
                return `<span title="${escapeAttr(bytesDetailed(row.bytes_downloaded))}">${main}</span>${detail}`;
              },
            },
            { title: 'Tentativas', field: 'attempts', width: 118, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
            {
              title: 'Erro',
              field: 'error',
              minWidth: 220,
              formatter: (cell) => {
                const value = cell.getValue();
                if (!value) return '<span style="color:var(--text-faint)">—</span>';
                return `<span title="${cellTitle(value, 400)}" style="color:#fca5a5">${escapeHtml(truncate(value, 64))}</span>`;
              },
            },
          ],
        });
        keyboardRows(table);

        target.querySelector('[data-prev]')?.addEventListener('click', () => {
          if (offset > 0) mountPage(Math.max(0, offset - LIMIT));
        });
        target.querySelector('[data-next]')?.addEventListener('click', () => {
          if (offset + LIMIT < total) mountPage(offset + LIMIT);
        });
      },
    });
  };

  mountPage(0);

  return () => {
    disposePanel?.();
    destroyTable(table);
    table = null;
  };
}
