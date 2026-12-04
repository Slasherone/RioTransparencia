import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  badgeIntegrity,
  createAsyncPanel,
  icon,
  kpi,
  pageHeader,
} from '../ui.js';
import { competenciaLabel, debounce, escapeHtml, nInt, pct } from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

function statusIndicador(status) {
  const mapa = {
    avaliado: ['ok', 'Avaliado'],
    parcial: ['warn', 'Parcial'],
    nao_avaliavel: ['neutral', 'Não avaliável'],
  };
  const [variant, label] = mapa[status] ?? ['neutral', status ?? '—'];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

function indicadorValor(item) {
  if (item.taxa !== null && item.taxa !== undefined) return pct(item.taxa, 2);
  if (item.contagem !== null && item.contagem !== undefined) return nInt(item.contagem);
  return '—';
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Panorama da base',
    title: 'Qualidade dos dados',
    description: 'Cobertura das inspeções, integridade dos arquivos, valores ausentes e duplicidades exatas. Integridade de arquivo não mede a qualidade semântica do dado.',
    iconName: 'shield',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let table = null;
  let disposePanel = null;

  const dispose = () => {
    disposePanel?.();
    destroyTable(table);
    table = null;
  };

  disposePanel = createAsyncPanel(region, {
    skeleton: 'cards',
    delay: 1000,
    loadingText: 'Calculando indicadores de qualidade…',
    load: () => api.getQualidade(),
    render: (target, response) => {
      const resumo = response?.resumo_global ?? {};
      const competencias = Array.isArray(response?.competencias) ? response.competencias : [];
      const missing = Array.isArray(response?.missing_por_coluna) ? response.missing_por_coluna : [];
      const semInspecao = Array.isArray(response?.competencias_sem_inspecao) ? response.competencias_sem_inspecao : [];
      const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
      const indicadores = Array.isArray(response?.indicadores) ? response.indicadores : [];
      const colunas = Array.isArray(response?.colunas) ? response.colunas : [];
      const checksFalhos = Object.entries(resumo.checks_falhos_total ?? {});
      const semMissing = missing.every((item) => Number(item.missing_total ?? 0) === 0);

      target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
        <div class="grid grid-kpi">
          ${kpi({
            label: 'Cobertura de inspeção',
            iconName: 'file',
            value: `${nInt(resumo.competencias_com_inspecao)} <small>/ ${nInt(competencias.length)}</small>`,
            sub: 'Competências com relatório de inspeção',
            foot: semInspecao.length
              ? `<span class="chip chip-warn">${nInt(semInspecao.length)} sem inspeção</span>`
              : '<span class="chip chip-ok">Cobertura completa</span>',
          })}
          ${kpi({
            label: 'Integridade',
            iconName: 'shield',
            value: pct(resumo.taxa_integridade, 1),
            sub: `${nInt(resumo.competencias_integras)} competências íntegras`,
            foot: `<span class="chip ${checksFalhos.length ? 'chip-danger' : 'chip-ok'}">${checksFalhos.length ? `${checksFalhos.length} tipo(s) de falha` : 'Nenhuma falha'}</span>`,
          })}
          ${kpi({
            label: 'Registros',
            iconName: 'layers',
            value: nInt(resumo.rows_total),
            sub: `Média de ${nInt(resumo.rows_media)} por competência`,
          })}
          ${kpi({
            label: 'Duplicidades exatas',
            iconName: 'users',
            value: nInt(resumo.duplicidades_grupos_total),
            sub: `${nInt(resumo.duplicidades_linhas_redundantes_total)} linhas redundantes`,
            foot: `<span class="chip chip-muted">${nInt(resumo.duplicidades_rows_involved_total)} linhas envolvidas</span>`,
          })}
          ${kpi({
            label: 'Valores ausentes',
            iconName: 'alert',
            value: nInt(resumo.missing_total),
            sub: `Taxa global: ${pct(resumo.taxa_missing_global, 2)}`,
            foot: `<span class="chip ${semMissing ? 'chip-ok' : 'chip-warn'}">${missing.length} colunas avaliadas</span>`,
          })}
        </div>

        <div class="callout" style="margin-top:14px">
          ${icon('info', 'icon icon-sm')}
          <span><strong>Leitura correta:</strong> "integrity_ok" valida o arquivo (linhas físicas, colunas, encoding, truncamento e hash). Duplicidades e valores ausentes descrevem o conteúdo. Nenhum registro foi removido: duplicidades são marcadas, não descartadas.</span>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('shield', 'icon icon-sm')} Indicadores de qualidade
              <span class="panel-sub">fórmula e limitação declaradas no registro</span>
            </div>
            <a class="btn btn-ghost btn-sm" href="${routeHref('indicadores')}" data-nav>${icon('book', 'icon icon-sm')} Registro</a>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Indicador</th>
                  <th scope="col">Status</th>
                  <th scope="col" class="num">Valor</th>
                  <th scope="col">Detalhe</th>
                </tr>
              </thead>
              <tbody>
                ${indicadores.map((item) => `<tr>
                  <td><span class="mono strong">${escapeHtml(item.id)}</span><span class="cell-sub">${escapeHtml(item.titulo)}</span></td>
                  <td>${statusIndicador(item.status)}</td>
                  <td class="num">${indicadorValor(item)}</td>
                  <td><span class="analytics-note">${escapeHtml(item.detalhe ?? '—')}</span></td>
                </tr>`).join('')}
              </tbody>
            </table>
            ${!indicadores.length ? '<div class="table-empty">A API não retornou indicadores de qualidade.</div>' : ''}
          </div>
          <div class="panel-foot"><span>${icon('info', 'icon icon-xs')} Nenhum indicador produz nota arbitrária; status e limitações são explícitos.</span></div>
        </section>

        <div class="grid grid-main-side" style="margin-top:14px">
          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('shield', 'icon icon-sm')} Qualidade por competência
                <span class="panel-sub">${nInt(competencias.length)} competências</span>
              </div>
            </div>
            <div class="table-toolbar">
              <label class="search-field">
                ${icon('search', 'icon icon-sm')}
                <span class="sr-only">Buscar competência</span>
                <input type="search" data-search placeholder="Buscar competência…" autocomplete="off">
              </label>
              <div class="table-toolbar-meta" data-count aria-live="polite">${nInt(competencias.length)} competências</div>
            </div>
            <div class="table-host" data-table role="region" aria-label="Qualidade por competência"></div>
            <div class="panel-foot">
              <span>${icon('info', 'icon icon-xs')} Duplicidades preservadas e contabilizadas.</span>
              <span class="mono">GET /api/qualidade</span>
            </div>
          </section>

          <section class="panel">
            <div class="panel-head">
              <div class="panel-title">${icon('alert', 'icon icon-sm')} Checagens com falha</div>
            </div>
            <div class="panel-body">
              ${checksFalhos.length ? `<dl class="metric-list">
                ${checksFalhos.map(([check, qtd]) => `<div class="metric-item"><dt>${escapeHtml(check)}</dt><dd>${nInt(qtd)}</dd></div>`).join('')}
              </dl>` : `<div class="state-icon" style="color:var(--ok);border-color:rgba(52,211,153,.3);background:var(--ok-soft)">${icon('check')}</div>
                <p class="state-title" style="margin-top:8px">Nenhuma checagem falhou</p>
                <p class="state-hint">Todas as competências inspecionadas passaram nas checagens de estrutura, encoding e correspondência de hash.</p>`}

              <h2 style="margin:18px 0 8px;font-size:10.5px;text-transform:uppercase;letter-spacing:.1em;color:var(--text-mute)">Competências sem inspeção</h2>
              ${semInspecao.length
                ? `<div class="chips">${semInspecao.map((c) => `<span class="chip chip-warn mono">${escapeHtml(c)}</span>`).join('')}</div>
                   <p class="analytics-note" style="margin-top:8px">Essas competências não entram nas taxas de integridade. Nenhum resultado é estimado.</p>`
                : '<p class="state-hint">Todas as competências possuem relatório de inspeção.</p>'}
            </div>
          </section>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Valores ausentes por coluna
              <span class="panel-sub">agregado das ${nInt(competencias.length)} competências</span>
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Coluna</th>
                  <th scope="col" class="num">Total ausente</th>
                  <th scope="col" class="num">Taxa média</th>
                  <th scope="col" class="num">Competências afetadas</th>
                </tr>
              </thead>
              <tbody>
                ${missing.map((item) => `<tr>
                  <td class="mono strong">${escapeHtml(item.coluna)}</td>
                  <td class="num">${nInt(item.missing_total)}</td>
                  <td class="num">${pct(item.missing_rate_media, 2)}</td>
                  <td class="num">${nInt(item.competencias_afetadas)}</td>
                </tr>`).join('')}
              </tbody>
            </table>
            ${!missing.length ? '<div class="table-empty">A API não retornou colunas para avaliação.</div>' : ''}
          </div>
          <div class="panel-foot">
            <span>${semMissing ? 'Nenhum valor ausente nas colunas inspecionadas.' : 'Há colunas com valores ausentes; nenhum preenchimento é inferido.'}</span>
            <span class="mono">GET /api/qualidade</span>
          </div>
        </section>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Qualidade por coluna
              <span class="panel-sub">completude e unicidade agregadas</span>
            </div>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Campo</th>
                  <th scope="col">Tipo inferido</th>
                  <th scope="col" class="num">Completude</th>
                  <th scope="col" class="num">Unicidade média</th>
                  <th scope="col">Padrão dominante</th>
                </tr>
              </thead>
              <tbody>
                ${colunas.map((item) => `<tr>
                  <td class="mono strong">${escapeHtml(item.campo)}</td>
                  <td class="mono">${escapeHtml(item.tipo_inferido ?? '—')}</td>
                  <td class="num">${pct(item.completude, 2)}</td>
                  <td class="num">${pct(item.unicidade_media, 2)}</td>
                  <td>${escapeHtml(item.padrao_dominante ?? '—')}</td>
                </tr>`).join('')}
              </tbody>
            </table>
            ${!colunas.length ? '<div class="table-empty">A API não retornou a visão por coluna.</div>' : ''}
          </div>
          <div class="panel-foot">
            <span>${icon('info', 'icon icon-xs')} Completude e unicidade são metadados agregados; nenhum valor de célula é exposto.</span>
          </div>
        </section>`;

      const host = target.querySelector('[data-table]');
      table = new window.Tabulator(host, {
        ...baseTableOptions(),
        data: competencias,
        height: '46vh',
        initialSort: [{ column: 'competencia', dir: 'desc' }],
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
          { title: 'Integridade', field: 'integrity_ok', width: 140, headerSort: false, formatter: (cell) => badgeIntegrity({ integrity_ok: cell.getValue(), checks_falhos: cell.getRow().getData().checks_falhos }) },
          { title: 'Registros', field: 'rows', width: 126, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
          {
            title: 'Duplicidades',
            field: 'duplicidades.groups',
            width: 158,
            hozAlign: 'right',
            headerHozAlign: 'right',
            sorter: 'number',
            formatter: (cell) => {
              const row = cell.getRow().getData();
              const grupos = cell.getValue();
              const redundantes = row?.duplicidades?.redundant_rows;
              return `<span>${nInt(grupos)}</span><span style="margin-left:4px;color:var(--text-faint);font-size:10.5px">/ ${nInt(redundantes)} redund.</span>`;
            },
          },
          { title: 'Ausentes', field: 'missing_total', width: 114, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
        ],
      });
      keyboardRows(table);

      const countEl = target.querySelector('[data-count]');
      const updateCount = (rows) => {
        countEl.textContent = rows.length === competencias.length
          ? `${nInt(rows.length)} competências`
          : `${nInt(rows.length)} de ${nInt(competencias.length)} competências`;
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
        table.setFilter((data) => `${data.competencia} ${competenciaLabel(data.competencia)}`.toLowerCase().includes(q));
      }, 160);
      search?.addEventListener('input', (event) => applyFilter(event.target.value));
    },
  });

  return () => {
    disposePanel?.();
    destroyTable(table);
    table = null;
  };
}
