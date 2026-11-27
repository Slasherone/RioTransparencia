/**
 * Central de Inteligência — achados determinísticos e alertas operacionais.
 *
 * A Central não conclui nada: reúne sinais já calculados pelo backend para
 * orientar trabalho humano. Nenhum valor individual é exibido e nenhum
 * indicador é recalculado no navegador.
 */

import { api } from '../api.js';
import { routeHref } from '../state.js';
import {
  avisosHtml,
  emptyStateHtml,
  errorStateHtml,
  filterContext,
  icon,
  kpi,
  loadingInlineHtml,
  pageHeader,
} from '../ui.js';
import {
  competenciaLabel,
  dateTime,
  escapeAttr,
  escapeHtml,
  nInt,
  truncate,
} from '../utils.js';
import { confiancaBadgeHtml, confiancaMeta } from '../components/monitoramento.js';
import { openNovaInvestigacaoDrawer } from '../components/investigacao.js';

const AVISOS_CENTRAL = {
  institucional_indisponivel: 'O recorte institucional não pôde ser calculado agora.',
  supersalarios_indisponivel: 'A consulta de supersalários não pôde ser concluída agora.',
  anomalias_indisponivel: 'A consulta de anomalias não pôde ser concluída agora.',
  alertas_indisponiveis: 'Os alertas operacionais não puderam ser consultados agora.',
};

const centralState = {
  competencia: '',
};

function competenciaList(competencias) {
  return [...new Set(
    (Array.isArray(competencias) ? competencias : [])
      .map((item) => (typeof item === 'string' ? item : item?.competencia))
      .filter((item) => /^\d{6}$/.test(String(item ?? ''))),
  )].sort().reverse();
}

function competenciaOptions(competencias, selecionada) {
  const lista = competenciaList(competencias);
  if (!lista.length) return '<option value="">Indisponível</option>';
  return lista
    .map((comp) => `<option value="${escapeAttr(comp)}"${comp === selecionada ? ' selected' : ''}>${escapeHtml(comp)} · ${escapeHtml(competenciaLabel(comp))}</option>`)
    .join('');
}

function centralAvisosHtml(avisos) {
  const lista = Array.isArray(avisos) ? avisos.filter(Boolean) : [];
  if (!lista.length) return '';
  const conhecidos = lista.filter((aviso) => AVISOS_CENTRAL[aviso]);
  const desconhecidos = lista.filter((aviso) => !AVISOS_CENTRAL[aviso]);
  const itens = [
    ...conhecidos.map((aviso) => `<div class="aviso">${icon('alert', 'icon icon-sm')}
      <span>${escapeHtml(AVISOS_CENTRAL[aviso])} <span class="aviso-code mono">${escapeHtml(aviso)}</span></span></div>`),
  ].join('');
  return `${itens ? `<div class="avisos" role="note" aria-label="Avisos da Central">${itens}</div>` : ''}
    ${avisosHtml(desconhecidos)}`;
}

function achadoCardHtml(achado) {
  const confianca = confiancaMeta(achado.confianca);
  const limitacoes = Array.isArray(achado.limitacoes) ? achado.limitacoes.filter(Boolean) : [];
  const hipoteses = Array.isArray(achado.hipoteses) ? achado.hipoteses.filter(Boolean) : [];
  return `<article class="mon-achado mon-conf-${escapeAttr(achado.confianca ?? 'baixa')}">
    <div class="mon-achado-head">
      ${confiancaBadgeHtml(achado.confianca)}
      <span class="chip chip-muted">${escapeHtml(achado.tipo || 'achado')}</span>
      ${achado.competencia ? `<span class="chip chip-muted">${escapeHtml(achado.competencia)} · ${escapeHtml(competenciaLabel(achado.competencia))}</span>` : ''}
      <span class="mon-achado-id mono">${escapeHtml(achado.id ?? '')}</span>
    </div>
    <h3 class="mon-achado-title">${escapeHtml(achado.titulo || 'Achado sem título')}</h3>
    <p class="mon-achado-desc">${escapeHtml(achado.descricao || 'Sem descrição informada pela API.')}</p>

    <dl class="mon-achado-meta">
      <div><dt>Critério</dt><dd>${escapeHtml(achado.criterio || '—')}</dd></div>
      <div><dt>Valor observado</dt><dd class="mono">${escapeHtml(achado.valor_observado || '—')}</dd></div>
      <div><dt>Referência</dt><dd class="mono">${escapeHtml(achado.referencia || '—')}</dd></div>
      <div><dt>Alvo</dt><dd class="mono">${escapeHtml(achado.alvo || '—')}</dd></div>
    </dl>

    <div class="mon-achado-blocks">
      <div class="mon-achado-block">
        <h4>${icon('alert', 'icon icon-xs')} Limitações</h4>
        ${limitacoes.length
    ? `<ul>${limitacoes.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`
    : '<p class="mon-vazio-inline">Nenhuma limitação declarada pela API.</p>'}
      </div>
      <div class="mon-achado-block">
        <h4>${icon('activity', 'icon icon-xs')} Hipóteses de trabalho</h4>
        ${hipoteses.length
    ? `<ul>${hipoteses.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`
    : '<p class="mon-vazio-inline">Nenhuma hipótese sugerida pela API.</p>'}
      </div>
    </div>

    <p class="analytics-note">Confiança ${escapeHtml(confianca.label.toLowerCase())}: o achado é sinal para revisão humana,
      não conclusão. A criação de investigação registra apenas uma hipótese de trabalho.</p>
    <div class="mon-achado-actions">
      <button type="button" class="btn btn-primary btn-sm" data-criar-investigacao="${escapeAttr(achado.id ?? '')}">
        ${icon('shield', 'icon icon-sm')} Criar investigação
      </button>
    </div>
  </article>`;
}

function centralHtml(data) {
  const achados = Array.isArray(data?.achados) ? data.achados : [];
  const alta = achados.filter((item) => item.confianca === 'alta').length;
  const media = achados.filter((item) => item.confianca === 'media').length;
  const baixa = achados.filter((item) => item.confianca === 'baixa').length;

  return `${centralAvisosHtml(data?.avisos)}
    <div class="mon-stack">
      <div class="grid grid-kpi">
        ${kpi({
    label: 'Achados',
    iconName: 'search',
    value: nInt(achados.length),
    sub: `Competência ${escapeHtml(data?.competencia ?? '—')} · ${escapeHtml(competenciaLabel(data?.competencia))}`,
    foot: '<span class="chip chip-muted">sinais, não conclusões</span>',
  })}
        ${kpi({
    label: 'Confiança alta',
    iconName: 'shield',
    value: nInt(alta),
    sub: 'achados com critério e referência declarados',
    foot: '<span class="chip chip-ok">leitura preferencial</span>',
  })}
        ${kpi({
    label: 'Confiança média',
    iconName: 'activity',
    value: nInt(media),
    sub: 'exigem contexto adicional',
  })}
        ${kpi({
    label: 'Confiança baixa',
    iconName: 'alert',
    value: nInt(baixa),
    sub: 'sinal estatístico ou alerta operacional',
    foot: baixa ? '<span class="chip chip-warn">não concluir isoladamente</span>' : '',
  })}
      </div>

      <div class="callout callout-warn">
        ${icon('alert', 'icon icon-sm')}
        <span><strong>Achado não é irregularidade.</strong> Variação, faixa de valor, outlier ou alerta são sinais
          para revisão humana. A Central declara critério, valor, referência, confiança, limitações e hipóteses;
          a conclusão é do operador, registrada em Investigação.</span>
      </div>

      ${achados.length
    ? `<div class="mon-achados">${achados.map(achadoCardHtml).join('')}</div>`
    : `<section class="panel">${emptyStateHtml({
      title: 'Nenhum achado para esta competência',
      detail: 'A Central não encontrou variação institucional, faixa de supersalários, outliers ou alertas novos aplicáveis.',
      hint: 'Ausência de achado não é atestado de regularidade; significa apenas que os critérios atuais não marcaram nada.',
      iconName: 'search',
      actions: `<a class="btn btn-sm" href="${routeHref('monitoramento')}" data-nav>${icon('activity', 'icon icon-sm')} Abrir Monitoramento</a>
        <a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
    })}</section>`}

      <div class="panel-foot mon-foot">
        <span>Gerado em ${escapeHtml(dateTime(data?.gerado_em))} · GET /api/monitoramento/central</span>
        <span class="mono">Cache-Control: no-store</span>
      </div>
    </div>`;
}

/**
 * Converte o achado em valores iniciais do drawer de investigação.
 * `parametros` vem pronto da API; o fallback usa os campos do próprio achado.
 */
function investigacaoInicial(achado) {
  const parametros = achado?.parametros && typeof achado.parametros === 'object'
    ? achado.parametros
    : {};
  const titulo = String(parametros.titulo || achado?.titulo || 'Achado da Central de Inteligência');
  const assunto = String(parametros.assunto || achado?.alvo || achado?.competencia || 'Central de Inteligência');
  const categoria = String(parametros.categoria || 'central');
  const observacoes = [
    `Achado ${achado?.id ?? '—'} · ${achado?.tipo ?? 'central'} · confiança ${achado?.confianca ?? '—'}.`,
    achado?.criterio ? `Critério: ${achado.criterio}` : '',
    achado?.valor_observado ? `Valor observado: ${achado.valor_observado}` : '',
    achado?.referencia ? `Referência: ${achado.referencia}` : '',
    achado?.competencia ? `Competência: ${achado.competencia}` : '',
    'Achado é sinal para revisão humana; não é irregularidade comprovada.',
  ].filter(Boolean).join('\n');
  return {
    titulo: truncate(titulo, 200),
    assunto: truncate(assunto, 300),
    categoria: truncate(categoria, 80),
    observacoes,
  };
}

function abrirInvestigacao(achado) {
  openNovaInvestigacaoDrawer({
    inicial: investigacaoInicial(achado),
    onCreated: (detalhe) => {
      if (!detalhe?.id) return;
      window.location.hash = routeHref('investigacoes', `id=${encodeURIComponent(detalhe.id)}`);
    },
  });
}

export function render(ctx) {
  const { el, filters, competencias } = ctx;
  const lista = competenciaList(competencias);
  const inicial = [centralState.competencia, filters?.competencia, lista[0]]
    .find((comp) => comp && lista.includes(comp)) ?? lista[0] ?? '';
  centralState.competencia = inicial;

  el.innerHTML = pageHeader({
    eyebrow: 'Investigação',
    title: 'Central de Inteligência',
    description: 'Achados determinísticos da competência, com critério, valor, referência, confiança, limitações e hipóteses. A Central organiza sinais para investigação humana; não emite conclusão.',
    iconName: 'shield',
    actions: `<a class="btn btn-sm" href="${routeHref('monitoramento')}" data-nav>${icon('activity', 'icon icon-sm')} Monitoramento</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'A Central usa apenas a competência selecionada abaixo; conjunto e área não recortam os achados.',
  }) + `
    <section class="panel mon-central-panel">
      <div class="panel-head">
        <div class="panel-title">${icon('search', 'icon icon-sm')} Achados da competência
          <span class="panel-sub">calculados sob demanda pela API local</span>
        </div>
      </div>
      <div class="analytics-controls mon-controls">
        <div class="field">
          <label for="mon-central-comp">Competência</label>
          <select id="mon-central-comp" data-central-comp${lista.length ? '' : ' disabled'}>
            ${competenciaOptions(competencias, inicial)}
          </select>
        </div>
        <button type="button" class="btn btn-sm" data-central-recarregar>${icon('refresh', 'icon icon-sm')} Recarregar</button>
      </div>
      <div data-region="mon-central"></div>
    </section>`;

  const compSelect = el.querySelector('[data-central-comp]');
  const regiao = el.querySelector('[data-region="mon-central"]');

  let ativo = true;
  let token = 0;
  let achadosAtuais = [];

  const carregar = async () => {
    const meu = ++token;
    if (!centralState.competencia) {
      regiao.innerHTML = emptyStateHtml({
        title: 'Selecione uma competência',
        detail: 'A Central de Inteligência exige uma competência presente na base local.',
        iconName: 'clock',
      });
      return;
    }
    regiao.setAttribute('aria-busy', 'true');
    regiao.innerHTML = loadingInlineHtml('Reunindo achados e alertas da competência…');
    try {
      const data = await api.getCentral({ competencia: centralState.competencia });
      if (!ativo || meu !== token) return;
      achadosAtuais = Array.isArray(data?.achados) ? data.achados : [];
      regiao.removeAttribute('aria-busy');
      regiao.innerHTML = centralHtml(data);
    } catch (error) {
      if (!ativo || meu !== token) return;
      regiao.removeAttribute('aria-busy');
      regiao.innerHTML = errorStateHtml(error, { retry: true });
      regiao.querySelector('[data-retry]')?.addEventListener('click', carregar);
    }
  };

  compSelect?.addEventListener('change', () => {
    centralState.competencia = compSelect.value;
    carregar();
  });
  el.querySelector('[data-central-recarregar]')?.addEventListener('click', carregar);

  regiao?.addEventListener('click', (event) => {
    const botao = event.target.closest('[data-criar-investigacao]');
    if (!botao) return;
    event.preventDefault();
    const id = botao.dataset.criarInvestigacao;
    const achado = achadosAtuais.find((item) => String(item.id) === String(id));
    if (achado) abrirInvestigacao(achado);
  });

  carregar();

  return () => {
    ativo = false;
    token += 1;
  };
}
