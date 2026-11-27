/**
 * Faixas de remuneração configuráveis (Supersalários e Distribuição).
 *
 * - A configuração vive no backend (`/api/configuracoes/faixas`) e é versionada.
 * - A validação local antecipa as mesmas regras do backend (1 a 10 valores,
 *   positivos, ordem crescente estrita, sem duplicidade). Em caso de erro, a
 *   mensagem do backend é exibida.
 * - Se a leitura falhar, a tela continua com o padrão e informa a indisponibilidade.
 */

import { api } from '../api.js';
import {
  closeDrawer,
  icon,
  loadingInlineHtml,
  openDrawer,
  setButtonBusy,
  showToast,
} from '../ui.js';
import { dateTime, escapeAttr, escapeHtml, money, nInt } from '../utils.js';

export const FAIXAS_PADRAO = ['20000.00', '30000.00', '40000.00', '50000.00'];

const MAX_FAIXAS = 10;

/** Normaliza a resposta da API (ou ausência dela) em uma configuração segura. */
export function normalizarConfig(raw) {
  const lista = Array.isArray(raw?.faixas)
    ? raw.faixas.map((item) => String(item ?? '').trim()).filter(Boolean)
    : [];
  return {
    chave: typeof raw?.chave === 'string' && raw.chave ? raw.chave : 'faixas_remuneracao',
    faixas: lista.length ? lista : [...FAIXAS_PADRAO],
    versao: Number.isFinite(Number(raw?.versao)) ? Number(raw.versao) : 0,
    origem: raw?.origem === 'configurado' ? 'configurado' : 'padrao',
    updated_at: typeof raw?.updated_at === 'string' ? raw.updated_at : null,
  };
}

/** Parâmetro `faixas` esperado pelos endpoints analíticos. */
export function faixasParam(config) {
  return normalizarConfig(config).faixas.join(',');
}

/**
 * Intervalos de distribuição derivados dos limites configurados:
 * `0-limite1, limite1-limite2, …, ultimo+`.
 * Usado apenas para montar o parâmetro da API de distribuição.
 */
export function faixasRanges(config) {
  const valores = normalizarConfig(config).faixas
    .map((faixa) => Number(faixa))
    .filter((numero) => Number.isFinite(numero) && numero > 0);
  if (!valores.length) return '';
  const intervalos = [`0-${valores[0]}`];
  for (let index = 1; index < valores.length; index += 1) {
    intervalos.push(`${valores[index - 1]}-${valores[index]}`);
  }
  intervalos.push(`${valores[valores.length - 1]}+`);
  return intervalos.join(',');
}

/**
 * Valida o texto digitado. Retorna `{ ok, faixas, error }`.
 * Aceita vírgula como separador de lista e ponto como separador decimal.
 */
export function parseFaixas(text) {
  const tokens = String(text ?? '')
    .replaceAll(';', ',')
    .split(',')
    .map((token) => token.trim())
    .filter(Boolean);

  if (!tokens.length) {
    return { ok: false, faixas: [], error: 'Informe ao menos uma faixa.' };
  }
  if (tokens.length > MAX_FAIXAS) {
    return { ok: false, faixas: [], error: `Use no máximo ${MAX_FAIXAS} faixas.` };
  }

  const valores = [];
  for (const token of tokens) {
    if (!/^\d+(?:\.\d{1,2})?$/.test(token)) {
      return {
        ok: false,
        faixas: [],
        error: `Valor inválido: “${token}”. Use apenas números, com ponto decimal (ex.: 20000 ou 20000.50).`,
      };
    }
    const numero = Number(token);
    if (!Number.isFinite(numero) || numero <= 0) {
      return { ok: false, faixas: [], error: 'Todos os valores devem ser positivos.' };
    }
    valores.push({ texto: token, numero });
  }

  for (let index = 1; index < valores.length; index += 1) {
    if (valores[index].numero <= valores[index - 1].numero) {
      return {
        ok: false,
        faixas: [],
        error: 'As faixas devem estar em ordem crescente estrita, sem valores repetidos.',
      };
    }
  }

  return { ok: true, faixas: valores.map((item) => item.texto), error: '' };
}

function origemBadge(config) {
  const configurado = config.origem === 'configurado';
  const title = config.updated_at
    ? `Atualizado em ${dateTime(config.updated_at)}`
    : 'Configuração padrão do projeto';
  return `<span class="badge badge-${configurado ? 'info' : 'neutral'}" title="${escapeAttr(title)}">
    ${configurado ? 'Configurado' : 'Padrão'} · v${escapeHtml(nInt(config.versao))}
  </span>`;
}

/**
 * Barra com as faixas atuais, origem/versão e botão de edição.
 * O chamador deve ligar `[data-editar-faixas]`.
 */
export function faixasBarHtml(config, { indisponivel = false, label = 'Faixas em uso' } = {}) {
  const atual = normalizarConfig(config);
  return `<div class="faixas-bar" role="region" aria-label="Faixas de remuneração em uso">
    <div class="faixas-bar-main">
      ${icon('coins', 'icon icon-sm')}
      <span class="faixas-bar-label">${escapeHtml(label)}</span>
      <span class="faixas-list">${atual.faixas.map((faixa) => `<span class="chip chip-muted mono">${escapeHtml(money(faixa))}</span>`).join('')}</span>
    </div>
    <div class="faixas-bar-side">
      ${origemBadge(atual)}
      <button type="button" class="btn btn-sm" data-editar-faixas>${icon('sliders', 'icon icon-sm')} Editar faixas</button>
    </div>
    ${indisponivel ? `<p class="faixas-bar-note">${icon('alert', 'icon icon-xs')}
      Não foi possível carregar a configuração salva; a tela usa o padrão do projeto. A consulta continua disponível.</p>` : ''}
  </div>`;
}

function editorHtml(config, { indisponivel = false } = {}) {
  const configurado = config.origem === 'configurado';
  return `<div class="faixas-editor">
    ${indisponivel ? `<div class="callout callout-warn">
      ${icon('alert', 'icon icon-sm')}
      <span>A configuração salva não pôde ser lida. Os valores abaixo são o padrão do projeto; você ainda pode tentar salvar uma nova configuração.</span>
    </div>` : ''}
    <div class="faixas-editor-section">
      <h3>${icon('sliders', 'icon icon-sm')} Valores das faixas</h3>
      <p class="analytics-note">
        De 1 a ${MAX_FAIXAS} valores positivos, separados por vírgula, em ordem crescente estrita e sem repetição.
        Use ponto como separador decimal. As faixas são cumulativas e analíticas — não são limites jurídicos.
      </p>
      <label class="field faixas-field" for="faixas-input">
        <span>Faixas (R$)</span>
        <input id="faixas-input" data-faixas-input type="text" inputmode="decimal"
               autocomplete="off" autocapitalize="off" spellcheck="false"
               value="${escapeAttr(config.faixas.join(', '))}"
               aria-describedby="faixas-input-help">
      </label>
      <p id="faixas-input-help" class="analytics-note">Exemplo: 20000, 30000, 40000, 50000</p>
      <div class="faixas-preview" data-faixas-preview aria-live="polite"></div>
      <p class="profile-form-error" data-faixas-erro role="alert" hidden></p>
    </div>

    <div class="faixas-editor-section">
      <h3>${icon('info', 'icon icon-sm')} Origem e versionamento</h3>
      <dl class="metric-list">
        <div class="metric-item"><dt>Chave</dt><dd>${escapeHtml(config.chave)}</dd></div>
        <div class="metric-item"><dt>Origem</dt><dd>${configurado ? 'Configurado' : 'Padrão'}</dd></div>
        <div class="metric-item"><dt>Versão</dt><dd>v${escapeHtml(nInt(config.versao))}</dd></div>
        <div class="metric-item"><dt>Atualizado em</dt><dd>${escapeHtml(dateTime(config.updated_at))}</dd></div>
      </dl>
      <p class="analytics-note">Salvar incrementa a versão corrente no backend e refaz a consulta desta tela. O valor anterior não é guardado nesta entrega.</p>
    </div>

    <div class="faixas-editor-actions">
      <button type="button" class="btn btn-primary" data-faixas-salvar>${icon('check', 'icon icon-sm')} Salvar faixas</button>
      <button type="button" class="btn btn-ghost" data-faixas-cancelar>Cancelar</button>
    </div>
  </div>`;
}

/**
 * Abre o editor de faixas em drawer acessível.
 * `onSaved(config)` é chamado após salvar com sucesso.
 */
export function openFaixasEditor({ config = null, onSaved = null } = {}) {
  let atual = normalizarConfig(config);
  let indisponivel = false;

  const drawer = openDrawer({
    eyebrow: 'Configuração',
    title: 'Faixas de remuneração',
    sub: 'Pisos inclusivos de valor bruto usados em Supersalários e Distribuição',
    body: `<div data-faixas-editor>${loadingInlineHtml('Carregando faixas configuradas…')}</div>`,
  });

  const region = drawer?.element?.querySelector('[data-faixas-editor]');
  if (!region) return;

  const render = () => {
    region.innerHTML = editorHtml(atual, { indisponivel });
    bind();
  };

  const bind = () => {
    const input = region.querySelector('[data-faixas-input]');
    const preview = region.querySelector('[data-faixas-preview]');
    const erro = region.querySelector('[data-faixas-erro]');
    const salvar = region.querySelector('[data-faixas-salvar]');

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

    const atualizarPreview = () => {
      if (!preview) return;
      const parsed = parseFaixas(input?.value);
      if (!parsed.ok) {
        preview.innerHTML = `<span class="faixas-preview-erro">${escapeHtml(parsed.error)}</span>`;
        return;
      }
      preview.innerHTML = `<span class="faixas-preview-label">Pré-visualização</span>
        ${parsed.faixas.map((faixa) => `<span class="chip chip-accent mono">${escapeHtml(money(faixa))}</span>`).join('')}
        <span class="analytics-note">${parsed.faixas.length} ${parsed.faixas.length === 1 ? 'faixa' : 'faixas'}</span>`;
    };

    const submeter = async () => {
      const parsed = parseFaixas(input?.value);
      if (!parsed.ok) {
        mostrarErro(parsed.error);
        input?.focus();
        return;
      }
      mostrarErro('');
      setButtonBusy(salvar, true, 'Salvando…');
      try {
        const salvo = normalizarConfig(await api.putConfigFaixas({ faixas: parsed.faixas }));
        closeDrawer();
        showToast(`Faixas atualizadas (v${salvo.versao}). A consulta foi refeita.`, { type: 'ok' });
        if (typeof onSaved === 'function') onSaved(salvo);
      } catch (error) {
        mostrarErro(error?.message ?? 'Não foi possível salvar as faixas.');
        setButtonBusy(salvar, false);
      }
    };

    input?.addEventListener('input', () => {
      mostrarErro('');
      atualizarPreview();
    });
    input?.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        submeter();
      }
    });
    salvar?.addEventListener('click', submeter);
    region.querySelector('[data-faixas-cancelar]')?.addEventListener('click', () => closeDrawer());

    atualizarPreview();
    input?.focus();
    try { input?.setSelectionRange(input.value.length, input.value.length); } catch { /* ignore */ }
  };

  render();

  // Reconsulta a configuração para exibir origem/versão atuais, sem bloquear a tela.
  api.getConfigFaixas()
    .then((raw) => {
      if (!region.isConnected) return;
      const anterior = JSON.stringify(atual);
      atual = normalizarConfig(raw);
      indisponivel = false;
      if (JSON.stringify(atual) !== anterior) render();
    })
    .catch(() => {
      if (!region.isConnected) return;
      indisponivel = true;
      render();
    });
}
