/**
 * Monitoramento — fonte, institucional, favoritos/individual, alertas e regras.
 *
 * Decisões de privacidade:
 * - matrícula favorita é dado pessoal local: a tela não a coloca na URL, no
 *   armazenamento do navegador, em logs ou no console e a exibe mascarada;
 * - busca, rótulos e alvos digitados ficam apenas na memória do formulário;
 * - nenhum indicador é recalculado no navegador: somas, variações e
 *   participações vêm prontas da API local.
 */

import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  avisosHtml,
  badgeHttp,
  createAsyncPanel,
  emptyStateHtml,
  errorStateHtml,
  filterContext,
  icon,
  kpi,
  loadingInlineHtml,
  pageHeader,
  setButtonBusy,
  showToast,
} from '../ui.js';
import {
  competenciaLabel,
  competenciaRange,
  dateTime,
  escapeAttr,
  escapeHtml,
  money,
  monthRangeOptions,
  nInt,
  pct,
  pctPoints,
  truncate,
} from '../utils.js';
import {
  camposRegraHtml,
  favoritoTipoBadgeHtml,
  favoritoTipoMeta,
  maskAlvo,
  regraCampos,
  statusAlertaBadgeHtml,
  severidadeBadgeHtml,
  severidadeMeta,
  variacaoBadgeHtml,
} from '../components/monitoramento.js';
import { openNovaInvestigacaoDrawer } from '../components/investigacao.js';

const TABS = [
  { id: 'fonte', label: 'Fonte', iconName: 'database' },
  { id: 'institucional', label: 'Institucional', iconName: 'layers' },
  { id: 'individual', label: 'Favoritos e individual', iconName: 'users' },
  { id: 'alertas', label: 'Alertas', iconName: 'alert' },
  { id: 'regras', label: 'Regras', iconName: 'sliders' },
];

const ALERTA_LIMITE = 50;
const LIMITES_TABELA = ['25', '50', '100', 'todos'];

const AVISOS_SEM_INFO = new Set(['nenhum_favorito', 'sem_orgaos', 'nenhum_alerta']);

const AVISO_QUALIDADE = {
  inspecao_ausente: 'Sem inspeção registrada',
  integrity_ok_false: 'Inspeção com falha de integridade',
};

const AVISO_INDIVIDUAL = {
  matricula_sem_registro: 'Sem registro na base para esta matrícula.',
  orgao_sem_dados: 'Órgão sem dados na competência mais recente.',
};

/** Estado apenas em memória. Nunca contém alvo, rótulo ou busca. */
const monitorState = {
  tab: 'fonte',
  institucionalCompetencia: '',
  institucionalOrdem: 'variacao_abs',
  // Alterado pela Fase 11: ordenação institucional cobre todas as colunas exibidas.
  institucionalLimite: '50',
  alertaStatus: '',
  alertaCompetencia: '',
  alertaOffset: 0,
};

/* --------------------------------------------------------------------------
   Utilidades
   -------------------------------------------------------------------------- */
function competenciaList(competencias) {
  const validas = (Array.isArray(competencias) ? competencias : [])
    .map((item) => (typeof item === 'string' ? item : item?.competencia))
    .filter((item) => /^\d{6}$/.test(String(item ?? '')));
  const latest = [...new Set(validas)].sort().at(-1) ?? '';
  if (!latest) return [];
  return monthRangeOptions(competencias, latest)
    .filter((item) => /^\d{6}$/.test(String(item ?? '')))
    .reverse();
}

function competenciaOptions(competencias, selecionada, { todas = false } = {}) {
  const lista = competenciaList(competencias);
  if (!lista.length) {
    return '<option value="">Indisponível</option>';
  }
  const inicial = todas
    ? `<option value=""${selecionada ? '' : ' selected'}>Todas as competências</option>`
    : '';
  return inicial + lista
    .map((comp) => `<option value="${escapeAttr(comp)}"${comp === selecionada ? ' selected' : ''}>${escapeHtml(comp)} · ${escapeHtml(competenciaLabel(comp))}</option>`)
    .join('');
}

function avisosRelevantes(avisos) {
  return (Array.isArray(avisos) ? avisos : []).filter((aviso) => !AVISOS_SEM_INFO.has(aviso));
}

function avisoIndividual(aviso) {
  if (!aviso) return '';
  return AVISO_INDIVIDUAL[aviso] ?? aviso;
}

function painelTitulo(iconName, title, sub = '') {
  return `<div class="panel-title">${icon(iconName, 'icon icon-sm')} ${escapeHtml(title)}
    ${sub ? `<span class="panel-sub">${escapeHtml(sub)}</span>` : ''}
  </div>`;
}

function tabelaVazia(mensagem) {
  return `<div class="table-empty">${escapeHtml(mensagem)}</div>`;
}

/* --------------------------------------------------------------------------
   Fonte
   -------------------------------------------------------------------------- */
function fonteHtml(data) {
  const total = Number(data?.competencias_total ?? 0);
  const avisos = avisosRelevantes(data?.avisos);
  if (!total) {
    return `${avisosHtml(avisos)}<section class="panel">${emptyStateHtml({
      title: 'Nenhuma competência na base local',
      detail: 'O monitoramento da fonte só é exibido após a primeira carga e inspeção dos arquivos oficiais.',
      hint: 'Nenhum dado fictício é apresentado. Verifique a coleta em Atualizações e a integridade em Qualidade.',
      iconName: 'database',
      actions: `<a class="btn btn-sm" href="${routeHref('atualizacoes')}">${icon('refresh', 'icon icon-sm')} Atualizações</a>
        <a class="btn btn-sm" href="${routeHref('qualidade')}">${icon('shield', 'icon icon-sm')} Qualidade</a>`,
    })}</section>`;
  }

  const meses = Array.isArray(data.meses_ausentes) ? data.meses_ausentes : [];
  const falhasColeta = Array.isArray(data.falhas_coleta) ? data.falhas_coleta : [];
  const falhasEtl = Array.isArray(data.falhas_etl) ? data.falhas_etl : [];
  const qualidade = Array.isArray(data.qualidade) ? data.qualidade : [];
  const falhasTotal = falhasColeta.length + falhasEtl.length;

  return `${avisosHtml(avisos)}
    <div class="mon-stack">
      <div class="grid grid-kpi">
        ${kpi({
    label: 'Competências',
    iconName: 'database',
    value: nInt(total),
    sub: competenciaRange(data.competencia_minima, data.competencia_maxima),
    foot: '<span class="chip chip-muted">arquivos oficiais locais</span>',
  })}
        ${kpi({
    label: 'Lacunas na série',
    iconName: 'clock',
    value: nInt(meses.length),
    sub: meses.length
      ? 'meses entre o mínimo e o máximo sem arquivo'
      : 'nenhum mês ausente entre mínimo e máximo',
    foot: meses.length
      ? '<span class="chip chip-warn">cobertura incompleta</span>'
      : '<span class="chip chip-ok">série contínua</span>',
  })}
        ${kpi({
    label: 'Falhas recentes',
    iconName: 'alert',
    value: nInt(falhasTotal),
    sub: `${nInt(falhasColeta.length)} de coleta · ${nInt(falhasEtl.length)} de ETL`,
    foot: falhasTotal
      ? '<span class="chip chip-warn">ver detalhes abaixo</span>'
      : '<span class="chip chip-ok">nenhuma falha registrada</span>',
  })}
        ${kpi({
    label: 'Qualidade com aviso',
    iconName: 'shield',
    value: nInt(qualidade.length),
    sub: 'competências sem inspeção ou com falha',
    foot: qualidade.length
      ? '<span class="chip chip-warn">não é falha de coleta</span>'
      : '<span class="chip chip-ok">nenhum aviso</span>',
  })}
      </div>

      <div class="grid grid-2">
        <section class="panel">
          <div class="panel-head">${painelTitulo('clock', 'Meses ausentes', 'lacunas entre mínimo e máximo')}</div>
          <div class="panel-body">
            ${meses.length
    ? `<div class="mon-lacunas">${meses.map((comp) => `<span class="chip chip-warn"><span class="mono">${escapeHtml(comp)}</span> ${escapeHtml(competenciaLabel(comp))}</span>`).join('')}</div>
                  <p class="analytics-note">Lacuna é ausência de arquivo na base local; não prova falha de coleta nem de publicação. Confira as falhas abaixo e a tela Atualizações.</p>`
    : '<p class="mon-vazio-inline">Nenhum mês ausente entre a competência mínima e a máxima.</p>'}
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">${painelTitulo('shield', 'Qualidade e integridade', 'até 50 competências com aviso')}</div>
          <div class="table-wrap">
            ${qualidade.length ? `<table class="data-table mon-table">
              <caption class="sr-only">Competências com aviso de qualidade ou integridade</caption>
              <thead><tr><th scope="col">Competência</th><th scope="col">Integridade</th><th scope="col" class="num">Linhas</th><th scope="col">Aviso</th></tr></thead>
              <tbody>${qualidade.map((item) => `<tr>
                <td><span class="mono strong">${escapeHtml(item.competencia)}</span><span class="mon-cell-sub">${escapeHtml(competenciaLabel(item.competencia))}</span></td>
                <td>${item.integrity_ok === true
    ? '<span class="badge badge-ok">Íntegra</span>'
    : item.integrity_ok === false
      ? '<span class="badge badge-danger">Falha</span>'
      : '<span class="badge badge-neutral">Sem inspeção</span>'}</td>
                <td class="num">${nInt(item.rows)}</td>
                <td class="cell-wrap">${escapeHtml(AVISO_QUALIDADE[item.aviso] ?? item.aviso ?? '—')}</td>
              </tr>`).join('')}</tbody>
            </table>` : tabelaVazia('Nenhuma competência com aviso de qualidade ou integridade.')}
          </div>
        </section>
      </div>

      <div class="grid grid-2">
        <section class="panel">
          <div class="panel-head">${painelTitulo('download', 'Falhas de coleta', 'últimos 7 dias')}</div>
          <div class="table-wrap">
            ${falhasColeta.length ? `<table class="data-table mon-table">
              <caption class="sr-only">Tentativas de coleta com erro</caption>
              <thead><tr><th scope="col" class="num">ID</th><th scope="col">Início</th><th scope="col">HTTP</th><th scope="col">Erro</th></tr></thead>
              <tbody>${falhasColeta.map((falha) => `<tr>
                <td class="num mono">#${nInt(falha.id)}</td>
                <td>${escapeHtml(dateTime(falha.started_at))}</td>
                <td>${badgeHttp(falha.http_status)}</td>
                <td class="cell-wrap">${escapeHtml(truncate(falha.erro ?? 'sem detalhe registrado', 160))}</td>
              </tr>`).join('')}</tbody>
            </table>` : tabelaVazia('Nenhuma falha de coleta registrada na janela recente.')}
          </div>
        </section>

        <section class="panel">
          <div class="panel-head">${painelTitulo('layers', 'Falhas de ETL', 'competências fora de publicado/inalterado')}</div>
          <div class="table-wrap">
            ${falhasEtl.length ? `<table class="data-table mon-table">
              <caption class="sr-only">Competências com falha de ETL</caption>
              <thead><tr><th scope="col">Competência</th><th scope="col">Status</th><th scope="col">Registrado em</th><th scope="col">Motivo</th></tr></thead>
              <tbody>${falhasEtl.map((falha) => `<tr>
                <td><span class="mono strong">${escapeHtml(falha.competencia)}</span><span class="mon-cell-sub">${escapeHtml(competenciaLabel(falha.competencia))}</span></td>
                <td><span class="badge badge-danger">${escapeHtml(falha.status)}</span></td>
                <td>${escapeHtml(dateTime(falha.created_at))}</td>
                <td class="cell-wrap">${escapeHtml(truncate(falha.motivo ?? 'sem motivo registrado', 160))}</td>
              </tr>`).join('')}</tbody>
            </table>` : tabelaVazia('Nenhuma falha de ETL registrada na janela recente.')}
          </div>
        </section>
      </div>

      <div class="callout callout-neutral">
        ${icon('info', 'icon icon-sm')}
        <span>Fonte íntegra não significa dado íntegro: duplicidades, chave múltipla e desvio contábil são diagnósticos de <strong>Qualidade</strong>. Lacuna de competência e falha de coleta são registros distintos.
          <a href="${routeHref('central')}">Ver Central de Inteligência ${icon('arrow-right', 'icon icon-xs')}</a></span>
      </div>

      <div class="panel-foot mon-foot">
        <span>${nInt(total)} competências · GET /api/monitoramento/fonte</span>
        <span class="mono">Cache-Control: no-store</span>
      </div>
    </div>`;
}

function renderFonte(panel) {
  return createAsyncPanel(panel, {
    skeleton: 'cards',
    delay: 900,
    loadingText: 'Lendo estado da fonte local…',
    load: () => api.getMonitoramentoFonte(),
    render: (target, data) => {
      target.innerHTML = fonteHtml(data);
    },
  });
}

/* --------------------------------------------------------------------------
   Institucional
   -------------------------------------------------------------------------- */
function ordenarOrgaos(itens, ordem) {
  const lista = [...itens];
  const variacao = (item) => {
    if (item.variacao_pct === null || item.variacao_pct === undefined) return null;
    const n = Number(item.variacao_pct);
    return Number.isFinite(n) ? n : null;
  };
  const nome = (item) => String(item.orgao || item.orgao_id || '').toLocaleLowerCase('pt-BR');
  const numero = (value) => {
    const n = Number(value ?? 0);
    return Number.isFinite(n) ? n : 0;
  };
  if (ordem === 'variacao_abs') {
    lista.sort((a, b) => Math.abs(variacao(b) ?? 0) - Math.abs(variacao(a) ?? 0));
  } else if (ordem === 'variacao_desc' || ordem === 'variacao_asc') {
    lista.sort((a, b) => {
      const va = variacao(a);
      const vb = variacao(b);
      if (va === null && vb === null) return 0;
      if (va === null) return 1;
      if (vb === null) return -1;
      return ordem === 'variacao_asc' ? va - vb : vb - va;
    });
  } else if (ordem === 'orgao_desc') {
    lista.sort((a, b) => nome(b).localeCompare(nome(a), 'pt-BR'));
  } else if (ordem === 'orgao') {
    lista.sort((a, b) => nome(a).localeCompare(nome(b), 'pt-BR'));
  } else if (ordem === 'registros_asc') {
    lista.sort((a, b) => numero(a.registros_atual) - numero(b.registros_atual));
  } else if (ordem === 'registros_desc') {
    lista.sort((a, b) => numero(b.registros_atual) - numero(a.registros_atual));
  } else if (ordem === 'soma_asc') {
    lista.sort((a, b) => numero(a.soma_bruta_atual) - numero(b.soma_bruta_atual));
  } else if (ordem === 'participacao_desc') {
    lista.sort((a, b) => numero(b.participacao_atual) - numero(a.participacao_atual));
  } else if (ordem === 'participacao_asc') {
    lista.sort((a, b) => numero(a.participacao_atual) - numero(b.participacao_atual));
  } else {
    lista.sort((a, b) => numero(b.soma_bruta_atual) - numero(a.soma_bruta_atual));
  }
  return lista;
}

function telaVaziaInstitucional() {
  return emptyStateHtml({
    title: 'Nenhum órgão retornado',
    detail: 'A API local não retornou órgãos para esta competência. Nenhum valor foi estimado.',
    iconName: 'layers',
    hint: 'Confira a cobertura do mapeamento em Órgãos e áreas.',
  });
}

function institucionalDataHtml(data) {
  const itens = Array.isArray(data?.itens) ? data.itens : [];
  const limite = monitorState.institucionalLimite === 'todos'
    ? itens.length
    : Number(monitorState.institucionalLimite) || 50;
  const ordenados = ordenarOrgaos(itens, monitorState.institucionalOrdem).slice(0, limite);

  return `${avisosHtml(avisosRelevantes(data?.avisos))}
    ${data?.competencia_anterior
    ? ''
    : `<div class="callout callout-neutral">${icon('info', 'icon icon-sm')}
        <span>Não há competência anterior na base local. A variação não pode ser calculada e permanece <strong>sem base anterior</strong>; nenhum zero foi inventado.</span></div>`}
    <div class="grid grid-kpi">
      ${kpi({
    label: 'Registros na competência',
    iconName: 'layers',
    value: nInt(data?.registros_atual),
    sub: `Anterior: ${nInt(data?.registros_anterior)}`,
    foot: `<span class="chip chip-muted">${escapeHtml(data?.competencia ?? '—')} · ${escapeHtml(competenciaLabel(data?.competencia))}</span>`,
  })}
      ${kpi({
    label: 'Soma bruta',
    iconName: 'wallet',
    value: money(data?.soma_bruta_atual),
    sub: `Anterior: ${money(data?.soma_bruta_anterior)}`,
    foot: '<span class="chip chip-muted">valor calculado pelo backend</span>',
  })}
      ${kpi({
    label: 'Variação total',
    iconName: 'trending',
    value: data?.variacao_pct === null || data?.variacao_pct === undefined
      ? '—'
      : pctPoints(data.variacao_pct, 2),
    sub: data?.competencia_anterior
      ? `Contra ${escapeHtml(data.competencia_anterior)} · ${escapeHtml(competenciaLabel(data.competencia_anterior))}`
      : 'Sem competência anterior',
    foot: '<span class="chip chip-warn">não é irregularidade</span>',
  })}
      ${kpi({
    label: 'Órgãos comparados',
    iconName: 'bars',
    value: nInt(itens.length),
    sub: 'mapeamento_ua@1 · próprio, não oficial',
  })}
    </div>

    <div class="callout callout-warn mon-callout-variacao">
      ${icon('alert', 'icon icon-sm')}
      <span><strong>Variação não é irregularidade.</strong> Uma oscilação de soma bruta ou de registros pode refletir mudança de composição, evento sazonal, correção de base ou alteração de lotação. O mapeamento por órgão é próprio (<span class="mono">mapeamento_ua@1</span>), não oficial.</span>
    </div>

    <section class="panel mon-panel-inner">
      <div class="panel-head">
        ${painelTitulo('layers', 'Órgãos por variação', `exibindo ${nInt(ordenados.length)} de ${nInt(itens.length)}`)}
      </div>
      <div class="table-wrap">
        ${ordenados.length ? `<table class="data-table mon-table">
          <caption class="sr-only">Variação institucional por órgão contra a competência anterior</caption>
          <thead>
            <tr>
              <th scope="col">Órgão</th>
              <th scope="col" class="num">Registros</th>
              <th scope="col" class="num">Soma bruta</th>
              <th scope="col">Variação</th>
              <th scope="col" class="num">Participação</th>
            </tr>
          </thead>
          <tbody>${ordenados.map((item) => `<tr>
            <td class="cell-wrap">
              <span class="mon-cell-main">${escapeHtml(item.orgao || item.orgao_id || '—')}</span>
              <span class="mon-cell-sub"><span class="mono">${escapeHtml(item.orgao_id ?? '')}</span>${item.area ? ` · ${escapeHtml(item.area)}` : ''}</span>
            </td>
            <td class="num">${nInt(item.registros_atual)}<span class="mon-cell-sub">antes ${nInt(item.registros_anterior)}</span></td>
            <td class="num">${money(item.soma_bruta_atual)}<span class="mon-cell-sub">antes ${money(item.soma_bruta_anterior)}</span></td>
            <td>${variacaoBadgeHtml(item.variacao_pct)}</td>
            <td class="num">${pct(item.participacao_atual, 2)}</td>
          </tr>`).join('')}</tbody>
        </table>` : telaVaziaInstitucional()}
      </div>
      <div class="panel-foot mon-foot">
        <span>${escapeHtml(data?.competencia ?? '—')} · ${escapeHtml(competenciaLabel(data?.competencia))}${data?.competencia_anterior ? ` contra ${escapeHtml(data.competencia_anterior)}` : ''}</span>
        <span class="mono">GET /api/monitoramento/institucional</span>
      </div>
    </section>`;
}

function renderInstitucional(panel, ctx) {
  const lista = competenciaList(ctx.competencias);
  const padrao = [monitorState.institucionalCompetencia, ctx.filters?.competencia, lista[0]]
    .find((comp) => comp && lista.includes(comp)) ?? lista[0] ?? '';
  monitorState.institucionalCompetencia = padrao;

  panel.innerHTML = `<section class="panel">
    <div class="panel-head">
      ${painelTitulo('scale', 'Comparação institucional', 'competência atual contra a anterior')}
    </div>
    <div class="analytics-controls mon-controls">
      <div class="field">
        <label for="mon-inst-competencia">Competência</label>
        <select id="mon-inst-competencia" data-inst-comp${lista.length ? '' : ' disabled'}>
          ${competenciaOptions(ctx.competencias, padrao)}
        </select>
      </div>
      <div class="field">
        <label for="mon-inst-ordem">Ordenar por</label>
        <select id="mon-inst-ordem" data-inst-ordem>
          <option value="variacao_abs">Variação (maior impacto)</option>
          <option value="variacao_desc">Variação (maior → menor)</option>
          <option value="variacao_asc">Variação (menor → maior)</option>
          <option value="soma_desc">Soma bruta (maior → menor)</option>
          <option value="soma_asc">Soma bruta (menor → maior)</option>
          <option value="registros_desc">Registros (maior → menor)</option>
          <option value="registros_asc">Registros (menor → maior)</option>
          <option value="participacao_desc">Participação (maior → menor)</option>
          <option value="participacao_asc">Participação (menor → maior)</option>
          <option value="orgao">Órgão (A–Z)</option>
          <option value="orgao_desc">Órgão (Z–A)</option>
        </select>
      </div>
      <div class="field">
        <label for="mon-inst-limite">Mostrar</label>
        <select id="mon-inst-limite" data-inst-limite>
          ${LIMITES_TABELA.map((valor) => `<option value="${valor}">${valor === 'todos' ? 'Todos os órgãos' : `${valor} órgãos`}</option>`).join('')}
        </select>
      </div>
      <button type="button" class="btn btn-sm" data-inst-recarregar>${icon('refresh', 'icon icon-sm')} Recarregar</button>
    </div>
    <div data-region="mon-inst"></div>
  </section>`;

  const compSelect = panel.querySelector('[data-inst-comp]');
  const ordemSelect = panel.querySelector('[data-inst-ordem]');
  const limiteSelect = panel.querySelector('[data-inst-limite]');
  const regiao = panel.querySelector('[data-region="mon-inst"]');
  if (ordemSelect) ordemSelect.value = monitorState.institucionalOrdem;
  if (limiteSelect) limiteSelect.value = monitorState.institucionalLimite;

  let ativo = true;
  let token = 0;
  let ultimo = null;

  const desenhar = () => {
    if (!ultimo || !regiao) return;
    regiao.innerHTML = institucionalDataHtml(ultimo);
  };

  const carregar = async () => {
    const meu = ++token;
    if (!monitorState.institucionalCompetencia) {
      regiao.innerHTML = emptyStateHtml({
        title: 'Selecione uma competência',
        detail: 'A comparação institucional exige uma competência presente na base local.',
        iconName: 'clock',
      });
      return;
    }
    regiao.setAttribute('aria-busy', 'true');
    regiao.innerHTML = loadingInlineHtml('Comparando órgãos com a competência anterior…');
    try {
      const data = await api.getMonitoramentoInstitucional({
        competencia: monitorState.institucionalCompetencia,
      });
      if (!ativo || meu !== token) return;
      ultimo = data;
      regiao.removeAttribute('aria-busy');
      desenhar();
    } catch (error) {
      if (!ativo || meu !== token) return;
      regiao.removeAttribute('aria-busy');
      regiao.innerHTML = errorStateHtml(error, { retry: true });
      regiao.querySelector('[data-retry]')?.addEventListener('click', carregar);
    }
  };

  compSelect?.addEventListener('change', () => {
    monitorState.institucionalCompetencia = compSelect.value;
    ultimo = null;
    carregar();
  });
  ordemSelect?.addEventListener('change', () => {
    monitorState.institucionalOrdem = ordemSelect.value;
    desenhar();
  });
  limiteSelect?.addEventListener('change', () => {
    monitorState.institucionalLimite = limiteSelect.value;
    desenhar();
  });
  panel.querySelector('[data-inst-recarregar]')?.addEventListener('click', carregar);

  carregar();

  return () => {
    ativo = false;
    token += 1;
  };
}

/* --------------------------------------------------------------------------
   Favoritos e painel individual
   -------------------------------------------------------------------------- */
function favoritoItemHtml(item) {
  const meta = favoritoTipoMeta(item.tipo);
  const rotulo = item.rotulo ? escapeHtml(item.rotulo) : 'Sem rótulo';
  return `<li class="mon-fav">
    <div class="mon-fav-main">
      <div class="mon-fav-head">
        ${favoritoTipoBadgeHtml(item.tipo)}
        <span class="mon-fav-rotulo">${rotulo}</span>
      </div>
      <div class="mon-fav-alvo">
        ${icon(meta.iconName, 'icon icon-xs')}
        <span class="mono">${escapeHtml(maskAlvo(item.tipo, item.alvo))}</span>
        ${item.tipo === 'matricula' ? '<span class="mon-fav-mask-note">matrícula mascarada</span>' : ''}
      </div>
    </div>
    <div class="mon-fav-side">
      <span class="mon-fav-date">${escapeHtml(dateTime(item.created_at))}</span>
      <button type="button" class="btn btn-sm" data-remover-favorito="${escapeAttr(item.id)}">
        ${icon('close', 'icon icon-sm')} Remover
      </button>
    </div>
  </li>`;
}

function individualRowHtml(item) {
  const meta = favoritoTipoMeta(item.tipo);
  const rotulo = item.rotulo ? escapeHtml(item.rotulo) : 'Sem rótulo';
  const disponivel = item.disponivel !== false;
  const situacao = disponivel
    ? '<span class="badge badge-ok">Disponível</span>'
    : `<span class="badge badge-warn">Indisponível</span><span class="mon-cell-sub">${escapeHtml(avisoIndividual(item.aviso))}</span>`;
  return `<tr>
    <td class="cell-wrap">
      <span class="mon-cell-main">${rotulo}</span>
      <span class="mon-cell-sub">${escapeHtml(meta.label)} · <span class="mono">${escapeHtml(maskAlvo(item.tipo, item.alvo))}</span></span>
    </td>
    <td>${item.competencia
    ? `<span class="mono strong">${escapeHtml(item.competencia)}</span><span class="mon-cell-sub">${escapeHtml(competenciaLabel(item.competencia))}</span>`
    : '—'}</td>
    <td class="num">${nInt(item.registros)}</td>
    <td class="num">${money(item.valor_bruto)}</td>
    <td class="num">${money(item.valor_liquido)}</td>
    <td>${variacaoBadgeHtml(item.variacao_pct)}</td>
    <td>${situacao}</td>
  </tr>`;
}

function renderIndividual(panel) {
  panel.innerHTML = `<div class="mon-stack">
    <div class="callout callout-neutral">
      ${icon('shield', 'icon icon-sm')}
      <span><strong>Favoritos são locais e sensíveis.</strong> Matrícula é identificador pessoal: ela fica apenas no SQLite operacional local,
        não vai para a URL, o armazenamento do navegador, logs ou telemetria, e é exibida mascarada. O painel individual reutiliza a porta detalhada
        e não copia linhas da folha.</span>
    </div>

    <section class="panel">
      <div class="panel-head">${painelTitulo('users', 'Novo favorito', 'matrícula ou órgão')}</div>
      <div class="panel-body">
        <form class="mon-fav-form" data-fav-form novalidate>
          <label class="inves-field">Tipo
            <select name="tipo" data-fav-tipo>
              <option value="matricula">Matrícula</option>
              <option value="orgao">Órgão</option>
            </select>
          </label>
          <label class="inves-field inves-field-grow">Alvo *
            <input name="alvo" maxlength="32" required autocomplete="off" spellcheck="false"
                   placeholder="Matrícula (até 32 caracteres)" data-fav-alvo>
          </label>
          <label class="inves-field inves-field-grow">Rótulo (opcional)
            <input name="rotulo" maxlength="120" autocomplete="off"
                   placeholder="Como você quer reconhecer este favorito">
          </label>
          <div class="inves-filter-actions">
            <button type="submit" class="btn btn-primary btn-sm">${icon('check', 'icon icon-sm')} Adicionar favorito</button>
          </div>
        </form>
        <p class="inves-error" data-fav-erro role="alert" hidden></p>
        <p class="inves-hint">Somente letras, números, ponto, hífen, sublinhado. A interface não grava o alvo em URL ou storage.</p>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">${painelTitulo('layers', 'Favoritos salvos', 'gerenciados localmente')}</div>
      <div data-region="mon-favoritos"></div>
    </section>

    <section class="panel">
      <div class="panel-head">${painelTitulo('activity', 'Painel individual', 'última competência por favorito')}</div>
      <div data-region="mon-individual"></div>
    </section>
  </div>`;

  const form = panel.querySelector('[data-fav-form]');
  const tipoSelect = panel.querySelector('[data-fav-tipo]');
  const alvoInput = panel.querySelector('[data-fav-alvo]');
  const erro = panel.querySelector('[data-fav-erro]');
  const favRegion = panel.querySelector('[data-region="mon-favoritos"]');
  const indRegion = panel.querySelector('[data-region="mon-individual"]');

  let ativo = true;

  const mostrarErro = (mensagem) => {
    if (!erro) return;
    if (mensagem) {
      erro.textContent = mensagem;
      erro.hidden = false;
    } else {
      erro.textContent = '';
      erro.hidden = true;
    }
  };

  const ajustarTipo = () => {
    if (!tipoSelect || !alvoInput) return;
    const matricula = tipoSelect.value === 'matricula';
    alvoInput.maxLength = matricula ? 32 : 64;
    alvoInput.placeholder = matricula
      ? 'Matrícula (até 32 caracteres)'
      : 'Identificador do órgão (até 64 caracteres)';
  };

  const carregarFavoritos = async () => {
    if (!favRegion) return;
    favRegion.setAttribute('aria-busy', 'true');
    favRegion.innerHTML = loadingInlineHtml('Lendo favoritos locais…');
    try {
      const data = await api.getFavoritosMonitoramento();
      if (!ativo) return;
      favRegion.removeAttribute('aria-busy');
      const itens = Array.isArray(data?.itens) ? data.itens : [];
      favRegion.innerHTML = `${avisosHtml(avisosRelevantes(data?.avisos))}
        ${itens.length
    ? `<ul class="mon-fav-list" role="list">${itens.map(favoritoItemHtml).join('')}</ul>`
    : `<div class="panel-body">${emptyStateHtml({
      title: 'Nenhum favorito cadastrado',
      detail: 'Cadastre uma matrícula ou um órgão para acompanhar a última competência disponível.',
      hint: 'Favoritos ficam apenas no banco operacional local.',
      iconName: 'users',
    })}</div>`}
        <div class="panel-foot mon-foot">
          <span>${nInt(data?.total ?? 0)} ${Number(data?.total ?? 0) === 1 ? 'favorito' : 'favoritos'} · GET /api/monitoramento/favoritos</span>
          <span class="mono">dados locais</span>
        </div>`;
    } catch (error) {
      if (!ativo) return;
      favRegion.removeAttribute('aria-busy');
      favRegion.innerHTML = errorStateHtml(error, { retry: true });
      favRegion.querySelector('[data-retry]')?.addEventListener('click', carregarFavoritos);
    }
  };

  const carregarIndividual = async () => {
    if (!indRegion) return;
    indRegion.setAttribute('aria-busy', 'true');
    indRegion.innerHTML = loadingInlineHtml('Consultando painel individual…');
    try {
      const data = await api.getMonitoramentoIndividual();
      if (!ativo) return;
      indRegion.removeAttribute('aria-busy');
      const itens = Array.isArray(data?.itens) ? data.itens : [];
      indRegion.innerHTML = `${avisosHtml(avisosRelevantes(data?.avisos))}
        <div class="table-wrap">
          ${itens.length ? `<table class="data-table mon-table">
            <caption class="sr-only">Resumo individual dos favoritos</caption>
            <thead>
              <tr>
                <th scope="col">Favorito</th>
                <th scope="col">Competência</th>
                <th scope="col" class="num">Registros</th>
                <th scope="col" class="num">Bruto</th>
                <th scope="col" class="num">Líquido</th>
                <th scope="col">Variação</th>
                <th scope="col">Situação</th>
              </tr>
            </thead>
            <tbody>${itens.map(individualRowHtml).join('')}</tbody>
          </table>` : emptyStateHtml({
    title: 'Painel individual vazio',
    detail: 'Adicione um favorito para ver a última competência, os valores bruto e líquido e a variação.',
    hint: 'A variação individual compara as duas competências mais recentes em que o favorito aparece e é calculada pelo backend.',
    iconName: 'activity',
  })}
        </div>
        <p class="analytics-note mon-note">Matrícula igual não prova mesma pessoa; vínculos não são consolidados. Ausência de registro não confirma desligamento. Bruto e líquido são valores oficiais independentes.</p>
        <div class="panel-foot mon-foot">
          <span>${nInt(itens.length)} ${Number(itens.length) === 1 ? 'item' : 'itens'} · GET /api/monitoramento/individual</span>
          <span class="mono">dados locais</span>
        </div>`;
    } catch (error) {
      if (!ativo) return;
      indRegion.removeAttribute('aria-busy');
      indRegion.innerHTML = errorStateHtml(error, { retry: true });
      indRegion.querySelector('[data-retry]')?.addEventListener('click', carregarIndividual);
    }
  };

  tipoSelect?.addEventListener('change', ajustarTipo);
  ajustarTipo();

  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const botao = form.querySelector('button[type="submit"]');
    const dados = new FormData(form);
    const tipo = String(dados.get('tipo') ?? '');
    const alvo = String(dados.get('alvo') ?? '').trim();
    const rotulo = String(dados.get('rotulo') ?? '').trim();
    if (tipo !== 'matricula' && tipo !== 'orgao') {
      mostrarErro('Selecione o tipo do favorito.');
      return;
    }
    if (!alvo) {
      mostrarErro(tipo === 'matricula' ? 'Informe a matrícula.' : 'Informe o identificador do órgão.');
      alvoInput?.focus();
      return;
    }
    const padrao = tipo === 'matricula' ? /^[0-9A-Za-z._-]{1,32}$/ : /^[0-9A-Za-z._-]{1,64}$/;
    if (!padrao.test(alvo)) {
      mostrarErro('Use apenas letras, números, ponto, hífen ou sublinhado, dentro do limite de caracteres.');
      alvoInput?.focus();
      return;
    }
    mostrarErro('');
    setButtonBusy(botao, true, 'Adicionando…');
    try {
      await api.criarFavoritoMonitoramento({ tipo, alvo, rotulo: rotulo || null });
      if (!ativo) return;
      showToast('Favorito salvo localmente.', { type: 'ok' });
      if (alvoInput) alvoInput.value = '';
      const rotuloInput = form.querySelector('[name="rotulo"]');
      if (rotuloInput) rotuloInput.value = '';
      await Promise.all([carregarFavoritos(), carregarIndividual()]);
    } catch (error) {
      if (!ativo) return;
      mostrarErro(error?.message ?? 'Não foi possível salvar o favorito.');
    } finally {
      if (ativo) setButtonBusy(botao, false);
    }
  });

  favRegion?.addEventListener('click', async (event) => {
    const botao = event.target.closest('[data-remover-favorito]');
    if (!botao) return;
    event.preventDefault();
    const id = Number(botao.dataset.removerFavorito);
    if (!Number.isInteger(id) || id <= 0) return;
    setButtonBusy(botao, true, 'Removendo…');
    try {
      await api.removerFavoritoMonitoramento(id);
      if (!ativo) return;
      showToast('Favorito removido.', { type: 'ok' });
      await Promise.all([carregarFavoritos(), carregarIndividual()]);
    } catch (error) {
      if (!ativo) return;
      showToast(error?.message ?? 'Não foi possível remover o favorito.', { type: 'danger' });
      setButtonBusy(botao, false);
    }
  });

  carregarFavoritos();
  carregarIndividual();

  return () => {
    ativo = false;
  };
}

/* --------------------------------------------------------------------------
   Alertas
   -------------------------------------------------------------------------- */
function alertaItemHtml(alerta) {
  const severidade = severidadeMeta(alerta.severidade);
  return `<article class="mon-alerta mon-sev-${escapeAttr(alerta.severidade ?? 'info')}">
    <div class="mon-alerta-head">
      ${severidadeBadgeHtml(alerta.severidade)}
      ${statusAlertaBadgeHtml(alerta.status)}
      <span class="chip chip-muted">${escapeHtml(alerta.regra_chave)}@v${nInt(alerta.regra_versao)}</span>
      ${alerta.competencia ? `<span class="chip chip-muted">${escapeHtml(alerta.competencia)} · ${escapeHtml(competenciaLabel(alerta.competencia))}</span>` : ''}
      <span class="mon-alerta-date">${escapeHtml(dateTime(alerta.created_at))}</span>
    </div>
    <h3 class="mon-alerta-title">${escapeHtml(alerta.titulo || 'Alerta sem título')}</h3>
    ${alerta.detalhe ? `<p class="mon-alerta-desc">${escapeHtml(alerta.detalhe)}</p>` : ''}
    <dl class="mon-alerta-meta">
      <div><dt>Critério</dt><dd>${escapeHtml(alerta.criterio || '—')}</dd></div>
      <div><dt>Valor observado</dt><dd class="mono">${escapeHtml(alerta.valor_observado || '—')}</dd></div>
      <div><dt>Referência</dt><dd class="mono">${escapeHtml(alerta.referencia || '—')}</dd></div>
      <div><dt>Alvo</dt><dd class="mono">${escapeHtml(alerta.alvo || '—')}</dd></div>
    </dl>
    <p class="analytics-note">Severidade ${escapeHtml(severidade.label.toLowerCase())} é um sinal para revisão humana. Alerta não é irregularidade comprovada.</p>
    <div class="mon-alerta-actions">
      <button type="button" class="btn btn-sm" data-alerta-investigar="${escapeAttr(alerta.id)}">
        ${icon('shield', 'icon icon-sm')} Abrir investigação
      </button>
      ${alerta.status === 'lido'
    ? '<span class="mon-alerta-done">Lido</span>'
    : `<button type="button" class="btn btn-sm" data-alerta-status="lido" data-alerta-id="${escapeAttr(alerta.id)}">
          ${icon('check', 'icon icon-sm')} Marcar lido
        </button>`}
      ${alerta.status === 'arquivado'
    ? '<span class="mon-alerta-done">Arquivado</span>'
    : `<button type="button" class="btn btn-sm" data-alerta-status="arquivado" data-alerta-id="${escapeAttr(alerta.id)}">
          ${icon('file', 'icon icon-sm')} Arquivar
        </button>`}
    </div>
  </article>`;
}

function alertaParametrosIniciais(alerta) {
  const observacoes = [
    `Sinal operacional do alerta #${alerta.id} · regra ${alerta.regra_chave}@v${alerta.regra_versao}.`,
    alerta.criterio ? `Critério: ${alerta.criterio}` : '',
    alerta.valor_observado ? `Valor observado: ${alerta.valor_observado}` : '',
    alerta.referencia ? `Referência: ${alerta.referencia}` : '',
    alerta.competencia ? `Competência: ${alerta.competencia}` : '',
    'Alerta é sinal para revisão humana; não é irregularidade comprovada.',
  ].filter(Boolean).join('\n');
  return {
    titulo: truncate(alerta.titulo || `Alerta ${alerta.regra_chave}`, 200),
    assunto: truncate(alerta.alvo || alerta.competencia || 'monitoramento', 300),
    categoria: 'alerta',
    observacoes,
  };
}

function abrirInvestigacaoAlerta(alerta) {
  openNovaInvestigacaoDrawer({
    inicial: alertaParametrosIniciais(alerta),
    onCreated: (detalhe) => {
      if (!detalhe?.id) return;
      window.location.hash = routeHref('investigacoes', `id=${encodeURIComponent(detalhe.id)}`);
    },
  });
}

function renderAlertas(panel, ctx) {
  const listaComp = competenciaList(ctx.competencias);
  if (monitorState.alertaCompetencia && !listaComp.includes(monitorState.alertaCompetencia)) {
    monitorState.alertaCompetencia = '';
  }
  const opcoes = competenciaOptions(ctx.competencias, monitorState.alertaCompetencia, { todas: true });
  const statusOpcoes = [
    { value: '', label: 'Todos os status' },
    { value: 'novo', label: 'Novo' },
    { value: 'lido', label: 'Lido' },
    { value: 'arquivado', label: 'Arquivado' },
  ];

  panel.innerHTML = `<div class="mon-stack">
    <section class="panel">
      <div class="panel-head">${painelTitulo('alert', 'Alertas operacionais', 'regras versionadas · revisão humana')}</div>
      <div class="analytics-controls mon-controls">
        <div class="field">
          <label for="mon-alerta-status">Status</label>
          <select id="mon-alerta-status" data-alerta-status-filtro>
            ${statusOpcoes.map((item) => `<option value="${item.value}"${item.value === monitorState.alertaStatus ? ' selected' : ''}>${escapeHtml(item.label)}</option>`).join('')}
          </select>
        </div>
        <div class="field">
          <label for="mon-alerta-comp">Competência</label>
          <select id="mon-alerta-comp" data-alerta-comp-filtro>${opcoes}</select>
        </div>
        <button type="button" class="btn btn-primary btn-sm" data-avaliar>${icon('activity', 'icon icon-sm')} Avaliar agora</button>
        <button type="button" class="btn btn-sm" data-alertas-recarregar>${icon('refresh', 'icon icon-sm')} Recarregar</button>
      </div>
      <div class="panel-body mon-alerta-nota">
        <p class="analytics-note">“Avaliar agora” usa a competência selecionada acima; se o filtro estiver em
          “todas”, usa a competência global (${escapeHtml(ctx.filters?.competencia || 'a mais recente')}).
          A avaliação grava apenas alertas operacionais no banco local.</p>
      </div>
      <div data-region="mon-alertas"></div>
    </section>
  </div>`;

  const statusSelect = panel.querySelector('[data-alerta-status-filtro]');
  const compSelect = panel.querySelector('[data-alerta-comp-filtro]');
  const avaliarBtn = panel.querySelector('[data-avaliar]');
  const regiao = panel.querySelector('[data-region="mon-alertas"]');

  let ativo = true;
  let token = 0;
  let ultimo = null;

  const desenhar = () => {
    if (!ultimo || !regiao) return;
    const itens = Array.isArray(ultimo.itens) ? ultimo.itens : [];
    const total = Number(ultimo.total ?? 0);
    const limit = Number(ultimo.limit ?? ALERTA_LIMITE);
    const offset = Number(ultimo.offset ?? monitorState.alertaOffset);
    const primeiro = total ? offset + 1 : 0;
    const ultimoItem = Math.min(offset + itens.length, total);
    const paginaAtual = Math.floor(offset / limit) + 1;
    const paginas = Math.max(1, Math.ceil(total / limit));
    const comFiltro = Boolean(monitorState.alertaStatus || monitorState.alertaCompetencia);

    regiao.innerHTML = `${avisosHtml(avisosRelevantes(ultimo.avisos))}
      <div class="mon-list-meta">
        <span>${total ? `Exibindo ${nInt(primeiro)}–${nInt(ultimoItem)} de ${nInt(total)} alertas` : 'Nenhum alerta'}</span>
        ${comFiltro ? `<span class="mon-active-filters">
          ${monitorState.alertaStatus ? `<span class="chip chip-muted">status: ${escapeHtml(monitorState.alertaStatus)}</span>` : ''}
          ${monitorState.alertaCompetencia ? `<span class="chip chip-muted">competência: ${escapeHtml(monitorState.alertaCompetencia)}</span>` : ''}
        </span>` : ''}
      </div>
      ${itens.length
    ? `<div class="mon-alertas">${itens.map(alertaItemHtml).join('')}</div>`
    : `<div class="panel-body">${emptyStateHtml({
      title: comFiltro ? 'Nenhum alerta com esses filtros' : 'Nenhum alerta registrado',
      detail: comFiltro
        ? 'Ajuste ou limpe os filtros para ver outros alertas.'
        : 'Avalie as regras ativas para gerar alertas operacionais da competência selecionada.',
      hint: 'Alerta é sinal para revisão humana; severidade não comprova irregularidade.',
      iconName: 'alert',
      actions: comFiltro
        ? `<button type="button" class="btn btn-sm" data-alerta-limpar>${icon('close', 'icon icon-sm')} Limpar filtros</button>`
        : `<button type="button" class="btn btn-primary btn-sm" data-avaliar>${icon('activity', 'icon icon-sm')} Avaliar agora</button>`,
    })}</div>`}
      ${total > limit ? `<div class="pager mon-pager">
        <span class="pager-info">Página ${nInt(paginaAtual)} de ${nInt(paginas)} · ${nInt(limit)} por página</span>
        <div class="pager-buttons">
          <button type="button" class="btn btn-sm" data-alerta-pagina="anterior"${offset <= 0 ? ' disabled' : ''}>${icon('chevron-left', 'icon icon-sm')} Anterior</button>
          <button type="button" class="btn btn-sm" data-alerta-pagina="proxima"${offset + limit >= total ? ' disabled' : ''}>Próxima ${icon('chevron-right', 'icon icon-sm')}</button>
        </div>
      </div>` : ''}
      <div class="panel-foot mon-foot">
        <span>GET /api/monitoramento/alertas${monitorState.alertaStatus ? `?status=${escapeHtml(monitorState.alertaStatus)}` : ''}</span>
        <span class="mono">Cache-Control: no-store</span>
      </div>`;
  };

  const carregar = async () => {
    const meu = ++token;
    regiao.setAttribute('aria-busy', 'true');
    regiao.innerHTML = loadingInlineHtml('Consultando alertas locais…');
    try {
      const data = await api.getAlertasMonitoramento({
        status: monitorState.alertaStatus || undefined,
        competencia: monitorState.alertaCompetencia || undefined,
        limit: ALERTA_LIMITE,
        offset: monitorState.alertaOffset,
      });
      if (!ativo || meu !== token) return;
      if (!data?.itens?.length && monitorState.alertaOffset > 0 && Number(data?.total ?? 0) > 0) {
        monitorState.alertaOffset = Math.max(
          0,
          Math.floor((Number(data.total) - 1) / ALERTA_LIMITE) * ALERTA_LIMITE,
        );
        carregar();
        return;
      }
      ultimo = data;
      regiao.removeAttribute('aria-busy');
      desenhar();
    } catch (error) {
      if (!ativo || meu !== token) return;
      regiao.removeAttribute('aria-busy');
      regiao.innerHTML = errorStateHtml(error, { retry: true });
      regiao.querySelector('[data-retry]')?.addEventListener('click', carregar);
    }
  };

  const competenciaAvaliacao = () => (
    monitorState.alertaCompetencia
      || ([ctx.filters?.competencia, listaComp[0]].find((comp) => comp && listaComp.includes(comp)) ?? listaComp[0] ?? '')
  );

  const avaliar = async (botao) => {
    const competencia = competenciaAvaliacao();
    if (!competencia) {
      showToast('Nenhuma competência disponível para avaliar.', { type: 'warn' });
      return;
    }
    setButtonBusy(botao, true, 'Avaliando…');
    try {
      const resultado = await api.avaliarAlertas({ competencia });
      if (!ativo) return;
      const gerados = Number(resultado?.gerados ?? 0);
      const avaliados = Number(resultado?.avaliados ?? 0);
      const semRegra = (resultado?.avisos ?? []).includes('nenhuma_regra_ativa');
      showToast(
        semRegra
          ? 'Nenhuma regra ativa; nenhum alerta foi avaliado. Ative uma regra na aba Regras.'
          : `Avaliação de ${competencia} concluída: ${gerados} alerta(s) gerado(s), ${avaliados} regra(s) ativa(s).`,
        { type: semRegra ? 'warn' : 'ok', timeout: 8000 },
      );
      monitorState.alertaOffset = 0;
      await carregar();
    } catch (error) {
      if (!ativo) return;
      showToast(error?.message ?? 'Não foi possível avaliar os alertas.', { type: 'danger' });
    } finally {
      if (ativo) setButtonBusy(botao, false);
    }
  };

  statusSelect?.addEventListener('change', () => {
    monitorState.alertaStatus = statusSelect.value;
    monitorState.alertaOffset = 0;
    carregar();
  });
  compSelect?.addEventListener('change', () => {
    monitorState.alertaCompetencia = compSelect.value;
    monitorState.alertaOffset = 0;
    carregar();
  });
  avaliarBtn?.addEventListener('click', () => avaliar(avaliarBtn));
  panel.querySelector('[data-alertas-recarregar]')?.addEventListener('click', carregar);

  regiao.addEventListener('click', async (event) => {
    const avaliarInterno = event.target.closest('[data-avaliar]');
    if (avaliarInterno) {
      event.preventDefault();
      await avaliar(avaliarInterno);
      return;
    }
    const limpar = event.target.closest('[data-alerta-limpar]');
    if (limpar) {
      event.preventDefault();
      monitorState.alertaStatus = '';
      monitorState.alertaCompetencia = '';
      monitorState.alertaOffset = 0;
      if (statusSelect) statusSelect.value = '';
      if (compSelect) compSelect.value = '';
      carregar();
      return;
    }
    const pagina = event.target.closest('[data-alerta-pagina]');
    if (pagina) {
      event.preventDefault();
      if (pagina.disabled) return;
      monitorState.alertaOffset = pagina.dataset.alertaPagina === 'proxima'
        ? monitorState.alertaOffset + ALERTA_LIMITE
        : Math.max(0, monitorState.alertaOffset - ALERTA_LIMITE);
      carregar();
      return;
    }
    const investigar = event.target.closest('[data-alerta-investigar]');
    if (investigar) {
      event.preventDefault();
      const id = Number(investigar.dataset.alertaInvestigar);
      const alerta = (ultimo?.itens ?? []).find((item) => Number(item.id) === id);
      if (alerta) abrirInvestigacaoAlerta(alerta);
      return;
    }
    const mudarStatus = event.target.closest('[data-alerta-status]');
    if (mudarStatus) {
      event.preventDefault();
      const id = Number(mudarStatus.dataset.alertaId);
      const status = mudarStatus.dataset.alertaStatus;
      if (!Number.isInteger(id) || !['novo', 'lido', 'arquivado'].includes(status)) return;
      setButtonBusy(mudarStatus, true, 'Atualizando…');
      try {
        await api.atualizarAlertaMonitoramento(id, { status });
        if (!ativo) return;
        showToast(status === 'lido' ? 'Alerta marcado como lido.' : 'Alerta arquivado.', { type: 'ok' });
        await carregar();
      } catch (error) {
        if (!ativo) return;
        showToast(error?.message ?? 'Não foi possível atualizar o alerta.', { type: 'danger' });
        setButtonBusy(mudarStatus, false);
      }
    }
  });

  carregar();

  return () => {
    ativo = false;
    token += 1;
  };
}

/* --------------------------------------------------------------------------
   Regras
   -------------------------------------------------------------------------- */
function regraHtml(regra) {
  const chave = String(regra.chave ?? '');
  return `<form class="panel mon-regra" data-regra="${escapeAttr(chave)}" novalidate>
    <div class="panel-head">
      <div class="panel-title">${icon('sliders', 'icon icon-sm')} ${escapeHtml(regra.nome || chave)}
        <span class="panel-sub mono">${escapeHtml(chave)}</span>
      </div>
      <div class="mon-regra-badges">
        <span class="badge badge-${regra.ativo ? 'ok' : 'neutral'}" data-regra-ativo>${regra.ativo ? 'ativa' : 'inativa'}</span>
        <span class="badge badge-neutral" data-regra-versao>versão ${nInt(regra.versao)}</span>
      </div>
    </div>
    <div class="panel-body">
      <p class="mon-regra-desc">${escapeHtml(regra.descricao || 'Sem descrição registrada.')}</p>
      <label class="mon-regra-ativo">
        <input type="checkbox" name="ativo"${regra.ativo ? ' checked' : ''}>
        <span>Regra ativa na avaliação</span>
      </label>
      ${camposRegraHtml(chave, regra.parametros)}
      <p class="inves-error" data-regra-erro role="alert" hidden></p>
      <div class="mon-regra-actions">
        <button type="submit" class="btn btn-primary btn-sm">${icon('check', 'icon icon-sm')} Salvar regra</button>
        <span class="mon-regra-updated" data-regra-updated>Atualizada em ${escapeHtml(dateTime(regra.updated_at))}</span>
      </div>
    </div>
  </form>`;
}

function renderRegras(panel) {
  let ativo = true;
  let token = 0;

  const carregar = async () => {
    const meu = ++token;
    panel.setAttribute('aria-busy', 'true');
    panel.innerHTML = loadingInlineHtml('Lendo regras versionadas…');
    try {
      const data = await api.getRegrasMonitoramento();
      if (!ativo || meu !== token) return;
      panel.removeAttribute('aria-busy');
      const itens = Array.isArray(data?.itens) ? data.itens : [];
      panel.innerHTML = `<div class="mon-stack">
        <div class="callout callout-neutral">
          ${icon('shield', 'icon icon-sm')}
          <span><strong>Versionamento.</strong> Salvar uma regra cria uma nova versão e registra o histórico local.
            Alertas já gerados mantêm a versão com que foram avaliados; a alteração <strong>não reescreve</strong> alertas anteriores.
            Regras ativas são avaliadas sob demanda em <strong>Alertas</strong>.</span>
        </div>
        ${itens.length
    ? `<div class="mon-regras">${itens.map(regraHtml).join('')}</div>`
    : `<section class="panel">${emptyStateHtml({
      title: 'Nenhuma regra cadastrada',
      detail: 'O banco operacional local ainda não possui regras de alerta.',
      hint: 'A inicialização do backend cria as quatro regras padrão.',
      iconName: 'sliders',
    })}</section>`}
        <div class="panel-foot mon-foot">
          <span>${nInt(itens.length)} regras · GET /api/monitoramento/regras</span>
          <span class="mono">PUT /api/monitoramento/regras/{chave}</span>
        </div>
      </div>`;

      panel.querySelectorAll('[data-regra]').forEach((form) => {
        form.addEventListener('submit', async (event) => {
          event.preventDefault();
          const chave = form.dataset.regra;
          const erro = form.querySelector('[data-regra-erro]');
          const botao = form.querySelector('button[type="submit"]');
          const parametros = {};
          let mensagem = '';
          for (const campo of regraCampos(chave)) {
            const bruto = String(new FormData(form).get(campo.name) ?? '').trim().replace(',', '.');
            const valor = campo.step === 1 ? Number.parseInt(bruto, 10) : Number.parseFloat(bruto);
            if (!Number.isFinite(valor)) {
              mensagem = `Informe ${campo.label.toLowerCase()}.`;
              break;
            }
            if (valor < campo.min || valor > campo.max) {
              mensagem = `${campo.label} deve estar entre ${campo.min} e ${campo.max}.`;
              break;
            }
            parametros[campo.name] = valor;
          }
          if (mensagem) {
            if (erro) {
              erro.textContent = mensagem;
              erro.hidden = false;
            }
            return;
          }
          if (erro) {
            erro.textContent = '';
            erro.hidden = true;
          }
          const ativoMarcado = Boolean(form.querySelector('[name="ativo"]')?.checked);
          setButtonBusy(botao, true, 'Salvando…');
          try {
            const atualizada = await api.atualizarRegraMonitoramento(chave, {
              ativo: ativoMarcado,
              parametros,
            });
            if (!ativo) return;
            const versao = form.querySelector('[data-regra-versao]');
            if (versao) versao.textContent = `versão ${nInt(atualizada?.versao)}`;
            const badge = form.querySelector('[data-regra-ativo]');
            if (badge) {
              badge.textContent = atualizada?.ativo ? 'ativa' : 'inativa';
              badge.className = `badge badge-${atualizada?.ativo ? 'ok' : 'neutral'}`;
            }
            const updated = form.querySelector('[data-regra-updated]');
            if (updated) updated.textContent = `Atualizada em ${dateTime(atualizada?.updated_at)}`;
            setButtonBusy(botao, false);
            showToast(`Regra “${atualizada?.nome ?? chave}” salva na versão ${atualizada?.versao ?? '—'}.`, { type: 'ok' });
          } catch (error) {
            if (!ativo) return;
            if (erro) {
              erro.textContent = error?.message ?? 'Não foi possível salvar a regra.';
              erro.hidden = false;
            }
            setButtonBusy(botao, false);
          }
        });
      });
    } catch (error) {
      if (!ativo || meu !== token) return;
      panel.removeAttribute('aria-busy');
      panel.innerHTML = errorStateHtml(error, { retry: true });
      panel.querySelector('[data-retry]')?.addEventListener('click', carregar);
    }
  };

  carregar();

  return () => {
    ativo = false;
    token += 1;
  };
}

/* --------------------------------------------------------------------------
   Entrada
   -------------------------------------------------------------------------- */
export function render(ctx) {
  const { el, filters, competencias } = ctx;

  const tabInicial = TABS.some((tab) => tab.id === monitorState.tab) ? monitorState.tab : 'fonte';

  el.innerHTML = pageHeader({
    eyebrow: 'Investigação',
    title: 'Monitoramento',
    description: 'Saúde da fonte, variação institucional, favoritos locais, alertas versionados e regras de monitoramento. Sinais para revisão humana — não são conclusões.',
    iconName: 'activity',
    actions: `<a class="btn btn-sm" href="${routeHref('central')}">${icon('shield', 'icon icon-sm')} Ver Central</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}">${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'Módulo operacional: competência, conjunto e área não recortam estas consultas. A competência global é usada apenas como padrão na comparação institucional e na avaliação de alertas.',
  }) + `
    <div class="mon-tabs" role="tablist" aria-label="Seções do monitoramento">
      ${TABS.map((tab) => `<button type="button" class="mon-tab" role="tab"
        id="mon-tab-${tab.id}" aria-controls="mon-panel-${tab.id}"
        aria-selected="${tab.id === tabInicial ? 'true' : 'false'}"
        tabindex="${tab.id === tabInicial ? '0' : '-1'}"
        data-mon-tab="${tab.id}">
        ${icon(tab.iconName, 'icon icon-sm')} <span>${escapeHtml(tab.label)}</span>
      </button>`).join('')}
    </div>
    <div class="mon-tabpanels">
      ${TABS.map((tab) => `<section class="mon-tabpanel" id="mon-panel-${tab.id}" role="tabpanel"
        aria-labelledby="mon-tab-${tab.id}"${tab.id === tabInicial ? '' : ' hidden'}></section>`).join('')}
    </div>`;

  const tabsEl = el.querySelector('.mon-tabs');
  const initialized = new Set();
  const disposers = new Map();
  let disposed = false;

  const initTab = (id) => {
    if (initialized.has(id)) return;
    const panel = el.querySelector(`#mon-panel-${id}`);
    if (!panel) return;
    initialized.add(id);
    let cleanup = null;
    if (id === 'fonte') cleanup = renderFonte(panel);
    else if (id === 'institucional') cleanup = renderInstitucional(panel, { filters, competencias });
    else if (id === 'individual') cleanup = renderIndividual(panel);
    else if (id === 'alertas') cleanup = renderAlertas(panel, { filters, competencias });
    else if (id === 'regras') cleanup = renderRegras(panel);
    if (typeof cleanup === 'function') disposers.set(id, cleanup);
    panel.dataset.monLoaded = '1';
  };

  const activate = (id, { focus = false } = {}) => {
    if (disposed) return;
    const alvo = TABS.find((tab) => tab.id === id);
    if (!alvo) return;
    monitorState.tab = id;
    el.querySelectorAll('[data-mon-tab]').forEach((botao) => {
      const selecionado = botao.dataset.monTab === id;
      botao.setAttribute('aria-selected', String(selecionado));
      botao.tabIndex = selecionado ? 0 : -1;
      botao.classList.toggle('is-active', selecionado);
      if (selecionado && focus) botao.focus();
    });
    TABS.forEach((tab) => {
      const panel = el.querySelector(`#mon-panel-${tab.id}`);
      if (panel) panel.hidden = tab.id !== id;
    });
    initTab(id);
  };

  tabsEl?.addEventListener('click', (event) => {
    const botao = event.target.closest('[data-mon-tab]');
    if (!botao) return;
    activate(botao.dataset.monTab);
  });

  tabsEl?.addEventListener('keydown', (event) => {
    const atual = event.target.closest('[data-mon-tab]');
    if (!atual) return;
    const indice = TABS.findIndex((tab) => tab.id === atual.dataset.monTab);
    if (indice < 0) return;
    let proximo = null;
    if (event.key === 'ArrowRight') proximo = TABS[(indice + 1) % TABS.length];
    else if (event.key === 'ArrowLeft') proximo = TABS[(indice - 1 + TABS.length) % TABS.length];
    else if (event.key === 'Home') proximo = TABS[0];
    else if (event.key === 'End') proximo = TABS[TABS.length - 1];
    if (!proximo) return;
    event.preventDefault();
    activate(proximo.id, { focus: true });
  });

  activate(tabInicial);

  return () => {
    disposed = true;
    for (const cleanup of disposers.values()) {
      try {
        cleanup?.();
      } catch {
        /* uma seção com defeito não impede a limpeza das demais */
      }
    }
    disposers.clear();
  };
}
