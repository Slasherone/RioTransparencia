import { api } from '../api.js';
import { routeHref } from '../state.js';
import { createAsyncPanel, icon, kpi, pageHeader } from '../ui.js';
import { competenciaLabel, dateTime, duration, escapeHtml, nInt } from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

function statusBadge(status) {
  const mapa = {
    published: ['ok', 'Publicado'],
    unchanged: ['neutral', 'Inalterado'],
    failed: ['danger', 'Falhou'],
    running: ['warn', 'Em execução'],
    partial: ['warn', 'Parcial'],
  };
  const [variant, label] = mapa[status] ?? ['neutral', status ?? '—'];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Panorama da base',
    title: 'Auditoria do ETL',
    description: 'Execuções registradas pelo pipeline: versões, competências processadas, duração, falhas e conferência entre o ponteiro publicado e o SQLite operacional.',
    iconName: 'activity',
    actions: `<a class="btn btn-sm" href="${routeHref('qualidade')}" data-nav>${icon('shield', 'icon icon-sm')} Qualidade</a>`,
  }) + '<div data-region="lista"></div><div data-region="detalhe" style="margin-top:14px"></div>';

  const lista = el.querySelector('[data-region="lista"]');
  const detalhe = el.querySelector('[data-region="detalhe"]');
  let table = null;
  let detalheTable = null;
  let disposeLista = null;
  let disposeDetalhe = null;

  const limparDetalhe = () => {
    disposeDetalhe?.();
    destroyTable(detalheTable);
    detalheTable = null;
    detalhe.innerHTML = '';
  };

  const abrirRun = (runId) => {
    limparDetalhe();
    disposeDetalhe = createAsyncPanel(detalhe, {
      skeleton: 'table',
      delay: 700,
      loadingText: 'Carregando detalhe do run…',
      load: () => api.getEtlRun(runId),
      render: (target, response) => {
        const run = response?.run ?? {};
        const competencias = Array.isArray(response?.competencias) ? response.competencias : [];
        const publicacao = Array.isArray(response?.publicacao) ? response.publicacao : [];
        const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
        const inconsistentes = publicacao.filter((item) => item.consistente === false).length;
        target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('activity', 'icon icon-sm')} Run <span class="mono">${escapeHtml(run.run_id ?? '')}</span>
                <span class="panel-sub">${statusBadge(run.status)}</span>
              </div>
              <button type="button" class="btn btn-ghost btn-sm" data-fechar>${icon('close', 'icon icon-sm')} Fechar</button>
            </div>
            <div class="panel-body">
              <div class="context-line">
                <span>ETL <span class="mono">${escapeHtml(run.etl_version ?? '—')}</span></span>
                <span class="sep">·</span><span>Layout <span class="mono">${escapeHtml(run.layout_version ?? '—')}</span></span>
                <span class="sep">·</span><span>Staging <span class="mono">${escapeHtml(run.staging_schema_version ?? '—')}</span></span>
                <span class="sep">·</span><span>${escapeHtml(dateTime(run.started_at))}</span>
                <span class="sep">·</span><span>${escapeHtml(duration(run.started_at, run.finished_at))}</span>
              </div>
              <div class="grid grid-kpi" style="margin-top:12px">
                ${kpi({ label: 'Competências', iconName: 'layers', value: nInt(run.competencias_total), sub: `${nInt(run.competencias_ok)} publicadas · ${nInt(run.competencias_unchanged)} inalteradas` })}
                ${kpi({ label: 'Falhas', iconName: 'alert', value: nInt(run.competencias_falhas), sub: run.error ? escapeHtml(run.error) : 'Sem erro registrado no run' })}
                ${kpi({ label: 'Publicação conferida', iconName: 'shield', value: nInt(publicacao.length), sub: inconsistentes ? `${nInt(inconsistentes)} divergência(s)` : 'Ponteiro compatível com o SQLite' })}
              </div>
            </div>
          </section>

          <section class="panel" style="margin-top:14px">
            <div class="panel-head">
              <div class="panel-title">${icon('database', 'icon icon-sm')} Competências do run</div>
            </div>
            <div class="table-host" data-table role="region" aria-label="Competências processadas no run"></div>
          </section>`;

        const host = target.querySelector('[data-table]');
        detalheTable = new window.Tabulator(host, {
          ...baseTableOptions(),
          data: competencias,
          height: '42vh',
          columns: [
            {
              title: 'Competência',
              field: 'competencia',
              width: 150,
              formatter: (cell) => {
                const value = cell.getValue();
                return `<span class="cell-main mono">${escapeHtml(value)}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
              },
            },
            { title: 'Status', field: 'status', width: 120, formatter: (cell) => statusBadge(cell.getValue()) },
            { title: 'Registros', field: 'rows', width: 118, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
            { title: 'Duração', field: 'duration_ms', width: 108, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `${nInt(cell.getValue())} ms` },
            { title: 'Duplicidades', field: 'duplicate_groups', width: 128, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `${nInt(cell.getValue())} / ${nInt(cell.getRow().getData().duplicate_extra_rows)}` },
            { title: 'SHA', field: 'arquivo_sha256', width: 130, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(String(cell.getValue() ?? '').slice(0, 12) || '—')}</span>` },
            {
              title: 'Motivo de falha',
              field: 'motivo_falha',
              minWidth: 180,
              formatter: (cell) => cell.getValue()
                ? `<span style="color:#fca5a5">${escapeHtml(cell.getValue())}</span>`
                : '<span style="color:var(--text-faint)">—</span>',
            },
          ],
        });
        keyboardRows(detalheTable);
        target.querySelector('[data-fechar]')?.addEventListener('click', limparDetalhe);
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      },
    });
  };

  disposeLista = createAsyncPanel(lista, {
    skeleton: 'table',
    delay: 900,
    loadingText: 'Carregando execuções do ETL…',
    load: () => api.getEtlAuditoria({ limit: 50 }),
    render: (target, response) => {
      const runs = Array.isArray(response?.runs) ? response.runs : [];
      const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
      if (!runs.length) {
        target.innerHTML = `<section class="panel"><div class="empty-state">
          <span class="state-icon">${icon('activity')}</span>
          <p class="state-title">Nenhuma execução de ETL registrada</p>
          <p class="state-detail">Execute o pipeline (<code>python -m riotransparencia.etl build</code>) para gerar o histórico. Nenhum run é simulado nesta tela.</p>
        </div></section>`;
        return;
      }
      const ultimo = runs[0];
      const falhas = runs.reduce((total, run) => total + Number(run.competencias_falhas ?? 0), 0);
      target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
        <div class="grid grid-kpi">
          ${kpi({ label: 'Execuções', iconName: 'activity', value: nInt(response?.total), sub: 'Histórico no SQLite operacional' })}
          ${kpi({ label: 'Último status', iconName: 'check', value: statusBadge(ultimo.status), sub: escapeHtml(dateTime(ultimo.started_at)) })}
          ${kpi({ label: 'Duração do último run', iconName: 'clock', value: `${nInt(ultimo.duration_ms)} ms`, sub: `${nInt(ultimo.competencias_ok)} publicadas · ${nInt(ultimo.competencias_unchanged)} inalteradas` })}
          ${kpi({ label: 'Falhas acumuladas', iconName: 'alert', value: nInt(falhas), sub: falhas ? 'Verifique as competências no detalhe' : 'Nenhuma falha registrada nos runs listados' })}
        </div>
        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('database', 'icon icon-sm')} Runs do ETL
              <span class="panel-sub">clique em uma linha para ver o detalhe</span>
            </div>
          </div>
          <div class="table-host" data-table role="region" aria-label="Execuções do ETL"></div>
          <div class="panel-foot"><span>Somente leitura: a auditoria não dispara ETL.</span><span class="mono">GET /api/etl/auditoria</span></div>
        </section>`;

      const host = target.querySelector('[data-table]');
      table = new window.Tabulator(host, {
        ...baseTableOptions(),
        data: runs,
        height: '46vh',
        initialSort: [{ column: 'id', dir: 'desc' }],
        columns: [
          { title: '#', field: 'id', width: 60, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${nInt(cell.getValue())}</span>` },
          { title: 'Run', field: 'run_id', width: 170, formatter: (cell) => `<span class="mono">${escapeHtml(cell.getValue() ?? '')}</span>` },
          { title: 'Status', field: 'status', width: 118, formatter: (cell) => statusBadge(cell.getValue()) },
          { title: 'Início', field: 'started_at', width: 166, formatter: (cell) => dateTime(cell.getValue()) },
          { title: 'Duração', field: 'duration_ms', width: 104, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => `${nInt(cell.getValue())} ms` },
          { title: 'Total', field: 'competencias_total', width: 84, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          { title: 'OK', field: 'competencias_ok', width: 72, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          { title: 'Inalteradas', field: 'competencias_unchanged', width: 106, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          { title: 'Falhas', field: 'competencias_falhas', width: 84, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          { title: 'ETL', field: 'etl_version', width: 88, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(cell.getValue() ?? '—')}</span>` },
        ],
      });
      keyboardRows(table, (row) => abrirRun(row.getData().run_id));
      table.on('rowClick', (_event, row) => abrirRun(row.getData().run_id));
    },
  });

  return () => {
    disposeLista?.();
    limparDetalhe();
    destroyTable(table);
    table = null;
  };
}
