/**
 * Componentes de interface reutilizáveis: estados, badges, cabeçalhos,
 * avisos, proveniência, toasts e painel lateral.
 */

import { escapeAttr, escapeHtml, nInt, truncate } from './utils.js';

export function icon(name, cls = 'icon') {
  return `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"></use></svg>`;
}

export function loadingInlineHtml(text = 'Consultando a API local…') {
  return `<div class="loading-inline" role="status">
    <span class="spinner" aria-hidden="true"></span>
    <span>${escapeHtml(text)}</span>
  </div>`;
}

export function skeletonHtml(kind = 'cards') {
  if (kind === 'cards') {
    return `<div class="grid-skeleton" aria-hidden="true">
      ${Array.from({ length: 4 }, () => '<div class="skeleton-card"></div>').join('')}
    </div>`;
  }
  if (kind === 'table') {
    return `<div class="skeleton-stack" aria-hidden="true">
      <div class="skeleton-line w-40"></div>
      ${Array.from({ length: 6 }, () => '<div class="skeleton-line"></div>').join('')}
      <div class="skeleton-line w-60"></div>
    </div>`;
  }
  return `<div class="skeleton-stack" aria-hidden="true">
    <div class="skeleton-block"></div>
    <div class="skeleton-line w-80"></div>
    <div class="skeleton-line w-60"></div>
  </div>`;
}

export function badgeIntegrity(inspecao) {
  if (!inspecao || inspecao.integrity_ok === null || inspecao.integrity_ok === undefined) {
    return '<span class="badge badge-neutral">Sem inspeção</span>';
  }
  if (inspecao.integrity_ok) {
    return `<span class="badge badge-ok"><span class="dot dot-ok" aria-hidden="true"></span>Íntegra</span>`;
  }
  const falhas = Array.isArray(inspecao.checks_falhos) ? inspecao.checks_falhos : [];
  const title = falhas.length ? `Checagens com falha: ${falhas.join(', ')}` : 'Inspeção com falha';
  return `<span class="badge badge-danger" title="${escapeAttr(title)}"><span class="dot dot-danger" aria-hidden="true"></span>Falha${falhas.length ? ` (${falhas.length})` : ''}</span>`;
}

const STATUS_ARQUIVO = {
  downloaded: ['ok', 'Baixado'],
  updated: ['info', 'Atualizado'],
  unchanged: ['neutral', 'Inalterado'],
  failed: ['danger', 'Falhou'],
  pending: ['warn', 'Pendente'],
  skipped_too_large: ['warn', 'Ignorado'],
};

export function badgeStatusArquivo(status) {
  if (!status) return '<span class="badge badge-neutral">—</span>';
  const [variant, label] = STATUS_ARQUIVO[status] ?? ['neutral', status];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

export function badgeHttp(status) {
  if (status === null || status === undefined) return '<span class="badge badge-neutral">—</span>';
  const code = Number(status);
  let variant = 'neutral';
  if (code >= 200 && code < 300) variant = 'ok';
  else if (code >= 300 && code < 400) variant = 'info';
  else if (code >= 400) variant = 'danger';
  return `<span class="badge badge-${variant} mono">${code}</span>`;
}

export function badgeOrigem(origem) {
  if (origem === 'catalogo') return '<span class="badge badge-info">Catálogo oficial</span>';
  if (origem === 'backfill') return '<span class="badge badge-warn">Fora da janela</span>';
  return '<span class="badge badge-neutral">Origem desconhecida</span>';
}

export function badgeConjunto(id) {
  if (id === 'folha_mensal@1') {
    return '<span class="badge badge-ok">folha_mensal@1 · aprovado</span>';
  }
  return `<span class="badge badge-warn">${escapeHtml(id ?? 'sem conjunto')}</span>`;
}

const AVISO_PATTERNS = [
  [/^multiplos_vinculos:(\d+)$/, (m) => `${nInt(m[1])} ${Number(m[1]) === 1 ? 'vínculo observado' : 'vínculos observados'} — não consolidados.`],
  [/^registros_em_chave_multipla:(\d+)$/, (m) => `${nInt(m[1])} ${Number(m[1]) === 1 ? 'registro compartilha' : 'registros compartilham'} chave com outros registros; a multiplicidade é preservada.`],
  [/^liquido_negativo:(\d+)$/, (m) => `${nInt(m[1])} ${Number(m[1]) === 1 ? 'registro com líquido negativo' : 'registros com líquido negativo'} — valor válido, preservado e não corrigido.`],
  [/^historico_limitado:(\d+)$/, (m) => `Histórico limitado às ${nInt(m[1])} competências mais recentes em que a matrícula aparece.`],
  [/^teto_presumido:.*$/, () => 'Teto de 2026 presumido: nenhuma norma nova localizada; confiança média.'],
  [/^sem_outliers_no_metodo:(\w+)$/, (m) => `Nenhum outlier marcado pelo método ${m[1]} com o limiar aplicado.`],
  [/^desvio_padrao_zero_sem_outliers$/, () => 'Desvio-padrão zero: z-score não produz outliers.'],
  [/^conjunto_sem_registros:(.+)$/, (m) => `O conjunto ${m[1]} não possui registros nesta competência.`],
  [/^sem_recorrencia_acima_da_faixa_base:(.+)$/, (m) => `Nenhuma matrícula acima da faixa base ${m[1]} na série do conjunto.`],
  [/^sem_faixas_retornadas$/, () => 'A API não retornou faixas para este recorte.'],
  [/^sem_registros_no_recorte:(\w+)$/, (m) => `Nenhum registro no recorte populacional ${m[1]} para esta competência, conjunto e área.`],
  [/^sem_registros_acima_do_piso:(.+)$/, (m) => `Nenhum registro acima do piso ${m[1]} para estes filtros.`],
  [/^area_inclui_classificacao_inferida$/, () => 'O recorte de área inclui classificação inferida de SIGLA_UA (prefixos S/E). Não é classificação oficial.'],
  [/^area_nao_classificado$/, () => 'O recorte “Não classificado” reúne unidades sem evidência documental; não é uma área oficial.'],
  [/^orgaos_incluem_inferencia$/, () => 'A lista de órgãos inclui classificação inferida de SIGLA_UA, sinalizada por órgão.'],
  [/^mapeamento_proprio_nao_oficial$/, () => 'O mapeamento de SIGLA_UA é próprio (mapeamento_ua@1), não oficial. SIGLA_UA mede lotação em UA, não força de trabalho.'],
  [/^nao_mapeado_registros:(\d+)$/, (m) => `${nInt(m[1])} ${Number(m[1]) === 1 ? 'registro sem unidade mapeada' : 'registros sem unidade mapeada'}; eles aparecem como “Não classificado”, sem redistribuição.`],
  [/^classificacao_inferida_registros:(\d+)$/, (m) => `${nInt(m[1])} ${Number(m[1]) === 1 ? 'registro depende' : 'registros dependem'} de classificação inferida (prefixos E/S), sinalizada na interface.`],
  [/^orgao_sem_dados:(.+)$/, (m) => `O órgão ${m[1]} não possui dados no período; nenhum zero foi inventado.`],
  [/^orgao_desconhecido:(.+)$/, (m) => `O identificador de órgão ${m[1]} não pertence ao mapeamento_ua@1.`],
];

/** Traduz códigos de aviso conhecidos da API sem esconder o código original. */
export function avisoLabel(aviso) {
  const raw = String(aviso ?? '');
  for (const [pattern, build] of AVISO_PATTERNS) {
    const match = pattern.exec(raw);
    if (match) return { label: build(match), raw };
  }
  return { label: raw, raw };
}

function avisoHtml(aviso, { danger = false } = {}) {
  const { label, raw } = avisoLabel(aviso);
  const code = label !== raw ? ` <span class="aviso-code mono">${escapeHtml(raw)}</span>` : '';
  return `<div class="aviso${danger ? ' aviso-danger' : ''}">
    ${icon(danger ? 'alert' : 'info')}
    <span>${escapeHtml(label)}${code}</span>
  </div>`;
}

export function avisosHtml(avisos, { danger = false } = {}) {
  const list = Array.isArray(avisos) ? avisos.filter(Boolean) : [];
  if (!list.length) return '';
  return `<div class="avisos" role="note" aria-label="Avisos da API">
    ${list.map((aviso) => avisoHtml(aviso, { danger })).join('')}
  </div>`;
}

export function pageHeader({ eyebrow, title, description, actions = '', iconName = 'bars' }) {
  return `<div class="page-head">
    <div class="page-head-top">
      <div>
        <span class="page-eyebrow">${icon(iconName, 'icon icon-xs')} ${escapeHtml(eyebrow)}</span>
        <h1 class="page-title">${escapeHtml(title)}</h1>
        ${description ? `<p class="page-desc">${escapeHtml(description)}</p>` : ''}
      </div>
      ${actions ? `<div class="page-actions">${actions}</div>` : ''}
    </div>
  </div>`;
}

export function filterContext(filters, { extra = '', note = '' } = {}) {
  const conjunto = filters?.conjunto ?? '';
  const conjuntoLabel = conjunto === 'folha_mensal@1'
    ? 'folha mensal (NORMAL)'
    : conjunto === 'complementos@1'
      ? 'complementos (≠ NORMAL)'
      : conjunto;
  const chips = [
    filters?.competencia
      ? `<span class="chip chip-accent">${icon('clock', 'icon icon-xs')} Competência <span class="mono">${escapeHtml(filters.competencia)}</span></span>`
      : '',
    conjunto
      ? `<span class="chip ${conjunto === 'folha_mensal@1' ? 'chip-ok' : 'chip-warn'}">${icon('layers', 'icon icon-xs')} ${escapeHtml(conjuntoLabel)}</span>`
      : '',
    extra,
  ].filter(Boolean).join('');
  return `<div class="context-line">
    <span>Contexto da consulta:</span>${chips}
    ${note ? `<span class="sep">·</span><span class="analytics-note">${escapeHtml(note)}</span>` : ''}
  </div>`;
}

export function kpi({ label, value, sub = '', foot = '', iconName = 'bars', id = '' }) {
  return `<div class="kpi"${id ? ` id="${escapeAttr(id)}"` : ''}>
    <div class="kpi-label">${icon(iconName, 'icon icon-xs')} ${escapeHtml(label)}</div>
    <div class="kpi-value">${value}</div>
    ${sub ? `<div class="kpi-sub">${sub}</div>` : ''}
    ${foot ? `<div class="kpi-foot">${foot}</div>` : ''}
  </div>`;
}

export function emptyStateHtml({ title = 'Nenhum registro', detail = '', iconName = 'file', hint = '', actions = '' } = {}) {
  return `<div class="empty-state">
    <span class="state-icon">${icon(iconName)}</span>
    <p class="state-title">${escapeHtml(title)}</p>
    ${detail ? `<p class="state-detail">${detail}</p>` : ''}
    ${hint ? `<p class="state-hint">${escapeHtml(hint)}</p>` : ''}
    ${actions ? `<div class="state-actions">${actions}</div>` : ''}
  </div>`;
}

function errorTitle(error, unavailable) {
  if (unavailable) return 'Painel indisponível nesta versão';
  if (error?.kind === 'network') return 'Sem conexão com a API local';
  if (error?.kind === 'timeout') return 'A API demorou para responder';
  if (error?.kind === 'parse') return 'Resposta inesperada da API';
  if (error?.status === 404) return 'Recurso não encontrado';
  return 'Não foi possível carregar os dados';
}

export function errorStateHtml(error, { retry = false, unavailable = false } = {}) {
  const isUnavailable = Boolean(unavailable && (error?.status === 404 || error?.status === 501));
  const title = errorTitle(error, isUnavailable);
  const detail = escapeHtml(error?.message ?? 'Erro desconhecido.');
  const path = error?.path ? `<p class="state-detail"><code>GET ${escapeHtml(error.path)}</code>${error.status ? ` · HTTP ${escapeHtml(error.status)}` : ''}</p>` : '';
  const hint = isUnavailable
    ? 'O contrato do endpoint já está previsto, mas a rota ainda não foi publicada pelo backend. Nenhum dado fictício é exibido.'
    : error?.kind === 'network'
      ? 'Inicie o backend com <code>.\\scripts\\run_backend.ps1</code> e tente novamente.'
      : error?.kind === 'timeout'
        ? 'A consulta pode ser repetida; se persistir, verifique a carga do backend local.'
        : '';
  return `<div class="error-state${isUnavailable ? ' unavailable-state' : ''}">
    <span class="state-icon">${icon('alert')}</span>
    <p class="state-title">${escapeHtml(title)}</p>
    <p class="state-detail">${detail}</p>
    ${path}
    ${hint ? `<p class="state-hint">${hint}</p>` : ''}
    ${retry ? `<div class="state-actions"><button type="button" class="btn btn-sm" data-retry>${icon('refresh', 'icon icon-sm')} Tentar novamente</button></div>` : ''}
  </div>`;
}

export function infoStateHtml({ title, detail = '', hint = '', iconName = 'info' }) {
  return `<div class="empty-state">
    <span class="state-icon">${icon(iconName)}</span>
    <p class="state-title">${escapeHtml(title)}</p>
    ${detail ? `<p class="state-detail">${detail}</p>` : ''}
    ${hint ? `<p class="state-hint">${escapeHtml(hint)}</p>` : ''}
  </div>`;
}

/**
 * Executa uma consulta e monta o painel com estados de carregamento,
 * skeleton após `delay` ms, vazio e erro com nova tentativa.
 */
export function createAsyncPanel(target, options) {
  const opts = {
    delay: 1000,
    skeleton: 'cards',
    loadingText: 'Consultando a API local…',
    unavailableOn404: false,
    ...options,
  };
  let currentDispose = null;

  const run = () => {
    currentDispose?.();
    let alive = true;
    const timer = setTimeout(() => {
      if (alive) target.innerHTML = skeletonHtml(opts.skeleton);
    }, opts.delay);
    target.setAttribute('aria-busy', 'true');
    target.innerHTML = loadingInlineHtml(opts.loadingText);

    const stop = () => {
      alive = false;
      clearTimeout(timer);
    };

    const retry = () => {
      if (!alive) return;
      stop();
      run();
    };

    currentDispose = stop;

    (async () => {
      try {
        const data = await opts.load();
        if (!alive) return;
        stop();
        target.removeAttribute('aria-busy');
        target.innerHTML = '';
        opts.render(target, data, { retry });
      } catch (error) {
        if (!alive) return;
        stop();
        target.removeAttribute('aria-busy');
        target.innerHTML = errorStateHtml(error, {
          retry: true,
          unavailable: opts.unavailableOn404,
        });
        target.querySelector('[data-retry]')?.addEventListener('click', retry);
      }
    })();

    return stop;
  };

  run();
  return () => currentDispose?.();
}

const ENVELOPE_HINTS = [
  ['conjunto_folha', 'Conjunto de folha'],
  ['conjunto', 'Conjunto de folha'],
  ['competencia', 'Competência'],
  ['area', 'Área'],
  ['mapeamento', 'Mapeamento'],
  ['competencias', 'Competências'],
  ['fontes', 'Arquivos de origem'],
  ['etl_run_ids', 'Builds do ETL'],
  ['politica_duplicidade', 'Política de duplicidade'],
  ['correcao', 'Correção monetária'],
  ['gerado_em', 'Gerado em'],
];

function envelopeValue(key, value) {
  if ((key === 'mapeamento' || key === 'conjunto_folha' || key === 'conjunto') && value && typeof value === 'object') {
    const id = value.id ?? value.mapeamento ?? '';
    const versao = value.versao ?? value.version ?? '';
    if (id) return `${id}${versao ? `@${versao}` : ''}`;
  }
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

/** Affordance "fonte e metodologia" com envelope de proveniência. */
export function provenanceDetails(envelope, avisos = [], { title = 'Fonte e metodologia' } = {}) {
  const hasEnvelope = envelope && typeof envelope === 'object' && Object.keys(envelope).length > 0;
  const warnings = Array.isArray(avisos) ? avisos.filter(Boolean) : [];
  if (!hasEnvelope && !warnings.length) return '';

  const pieces = [];
  if (warnings.length) {
    pieces.push(`<p><strong>Avisos da resposta</strong></p>
      <ul class="limitation-list">${warnings.map((w) => {
        const { label, raw } = avisoLabel(w);
        const code = label !== raw ? ` <span class="aviso-code mono">${escapeHtml(raw)}</span>` : '';
        return `<li>${escapeHtml(label)}${code}</li>`;
      }).join('')}</ul>`);
  }

  if (hasEnvelope) {
    const resolved = { ...envelope };
    if (resolved.area === undefined && envelope.filtros && typeof envelope.filtros === 'object') {
      resolved.area = envelope.filtros.area;
      resolved.mapeamento = envelope.filtros.mapeamento;
    }
    const known = ENVELOPE_HINTS
      .filter(([key]) => resolved[key] !== undefined && resolved[key] !== null)
      .map(([key, label]) => {
        const value = resolved[key];
        const display = envelopeValue(key, value);
        return `<li><strong>${escapeHtml(label)}:</strong> ${escapeHtml(truncate(display, 220))}</li>`;
      });
    if (known.length) {
      pieces.push(`<ul class="limitation-list">${known.join('')}</ul>`);
    }

    const limitacoes = envelope.limitacoes ?? envelope.limitations;
    if (Array.isArray(limitacoes) && limitacoes.length) {
      pieces.push(`<p><strong>Limitações declaradas</strong></p>
        <ul class="limitation-list">${limitacoes.map((l) => `<li>${escapeHtml(l)}</li>`).join('')}</ul>`);
    }

    pieces.push(`<details class="disclosure">
      <summary>Ver envelope completo (JSON)</summary>
      <div class="disclosure-body"><pre>${escapeHtml(JSON.stringify(envelope, null, 2))}</pre></div>
    </details>`);
  }

  return `<details class="disclosure">
    <summary>${icon('shield', 'icon icon-sm')} ${escapeHtml(title)}</summary>
    <div class="disclosure-body">${pieces.join('')}</div>
  </details>`;
}

/** Tabela simples para pares chave/valor (percentis, metadados etc.). */
export function metricList(items) {
  return `<dl class="metric-list">
    ${items.map(([label, value]) => `<div class="metric-item"><dt>${escapeHtml(label)}</dt><dd>${value}</dd></div>`).join('')}
  </dl>`;
}

export function checkList(checks) {
  const entries = Object.entries(checks ?? {});
  if (!entries.length) return '<p class="state-hint">Nenhuma checagem registrada.</p>';
  return `<div class="check-list">
    ${entries.map(([name, ok]) => `<div class="check-item">
      <span class="${ok ? 'check-ok' : 'check-fail'}">${icon(ok ? 'check' : 'close', 'icon')}</span>
      <span class="check-name">${escapeHtml(name)}</span>
      <span class="badge ${ok ? 'badge-ok' : 'badge-danger'}">${ok ? 'OK' : 'Falhou'}</span>
    </div>`).join('')}
  </div>`;
}

export function showToast(message, { type = 'info', timeout = 7000 } = {}) {
  const container = document.getElementById('toasts');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.setAttribute('role', type === 'danger' ? 'alert' : 'status');
  const iconName = type === 'danger' ? 'alert' : type === 'ok' ? 'check' : type === 'warn' ? 'alert' : 'info';
  toast.innerHTML = `${icon(iconName, 'icon icon-sm')}
    <span class="toast-text">${escapeHtml(message)}</span>
    <button type="button" class="toast-close" aria-label="Fechar aviso">
      ${icon('close', 'icon icon-sm')}
    </button>`;

  let removed = false;
  const remove = () => {
    if (removed) return;
    removed = true;
    toast.classList.add('is-leaving');
    setTimeout(() => toast.remove(), 220);
  };
  toast.querySelector('.toast-close')?.addEventListener('click', remove);
  container.appendChild(toast);
  if (timeout > 0) setTimeout(remove, timeout);
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

let activeDrawer = null;

/** Painel lateral acessível (dialog modal) para detalhes. */
export function openDrawer({ eyebrow = '', title = '', sub = '', body = '', trigger = null }) {
  closeDrawer();

  const scrim = document.getElementById('scrim');
  const drawer = document.createElement('div');
  drawer.className = 'drawer';
  drawer.setAttribute('role', 'dialog');
  drawer.setAttribute('aria-modal', 'true');
  drawer.setAttribute('aria-labelledby', 'drawer-title');
  drawer.tabIndex = -1;
  drawer.innerHTML = `<div class="drawer-head">
      <div class="drawer-head-main">
        ${eyebrow ? `<div class="drawer-eyebrow">${escapeHtml(eyebrow)}</div>` : ''}
        <h2 class="drawer-title" id="drawer-title">${escapeHtml(title)}</h2>
        ${sub ? `<div class="drawer-sub">${escapeHtml(sub)}</div>` : ''}
      </div>
      <button type="button" class="icon-btn" data-drawer-close aria-label="Fechar detalhe">
        ${icon('close')}
      </button>
    </div>
    <div class="drawer-body" data-drawer-body>${body}</div>`;

  document.body.appendChild(drawer);
  document.body.classList.add('drawer-open');
  const previousFocus = trigger ?? document.activeElement;

  const bodyEl = drawer.querySelector('[data-drawer-body]');

  const onKeydown = (event) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeDrawer();
      return;
    }
    if (event.key !== 'Tab') return;
    const focusables = [...drawer.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
    if (!focusables.length) {
      event.preventDefault();
      drawer.focus();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  };

  const handleScrim = () => closeDrawer();

  if (scrim) {
    scrim.hidden = false;
    requestAnimationFrame(() => scrim.classList.add('is-open'));
    scrim.addEventListener('click', handleScrim);
  }
  requestAnimationFrame(() => drawer.classList.add('is-open'));
  drawer.querySelector('[data-drawer-close]')?.addEventListener('click', () => closeDrawer());
  document.addEventListener('keydown', onKeydown);
  drawer.focus();

  activeDrawer = {
    element: drawer,
    close: () => {
      document.removeEventListener('keydown', onKeydown);
      drawer.classList.remove('is-open');
      if (scrim) {
        scrim.classList.remove('is-open');
        scrim.removeEventListener('click', handleScrim);
        setTimeout(() => {
          if (activeDrawer?.element !== drawer) scrim.hidden = true;
        }, 260);
      }
      document.body.classList.remove('drawer-open');
      setTimeout(() => {
        drawer.remove();
        if (!document.activeElement || document.activeElement === document.body) {
          const fallback = document.getElementById('main');
          try { fallback?.focus({ preventScroll: true }); } catch { /* ignore */ }
        }
      }, 280);
      if (previousFocus?.isConnected && typeof previousFocus.focus === 'function') {
        try { previousFocus.focus({ preventScroll: true }); } catch { /* ignore */ }
      }
    },
    setContent(html) {
      if (bodyEl) bodyEl.innerHTML = html;
    },
    setTitle(text) {
      const el = drawer.querySelector('#drawer-title');
      if (el) el.textContent = text;
    },
  };
  return activeDrawer;
}

export function closeDrawer() {
  if (!activeDrawer) return;
  const current = activeDrawer;
  activeDrawer = null;
  current.close();
}

export function setButtonBusy(button, busy, label = 'Carregando…') {
  if (!button) return;
  if (busy) {
    button.dataset.originalLabel = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="spinner" aria-hidden="true"></span>${escapeHtml(label)}`;
  } else {
    button.disabled = false;
    if (button.dataset.originalLabel) button.innerHTML = button.dataset.originalLabel;
  }
}

export function countLabel(count, singular, pluralForm) {
  const n = Number(count ?? 0);
  return `${nInt(n)} ${n === 1 ? singular : pluralForm}`;
}
