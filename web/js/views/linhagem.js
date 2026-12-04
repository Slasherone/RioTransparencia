import { api } from '../api.js';
import { getFilters, routeHref } from '../state.js';
import { createAsyncPanel, icon, pageHeader } from '../ui.js';
import { bytes, escapeHtml, nInt } from '../utils.js';

function statusEtapa(status) {
  const mapa = {
    presente: ['ok', 'Presente'],
    ausente: ['danger', 'Ausente'],
    divergente: ['warn', 'Divergente'],
    nao_aplicavel: ['neutral', 'Não aplicável'],
  };
  const [variant, label] = mapa[status] ?? ['neutral', status ?? '—'];
  return `<span class="badge badge-${variant}">${escapeHtml(label)}</span>`;
}

function etapaHtml(etapa) {
  const caminho = etapa.caminho
    ? `<span class="mono" style="font-size:11px;color:var(--text-mute);word-break:break-all">${escapeHtml(etapa.caminho)}</span>`
    : '';
  const sha = etapa.sha256
    ? `<span class="cell-sub mono" title="${escapeHtml(etapa.sha256)}">SHA ${escapeHtml(String(etapa.sha256).slice(0, 16))}…</span>`
    : '';
  const tamanho = etapa.tamanho_bytes !== null && etapa.tamanho_bytes !== undefined
    ? `<span class="chip chip-muted">${bytes(etapa.tamanho_bytes)}</span>`
    : '';
  return `<article class="panel" style="padding:12px">
    <div class="panel-head" style="margin-bottom:6px">
      <div class="panel-title" style="font-size:12px">
        <span class="mono" style="color:var(--text-faint)">${nInt(etapa.ordem)}</span>
        ${escapeHtml(etapa.etapa)}
        ${statusEtapa(etapa.status)}
      </div>
    </div>
    ${caminho}
    <div class="context-line" style="margin-top:6px">${sha}${tamanho}</div>
    ${etapa.detalhe ? `<p class="analytics-note" style="margin-top:6px">${escapeHtml(etapa.detalhe)}</p>` : ''}
  </article>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Referência',
    title: 'Linhagem dos dados',
    description: 'Cadeia rastreável da competência: fonte → arquivo bruto + SHA → inspeção → staging → build/manifest → ponteiro publicado → registro operacional. Nenhuma linha da folha é lida.',
    iconName: 'layers',
    actions: `<a class="btn btn-sm" href="${routeHref('etl')}" data-nav>${icon('activity', 'icon icon-sm')} Auditoria ETL</a>`,
  }) + `<div data-region="seletor" style="margin-bottom:12px"></div><div data-region="conteudo"></div>`;

  const seletor = el.querySelector('[data-region="seletor"]');
  const region = el.querySelector('[data-region="conteudo"]');
  let dispose = null;

  const carregar = (competencia) => {
    dispose?.();
    dispose = createAsyncPanel(region, {
      skeleton: 'cards',
      delay: 800,
      loadingText: 'Resolvendo a cadeia de linhagem…',
      load: () => api.getLinhagem({ competencia }),
      render: (target, response) => {
        const etapas = Array.isArray(response?.etapas) ? response.etapas : [];
        const indicadores = Array.isArray(response?.indicadores) ? response.indicadores : [];
        const avisos = Array.isArray(response?.avisos) ? response.avisos : [];
        const presentes = etapas.filter((item) => item.status === 'presente').length;
        target.innerHTML = `${avisos.length ? `<div class="avisos">${avisos.map((a) => `<div class="aviso">${icon('info', 'icon icon-sm')}<span>${escapeHtml(a)}</span></div>`).join('')}</div>` : ''}
          <div class="context-line">
            <span>Competência <span class="mono">${escapeHtml(response?.competencia ?? competencia)}</span></span>
            <span class="sep">·</span><span>${nInt(presentes)}/${nInt(etapas.length)} etapas presentes</span>
            <span class="sep">·</span><span>${nInt(indicadores.length)} indicadores aplicáveis</span>
          </div>
          <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(260px,1fr));margin-top:12px">
            ${etapas.map(etapaHtml).join('')}
          </div>
          <section class="panel" style="margin-top:14px">
            <div class="panel-head">
              <div class="panel-title">${icon('book', 'icon icon-sm')} Indicadores ligados a esta competência</div>
            </div>
            <div class="panel-body">
              <div class="chips">
                ${indicadores.map((id) => `<a class="chip chip-accent" href="${routeHref('indicadores')}" data-nav title="${escapeHtml(id)}"><span class="mono">${escapeHtml(id)}</span></a>`).join('')}
              </div>
              <p class="analytics-note" style="margin-top:8px">O registro de indicadores descreve fórmula, conjunto, política de duplicidade e limitações. Nenhum valor individual é exposto aqui.</p>
            </div>
          </section>`;
      },
    });
  };

  createAsyncPanel(seletor, {
    skeleton: 'none',
    delay: 0,
    loadingText: 'Carregando competências…',
    load: () => api.getCompetencias(),
    render: (target, response) => {
      const competencias = (Array.isArray(response?.competencias) ? response.competencias : [])
        .map((item) => item.competencia)
        .filter(Boolean)
        .sort()
        .reverse();
      const atual = getFilters().competencia;
      const inicial = competencias.includes(atual) ? atual : (competencias[0] ?? '');
      target.innerHTML = `<section class="panel"><div class="panel-body" style="display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap">
        <label class="field" style="max-width:220px">
          <span>Competência</span>
          <select data-competencia>
            ${competencias.length
              ? competencias.map((c) => `<option value="${c}" ${c === inicial ? 'selected' : ''}>${c}</option>`).join('')
              : '<option value="">Nenhuma competência registrada</option>'}
          </select>
        </label>
        <span class="analytics-note">A linhagem é resolvida sob demanda no disco local.</span>
      </div></section>`;
      const select = target.querySelector('[data-competencia]');
      select?.addEventListener('change', () => carregar(select.value));
      if (inicial) carregar(inicial);
      else region.innerHTML = `<section class="panel"><div class="empty-state"><span class="state-icon">${icon('layers')}</span><p class="state-title">Nenhuma competência registrada</p><p class="state-detail">Execute a coleta e o ETL para gerar a cadeia de linhagem.</p></div></section>`;
    },
  });

  return () => {
    dispose?.();
  };
}
