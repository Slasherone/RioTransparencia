import { api } from '../api.js';
import { createAsyncPanel, icon, kpi, pageHeader } from '../ui.js';
import { debounce, escapeHtml, nInt } from '../utils.js';
import { baseTableOptions, destroyTable, keyboardRows } from '../components/tables.js';

const CAMADAS = [
  { id: 'todas', label: 'Todas as camadas' },
  { id: 'fonte', label: 'Fonte' },
  { id: 'staging', label: 'Staging' },
  { id: 'fato', label: 'Fato' },
  { id: 'semantico', label: 'Semântico' },
];

function camadaBadge(camada) {
  const mapa = {
    fonte: ['info', 'Fonte'],
    staging: ['neutral', 'Staging'],
    fato: ['ok', 'Fato'],
    semantico: ['warn', 'Semântico'],
  };
  const [variant, label] = mapa[camada] ?? ['neutral', camada ?? '—'];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Referência',
    title: 'Dicionário de dados',
    description: 'Campos da fonte oficial, do staging, do fato publicado e da camada semântica. Inclui tipo, origem, transformações, limitações e marcação de sensibilidade. Nenhum valor de linha é exibido.',
    iconName: 'layers',
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let table = null;
  let dispose = null;

  dispose = createAsyncPanel(region, {
    skeleton: 'table',
    delay: 800,
    loadingText: 'Carregando dicionário de dados…',
    load: () => api.getDicionario(),
    render: (target, response) => {
      const campos = Array.isArray(response?.campos) ? response.campos : [];
      const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
      const porCamada = campos.reduce((acc, item) => {
        acc[item.camada] = (acc[item.camada] ?? 0) + 1;
        return acc;
      }, {});
      const sensiveis = campos.filter((item) => item.sensivel).length;

      target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
        <div class="grid grid-kpi">
          ${kpi({ label: 'Campos', iconName: 'layers', value: nInt(campos.length), sub: `Versão ${nInt(response?.versao)} do dicionário` })}
          ${kpi({ label: 'Fonte', iconName: 'database', value: nInt(porCamada.fonte ?? 0), sub: 'Colunas oficiais do CSV' })}
          ${kpi({ label: 'Staging + fato', iconName: 'file', value: nInt((porCamada.staging ?? 0) + (porCamada.fato ?? 0)), sub: 'Campos internos e do Parquet' })}
          ${kpi({ label: 'Sensíveis', iconName: 'shield', value: nInt(sensiveis), sub: 'Nunca expostos em rotas agregadas' })}
        </div>

        <div class="callout" style="margin-top:14px">
          ${icon('info', 'icon icon-sm')}
          <span><strong>Leitura correta:</strong> o dicionário descreve o schema real do pipeline. Campos marcados como sensíveis são metadados: nenhum nome ou matrícula é retornado por esta rota.</span>
        </div>

        <section class="panel" style="margin-top:14px">
          <div class="panel-head">
            <div class="panel-title">${icon('layers', 'icon icon-sm')} Campos
              <span class="panel-sub" data-count>${nInt(campos.length)} campos</span>
            </div>
          </div>
          <div class="table-toolbar">
            <label class="search-field">
              ${icon('search', 'icon icon-sm')}
              <span class="sr-only">Buscar campo</span>
              <input type="search" data-search placeholder="Buscar campo ou origem…" autocomplete="off">
            </label>
            <label class="field" style="max-width:210px">
              <span class="sr-only">Filtrar por camada</span>
              <select data-camada>
                ${CAMADAS.map((item) => `<option value="${item.id}">${escapeHtml(item.label)}</option>`).join('')}
              </select>
            </label>
            <div class="table-toolbar-meta mono">GET /api/dicionario</div>
          </div>
          <div class="table-host" data-table role="region" aria-label="Dicionário de dados"></div>
          <div class="panel-foot">
            <span>${icon('info', 'icon icon-xs')} Fonte: schema real do pipeline, não documentação paralela.</span>
          </div>
        </section>`;

      const host = target.querySelector('[data-table]');
      table = new window.Tabulator(host, {
        ...baseTableOptions(),
        data: campos,
        height: '52vh',
        initialSort: [{ column: 'camada', dir: 'asc' }],
        columns: [
          { title: 'Campo', field: 'campo', width: 190, formatter: (cell) => `<span class="mono strong">${escapeHtml(cell.getValue() ?? '')}</span>` },
          { title: 'Rótulo', field: 'rotulo', minWidth: 190, formatter: (cell) => escapeHtml(cell.getValue() ?? '') },
          { title: 'Camada', field: 'camada', width: 112, formatter: (cell) => camadaBadge(cell.getValue()) },
          { title: 'Tipo', field: 'tipo', width: 150, formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${escapeHtml(cell.getValue() ?? '')}</span>` },
          { title: 'Sensível', field: 'sensivel', width: 92, hozAlign: 'center', headerHozAlign: 'center', formatter: (cell) => cell.getValue() ? '<span class="chip chip-danger">sim</span>' : '<span class="chip chip-muted">não</span>' },
          {
            title: 'Limitações',
            field: 'limitacoes',
            minWidth: 280,
            formatter: (cell) => {
              const lista = Array.isArray(cell.getValue()) ? cell.getValue() : [];
              if (!lista.length) return '<span style="color:var(--text-faint)">—</span>';
              return `<span title="${escapeHtml(lista.join(' · '))}">${escapeHtml(lista[0])}${lista.length > 1 ? ` <span style="color:var(--text-faint)">(+${lista.length - 1})</span>` : ''}</span>`;
            },
          },
        ],
      });
      keyboardRows(table);

      const countEl = target.querySelector('[data-count]');
      const search = target.querySelector('[data-search]');
      const camada = target.querySelector('[data-camada]');
      const aplicar = () => {
        const q = String(search?.value ?? '').trim().toLowerCase();
        const selecionada = camada?.value ?? 'todas';
        table.setFilter((data) => {
          if (selecionada !== 'todas' && data.camada !== selecionada) return false;
          if (!q) return true;
          const texto = [data.campo, data.rotulo, data.tipo, data.origem, ...(data.limitacoes ?? [])]
            .join(' ').toLowerCase();
          return texto.includes(q);
        });
      };
      const atualizarContagem = () => {
        const ativos = table.getRows('active').length;
        countEl.textContent = `${nInt(ativos)} de ${nInt(campos.length)} campos`;
      };
      table.on('dataFiltered', atualizarContagem);
      const debounced = debounce(aplicar, 150);
      search?.addEventListener('input', debounced);
      camada?.addEventListener('change', aplicar);
      atualizarContagem();
    },
  });

  return () => {
    dispose?.();
    destroyTable(table);
    table = null;
  };
}
