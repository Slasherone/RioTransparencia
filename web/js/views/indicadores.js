import { api } from '../api.js';
import { routeHref } from '../state.js';
import { createAsyncPanel, icon, kpi, pageHeader } from '../ui.js';
import { debounce, escapeHtml, nInt } from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

const CATEGORIAS = [
  { id: 'todas', label: 'Todas as categorias' },
  { id: 'metadado', label: 'Metadado' },
  { id: 'analitico', label: 'Analítico' },
  { id: 'qualidade', label: 'Qualidade' },
  { id: 'investigacao', label: 'Investigação' },
];

function categoriaBadge(categoria) {
  const mapa = {
    metadado: ['info', 'Metadado'],
    analitico: ['accent', 'Analítico'],
    qualidade: ['ok', 'Qualidade'],
    investigacao: ['warn', 'Investigação'],
  };
  const [variant, label] = mapa[categoria] ?? ['neutral', categoria ?? '—'];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

function detalheHtml(item) {
  const limitacoes = Array.isArray(item.limitacoes) ? item.limitacoes : [];
  const rotas = Array.isArray(item.rotas) ? item.rotas : [];
  return `<section class="panel" data-detalhe style="margin-top:14px">
    <div class="panel-head">
      <div class="panel-title">${icon('book', 'icon icon-sm')} <span class="mono">${escapeHtml(item.chave)}</span> · ${escapeHtml(item.titulo)}</div>
      <button type="button" class="btn btn-ghost btn-sm" data-fechar>${icon('close', 'icon icon-sm')} Fechar</button>
    </div>
    <div class="panel-body">
      <p class="page-desc" style="margin:0 0 12px">${escapeHtml(item.descricao)}</p>
      <dl class="metric-list">
        <div class="metric-item"><dt>Nível</dt><dd class="mono">${escapeHtml(item.nivel)}</dd></div>
        <div class="metric-item"><dt>Categoria</dt><dd>${categoriaBadge(item.categoria)}</dd></div>
        <div class="metric-item"><dt>Unidade</dt><dd>${escapeHtml(item.unidade)}</dd></div>
        <div class="metric-item"><dt>Conjunto</dt><dd class="mono">${escapeHtml(item.conjunto ?? 'não se aplica')}</dd></div>
        <div class="metric-item"><dt>Duplicidade</dt><dd class="mono">${escapeHtml(item.politica_duplicidade)}</dd></div>
        <div class="metric-item"><dt>IPCA</dt><dd class="mono">${escapeHtml(item.tratamento_ipca)}</dd></div>
      </dl>
      <h2 style="margin:16px 0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.1em;color:var(--text-mute)">Fórmula</h2>
      <pre class="mono" style="white-space:pre-wrap;background:var(--bg-soft);padding:10px;border-radius:8px">${escapeHtml(item.formula)}</pre>
      <h2 style="margin:16px 0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.1em;color:var(--text-mute)">Limitações</h2>
      ${limitacoes.length
        ? `<ul style="margin:0;padding-left:18px">${limitacoes.map((l) => `<li>${escapeHtml(l)}</li>`).join('')}</ul>`
        : '<p class="state-hint">Nenhuma limitação declarada além das regras gerais.</p>'}
      ${rotas.length ? `<h2 style="margin:16px 0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.1em;color:var(--text-mute)">Rotas</h2><div class="chips">${rotas.map((r) => `<span class="chip chip-muted mono">${escapeHtml(r)}</span>`).join('')}</div>` : ''}
    </div>
  </section>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Referência',
    title: 'Registro de indicadores',
    description: 'Fonte única de metodologia: identificador versionado, nível, fórmula, conjunto de folha, política de duplicidade, tratamento de IPCA e limitações. A interface lê este registro em vez de duplicar texto.',
    iconName: 'book',
    actions: `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a><a class="btn btn-sm" href="${routeHref('dicionario')}" data-nav>${icon('layers', 'icon icon-sm')} Dicionário</a>`,
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let table = null;
  let dispose = null;

  dispose = createAsyncPanel(region, {
    skeleton: 'table',
    delay: 800,
    loadingText: 'Carregando registro de indicadores…',
    load: () => api.getIndicadores(),
    render: (target, response) => {
      const indicadores = Array.isArray(response?.indicadores) ? response.indicadores : [];
      const registro = response?.registro ?? {};
      const porCategoria = indicadores.reduce((acc, item) => {
        acc[item.categoria] = (acc[item.categoria] ?? 0) + 1;
        return acc;
      }, {});
      target.innerHTML = `<div class="grid grid-kpi">
          ${kpi({ label: 'Indicadores', iconName: 'book', value: nInt(response?.total), sub: `Registro ${escapeHtml(registro.id ?? '')}@${nInt(registro.versao)}` })}
          ${kpi({ label: 'Analíticos', iconName: 'bars', value: nInt(porCategoria.analitico ?? 0), sub: 'Resumo, série, rankings, anomalias, teto…' })}
          ${kpi({ label: 'Qualidade', iconName: 'shield', value: nInt(porCategoria.qualidade ?? 0), sub: 'Integridade, completude, unicidade…' })}
          ${kpi({ label: 'Metadados', iconName: 'database', value: nInt((porCategoria.metadado ?? 0) + (porCategoria.investigacao ?? 0)), sub: 'Campos e trabalho operacional' })}
        </div>

        <div class="callout" style="margin-top:14px">
          ${icon('info', 'icon icon-sm')}
          <span><strong>Como ler:</strong> um indicador não é conclusão. Ele declara o conjunto, a política de duplicidade e as limitações; valores elevados ou anomalias continuam sendo hipóteses investigativas.</span>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('book', 'icon icon-sm')} Registro versionado
              <span class="panel-sub" data-count>${nInt(indicadores.length)} indicadores</span>
            </div>
          </div>
          <div class="table-toolbar">
            <label class="search-field">
              ${icon('search', 'icon icon-sm')}
              <span class="sr-only">Buscar indicador</span>
              <input type="search" data-search placeholder="Buscar id, título ou fórmula…" autocomplete="off">
            </label>
            <label class="field" style="max-width:220px">
              <span class="sr-only">Filtrar por categoria</span>
              <select data-categoria>
                ${CATEGORIAS.map((item) => `<option value="${item.id}">${escapeHtml(item.label)}</option>`).join('')}
              </select>
            </label>
            <div class="table-toolbar-meta mono">GET /api/indicadores</div>
          </div>
          <div class="table-host" data-table role="region" aria-label="Registro de indicadores"></div>
          <div class="panel-foot"><span>${icon('info', 'icon icon-xs')} Fonte: <span class="mono">analytics/indicators.py</span> (versão ${nInt(registro.versao)}).</span></div>
        </section>
        <div data-region="detalhe"></div>`;

      const host = target.querySelector('[data-table]');
      table = new window.Tabulator(host, {
        ...baseTableOptions(),
        data: indicadores,
        height: '48vh',
        initialSort: [{ column: 'id', dir: 'asc' }],
        columns: [
          { title: 'ID', field: 'id', width: 240, formatter: (cell) => `<span class="mono strong">${escapeHtml(cell.getValue() ?? '')}</span>` },
          { title: 'Título', field: 'titulo', minWidth: 200, formatter: (cell) => escapeHtml(cell.getValue() ?? '') },
          { title: 'Categoria', field: 'categoria', width: 118, formatter: (cell) => categoriaBadge(cell.getValue()) },
          { title: 'Nível', field: 'nivel', width: 118, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(cell.getValue() ?? '')}</span>` },
          { title: 'Conjunto', field: 'conjunto', width: 138, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(cell.getValue() ?? '—')}</span>` },
          { title: 'Versão', field: 'versao', width: 82, hozAlign: 'right', headerHozAlign: 'right', sorter: 'number', formatter: (cell) => nInt(cell.getValue()) },
        ],
      });
      keyboardRows(table, (row) => {
        const detalhe = target.querySelector('[data-region="detalhe"]');
        detalhe.innerHTML = detalheHtml(row.getData());
        detalhe.querySelector('[data-fechar]')?.addEventListener('click', () => { detalhe.innerHTML = ''; });
        detalhe.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
      table.on('rowClick', (_event, row) => {
        const detalhe = target.querySelector('[data-region="detalhe"]');
        detalhe.innerHTML = detalheHtml(row.getData());
        detalhe.querySelector('[data-fechar]')?.addEventListener('click', () => { detalhe.innerHTML = ''; });
        detalhe.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });

      const countEl = target.querySelector('[data-count]');
      const search = target.querySelector('[data-search]');
      const categoria = target.querySelector('[data-categoria]');
      const aplicar = () => {
        const q = String(search?.value ?? '').trim().toLowerCase();
        const selecionada = categoria?.value ?? 'todas';
        table.setFilter((data) => {
          if (selecionada !== 'todas' && data.categoria !== selecionada) return false;
          if (!q) return true;
          return [data.id, data.titulo, data.descricao, data.formula].join(' ').toLowerCase().includes(q);
        });
      };
      table.on('dataFiltered', () => {
        countEl.textContent = `${nInt(table.getRows('active').length)} de ${nInt(indicadores.length)} indicadores`;
      });
      const debounced = debounce(aplicar, 150);
      search?.addEventListener('input', debounced);
      categoria?.addEventListener('change', aplicar);
    },
  });

  return () => {
    dispose?.();
    destroyTable(table);
    table = null;
  };
}
