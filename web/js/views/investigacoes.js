/**
 * Investigações — lista, KPIs, filtros e detalhe (Fase 7).
 *
 * Regras de privacidade desta tela:
 * - somente o ID interno da investigação pode aparecer na URL (`#/investigacoes?id=1`);
 * - título, assunto, responsável, busca e qualquer conteúdo humano permanecem
 *   apenas na memória da página (nunca em localStorage/sessionStorage/logs);
 * - nenhum dado da folha é copiado para o módulo: evidências são referências
 *   (competência + SHA-256 + linha) conferidas contra o build publicado.
 */

import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  emptyStateHtml,
  errorStateHtml,
  filterContext,
  icon,
  kpi,
  loadingInlineHtml,
  pageHeader,
  setButtonBusy,
  showToast,
  skeletonHtml,
} from '../ui.js';
import {
  debounce,
  escapeAttr,
  escapeHtml,
  nInt,
} from '../utils.js';
import {
  PRIORIDADE_OPTIONS,
  STATUS_OPTIONS,
  detalheBodyHtml,
  dossieActionsHtml,
  listaItemHtml,
  openNovaInvestigacaoDrawer,
  prioridadeLabel,
  statusLabel,
} from '../components/investigacao.js';

const LIMITE_PAGINA = 20;

/**
 * Filtros da lista ficam só na memória do módulo. A busca pode conter nome ou
 * assunto e, por isso, nunca é escrita na URL ou no armazenamento do navegador.
 */
const listaState = {
  status: '',
  prioridade: '',
  busca: '',
  offset: 0,
};

function selectOptions(items, selected, { vazio = '' } = {}) {
  const inicial = vazio ? `<option value="">${escapeHtml(vazio)}</option>` : '';
  return inicial + items
    .map((item) => `<option value="${escapeAttr(item.value)}"${item.value === selected ? ' selected' : ''}>${escapeHtml(item.label)}</option>`)
    .join('');
}

function contaPorStatus(resumo, status) {
  const mapa = resumo?.por_status && typeof resumo.por_status === 'object' ? resumo.por_status : {};
  const valor = Number(mapa[status] ?? 0);
  return Number.isFinite(valor) ? valor : 0;
}

function temFiltrosAtivos() {
  return Boolean(listaState.status || listaState.prioridade || listaState.busca);
}

/* --------------------------------------------------------------------------
   Lista
   -------------------------------------------------------------------------- */
function renderLista({ el, filters }) {
  let disposed = false;
  let loadToken = 0;

  const backMethodology = `<a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`;
  const novaButton = `<button type="button" class="btn btn-primary btn-sm" data-nova>${icon('file', 'icon icon-sm')} Nova investigação</button>`;

  el.innerHTML = `${pageHeader({
    eyebrow: 'Investigação',
    title: 'Investigações',
    description: 'Registro operacional de hipóteses, evidências e conclusões humanas. A revalidação é explícita e não sobrescreve conclusões.',
    iconName: 'shield',
    actions: `${backMethodology}${novaButton}`,
  })}
  ${filterContext(filters, {
    note: 'Módulo operacional: competência, conjunto e área não recortam a lista nem o detalhe. Os filtros globais permanecem apenas para navegação entre módulos.',
  })}
  <div class="callout callout-neutral inves-privacy">
    ${icon('shield', 'icon icon-sm')}
    <span>Conteúdo de investigação é trabalho humano local. Nenhum título, assunto ou responsável vai para
      a URL, o armazenamento do navegador ou logs. Evidências são referências oficiais; o dossiê
      <strong>não é conclusão jurídica</strong>.</span>
  </div>
  <div class="grid grid-kpi inves-kpis" data-region="kpis" aria-busy="true">${skeletonHtml('cards')}</div>
  <p class="inves-hint inves-kpi-note">Os cartões por status usam a contagem global de
    <span class="mono">resumo.por_status</span>; a linha de resultados reflete os filtros aplicados.</p>
  <section class="panel inves-filters" aria-labelledby="inves-filtros-titulo">
    <div class="panel-head">
      <div class="panel-title" id="inves-filtros-titulo">${icon('search', 'icon icon-sm')} Filtros da lista
        <span class="panel-sub">status, prioridade e busca</span>
      </div>
    </div>
    <div class="panel-body">
      <form class="inves-filter-form" data-form-filtros role="search" novalidate>
        <label class="inves-field">Status
          <select data-filtro-status>${selectOptions(STATUS_OPTIONS, listaState.status, { vazio: 'Todos os status' })}</select>
        </label>
        <label class="inves-field">Prioridade
          <select data-filtro-prioridade>${selectOptions(PRIORIDADE_OPTIONS, listaState.prioridade, { vazio: 'Todas as prioridades' })}</select>
        </label>
        <label class="inves-field inves-field-grow">Busca
          <input type="search" data-filtro-busca maxlength="120" autocomplete="off"
                 value="${escapeAttr(listaState.busca)}"
                 placeholder="Título, assunto ou responsável"
                 aria-describedby="inves-busca-help">
        </label>
        <div class="inves-filter-actions">
          <button type="submit" class="btn btn-primary btn-sm">${icon('search', 'icon icon-sm')} Aplicar</button>
          <button type="button" class="btn btn-ghost btn-sm" data-limpar-filtros>${icon('close', 'icon icon-sm')} Limpar</button>
        </div>
      </form>
      <p id="inves-busca-help" class="inves-hint">A busca textual não é gravada na URL nem no armazenamento do
        navegador. Ao abrir uma investigação, o hash leva apenas o ID interno (além dos filtros globais).</p>
    </div>
  </section>
  <div data-region="impactos"></div>
  <section class="panel inves-results" aria-labelledby="inves-resultados-titulo">
    <div class="panel-head">
      <div class="panel-title" id="inves-resultados-titulo">${icon('layers', 'icon icon-sm')} Investigações
        <span class="panel-sub">ordenadas por status e atualização</span>
      </div>
    </div>
    <div data-region="resultados"></div>
  </section>`;

  const kpisRegion = el.querySelector('[data-region="kpis"]');
  const impactosRegion = el.querySelector('[data-region="impactos"]');
  const results = el.querySelector('[data-region="resultados"]');
  const form = el.querySelector('[data-form-filtros]');
  const statusSelect = el.querySelector('[data-filtro-status]');
  const prioridadeSelect = el.querySelector('[data-filtro-prioridade]');
  const buscaInput = el.querySelector('[data-filtro-busca]');

  const abrirNova = () => {
    openNovaInvestigacaoDrawer({
      onCreated: (detalhe) => {
        window.location.hash = routeHref('investigacoes', `id=${detalhe.id}`);
      },
    });
  };

  const renderKpis = (lista) => {
    const resumo = lista?.resumo ?? {};
    const mapa = resumo?.por_status && typeof resumo.por_status === 'object' ? resumo.por_status : {};
    const global = Object.values(mapa).reduce((total, valor) => {
      const numero = Number(valor);
      return total + (Number.isFinite(numero) ? numero : 0);
    }, 0);
    const aguardandoDoc = contaPorStatus(resumo, 'aguardando_documentacao');
    const aguardandoVal = contaPorStatus(resumo, 'aguardando_validacao');
    const aguardando = aguardandoDoc + aguardandoVal;
    const totalFiltrado = Number(lista?.total ?? 0);
    kpisRegion.setAttribute('aria-busy', 'false');
    kpisRegion.innerHTML = `
      ${kpi({
    label: 'Total',
    iconName: 'layers',
    value: nInt(global),
    sub: 'investigações registradas na base local',
    foot: temFiltrosAtivos() ? `<span class="chip chip-muted">no filtro: ${nInt(totalFiltrado)}</span>` : '',
  })}
      ${kpi({
    label: 'Novas',
    iconName: 'file',
    value: nInt(contaPorStatus(resumo, 'nova')),
    sub: 'status nova',
  })}
      ${kpi({
    label: 'Em análise',
    iconName: 'activity',
    value: nInt(contaPorStatus(resumo, 'em_analise')),
    sub: 'status em análise',
  })}
      ${kpi({
    label: 'Aguardando',
    iconName: 'clock',
    value: nInt(aguardando),
    sub: `documentação ${nInt(aguardandoDoc)} · validação ${nInt(aguardandoVal)}`,
    foot: aguardando > 0 ? '<span class="chip chip-warn">exige acompanhamento</span>' : '',
  })}
      ${kpi({
    label: 'Concluídas',
    iconName: 'check',
    value: nInt(contaPorStatus(resumo, 'concluida')),
    sub: 'status concluída',
    foot: `<span class="chip chip-muted">${nInt(contaPorStatus(resumo, 'arquivada'))} arquivadas</span>`,
  })}`;
  };

  const renderImpactos = (impactos) => {
    if (impactos && impactos.__erro) {
      impactosRegion.innerHTML = `<div class="callout callout-neutral inves-impact-offline">
        ${icon('alert', 'icon icon-sm')}
        <span>Não foi possível verificar impactos de revalidação agora. A lista abaixo continua válida;
          tente novamente mais tarde.</span>
      </div>`;
      return;
    }
    const avisos = Array.isArray(impactos?.avisos) ? impactos.avisos : [];
    const baseIndisponivel = avisos.includes('base_sem_tabelas');
    const notaBase = baseIndisponivel
      ? `<div class="callout callout-neutral inves-impact-offline" role="note">
        ${icon('info', 'icon icon-sm')}
        <span>Base de ingestão/ETL indisponível: o SHA atual não pôde ser conferido agora.
          Nenhuma alteração é inferida e nenhuma conclusão foi sobrescrita. O detalhe de cada
          investigação registra o aviso.</span>
      </div>`
      : '';
    const itens = Array.isArray(impactos?.itens) ? impactos.itens : [];
    const total = Number(impactos?.total_evidencias ?? 0);
    if (!itens.length || total <= 0) {
      impactosRegion.innerHTML = notaBase;
      return;
    }
    impactosRegion.innerHTML = `${notaBase}<div class="callout callout-warn inves-impact" role="note">
      ${icon('alert', 'icon icon-sm')}
      <div>
        <strong>${nInt(itens.length)} ${Number(itens.length) === 1 ? 'investigação tem' : 'investigações têm'}
          ${nInt(total)} ${Number(total) === 1 ? 'evidência impactada' : 'evidências impactadas'}.</strong>
        <p>O arquivo publicado mudou ou não está mais disponível. As conclusões <strong>não foram
          sobrescritas</strong>; a revalidação é uma ação explícita no detalhe de cada investigação.</p>
        <ul class="inves-impact-list">
          ${itens.map((item) => `<li>
            <a href="${escapeAttr(routeHref('investigacoes', `id=${item.investigacao_id}`))}">#${nInt(item.investigacao_id)} ${escapeHtml(item.titulo)}</a>
            <span class="inves-hint">${nInt(item.evidencias?.length ?? 0)} ${Number(item.evidencias?.length ?? 0) === 1 ? 'evidência' : 'evidências'}</span>
          </li>`).join('')}
        </ul>
      </div>
    </div>`;
  };

  const renderVazio = () => {
    const comFiltro = temFiltrosAtivos();
    return emptyStateHtml({
      title: comFiltro ? 'Nenhuma investigação com esses filtros' : 'Nenhuma investigação registrada',
      detail: comFiltro
        ? 'Ajuste ou limpe os filtros para ver outros registros. A busca cobre título, assunto e responsável.'
        : 'Registre uma hipótese de trabalho, referências oficiais e conclusões. O módulo não copia linhas da folha.',
      hint: 'Investigações, evidências e conclusões são trabalho humano local. Valor elevado ou outlier não comprova irregularidade.',
      iconName: 'shield',
      actions: comFiltro
        ? `<button type="button" class="btn btn-sm" data-limpar-filtros>${icon('close', 'icon icon-sm')} Limpar filtros</button>`
        : `<button type="button" class="btn btn-primary btn-sm" data-nova>${icon('file', 'icon icon-sm')} Nova investigação</button>`,
    });
  };

  const renderListaResultados = (lista) => {
    const itens = Array.isArray(lista?.itens) ? lista.itens : [];
    const total = Number(lista?.total ?? 0);
    const limit = Number(lista?.limit ?? LIMITE_PAGINA);
    const offset = Number(lista?.offset ?? listaState.offset);
    const primeiro = total ? offset + 1 : 0;
    const ultimo = Math.min(offset + itens.length, total);
    const paginaAtual = Math.floor(offset / limit) + 1;
    const paginas = Math.max(1, Math.ceil(total / limit));
    const ativos = [
      listaState.status ? `Status: ${statusLabel(listaState.status)}` : '',
      listaState.prioridade ? `Prioridade: ${prioridadeLabel(listaState.prioridade)}` : '',
      listaState.busca ? 'Busca textual ativa' : '',
    ].filter(Boolean);

    results.innerHTML = `<div class="inves-list-meta" role="status" aria-live="polite">
      <span>${total ? `Exibindo ${nInt(primeiro)}–${nInt(ultimo)} de ${nInt(total)}` : 'Nenhum registro'}</span>
      ${ativos.length ? `<span class="inves-active-filters">${ativos.map((texto) => `<span class="chip chip-muted">${escapeHtml(texto)}</span>`).join('')}</span>` : ''}
    </div>
    ${itens.length
    ? `<div class="inves-list">${itens.map((item) => listaItemHtml(item)).join('')}</div>`
    : renderVazio()}
    ${total > limit ? `<div class="pager inves-pager">
      <span class="pager-info">Página ${nInt(paginaAtual)} de ${nInt(paginas)} · ${nInt(limit)} por página</span>
      <div class="pager-buttons">
        <button type="button" class="btn btn-sm" data-pagina="anterior"${offset <= 0 ? ' disabled' : ''}>
          ${icon('chevron-left', 'icon icon-sm')} Anterior
        </button>
        <button type="button" class="btn btn-sm" data-pagina="proxima"${offset + limit >= total ? ' disabled' : ''}>
          Próxima ${icon('chevron-right', 'icon icon-sm')}
        </button>
      </div>
    </div>` : ''}`;
  };

  const load = async () => {
    const token = ++loadToken;
    results.setAttribute('aria-busy', 'true');
    results.innerHTML = loadingInlineHtml('Consultando investigações na API local…');
    const parametros = {
      status: listaState.status || undefined,
      prioridade: listaState.prioridade || undefined,
      busca: listaState.busca.trim() || undefined,
      limit: LIMITE_PAGINA,
      offset: listaState.offset,
    };
    try {
      const lista = await api.getInvestigacoes(parametros);
      if (disposed || token !== loadToken) return;

      const total = Number(lista?.total ?? 0);
      if (!lista?.itens?.length && listaState.offset > 0 && total > 0) {
        listaState.offset = Math.max(0, Math.floor((total - 1) / LIMITE_PAGINA) * LIMITE_PAGINA);
        load();
        return;
      }

      renderKpis(lista);
      renderListaResultados(lista);
      results.removeAttribute('aria-busy');
    } catch (error) {
      if (disposed || token !== loadToken) return;
      results.removeAttribute('aria-busy');
      kpisRegion.setAttribute('aria-busy', 'false');
      kpisRegion.innerHTML = '';
      results.innerHTML = `<div role="alert">${errorStateHtml(error, { retry: true })}</div>`;
      results.querySelector('[data-retry]')?.addEventListener('click', load);
    }
  };

  // O painel de impactos é global (não depende dos filtros da lista) e é
  // carregado uma vez, sem atrasar a listagem principal.
  let impactosEmAndamento = false;
  const carregarImpactos = async () => {
    if (impactosEmAndamento) return;
    impactosEmAndamento = true;
    try {
      const impactos = await api.getImpactosInvestigacoes();
      if (!disposed) renderImpactos(impactos);
    } catch (error) {
      if (!disposed) renderImpactos({ __erro: error });
    } finally {
      impactosEmAndamento = false;
    }
  };

  const aplicarFiltros = () => {
    listaState.status = statusSelect?.value ?? '';
    listaState.prioridade = prioridadeSelect?.value ?? '';
    listaState.busca = buscaInput?.value ?? '';
    listaState.offset = 0;
    load();
  };

  form?.addEventListener('submit', (event) => {
    event.preventDefault();
    aplicarFiltros();
  });
  statusSelect?.addEventListener('change', aplicarFiltros);
  prioridadeSelect?.addEventListener('change', aplicarFiltros);

  const limpar = () => {
    listaState.status = '';
    listaState.prioridade = '';
    listaState.busca = '';
    listaState.offset = 0;
    if (statusSelect) statusSelect.value = '';
    if (prioridadeSelect) prioridadeSelect.value = '';
    if (buscaInput) buscaInput.value = '';
    load();
    buscaInput?.focus();
  };

  el.querySelector('[data-nova]')?.addEventListener('click', abrirNova);

  results.addEventListener('click', (event) => {
    const nova = event.target.closest('[data-nova]');
    if (nova) {
      event.preventDefault();
      abrirNova();
      return;
    }
    const limparBtn = event.target.closest('[data-limpar-filtros]');
    if (limparBtn) {
      event.preventDefault();
      limpar();
      return;
    }
    const pagina = event.target.closest('[data-pagina]');
    if (pagina) {
      event.preventDefault();
      if (pagina.disabled) return;
      listaState.offset = pagina.dataset.pagina === 'proxima'
        ? listaState.offset + LIMITE_PAGINA
        : Math.max(0, listaState.offset - LIMITE_PAGINA);
      load();
    }
  });

  load();
  carregarImpactos();

  return () => {
    disposed = true;
    loadToken += 1;
  };
}

/* --------------------------------------------------------------------------
   Detalhe
   -------------------------------------------------------------------------- */
function mostrarErroFormulario(elemento, mensagem) {
  if (!elemento) return;
  if (mensagem) {
    elemento.textContent = mensagem;
    elemento.hidden = false;
  } else {
    elemento.textContent = '';
    elemento.hidden = true;
  }
}

function renderDetalhe({ el, filters, id }) {
  let disposed = false;
  let loadToken = 0;
  let detalheAtual = null;
  let operador = '';

  const voltarHref = routeHref('investigacoes');

  const focarPainel = (selector) => {
    const painel = el.querySelector(selector);
    if (!painel) return;
    try { painel.focus({ preventScroll: true }); } catch { /* ignore */ }
    try { painel.scrollIntoView({ block: 'start' }); } catch { /* ignore */ }
  };

  const renderErro = (error) => {
    const naoEncontrada = error?.status === 404;
    el.innerHTML = `${pageHeader({
      eyebrow: 'Investigação',
      title: naoEncontrada ? 'Investigação não encontrada' : 'Não foi possível abrir a investigação',
      description: naoEncontrada
        ? `O ID #${id} não existe no banco operacional local.`
        : 'A interface não alterou nenhum registro. Verifique a API local e tente novamente.',
      iconName: 'shield',
      actions: `<a class="btn btn-sm" href="${escapeAttr(voltarHref)}">${icon('chevron-left', 'icon icon-sm')} Voltar à lista</a>`,
    })}<section class="panel"${naoEncontrada ? '' : ' role="alert"'}>${naoEncontrada
      ? emptyStateHtml({
        title: 'Registro ausente',
        detail: 'A investigação pode ter sido removida manualmente do banco operacional. Nenhum dado fictício é exibido.',
        hint: 'A URL não carrega título nem conteúdo: apenas o ID interno (e os filtros globais).',
        iconName: 'search',
        actions: `<a class="btn btn-sm" href="${escapeAttr(voltarHref)}">${icon('chevron-left', 'icon icon-sm')} Voltar à lista</a>`,
      })
      : errorStateHtml(error, { retry: true })}</section>`;
    document.title = 'Investigação indisponível · Rio Transparência';
    if (!naoEncontrada) {
      el.querySelector('[data-retry]')?.addEventListener('click', () => carregar({ initial: true }));
    }
  };

  const bindDetalhe = (detalhe) => {
    detalheAtual = detalhe;
    const body = el.querySelector('[data-region="detalhe-body"]');
    if (!body) return;

    const operadorInput = body.querySelector('[data-operador]');
    operadorInput?.addEventListener('input', () => {
      operador = operadorInput.value;
    });
    const getOperador = () => (operadorInput?.value ?? '').trim() || null;

    body.querySelector('[data-ir-evidencias]')?.addEventListener('click', () => {
      focarPainel('#inves-painel-evidencias');
    });

    body.querySelector('[data-abrir-evidencia]')?.addEventListener('click', () => {
      const detalhes = body.querySelector('.inves-form-details');
      if (!detalhes) return;
      detalhes.open = true;
      try { detalhes.scrollIntoView({ block: 'nearest' }); } catch { /* ignore */ }
      detalhes.querySelector('[name="titulo"]')?.focus();
    });

    /* --------------------------------------------------------------- edição */
    const formEdicao = body.querySelector('[data-form-edicao]');
    formEdicao?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const erro = body.querySelector('[data-erro-edicao]');
      const nota = body.querySelector('[data-edicao-nota]');
      const salvar = formEdicao.querySelector('[data-salvar-edicao]');
      const fd = new FormData(formEdicao);
      const proximo = {
        status: String(fd.get('status') ?? ''),
        prioridade: String(fd.get('prioridade') ?? ''),
        responsavel: String(fd.get('responsavel') ?? '').trim(),
        categoria: String(fd.get('categoria') ?? '').trim(),
        assunto: String(fd.get('assunto') ?? '').trim(),
        observacoes: String(fd.get('observacoes') ?? '').trim(),
        conclusoes: String(fd.get('conclusoes') ?? '').trim(),
      };
      if (!proximo.categoria) {
        mostrarErroFormulario(erro, 'Informe uma categoria para a investigação.');
        formEdicao.querySelector('[name="categoria"]')?.focus();
        return;
      }
      if (!STATUS_OPTIONS.some((item) => item.value === proximo.status)) {
        mostrarErroFormulario(erro, 'Selecione um status válido.');
        return;
      }
      if (!PRIORIDADE_OPTIONS.some((item) => item.value === proximo.prioridade)) {
        mostrarErroFormulario(erro, 'Selecione uma prioridade válida.');
        return;
      }

      const atual = {
        status: detalhe.status,
        prioridade: detalhe.prioridade,
        responsavel: (detalhe.responsavel ?? '').trim(),
        categoria: detalhe.categoria ?? '',
        assunto: detalhe.assunto ?? '',
        observacoes: detalhe.observacoes ?? '',
        conclusoes: detalhe.conclusoes ?? '',
      };
      const payload = {};
      for (const campo of Object.keys(proximo)) {
        if (proximo[campo] !== atual[campo]) payload[campo] = proximo[campo];
      }
      for (const campo of ['responsavel', 'observacoes', 'conclusoes']) {
        if (campo in payload && payload[campo] === '') payload[campo] = null;
      }
      if (!Object.keys(payload).length) {
        mostrarErroFormulario(erro, '');
        if (nota) nota.textContent = 'Nenhuma alteração para salvar.';
        return;
      }
      mostrarErroFormulario(erro, '');
      if (nota) nota.textContent = '';
      setButtonBusy(salvar, true, 'Salvando…');
      try {
        await api.atualizarInvestigacao(detalhe.id, payload, { autor: getOperador() });
        showToast('Investigação atualizada. O histórico registrou as mudanças.', { type: 'ok' });
        await carregar({ focusSelector: '#inves-painel-dados' });
      } catch (error) {
        mostrarErroFormulario(erro, error?.message ?? 'Não foi possível salvar as alterações.');
        setButtonBusy(salvar, false);
      }
    });

    /* ------------------------------------------------------------ evidências */
    const formEvidencia = body.querySelector('[data-form-evidencia]');

    // Consulta o SHA do build publicado quando a competência é informada.
    // Ajuda a registrar evidência revalidável sem copiar qualquer linha da folha.
    if (formEvidencia) {
      const campoCompetencia = formEvidencia.querySelector('[name="competencia"]');
      const campoSha = formEvidencia.querySelector('[name="arquivo_sha256"]');
      const lookup = formEvidencia.querySelector('[data-sha-lookup]');
      let lookupToken = 0;
      let ultimaCompetencia = '';
      let shaAtual = '';

      const limparLookup = () => {
        lookupToken += 1;
        ultimaCompetencia = '';
        shaAtual = '';
        if (!lookup) return;
        lookup.hidden = true;
        lookup.innerHTML = '';
      };

      const consultarSha = async (valor) => {
        if (!lookup || !lookup.isConnected) return;
        const competencia = String(valor ?? '').trim();
        if (!/^\d{6}$/.test(competencia)) {
          limparLookup();
          return;
        }
        if (competencia === ultimaCompetencia) return;
        ultimaCompetencia = competencia;
        shaAtual = '';
        const token = ++lookupToken;
        lookup.hidden = false;
        lookup.innerHTML = `<span class="inves-hint">${icon('clock', 'icon icon-xs')} Consultando SHA atual de <span class="mono">${escapeHtml(competencia)}</span>…</span>`;
        try {
          const meta = await api.getInvestigacaoShaAtual(competencia);
          if (token !== lookupToken || !lookup.isConnected) return;
          const sha = meta?.sha_atual ? String(meta.sha_atual) : '';
          const aviso = meta?.aviso ? String(meta.aviso) : '';
          const disponivel = meta?.disponivel === true;
          if (!disponivel || !/^[a-fA-F0-9]{64}$/.test(sha)) {
            ultimaCompetencia = '';
            let motivo = 'SHA atual indisponível';
            if (aviso === 'base_sem_tabelas') {
              motivo = 'Base indisponível — não foi possível conferir o SHA agora';
            } else if (aviso === 'sem_build_publicado') {
              motivo = 'Sem build publicado para esta competência';
            }
            const codigo = aviso ? ` <span class="aviso-code mono">${escapeHtml(aviso)}</span>` : '';
            lookup.innerHTML = `<span class="inves-hint">${icon('alert', 'icon icon-xs')} ${escapeHtml(motivo)}.${codigo} Preencha o campo manualmente.</span>`;
            return;
          }
          shaAtual = sha;
          const build = meta?.build_run_id ? String(meta.build_run_id) : '';
          lookup.innerHTML = `<span class="inves-sha-current">SHA atual do build:
              <span class="mono" title="${escapeAttr(build ? `build ${build}` : sha)}">${escapeHtml(sha)}</span></span>
            <button type="button" class="btn btn-sm" data-usar-sha>${icon('check', 'icon icon-sm')} Usar SHA atual</button>`;
        } catch (error) {
          if (token !== lookupToken || !lookup.isConnected) return;
          ultimaCompetencia = '';
          const motivo = error?.status === 404
            ? 'competência não encontrada na base local'
            : 'consulta indisponível';
          lookup.innerHTML = `<span class="inves-hint">${icon('info', 'icon icon-xs')} Não foi possível obter o SHA atual (${escapeHtml(motivo)}). Preencha manualmente se necessário.</span>`;
        }
      };

      campoCompetencia?.addEventListener('input', debounce(() => consultarSha(campoCompetencia.value), 400));
      campoCompetencia?.addEventListener('blur', () => consultarSha(campoCompetencia.value));
      lookup?.addEventListener('click', (event) => {
        const usar = event.target.closest('[data-usar-sha]');
        if (!usar || !shaAtual) return;
        event.preventDefault();
        if (campoSha) {
          campoSha.value = shaAtual;
          campoSha.focus();
        }
        mostrarErroFormulario(formEvidencia.querySelector('[data-erro-evidencia]'), '');
        showToast('SHA atual aplicado ao campo de evidência.', { type: 'ok', timeout: 3500 });
      });
    }

    formEvidencia?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const erro = formEvidencia.querySelector('[data-erro-evidencia]');
      const botao = formEvidencia.querySelector('button[type="submit"]');
      const fd = new FormData(formEvidencia);
      const titulo = String(fd.get('titulo') ?? '').trim();
      const competencia = String(fd.get('competencia') ?? '').trim();
      const sha = String(fd.get('arquivo_sha256') ?? '').trim();
      const sourceLineRaw = String(fd.get('source_line') ?? '').trim();
      const valorRaw = String(fd.get('valor_observado') ?? '').trim().replace(',', '.');

      if (!titulo) {
        mostrarErroFormulario(erro, 'Informe o título da evidência.');
        formEvidencia.querySelector('[name="titulo"]')?.focus();
        return;
      }
      if (competencia && !/^\d{6}$/.test(competencia)) {
        mostrarErroFormulario(erro, 'A competência deve seguir AAAAMM (por exemplo, 202610).');
        formEvidencia.querySelector('[name="competencia"]')?.focus();
        return;
      }
      if (sha && !/^[a-fA-F0-9]{64}$/.test(sha)) {
        mostrarErroFormulario(erro, 'O SHA-256 deve ter 64 caracteres hexadecimais.');
        formEvidencia.querySelector('[name="arquivo_sha256"]')?.focus();
        return;
      }
      let sourceLine;
      if (sourceLineRaw) {
        sourceLine = Number(sourceLineRaw);
        if (!Number.isInteger(sourceLine) || sourceLine < 1) {
          mostrarErroFormulario(erro, 'A linha de origem deve ser um inteiro positivo.');
          formEvidencia.querySelector('[name="source_line"]')?.focus();
          return;
        }
      }
      if (valorRaw && !/^-?\d+(\.\d{1,2})?$/.test(valorRaw)) {
        mostrarErroFormulario(erro, 'O valor observado deve ser decimal com até 2 casas (ex.: 1234.56).');
        formEvidencia.querySelector('[name="valor_observado"]')?.focus();
        return;
      }

      const payload = { titulo };
      const opcionais = {
        competencia,
        arquivo_sha256: sha ? sha.toLowerCase() : '',
        source_line: sourceLine,
        etl_run_id: String(fd.get('etl_run_id') ?? '').trim(),
        criterio: String(fd.get('criterio') ?? '').trim(),
        resultado: String(fd.get('resultado') ?? '').trim(),
        valor_observado: valorRaw,
        coletado_em: String(fd.get('coletado_em') ?? '').trim(),
        base_versao: String(fd.get('base_versao') ?? '').trim(),
      };
      for (const [campo, valor] of Object.entries(opcionais)) {
        if (valor !== undefined && valor !== null && valor !== '') payload[campo] = valor;
      }

      mostrarErroFormulario(erro, '');
      setButtonBusy(botao, true, 'Registrando…');
      try {
        await api.adicionarEvidencia(detalhe.id, payload, { autor: getOperador() });
        showToast('Evidência registrada. Ela referencia o arquivo e a linha oficiais.', { type: 'ok' });
        await carregar({ focusSelector: '#inves-painel-evidencias' });
      } catch (error) {
        mostrarErroFormulario(erro, error?.message ?? 'Não foi possível registrar a evidência.');
        setButtonBusy(botao, false);
      }
    });

    body.addEventListener('click', async (event) => {
      const botao = event.target.closest('[data-revalidar]');
      if (!botao) return;
      event.preventDefault();
      const evidenciaId = Number(botao.dataset.revalidar);
      if (!Number.isInteger(evidenciaId) || evidenciaId <= 0) return;
      const erro = body.querySelector('[data-erro-revalidacao]');
      mostrarErroFormulario(erro, '');
      setButtonBusy(botao, true, 'Revalidando…');
      try {
        await api.revalidarEvidencia(detalhe.id, evidenciaId, { autor: getOperador() });
        showToast('Evidência revalidada contra o build publicado. A conclusão não foi alterada.', { type: 'ok' });
        await carregar({ focusSelector: '#inves-painel-evidencias' });
      } catch (error) {
        mostrarErroFormulario(erro, error?.message ?? 'Não foi possível revalidar a evidência.');
        setButtonBusy(botao, false);
      }
    });

    /* ------------------------------------------------------------ comentários */
    const formComentario = body.querySelector('[data-form-comentario]');
    formComentario?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const erro = formComentario.querySelector('[data-erro-comentario]');
      const botao = formComentario.querySelector('button[type="submit"]');
      const texto = String(new FormData(formComentario).get('texto') ?? '').trim();
      if (!texto) {
        mostrarErroFormulario(erro, 'Escreva um comentário antes de enviar.');
        formComentario.querySelector('[name="texto"]')?.focus();
        return;
      }
      mostrarErroFormulario(erro, '');
      setButtonBusy(botao, true, 'Enviando…');
      try {
        await api.comentarInvestigacao(detalhe.id, { texto, autor: getOperador() });
        showToast('Comentário registrado no histórico de trabalho.', { type: 'ok' });
        await carregar({ focusSelector: '#inves-painel-comentarios' });
      } catch (error) {
        mostrarErroFormulario(erro, error?.message ?? 'Não foi possível registrar o comentário.');
        setButtonBusy(botao, false);
      }
    });

    /* -------------------------------------------------------------- documentos */
    const formDocumento = body.querySelector('[data-form-documento]');
    formDocumento?.addEventListener('submit', async (event) => {
      event.preventDefault();
      const erro = formDocumento.querySelector('[data-erro-documento]');
      const botao = formDocumento.querySelector('button[type="submit"]');
      const fd = new FormData(formDocumento);
      const titulo = String(fd.get('titulo') ?? '').trim();
      const caminho = String(fd.get('caminho') ?? '').trim().replaceAll('\\', '/');
      const sha = String(fd.get('sha256') ?? '').trim();
      const descricao = String(fd.get('descricao') ?? '').trim();

      if (!titulo) {
        mostrarErroFormulario(erro, 'Informe o título do documento.');
        formDocumento.querySelector('[name="titulo"]')?.focus();
        return;
      }
      if (!caminho) {
        mostrarErroFormulario(erro, 'Informe o caminho relativo do documento.');
        formDocumento.querySelector('[name="caminho"]')?.focus();
        return;
      }
      if (caminho.startsWith('/') || /^[A-Za-z]:/.test(caminho) || caminho.split('/').includes('..')) {
        mostrarErroFormulario(erro, 'Use caminho relativo, sem unidade de disco, barra inicial ou "..".');
        formDocumento.querySelector('[name="caminho"]')?.focus();
        return;
      }
      if (sha && !/^[a-fA-F0-9]{64}$/.test(sha)) {
        mostrarErroFormulario(erro, 'O SHA-256 deve ter 64 caracteres hexadecimais.');
        formDocumento.querySelector('[name="sha256"]')?.focus();
        return;
      }

      const payload = { titulo, caminho };
      if (sha) payload.sha256 = sha.toLowerCase();
      if (descricao) payload.descricao = descricao;

      mostrarErroFormulario(erro, '');
      setButtonBusy(botao, true, 'Registrando…');
      try {
        await api.adicionarDocumento(detalhe.id, payload);
        showToast('Documento registrado. O arquivo não foi copiado para a investigação.', { type: 'ok' });
        await carregar({ focusSelector: '#inves-painel-documentos' });
      } catch (error) {
        mostrarErroFormulario(erro, error?.message ?? 'Não foi possível registrar o documento.');
        setButtonBusy(botao, false);
      }
    });
  };

  const render = (detalhe) => {
    detalheAtual = detalhe;
    const actions = `<a class="btn btn-sm" href="${escapeAttr(voltarHref)}">${icon('chevron-left', 'icon icon-sm')} Voltar</a>
      ${dossieActionsHtml(detalhe)}`;
    el.innerHTML = `${pageHeader({
      eyebrow: `Investigação #${detalhe.id}`,
      title: detalhe.titulo || 'Investigação sem título',
      description: detalhe.assunto || 'Registro operacional local de hipóteses, evidências e conclusões humanas.',
      iconName: 'shield',
      actions,
    })}
    ${filterContext(filters, {
      note: 'Módulo operacional: competência, conjunto e área não recortam esta investigação. A URL leva apenas o ID interno, além dos filtros globais.',
    })}
    <div data-region="detalhe-body">${detalheBodyHtml(detalhe, { operador })}</div>`;
    // O título da aba não repete conteúdo humano: apenas o ID interno.
    document.title = `Investigação #${detalhe.id} · Rio Transparência`;
    bindDetalhe(detalhe);
  };

  const carregar = async ({ initial = false, focusSelector = '' } = {}) => {
    const token = ++loadToken;
    const operadorDom = el.querySelector('[data-operador]');
    if (operadorDom) operador = operadorDom.value;
    if (initial) {
      el.innerHTML = `${pageHeader({
        eyebrow: 'Investigação',
        title: 'Carregando investigação',
        description: 'Consultando o registro operacional local…',
        iconName: 'shield',
        actions: `<a class="btn btn-sm" href="${escapeAttr(voltarHref)}">${icon('chevron-left', 'icon icon-sm')} Voltar</a>`,
      })}<section class="panel"><div class="panel-body">${loadingInlineHtml('Lendo investigação, evidências e histórico…')}</div></section>`;
    }
    try {
      const detalhe = await api.getInvestigacao(id);
      if (disposed || token !== loadToken) return;
      render(detalhe);
      if (focusSelector) focarPainel(focusSelector);
    } catch (error) {
      if (disposed || token !== loadToken) return;
      if (initial || !detalheAtual || error?.status === 404) {
        renderErro(error);
      } else {
        showToast(
          'A ação foi concluída, mas a tela não pôde ser atualizada. Recarregue ou volte à lista.',
          { type: 'warn' },
        );
      }
    }
  };

  carregar({ initial: true });

  return () => {
    disposed = true;
    loadToken += 1;
  };
}

/* --------------------------------------------------------------------------
   Entrada
   -------------------------------------------------------------------------- */
export function render(ctx) {
  const { el, filters, params } = ctx;
  const rawId = params?.get?.('id') ?? '';
  const id = Number.parseInt(rawId, 10);
  if (rawId && Number.isInteger(id) && id > 0) {
    return renderDetalhe({ el, filters, id });
  }
  return renderLista({ el, filters });
}
