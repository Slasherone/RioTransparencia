/**
 * Componentes de apresentação do módulo de investigações.
 *
 * Somente HTML escapado. Nenhum título, assunto ou responsável é gravado em
 * URL, localStorage/sessionStorage, logs ou console. O componente não calcula
 * regras de negócio: apenas formata o que a API local devolveu.
 */

import { api, investigacaoDossieHref } from '../api.js';
import { routeHref } from '../state.js';
import {
  avisoLabel,
  closeDrawer,
  icon,
  openDrawer,
  setButtonBusy,
  showToast,
} from '../ui.js';
import {
  dateTime,
  escapeAttr,
  escapeHtml,
  nInt,
  truncate,
} from '../utils.js';

export const STATUS_OPTIONS = [
  { value: 'nova', label: 'Nova', variant: 'info' },
  { value: 'em_analise', label: 'Em análise', variant: 'accent' },
  { value: 'aguardando_documentacao', label: 'Aguardando documentação', variant: 'warn' },
  { value: 'aguardando_validacao', label: 'Aguardando validação', variant: 'warn' },
  { value: 'concluida', label: 'Concluída', variant: 'ok' },
  { value: 'arquivada', label: 'Arquivada', variant: 'neutral' },
];

export const PRIORIDADE_OPTIONS = [
  { value: 'baixa', label: 'Baixa', variant: 'neutral' },
  { value: 'media', label: 'Média', variant: 'info' },
  { value: 'alta', label: 'Alta', variant: 'warn' },
  { value: 'critica', label: 'Crítica', variant: 'danger' },
];

const REVALIDACAO = {
  ok: { variant: 'ok', label: 'OK', help: 'SHA-256 confere com o build publicado.' },
  alterado: { variant: 'warn', label: 'Alterado', help: 'SHA-256 atual difere do registrado.' },
  ausente: { variant: 'danger', label: 'Ausente', help: 'Sem arquivo publicado para a competência.' },
  indisponivel: {
    variant: 'neutral',
    label: 'Base indisponível',
    help: 'Base indisponível — não foi possível conferir o SHA agora.',
  },
  sem_referencia: { variant: 'neutral', label: 'Sem referência', help: 'Sem competência ou SHA para conferir.' },
};

const AVISOS_INVESTIGACAO = {
  base_sem_tabelas: 'As tabelas de ingestão/ETL não estão disponíveis nesta instalação. O SHA atual não foi conferido e nenhuma conclusão foi alterada.',
  sem_build_publicado: 'Não há build publicado para a competência. O SHA atual não foi conferido e nenhuma conclusão foi alterada.',
};

const CAMPO_LABEL = {
  criacao: 'Investigação criada',
  titulo: 'Título',
  assunto: 'Assunto',
  categoria: 'Categoria',
  prioridade: 'Prioridade',
  status: 'Status',
  responsavel: 'Responsável',
  observacoes: 'Observações',
  conclusoes: 'Conclusões',
  comentario: 'Comentário registrado',
  evidencia: 'Evidência adicionada',
  evidencia_revalidada: 'Evidência revalidada',
  documento: 'Documento registrado',
};

export function statusMeta(status) {
  return STATUS_OPTIONS.find((item) => item.value === status)
    ?? { value: status, label: status ? String(status) : '—', variant: 'neutral' };
}

export function prioridadeMeta(prioridade) {
  return PRIORIDADE_OPTIONS.find((item) => item.value === prioridade)
    ?? { value: prioridade, label: prioridade ? String(prioridade) : '—', variant: 'neutral' };
}

export function statusLabel(status) {
  return statusMeta(status).label;
}

export function prioridadeLabel(prioridade) {
  return prioridadeMeta(prioridade).label;
}

function tagHtml(label, meta) {
  return `<span class="inves-tag inves-tag-${meta.variant}" title="${escapeAttr(`${label}: ${meta.label}`)}">
    <span class="inves-tag-label">${escapeHtml(label)}</span>${escapeHtml(meta.label)}
  </span>`;
}

export function statusTagHtml(status) {
  return tagHtml('Status', statusMeta(status));
}

export function prioridadeTagHtml(prioridade) {
  return tagHtml('Prioridade', prioridadeMeta(prioridade));
}

export function revalidacaoBadgeHtml(status) {
  const meta = REVALIDACAO[status] ?? REVALIDACAO.sem_referencia;
  return `<span class="badge badge-${meta.variant}" title="${escapeAttr(meta.help)}">${escapeHtml(meta.label)}</span>`;
}

export function shaShort(sha) {
  const raw = String(sha ?? '');
  if (!raw) return '—';
  return raw.length > 14 ? `${raw.slice(0, 12)}…` : raw;
}

function optionsHtml(items, selected) {
  return items
    .map((item) => `<option value="${item.value}"${item.value === selected ? ' selected' : ''}>${escapeHtml(item.label)}</option>`)
    .join('');
}

function painelTitulo(iconName, title, sub = '', id = '') {
  return `<div class="panel-title"${id ? ` id="${escapeAttr(id)}"` : ''}>${icon(iconName, 'icon icon-sm')} ${escapeHtml(title)}
    ${sub ? `<span class="panel-sub">${escapeHtml(sub)}</span>` : ''}
  </div>`;
}

/* --------------------------------------------------------------------------
   Lista
   -------------------------------------------------------------------------- */
export function listaItemHtml(item) {
  const href = routeHref('investigacoes', `id=${encodeURIComponent(item.id)}`);
  const pendente = item.revalidacao_pendente
    ? `<span class="badge badge-warn" title="O arquivo publicado mudou ou sumiu; a conclusão não foi sobrescrita.">
        ${icon('alert', 'icon icon-xs')} Revalidação pendente
      </span>`
    : '';
  return `<a class="inves-card" href="${escapeAttr(href)}">
    <span class="inves-card-main">
      <span class="inves-card-head">
        <span class="inves-card-id mono">#${nInt(item.id)}</span>
        <span class="inves-card-title">${escapeHtml(item.titulo || 'Sem título')}</span>
        ${pendente}
      </span>
      <span class="inves-card-sub">${escapeHtml(truncate(item.assunto || item.categoria || 'Sem assunto informado', 180))}</span>
      <span class="inves-card-tags">
        ${statusTagHtml(item.status)}
        ${prioridadeTagHtml(item.prioridade)}
        <span class="chip chip-muted">${icon('layers', 'icon icon-xs')} ${escapeHtml(item.categoria || 'sem categoria')}</span>
      </span>
    </span>
    <span class="inves-card-side">
      <span class="inves-card-meta">${icon('users', 'icon icon-xs')} ${escapeHtml(item.responsavel || 'Sem responsável')}</span>
      <span class="inves-card-meta">
        ${icon('layers', 'icon icon-xs')} ${nInt(item.n_evidencias)} ${Number(item.n_evidencias) === 1 ? 'evidência' : 'evidências'}
        · ${nInt(item.n_comentarios)} ${Number(item.n_comentarios) === 1 ? 'comentário' : 'comentários'}
      </span>
      <span class="inves-card-meta">${icon('clock', 'icon icon-xs')} Atualizada em ${dateTime(item.updated_at)}</span>
    </span>
  </a>`;
}

/* --------------------------------------------------------------------------
   Detalhe — dossiê
   -------------------------------------------------------------------------- */
export function dossieActionsHtml(detail) {
  const formatos = Array.isArray(detail?.formatos_dossie) ? detail.formatos_dossie : [];
  const id = detail?.id;
  const botoes = [];
  if (formatos.includes('html')) {
    botoes.push(`<a class="btn btn-sm" href="${escapeAttr(investigacaoDossieHref(id, 'html'))}"
      download title="Baixar dossiê de trabalho em HTML">${icon('download', 'icon icon-sm')} Dossiê HTML</a>`);
  }
  if (formatos.includes('csv')) {
    botoes.push(`<a class="btn btn-sm" href="${escapeAttr(investigacaoDossieHref(id, 'csv'))}"
      download title="Baixar dossiê de trabalho em CSV">${icon('download', 'icon icon-sm')} Dossiê CSV</a>`);
  }
  if (formatos.includes('pdf')) {
    botoes.push(`<a class="btn btn-sm" href="${escapeAttr(investigacaoDossieHref(id, 'pdf'))}"
      download title="Baixar dossiê de trabalho em PDF">${icon('download', 'icon icon-sm')} Dossiê PDF</a>`);
  } else {
    botoes.push(`<span class="btn btn-sm is-disabled" aria-disabled="true"
      role="note" aria-label="PDF indisponível nesta instalação (dependência não autorizada)"
      title="PDF indisponível nesta instalação (dependência não autorizada)">
      ${icon('file', 'icon icon-sm')} PDF indisponível
    </span>`);
  }
  if (formatos.includes('xlsx')) {
    botoes.push(`<a class="btn btn-sm" href="${escapeAttr(investigacaoDossieHref(id, 'xlsx'))}"
      download title="Baixar dossiê de trabalho em Excel">${icon('download', 'icon icon-sm')} Dossiê Excel</a>`);
  }
  return `<span class="inves-dossie-actions" role="group" aria-label="Exportar dossiê">${botoes.join('')}</span>`;
}

export function dossiePdfNoteHtml(detail) {
  const formatos = Array.isArray(detail?.formatos_dossie) ? detail.formatos_dossie : [];
  if (formatos.includes('pdf')) {
    return `<p class="inves-hint">PDF disponível nesta instalação. O dossiê organiza referências e conclusões humanas; não é peça jurídica.</p>`;
  }
  return `<p class="inves-pdf-note">${icon('alert', 'icon icon-xs')}
    PDF indisponível nesta instalação (dependência não autorizada). Use HTML, CSV${formatos.includes('xlsx') ? ' ou Excel' : ''}.</p>`;
}

/* --------------------------------------------------------------------------
   Detalhe — corpo
   -------------------------------------------------------------------------- */
function impactoHtml(detail) {
  if (!detail.revalidacao_pendente) return '';
  const n = Number(detail.n_evidencias_impactadas ?? 0);
  return `<div class="callout callout-warn inves-impact" role="note">
    ${icon('alert', 'icon icon-sm')}
    <div>
      <strong>Revalidação pendente em ${nInt(n)} ${n === 1 ? 'evidência' : 'evidências'}.</strong>
      <p>O arquivo publicado da competência mudou ou não está mais disponível. A conclusão registrada
        <strong>não foi sobrescrita</strong>: revalidar é uma ação explícita e apenas confirma a referência
        contra o build atual.</p>
      <button type="button" class="inves-linkbtn" data-ir-evidencias>Ir para as evidências ${icon('arrow-right', 'icon icon-xs')}</button>
    </div>
  </div>`;
}

function edicaoHtml(detail) {
  return `<form class="inves-form" data-form-edicao novalidate>
    <div class="inves-form-grid">
      <label class="inves-field">Status
        <select name="status">${optionsHtml(STATUS_OPTIONS, detail.status)}</select>
      </label>
      <label class="inves-field">Prioridade
        <select name="prioridade">${optionsHtml(PRIORIDADE_OPTIONS, detail.prioridade)}</select>
      </label>
      <label class="inves-field">Responsável
        <input name="responsavel" maxlength="120" autocomplete="off" value="${escapeAttr(detail.responsavel ?? '')}">
      </label>
      <label class="inves-field">Categoria
        <input name="categoria" maxlength="80" required autocomplete="off" value="${escapeAttr(detail.categoria ?? '')}">
      </label>
      <label class="inves-field inves-field-wide">Assunto
        <input name="assunto" maxlength="300" autocomplete="off" value="${escapeAttr(detail.assunto ?? '')}">
      </label>
      <label class="inves-field inves-field-wide">Observações
        <textarea name="observacoes" rows="4" maxlength="20000">${escapeHtml(detail.observacoes ?? '')}</textarea>
      </label>
      <label class="inves-field inves-field-wide">Conclusões
        <textarea name="conclusoes" rows="4" maxlength="20000">${escapeHtml(detail.conclusoes ?? '')}</textarea>
      </label>
    </div>
    <p class="inves-hint">Somente campos alterados são enviados. Conclusão é texto do operador e não é
      sobrescrita pela revalidação de evidências.</p>
    <p class="inves-error" data-erro-edicao role="alert" hidden></p>
    <p class="inves-hint" data-edicao-nota role="status" aria-live="polite"></p>
    <div class="inves-form-actions">
      <button type="submit" class="btn btn-primary" data-salvar-edicao>${icon('check', 'icon icon-sm')} Salvar alterações</button>
    </div>
  </form>`;
}

function evidenciaRowHtml(ev) {
  const status = REVALIDACAO[ev.status_revalidacao] ?? REVALIDACAO.sem_referencia;
  const revalidavel = ev.status_revalidacao === 'alterado' || ev.status_revalidacao === 'ausente';
  const shaTitle = [
    ev.arquivo_sha256 ? `Registrado: ${ev.arquivo_sha256}` : 'SHA registrado: —',
    ev.revalidado_sha256 ? `Revalidado: ${ev.revalidado_sha256}` : '',
    ev.sha_atual ? `Atual: ${ev.sha_atual}` : '',
  ].filter(Boolean).join('\n');
  const extras = [
    ev.criterio ? `<span class="inves-cell-sub" title="${escapeAttr(ev.criterio)}">Critério: ${escapeHtml(truncate(ev.criterio, 110))}</span>` : '',
    ev.resultado ? `<span class="inves-cell-sub" title="${escapeAttr(ev.resultado)}">Resultado: ${escapeHtml(truncate(ev.resultado, 110))}</span>` : '',
    ev.valor_observado ? `<span class="inves-cell-sub">Valor observado: <span class="mono">${escapeHtml(ev.valor_observado)}</span></span>` : '',
    ev.base_versao || ev.etl_run_id
      ? `<span class="inves-cell-sub">${ev.base_versao ? `Base ${escapeHtml(ev.base_versao)}` : ''}${ev.base_versao && ev.etl_run_id ? ' · ' : ''}${ev.etl_run_id ? `build ${escapeHtml(ev.etl_run_id)}` : ''}</span>`
      : '',
    ev.coletado_em ? `<span class="inves-cell-sub">Coletado em ${escapeHtml(ev.coletado_em)}</span>` : '',
  ].filter(Boolean).join('');

  return `<tr>
    <td>
      ${revalidacaoBadgeHtml(ev.status_revalidacao)}
      <span class="inves-cell-sub">${escapeHtml(status.help)}</span>
      ${ev.revalidado_em ? `<span class="inves-cell-sub">Revalidado em ${dateTime(ev.revalidado_em)}</span>` : ''}
    </td>
    <td class="cell-wrap">
      <span class="strong">${escapeHtml(ev.titulo || 'Sem título')}</span>
      ${extras}
    </td>
    <td class="mono">${escapeHtml(ev.competencia ?? '—')}</td>
    <td class="num">${ev.source_line === null || ev.source_line === undefined ? '—' : nInt(ev.source_line)}</td>
    <td>
      <span class="inves-sha mono" title="${escapeAttr(shaTitle)}">${escapeHtml(shaShort(ev.arquivo_sha256))}</span>
      <span class="inves-cell-sub">atual: <span class="mono">${escapeHtml(shaShort(ev.sha_atual))}</span></span>
    </td>
    <td>
      ${revalidavel
    ? `<button type="button" class="btn btn-sm" data-revalidar="${escapeAttr(ev.id)}"
         title="Confirma a evidência contra o build publicado; não altera a conclusão">${icon('refresh', 'icon icon-sm')} Revalidar</button>`
    : `<span class="inves-hint">${ev.status_revalidacao === 'ok'
      ? 'em dia'
      : ev.status_revalidacao === 'indisponivel'
        ? 'sem conferência'
        : '—'}</span>`}
    </td>
  </tr>`;
}

function evidenciasHtml(detail) {
  const evidencias = Array.isArray(detail.evidencias) ? detail.evidencias : [];
  return `<div class="inves-panel-body">
    ${evidencias.length ? `<div class="table-wrap">
      <table class="data-table inves-table">
        <caption class="sr-only">Evidências registradas nesta investigação</caption>
        <thead>
          <tr>
            <th scope="col">Revalidação</th>
            <th scope="col">Evidência</th>
            <th scope="col">Competência</th>
            <th scope="col" class="num">Linha</th>
            <th scope="col">SHA-256</th>
            <th scope="col">Ação</th>
          </tr>
        </thead>
        <tbody>${evidencias.map(evidenciaRowHtml).join('')}</tbody>
      </table>
    </div>` : `<p class="inves-empty-inline">Nenhuma evidência registrada. A evidência referencia um registro oficial; não copia a linha.</p>`}
    <p class="inves-error" data-erro-revalidacao role="alert" hidden></p>

    <details class="disclosure inves-form-details">
      <summary>${icon('file', 'icon icon-sm')} Adicionar evidência</summary>
      <div class="disclosure-body">
        <form class="inves-form" data-form-evidencia novalidate>
          <div class="inves-form-grid">
            <label class="inves-field inves-field-wide">Título da evidência *
              <input name="titulo" required maxlength="200" autocomplete="off">
            </label>
            <label class="inves-field">Competência
              <input name="competencia" maxlength="6" inputmode="numeric" placeholder="AAAAMM"
                     pattern="\\d{6}" autocomplete="off">
            </label>
            <label class="inves-field">Linha de origem
              <input name="source_line" type="number" min="1" step="1" inputmode="numeric">
            </label>
            <label class="inves-field inves-field-wide">SHA-256 do arquivo
              <input name="arquivo_sha256" maxlength="64" spellcheck="false" autocomplete="off"
                     placeholder="64 caracteres hexadecimais">
            </label>
            <div class="inves-sha-lookup" data-sha-lookup hidden aria-live="polite"></div>
            <label class="inves-field">Build do ETL
              <input name="etl_run_id" maxlength="120" autocomplete="off">
            </label>
            <label class="inves-field">Versão da base
              <input name="base_versao" maxlength="120" autocomplete="off">
            </label>
            <label class="inves-field">Valor observado
              <input name="valor_observado" maxlength="40" inputmode="decimal" placeholder="1234.56">
            </label>
            <label class="inves-field">Coletado em
              <input name="coletado_em" maxlength="40" placeholder="ISO ou data local">
            </label>
            <label class="inves-field inves-field-wide">Critério
              <textarea name="criterio" rows="2" maxlength="4000"></textarea>
            </label>
            <label class="inves-field inves-field-wide">Resultado
              <textarea name="resultado" rows="2" maxlength="4000"></textarea>
            </label>
          </div>
          <p class="inves-hint">A evidência guarda competência, SHA, linha e build — nunca nome ou matrícula.
            Com a competência preenchida, a interface consulta o SHA do build publicado e oferece o SHA atual.
            Revalidar só é necessário quando o arquivo publicado muda ou some.</p>
          <p class="inves-error" data-erro-evidencia role="alert" hidden></p>
          <div class="inves-form-actions">
            <button type="submit" class="btn btn-primary">${icon('check', 'icon icon-sm')} Registrar evidência</button>
          </div>
        </form>
      </div>
    </details>
  </div>`;
}

function comentariosHtml(detail) {
  const comentarios = Array.isArray(detail.comentarios) ? detail.comentarios : [];
  const lista = [...comentarios].reverse();
  return `<div class="panel-body">
    <form class="inves-form" data-form-comentario novalidate>
      <label class="inves-field">Novo comentário
        <textarea name="texto" rows="3" required maxlength="5000"
                  placeholder="Registre o andamento, a decisão ou a pendência. Não inclua dados pessoais desnecessários."></textarea>
      </label>
      <p class="inves-hint">O comentário usa o operador informado na lateral como autor, quando preenchido.</p>
      <p class="inves-error" data-erro-comentario role="alert" hidden></p>
      <div class="inves-form-actions">
        <button type="submit" class="btn btn-primary">${icon('check', 'icon icon-sm')} Adicionar comentário</button>
      </div>
    </form>

    ${lista.length ? `<ol class="inves-comment-list" role="list">
      ${lista.map((comentario) => `<li class="inves-comment">
        <div class="inves-comment-head">
          <strong>${escapeHtml(comentario.autor || 'Operador não informado')}</strong>
          <span class="mono">${escapeHtml(dateTime(comentario.created_at))}</span>
        </div>
        <div class="inves-comment-body">${escapeHtml(comentario.texto)}</div>
      </li>`).join('')}
    </ol>` : '<p class="inves-empty-inline">Nenhum comentário registrado.</p>'}
  </div>`;
}

function documentosHtml(detail) {
  const documentos = Array.isArray(detail.documentos) ? detail.documentos : [];
  const lista = [...documentos].reverse();
  return `<div class="panel-body">
    <form class="inves-form" data-form-documento novalidate>
      <div class="inves-form-grid">
        <label class="inves-field inves-field-wide">Título do documento *
          <input name="titulo" required maxlength="200" autocomplete="off">
        </label>
        <label class="inves-field inves-field-wide">Caminho relativo *
          <input name="caminho" required maxlength="500" spellcheck="false" autocomplete="off"
                 placeholder="data/reports/... ou docs/...">
        </label>
        <label class="inves-field inves-field-wide">SHA-256 (opcional)
          <input name="sha256" maxlength="64" spellcheck="false" autocomplete="off"
                 placeholder="64 caracteres hexadecimais">
        </label>
        <label class="inves-field inves-field-wide">Descrição
          <textarea name="descricao" rows="2" maxlength="4000"></textarea>
        </label>
      </div>
      <p class="inves-hint">Caminho relativo, sem unidade de disco e sem <span class="mono">..</span>.
        O arquivo não é copiado: a investigação guarda apenas os metadados.</p>
      <p class="inves-error" data-erro-documento role="alert" hidden></p>
      <div class="inves-form-actions">
        <button type="submit" class="btn btn-primary">${icon('check', 'icon icon-sm')} Registrar documento</button>
      </div>
    </form>

    ${lista.length ? `<ul class="inves-doc-list" role="list">
      ${lista.map((documento) => `<li class="inves-doc">
        <div class="inves-doc-head">
          <strong>${escapeHtml(documento.titulo || 'Sem título')}</strong>
          <span class="mono">${escapeHtml(dateTime(documento.created_at))}</span>
        </div>
        <div class="inves-doc-path mono">${escapeHtml(documento.caminho)}</div>
        ${documento.descricao ? `<div class="inves-doc-desc">${escapeHtml(documento.descricao)}</div>` : ''}
        ${documento.sha256 ? `<div class="inves-cell-sub">SHA-256 <span class="mono">${escapeHtml(shaShort(documento.sha256))}</span></div>` : ''}
      </li>`).join('')}
    </ul>` : '<p class="inves-empty-inline">Nenhum documento registrado.</p>'}
  </div>`;
}

function formatarValorHistorico(item) {
  if (item.campo === 'status') {
    return `${escapeHtml(statusLabel(item.valor_anterior ?? ''))} → <strong>${escapeHtml(statusLabel(item.valor_novo ?? ''))}</strong>`;
  }
  if (item.campo === 'prioridade') {
    return `${escapeHtml(prioridadeLabel(item.valor_anterior ?? ''))} → <strong>${escapeHtml(prioridadeLabel(item.valor_novo ?? ''))}</strong>`;
  }
  if (item.campo === 'evidencia_revalidada') {
    return `<span class="mono">${escapeHtml(shaShort(item.valor_anterior))}</span> → <span class="mono">${escapeHtml(shaShort(item.valor_novo))}</span>`;
  }
  if (item.campo === 'criacao') {
    return `Título “${escapeHtml(truncate(item.valor_novo ?? '', 140))}”`;
  }
  const anterior = item.valor_anterior === null || item.valor_anterior === undefined || item.valor_anterior === ''
    ? ''
    : `<span class="inves-history-prev">Anterior: ${escapeHtml(truncate(item.valor_anterior, 120))}</span>`;
  const novo = item.valor_novo === null || item.valor_novo === undefined || item.valor_novo === ''
    ? '—'
    : escapeHtml(truncate(item.valor_novo, 160));
  const detalhe = item.detalhe ? `<span class="inves-cell-sub">${escapeHtml(truncate(item.detalhe, 80))}</span>` : '';
  return `${anterior}${anterior ? '<br>' : ''}${novo}${detalhe}`;
}

function historicoHtml(detail) {
  const historico = Array.isArray(detail.historico) ? detail.historico : [];
  const lista = [...historico].reverse();
  if (!lista.length) {
    return '<div class="panel-body"><p class="inves-empty-inline">Sem histórico registrado.</p></div>';
  }
  return `<div class="panel-body">
    <ol class="inves-history" role="list">
      ${lista.map((item) => `<li class="inves-history-item">
        <span class="inves-history-node" aria-hidden="true"></span>
        <div class="inves-history-main">
          <div class="inves-history-head">
            <strong>${escapeHtml(CAMPO_LABEL[item.campo] ?? item.campo)}</strong>
            <span class="inves-history-time mono">${escapeHtml(dateTime(item.created_at))}</span>
          </div>
          <div class="inves-history-body">${formatarValorHistorico(item)}</div>
          <div class="inves-history-meta">${item.autor ? `por ${escapeHtml(item.autor)}` : 'autor não informado'}
            · <span class="mono" title="Campo registrado no histórico">${escapeHtml(item.campo)}</span></div>
        </div>
      </li>`).join('')}
    </ol>
    <p class="inves-hint">Eventos mais recentes no topo. O histórico registra alterações de campo, comentários,
      evidências e documentos.</p>
  </div>`;
}

export function detalheBodyHtml(detail, { operador = '' } = {}) {
  const evidencias = Array.isArray(detail.evidencias) ? detail.evidencias : [];
  const comentarios = Array.isArray(detail.comentarios) ? detail.comentarios : [];
  const documentos = Array.isArray(detail.documentos) ? detail.documentos : [];
  const avisos = (Array.isArray(detail.avisos) ? detail.avisos : []).filter((item) => item !== 'revalidacao_pendente');

  return `${avisos.length ? `<div class="avisos" role="note" aria-label="Avisos da API">${avisos
    .map((aviso) => {
      const local = AVISOS_INVESTIGACAO[aviso];
      const { label, raw } = local ? { label: local, raw: aviso } : avisoLabel(aviso);
      const code = label !== raw ? ` <span class="aviso-code mono">${escapeHtml(raw)}</span>` : '';
      return `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(label)}${code}</span></div>`;
    })
    .join('')}</div>` : ''}
  ${impactoHtml(detail)}

  <div class="grid grid-main-side inves-detail-grid">
    <div class="inves-detail-main">
      <section class="panel" id="inves-painel-dados" tabindex="-1" aria-labelledby="inves-titulo-dados">
        <div class="panel-head">
          <div class="panel-title" id="inves-titulo-dados">${icon('sliders', 'icon icon-sm')} Dados da investigação
            <span class="panel-sub">alterações registram histórico</span>
          </div>
        </div>
        <div class="panel-body">${edicaoHtml(detail)}</div>
      </section>

      <section class="panel inves-section" id="inves-painel-evidencias" tabindex="-1" aria-labelledby="inves-titulo-evidencias">
        <div class="panel-head">
          ${painelTitulo('layers', 'Evidências', `${evidencias.length} ${evidencias.length === 1 ? 'referência' : 'referências'}`, 'inves-titulo-evidencias')}
          <button type="button" class="btn btn-sm" data-abrir-evidencia>${icon('file', 'icon icon-sm')} Nova evidência</button>
        </div>
        ${evidenciasHtml(detail)}
      </section>

      <section class="panel inves-section" id="inves-painel-comentarios" tabindex="-1" aria-labelledby="inves-titulo-comentarios">
        <div class="panel-head">
          ${painelTitulo('activity', 'Comentários', `${comentarios.length} ${comentarios.length === 1 ? 'registrado' : 'registrados'}`, 'inves-titulo-comentarios')}
        </div>
        ${comentariosHtml(detail)}
      </section>

      <section class="panel inves-section" id="inves-painel-documentos" tabindex="-1" aria-labelledby="inves-titulo-documentos">
        <div class="panel-head">
          ${painelTitulo('file', 'Documentos', `${documentos.length} ${documentos.length === 1 ? 'registrado' : 'registrados'}`, 'inves-titulo-documentos')}
        </div>
        ${documentosHtml(detail)}
      </section>

      <section class="panel inves-section" id="inves-painel-historico" tabindex="-1" aria-labelledby="inves-titulo-historico">
        <div class="panel-head">
          ${painelTitulo('clock', 'Histórico', 'trilha de auditoria local', 'inves-titulo-historico')}
        </div>
        ${historicoHtml(detail)}
      </section>
    </div>

    <aside class="inves-detail-side">
      <section class="panel inves-summary" aria-labelledby="inves-titulo-situacao">
        <div class="panel-head">
          <div class="panel-title" id="inves-titulo-situacao">${icon('shield', 'icon icon-sm')} Situação</div>
        </div>
        <div class="panel-body">
          <div class="inves-tag-row">
            ${statusTagHtml(detail.status)}
            ${prioridadeTagHtml(detail.prioridade)}
            ${detail.revalidacao_pendente
    ? `<span class="badge badge-warn" title="Revalidação pendente; a conclusão não foi sobrescrita.">
        ${icon('alert', 'icon icon-xs')} ${nInt(detail.n_evidencias_impactadas)} ${Number(detail.n_evidencias_impactadas) === 1 ? 'evidência impactada' : 'evidências impactadas'}
      </span>`
    : '<span class="badge badge-ok">sem alteração pendente</span>'}
          </div>
          <dl class="metric-list inves-metrics">
            <div class="metric-item"><dt>Categoria</dt><dd>${escapeHtml(detail.categoria || '—')}</dd></div>
            <div class="metric-item"><dt>Responsável</dt><dd>${escapeHtml(detail.responsavel || '—')}</dd></div>
            <div class="metric-item"><dt>Criada em</dt><dd>${escapeHtml(dateTime(detail.created_at))}</dd></div>
            <div class="metric-item"><dt>Atualizada em</dt><dd>${escapeHtml(dateTime(detail.updated_at))}</dd></div>
            ${detail.archived_at ? `<div class="metric-item"><dt>Arquivada em</dt><dd>${escapeHtml(dateTime(detail.archived_at))}</dd></div>` : ''}
            <div class="metric-item"><dt>Evidências</dt><dd>${nInt(evidencias.length)}</dd></div>
            <div class="metric-item"><dt>Comentários</dt><dd>${nInt(comentarios.length)}</dd></div>
            <div class="metric-item"><dt>Documentos</dt><dd>${nInt(documentos.length)}</dd></div>
          </dl>

          <label class="inves-field inves-operador-field">Operador (opcional)
            <input data-operador maxlength="120" autocomplete="off" value="${escapeAttr(operador)}"
                   aria-describedby="inves-operador-help">
          </label>
          <p id="inves-operador-help" class="inves-hint">Atribui autor a edições, comentários e revalidações.
            O valor fica apenas na memória desta tela e não vai para URL ou armazenamento.</p>

          <div class="inves-dossie-block">
            <h3>${icon('download', 'icon icon-sm')} Dossiê de trabalho</h3>
            <p class="inves-hint">Exporta identificação, evidências, comentários, documentos, histórico e
              conclusões. Não é conclusão jurídica e deve ser revisado antes de uso externo. Use os botões
              de exportação no topo da página.</p>
            ${dossiePdfNoteHtml(detail)}
          </div>

          <div class="callout callout-neutral inves-limits">
            ${icon('info', 'icon icon-sm')}
            <span>Valor elevado, outlier ou possível extrapolação de teto <strong>não comprovam irregularidade</strong>.
              Ausência de registro não confirma desligamento. A conclusão é hipótese de trabalho do operador.</span>
          </div>
        </div>
      </section>
    </aside>
  </div>`;
}

/* --------------------------------------------------------------------------
   Drawer de criação
   -------------------------------------------------------------------------- */
function novaFormHtml(inicial = {}) {
  const dados = inicial && typeof inicial === 'object' ? inicial : {};
  const titulo = String(dados.titulo ?? '');
  const assunto = String(dados.assunto ?? '');
  const categoria = String(dados.categoria ?? '');
  const observacoes = String(dados.observacoes ?? '');
  return `<form class="inves-form" data-nova-form novalidate>
    <div class="inves-form-grid">
      <label class="inves-field inves-field-wide">Título *
        <input name="titulo" required maxlength="200" autocomplete="off" aria-describedby="inves-nova-help"
               value="${escapeAttr(titulo)}">
      </label>
      <label class="inves-field inves-field-wide">Assunto
        <input name="assunto" maxlength="300" autocomplete="off" value="${escapeAttr(assunto)}">
      </label>
      <label class="inves-field">Categoria *
        <input name="categoria" required maxlength="80" autocomplete="off"
               placeholder="Ex.: remuneração, contratação, diárias"
               value="${escapeAttr(categoria)}">
      </label>
      <label class="inves-field">Prioridade
        <select name="prioridade">${optionsHtml(PRIORIDADE_OPTIONS, 'media')}</select>
      </label>
      <label class="inves-field">Status inicial
        <select name="status">${optionsHtml(STATUS_OPTIONS, 'nova')}</select>
      </label>
      <label class="inves-field">Responsável
        <input name="responsavel" maxlength="120" autocomplete="off">
      </label>
      <label class="inves-field inves-field-wide">Observações
        <textarea name="observacoes" rows="5" maxlength="20000">${escapeHtml(observacoes)}</textarea>
      </label>
    </div>
    <p id="inves-nova-help" class="inves-hint">Registro operacional local. Para evidências, referencie
      competência, SHA-256 e linha de origem — não cole nome, matrícula ou contracheque.</p>
    <p class="inves-error" data-nova-erro role="alert" hidden></p>
    <div class="inves-form-actions">
      <button type="submit" class="btn btn-primary" data-nova-salvar>${icon('check', 'icon icon-sm')} Criar investigação</button>
      <button type="button" class="btn btn-ghost" data-nova-cancelar>Cancelar</button>
    </div>
  </form>`;
}

/**
 * Abre o drawer acessível de criação. `onCreated(detalhe)` é chamado após 201.
 * `inicial` pré-preenche título, assunto, categoria e observações (ex.: achado
 * da Central ou alerta). O conteúdo continua apenas na memória do formulário.
 */
export function openNovaInvestigacaoDrawer({ onCreated = null, inicial = null } = {}) {
  const preenchido = inicial && typeof inicial === 'object' ? inicial : {};
  const drawer = openDrawer({
    eyebrow: 'Investigação',
    title: 'Nova investigação',
    sub: 'Hipótese de trabalho, referências e conclusão ficam no banco operacional local',
    body: `<div data-nova-investigacao>${novaFormHtml(preenchido)}</div>`,
  });
  const region = drawer?.element?.querySelector('[data-nova-investigacao]');
  if (!region) return;

  const form = region.querySelector('[data-nova-form]');
  const erro = region.querySelector('[data-nova-erro]');
  const salvar = region.querySelector('[data-nova-salvar]');

  const mostrarErro = (message) => {
    if (!erro) return;
    if (message) {
      erro.textContent = message;
      erro.hidden = false;
    } else {
      erro.textContent = '';
      erro.hidden = true;
    }
  };

  const submit = async (event) => {
    event?.preventDefault?.();
    const fd = new FormData(form);
    const titulo = String(fd.get('titulo') ?? '').trim();
    const assunto = String(fd.get('assunto') ?? '').trim();
    const categoria = String(fd.get('categoria') ?? '').trim();
    const responsavel = String(fd.get('responsavel') ?? '').trim();
    const observacoes = String(fd.get('observacoes') ?? '').trim();

    if (!titulo) {
      mostrarErro('Informe um título para a investigação.');
      form?.querySelector('[name="titulo"]')?.focus();
      return;
    }
    if (titulo.length > 200) {
      mostrarErro('O título deve ter no máximo 200 caracteres.');
      return;
    }
    if (!categoria) {
      mostrarErro('Informe uma categoria (ex.: remuneração, contratação).');
      form?.querySelector('[name="categoria"]')?.focus();
      return;
    }
    if (categoria.length > 80) {
      mostrarErro('A categoria deve ter no máximo 80 caracteres.');
      return;
    }

    const payload = {
      titulo,
      assunto,
      categoria,
      prioridade: String(fd.get('prioridade') ?? 'media'),
      status: String(fd.get('status') ?? 'nova'),
      responsavel: responsavel || null,
      observacoes: observacoes || null,
    };

    mostrarErro('');
    setButtonBusy(salvar, true, 'Criando…');
    try {
      const detalhe = await api.criarInvestigacao(payload);
      closeDrawer();
      showToast(`Investigação #${detalhe.id} criada.`, { type: 'ok' });
      if (typeof onCreated === 'function') onCreated(detalhe);
    } catch (error) {
      mostrarErro(error?.message ?? 'Não foi possível criar a investigação.');
      setButtonBusy(salvar, false);
    }
  };

  form?.addEventListener('submit', submit);
  region.querySelector('[data-nova-cancelar]')?.addEventListener('click', () => closeDrawer());
  const tituloInput = region.querySelector('[name="titulo"]');
  tituloInput?.focus();
  if (tituloInput?.value) {
    try {
      const fim = tituloInput.value.length;
      tituloInput.setSelectionRange(fim, fim);
    } catch {
      /* seleção indisponível no ambiente */
    }
  }
}
