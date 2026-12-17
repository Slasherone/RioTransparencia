/**
 * Componentes compartilhados das portas detalhadas (D023):
 * ordenação, paginação, tabela sem scroll interno fixo e cartões/perfil.
 */

import { baseTableOptions, destroyTable, keyboardRows } from './tables.js';
import { escapeAttr, escapeHtml, money, nInt, truncate } from '../utils.js';

export const TAMANHOS_PAGINA = [25, 50, 100, 200, 500];

export const ORDENS_DETALHE = [
  { id: 'bruto', label: 'Maior valor bruto' },
  { id: 'bruto_menor', label: 'Menor valor bruto' },
  { id: 'liquido', label: 'Maior valor líquido' },
  { id: 'liquido_menor', label: 'Menor valor líquido' },
  { id: 'nome', label: 'Nome (A–Z)' },
  { id: 'nome_desc', label: 'Nome (Z–A)' },
  { id: 'unidade', label: 'Unidade (A–Z)' },
  { id: 'unidade_desc', label: 'Unidade (Z–A)' },
  { id: 'tipo_folha', label: 'Tipo de folha (A–Z)' },
  { id: 'tipo_folha_desc', label: 'Tipo de folha (Z–A)' },
];

export const ORDENS_ANOMALIA = [
  { id: 'desvio', label: 'Maior desvio além do limite (padrão)' },
  { id: 'desvio_menor', label: 'Menor desvio além do limite' },
  ...ORDENS_DETALHE,
];

export function ordemOptionsHtml(ordens, selecionada = 'bruto') {
  return ordens
    .map((item) => `<option value="${escapeAttr(item.id)}"${item.id === selecionada ? ' selected' : ''}>${escapeHtml(item.label)}</option>`)
    .join('');
}

export function tamanhoOptionsHtml(tamanhos = TAMANHOS_PAGINA, selecionado = 50) {
  return tamanhos
    .map((n) => `<option value="${n}"${Number(n) === Number(selecionado) ? ' selected' : ''}>${nInt(n)} por página</option>`)
    .join('');
}

export function registroColumns({ extras = [] } = {}) {
  const base = [
    {
      title: '#',
      field: 'posicao',
      width: 62,
      hozAlign: 'right',
      headerHozAlign: 'right',
      headerSort: false,
      formatter: (cell) => `<span class="mono" style="color:var(--text-mute)">${nInt(cell.getValue())}</span>`,
    },
    {
      title: 'Nome',
      field: 'nome',
      minWidth: 190,
      headerSort: false,
      formatter: (cell) => `<span class="cell-link" title="Abrir perfil individual">${escapeHtml(cell.getValue() ?? '—')}</span>`,
    },
    { title: 'Bruto', field: 'valor_bruto', width: 128, hozAlign: 'right', headerHozAlign: 'right', headerSort: false, formatter: (cell) => money(cell.getValue()) },
    { title: 'Líquido', field: 'valor_liquido', width: 128, hozAlign: 'right', headerHozAlign: 'right', headerSort: false, formatter: (cell) => money(cell.getValue()) },
    { title: 'Matrícula', field: 'matricula', width: 124, headerSort: false, formatter: (cell) => `<span class="mono">${escapeHtml(cell.getValue() ?? '—')}</span>` },
    {
      title: 'Unidade',
      field: 'sigla_ua',
      minWidth: 150,
      headerSort: false,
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
      headerSort: false,
      formatter: (cell) => `<span class="mono" style="font-size:11px">${escapeHtml(cell.getValue() ?? '—')}</span>`,
    },
    ...extras,
    {
      title: 'Reg. na chave',
      field: 'registros_na_chave',
      width: 142,
      hozAlign: 'right',
      headerHozAlign: 'right',
      headerSort: false,
      formatter: (cell) => nInt(cell.getValue()),
    },
  ];
  return base;
}

/**
 * Monta tabela Tabulator sem altura fixa (a página é o único scroll vertical).
 * Clique na linha ou Enter/Espaço abre o Perfil via callback `onSelect`.
 */
export function mountRegistrosTable(host, { itens, columns, onSelect, ariaLabel }) {
  const table = new window.Tabulator(host, {
    ...baseTableOptions({ ariaLabel }),
    layout: 'fitDataFill',
    data: itens,
    height: false,
    columns: columns ?? registroColumns(),
  });
  if (typeof onSelect === 'function') {
    table.on('rowClick', (event, row) => {
      if (event?.target?.closest?.('a, button')) return;
      onSelect(row.getData(), row);
    });
    keyboardRows(table, (row) => onSelect(row.getData(), row));
  }
  return table;
}

export function destroyRegistrosTable(table) {
  destroyTable(table);
}

export function pagerHtml({ offset = 0, limite = 50, total = 0, unidade = 'registros' } = {}) {
  const size = Math.max(1, Number(limite) || 1);
  const totalNum = Math.max(0, Number(total) || 0);
  const off = Math.max(0, Number(offset) || 0);
  const inicio = totalNum ? Math.min(off + 1, totalNum) : 0;
  const fim = Math.min(off + size, totalNum);
  const pagina = Math.floor(off / size) + 1;
  const paginas = Math.max(1, Math.ceil(totalNum / size));
  const disabledPrev = pagina <= 1;
  const disabledNext = pagina >= paginas;
  const label = unidade === 'registros' ? 'registros' : unidade;
  return `<div class="detail-pager" role="navigation" aria-label="Paginação de ${escapeAttr(label)}">
    <span class="detail-pager-info" data-pager-info>Exibindo ${nInt(inicio)}–${nInt(fim)} de ${nInt(totalNum)} ${escapeHtml(label)}</span>
    <div class="detail-pager-actions">
      <button type="button" class="btn btn-sm" data-page="first"${disabledPrev ? ' disabled' : ''} aria-label="Primeira página">« Primeira</button>
      <button type="button" class="btn btn-sm" data-page="prev"${disabledPrev ? ' disabled' : ''} aria-label="Página anterior">‹ Anterior</button>
      <span class="detail-pager-page" data-pager-page>Página ${nInt(pagina)} de ${nInt(paginas)}</span>
      <button type="button" class="btn btn-sm" data-page="next"${disabledNext ? ' disabled' : ''} aria-label="Próxima página">Próxima ›</button>
      <button type="button" class="btn btn-sm" data-page="last"${disabledNext ? ' disabled' : ''} aria-label="Última página">Última »</button>
    </div>
  </div>`;
}

export function bindPager(root, { offset = 0, limite = 50, total = 0, onChange } = {}) {
  if (!root || typeof onChange !== 'function') return;
  const size = Math.max(1, Number(limite) || 1);
  const totalNum = Math.max(0, Number(total) || 0);
  const off = Math.max(0, Number(offset) || 0);
  const paginas = Math.max(1, Math.ceil(totalNum / size));
  const lastOffset = Math.max(0, (paginas - 1) * size);
  const alvos = {
    first: 0,
    prev: Math.max(0, off - size),
    next: Math.min(lastOffset, off + size),
    last: lastOffset,
  };
  root.querySelectorAll('[data-page]').forEach((button) => {
    button.addEventListener('click', () => {
      const alvo = alvos[button.dataset.page];
      if (alvo === undefined || alvo === off) return;
      onChange(alvo);
    });
  });
}
