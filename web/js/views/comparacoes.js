import { routeHref } from '../state.js';
import {
  filterContext,
  icon,
  pageHeader,
} from '../ui.js';
import { escapeHtml } from '../utils.js';
import { mountComparacaoPanel, validateMatricula } from '../components/comparacao.js';
import { mountTimelinePanel } from '../components/timeline.js';

const ESTADO_INICIAL = `<div class="profile-intro">
  <div class="profile-intro-icon">${icon('scale')}</div>
  <div>
    <h2 class="profile-intro-title">Compare um registro com o grupo e veja a linha do tempo</h2>
    <p class="profile-intro-text">
      A comparação posiciona o maior registro da matrícula no grupo escolhido (órgão, área ou
      conjunto inteiro) sem exibir nome de pessoa. A linha do tempo lista os eventos observados
      na base: primeira e última observação, mudanças de unidade ou tipo de folha, lacunas e
      variações remuneratórias.
    </p>
    <div class="limit-grid" style="margin-top:14px">
      <div class="limit-card">
        <h3>${icon('shield', 'icon icon-sm')} Supressão por k</h3>
        <p>Grupos com menos de 5 registros e de 5 matrículas distintas têm média, mediana, percentis e posição suprimidos. A tela não estima nem recalcula esses valores.</p>
      </div>
      <div class="limit-card">
        <h3>${icon('info', 'icon icon-sm')} Ausência ≠ desligamento</h3>
        <p>Uma competência sem registro não confirma desligamento. A fonte não traz situação funcional, admissão ou exoneração.</p>
      </div>
      <div class="limit-card">
        <h3>${icon('alert', 'icon icon-sm')} Registro ≠ pessoa</h3>
        <p>A comparação é por registro de pagamento. Matrícula igual não prova mesma pessoa e vínculos não são consolidados.</p>
      </div>
    </div>
  </div>
</div>`;

export function render(ctx) {
  const { el, filters } = ctx;
  const conjunto = filters?.conjunto ?? 'folha_mensal@1';
  const competencia = filters?.competencia ?? '';

  el.innerHTML = pageHeader({
    eyebrow: 'Indivíduo',
    title: 'Comparações',
    description: 'Comparação contextual de uma matrícula com o grupo do órgão, da área ou da Prefeitura e linha do tempo dos eventos observados. Sem nome de pessoa e sem persistir o identificador.',
    iconName: 'scale',
    actions: `<a class="btn btn-sm" href="${routeHref('rankings')}" data-nav>${icon('trophy', 'icon icon-sm')} Rankings</a>
      <a class="btn btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>`,
  }) + filterContext(filters, {
    note: 'A comparação usa a competência global; a linha do tempo percorre as competências em que a matrícula aparece.',
  });

  el.innerHTML += `
    <section class="panel profile-search-panel">
      <div class="panel-head">
        <div class="panel-title">${icon('search', 'icon icon-sm')} Buscar matrícula
          <span class="panel-sub">texto exato · zeros à esquerda preservados</span>
        </div>
      </div>
      <div class="panel-body">
        <form class="profile-search-form" data-search-form novalidate>
          <div class="profile-search-field">
            <label class="sr-only" for="comparacoes-matricula">Matrícula</label>
            ${icon('search', 'icon icon-sm')}
            <input id="comparacoes-matricula" data-matricula type="text" inputmode="text"
                   autocomplete="off" autocapitalize="off" spellcheck="false"
                   maxlength="32" placeholder="Digite a matrícula exata (ex.: 0001234)"
                   aria-describedby="comparacoes-matricula-help">
          </div>
          <button type="submit" class="btn btn-primary" data-buscar>${icon('search', 'icon icon-sm')} Comparar</button>
        </form>
        <p id="comparacoes-matricula-help" class="analytics-note" style="margin-top:8px">
          Somente dígitos, letras, ponto, hífen ou sublinhado (1 a 32 caracteres). A matrícula não é
          gravada na URL, no armazenamento local nem em logs.
        </p>
        <p class="profile-form-error" data-form-error role="alert" hidden></p>
      </div>
    </section>

    <div data-region="comparacoes-resultado" style="margin-top:14px"></div>`;

  const form = el.querySelector('[data-search-form]');
  const input = el.querySelector('[data-matricula]');
  const formError = el.querySelector('[data-form-error]');
  const result = el.querySelector('[data-region="comparacoes-resultado"]');

  let comparacaoPanel = null;
  let timelinePanel = null;

  const setFormError = (message) => {
    if (!formError) return;
    if (message) {
      formError.textContent = message;
      formError.hidden = false;
    } else {
      formError.textContent = '';
      formError.hidden = true;
    }
  };

  const cleanupPanels = () => {
    comparacaoPanel?.destroy();
    comparacaoPanel = null;
    timelinePanel?.destroy();
    timelinePanel = null;
  };

  const mostrarInicial = () => {
    cleanupPanels();
    result.innerHTML = `<section class="panel">${ESTADO_INICIAL}</section>`;
  };

  const montarResultado = (matricula) => {
    cleanupPanels();
    result.innerHTML = `
      <section class="panel">
        <div class="panel-head">
          <div class="panel-title">${icon('users', 'icon icon-sm')} Matrícula consultada
            <span class="panel-sub">comparação e linha do tempo abaixo</span>
          </div>
          <span class="badge badge-neutral mono">${escapeHtml(matricula)}</span>
        </div>
        <div class="panel-body">
          <div class="comparacao-links">
            <a class="btn btn-sm" href="${routeHref('perfil')}" data-nav title="Abrir o perfil individual (a matrícula não é colocada na URL)">
              ${icon('users', 'icon icon-sm')} Perfil individual
            </a>
            <a class="btn btn-sm" href="${routeHref('rankings')}" data-nav>${icon('trophy', 'icon icon-sm')} Rankings</a>
            <button type="button" class="btn btn-sm btn-ghost" data-limpar>${icon('refresh', 'icon icon-sm')} Limpar busca</button>
          </div>
          <p class="analytics-note" style="margin-top:10px">
            Competência da comparação: <span class="mono">${escapeHtml(competencia || '—')}</span>
            · conjunto <span class="mono">${escapeHtml(conjunto)}</span>.
            O link do perfil abre a tela sem o identificador: a matrícula nunca é gravada na URL.
          </p>
        </div>
      </section>
      <div data-region="comparacao" style="margin-top:14px"></div>
      <div data-region="timeline" style="margin-top:14px"></div>`;

    comparacaoPanel = mountComparacaoPanel(result.querySelector('[data-region="comparacao"]'), {
      matricula,
      competencia,
      conjunto,
    });
    timelinePanel = mountTimelinePanel(result.querySelector('[data-region="timeline"]'), {
      matricula,
      conjunto,
      limiteCompetencias: 70,
      limiarVariacao: 30,
    });

    result.querySelector('[data-limpar]')?.addEventListener('click', () => {
      if (input) input.value = '';
      setFormError('');
      mostrarInicial();
      input?.focus();
    });
  };

  form?.addEventListener('submit', (event) => {
    event.preventDefault();
    const validacao = validateMatricula(input?.value);
    setFormError('');
    if (!validacao.ok) {
      setFormError(validacao.error);
      input?.focus();
      return;
    }
    montarResultado(validacao.matricula);
  });

  mostrarInicial();
  input?.focus();

  return () => {
    cleanupPanels();
  };
}
