/**
 * Utilitários de tabela (Tabulator 6.7.1 vendorizado).
 * Nenhuma tabela calcula indicador: apenas formata o que a API entrega.
 */

import { bytes, competenciaLabel, dateTime, escapeAttr, escapeHtml, money, nInt } from '../utils.js';
import { badgeIntegrity, badgeOrigem, badgeStatusArquivo } from '../ui.js';

export function baseTableOptions({ ariaLabel } = {}) {
  return {
    layout: 'fitDataFill',
    responsiveLayout: false,
    placeholder: 'Nenhum registro para exibir',
    height: false,
    maxHeight: false,
    selectableRows: 1,
    moveableColumns: false,
    columnDefaults: {
      headerHozAlign: 'left',
      vertAlign: 'middle',
      resizable: false,
      headerTooltip: true,
    },
    ...(ariaLabel ? { ariaLabel } : {}),
  };
}

/**
 * Torna as linhas alcançáveis por teclado com roving tabindex: a tabela é uma
 * única parada de Tab; setas/Home/End movem o foco entre linhas e Enter/Espaço
 * ativam a linha. Evita dezenas de paradas de Tab e saltos de rolagem.
 */
export function keyboardRows(table, onChange = null) {
  const tidyHolder = () => {
    const root = table.element;
    if (!root) return;
    const holder = root.querySelector('.tabulator-tableholder');
    if (!holder) return;
    if (holder.hasAttribute('tabindex')) holder.removeAttribute('tabindex');
    if (holder.getAttribute('role') !== 'presentation') holder.setAttribute('role', 'presentation');
  };

  const watchHolder = () => {
    const root = table.element;
    if (!root || table.__rioA11yObserver) return;
    tidyHolder();
    try {
      const observer = new MutationObserver(tidyHolder);
      observer.observe(root, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ['tabindex', 'role'],
      });
      table.__rioA11yObserver = observer;
    } catch {
      /* ambiente sem MutationObserver */
    }
  };

  const setActiveRow = (root, active) => {
    root.querySelectorAll('.tabulator-row').forEach((row) => {
      row.tabIndex = row === active ? 0 : -1;
    });
  };

  const rowComponent = (row) => {
    try {
      const component = table.getRow(row);
      if (component) return component;
    } catch {
      /* fallback abaixo */
    }
    try {
      return (table.getRows?.() ?? []).find((item) => {
        try {
          return item.getElement() === row;
        } catch {
          return false;
        }
      }) ?? null;
    } catch {
      return null;
    }
  };

  const keydownHandler = (root, row, event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      if (typeof onChange === 'function') {
        onChange(rowComponent(row) ?? row, event);
      } else {
        row.click();
      }
      return;
    }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    const rows = [...root.querySelectorAll('.tabulator-row')];
    const index = rows.indexOf(row);
    if (index < 0) return;
    let next = null;
    if (event.key === 'ArrowDown') next = rows[Math.min(rows.length - 1, index + 1)];
    else if (event.key === 'ArrowUp') next = rows[Math.max(0, index - 1)];
    else if (event.key === 'Home') next = rows[0];
    else next = rows[rows.length - 1];
    if (next && next !== row) {
      event.preventDefault();
      setActiveRow(root, next);
      next.focus();
    }
  };

  const apply = () => {
    const root = table.element;
    if (!root) return;

    tidyHolder();
    setTimeout(tidyHolder, 40);

    const rows = [...root.querySelectorAll('.tabulator-row')];
    if (!rows.length) return;
    const focused = document.activeElement?.closest?.('.tabulator-row');
    rows.forEach((row) => {
      if (row.dataset.kbReady !== '1') {
        row.dataset.kbReady = '1';
        row.addEventListener('focus', () => setActiveRow(root, row));
        row.addEventListener('keydown', (event) => keydownHandler(root, row, event));
      }
      row.tabIndex = row === focused ? 0 : -1;
    });
    if (focused && rows.includes(focused)) return;
    if (!rows.some((row) => row.tabIndex === 0)) rows[0].tabIndex = 0;
  };
  table.on('tableBuilt', () => {
    apply();
    watchHolder();
  });
  table.on('renderComplete', apply);
  table.on('dataProcessed', apply);
}

export function destroyTable(table) {
  try {
    table?.__rioA11yObserver?.disconnect();
  } catch {
    /* observer já desconectado */
  }
  try {
    table?.destroy();
  } catch {
    /* tabela já destruída */
  }
}

export const formatters = {
  competencia(cell) {
    const value = cell.getValue();
    if (!value) return '—';
    return `<span class="cell-main mono">${escapeHtml(value)}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
  },
  rows(cell) {
    const value = cell.getValue();
    return value === null || value === undefined ? '—' : nInt(value);
  },
  bytes(cell) {
    return bytes(cell.getValue());
  },
  dateTime(cell) {
    return dateTime(cell.getValue());
  },
  integrity(cell) {
    return badgeIntegrity(cell.getValue());
  },
  origem(cell) {
    return badgeOrigem(cell.getValue());
  },
  status(cell) {
    return badgeStatusArquivo(cell.getValue());
  },
  money(cell) {
    return money(cell.getValue());
  },
};

export function competenciaColumn({ title = 'Competência', width = 130 } = {}) {
  return {
    title,
    field: 'competencia',
    width,
    sorter: 'string',
    formatter: (cell) => {
      const value = cell.getValue();
      if (!value) return '—';
      return `<span class="cell-main mono">${escapeHtml(value)}</span><span class="cell-sub">${escapeHtml(competenciaLabel(value))}</span>`;
    },
  };
}

export function integrityColumn({ title = 'Integridade', field = 'inspecao' } = {}) {
  return {
    title,
    field,
    width: 122,
    headerSort: false,
    formatter: (cell) => badgeIntegrity(cell.getValue()),
  };
}

export function emptyTableHtml(message = 'Nenhum registro para exibir.', detail = '') {
  return `<div class="table-empty">${escapeHtml(message)}${detail ? `<br><span class="state-hint">${escapeHtml(detail)}</span>` : ''}</div>`;
}

/** Atributos seguros para conteúdo em células Tabulator. */
export function cellTitle(value, max = 120) {
  const text = String(value ?? '').slice(0, max);
  return escapeAttr(text);
}
