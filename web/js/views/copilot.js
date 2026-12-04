import { api } from '../api.js';
import { getFilters, routeHref } from '../state.js';
import { createAsyncPanel, icon, pageHeader, showToast } from '../ui.js';
import { escapeHtml } from '../utils.js';

const CAMPOS_CONFIG = [
  { nome: 'base_url', rotulo: 'URL base (OpenAI-compatible)', tipo: 'text', placeholder: 'http://127.0.0.1:11434/v1', dica: 'Ollama: http://127.0.0.1:11434/v1 · LM Studio: http://127.0.0.1:1234/v1' },
  { nome: 'modelo', rotulo: 'Modelo', tipo: 'text', placeholder: 'llama3.2', dica: 'Nome exato do modelo carregado no servidor local.' },
  { nome: 'api_key', rotulo: 'Chave (opcional)', tipo: 'password', placeholder: 'deixe em branco para manter', dica: 'Fica apenas no SQLite local; nunca é devolvida pela API.' },
  { nome: 'timeout_s', rotulo: 'Timeout (s)', tipo: 'number', min: 5, max: 180, step: 1, dica: 'Tempo máximo de cada chamada ao modelo.' },
  { nome: 'temperatura', rotulo: 'Temperatura', tipo: 'number', min: 0, max: 2, step: 0.1, dica: '0 = mais determinístico; 2 = mais criativo.' },
  { nome: 'max_tokens', rotulo: 'Máx. tokens', tipo: 'number', min: 64, max: 4096, step: 64, dica: 'Limite da resposta do modelo.' },
  { nome: 'max_iteracoes', rotulo: 'Máx. iterações', tipo: 'number', min: 1, max: 8, step: 1, dica: 'Limite do laço de ferramentas.' },
];

function campoHtml(campo, valor) {
  const atributos = [
    `name="${campo.nome}"`,
    `type="${campo.tipo}"`,
    campo.placeholder ? `placeholder="${escapeHtml(campo.placeholder)}"` : '',
    campo.min !== undefined ? `min="${campo.min}"` : '',
    campo.max !== undefined ? `max="${campo.max}"` : '',
    campo.step !== undefined ? `step="${campo.step}"` : '',
  ].filter(Boolean).join(' ');
  return `<label class="field">
    <span>${escapeHtml(campo.rotulo)}</span>
    <input ${atributos} value="${campo.nome === 'api_key' ? '' : escapeHtml(valor ?? '')}" autocomplete="off">
    ${campo.dica ? `<span class="field-help">${escapeHtml(campo.dica)}</span>` : ''}
  </label>`;
}

function bolhaHtml(papel, conteudo, ferramentas = []) {
  const classe = papel === 'user' ? 'copilot-user' : 'copilot-assistant';
  const rotulo = papel === 'user' ? 'Você' : 'Rio Copilot';
  const chips = ferramentas.length
    ? `<div class="chips" style="margin-top:8px">${ferramentas.map((f) => `<span class="chip ${f.ok ? 'chip-ok' : 'chip-warn'}" title="Ferramenta acionada"><span class="mono">${escapeHtml(f.ferramenta)}</span>${f.ok ? '' : ' · falhou'}</span>`).join('')}</div>`
    : '';
  return `<div class="copilot-msg ${classe}">
    <div class="copilot-who">${escapeHtml(rotulo)}</div>
    <div class="copilot-text">${escapeHtml(conteudo).replace(/\n/g, '<br>')}</div>
    ${chips}
  </div>`;
}

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Investigação',
    title: 'Rio Copilot',
    description: 'Assistente opcional e local. Ele escolhe ferramentas de leitura agregada; o backend calcula os números. Nenhum nome, matrícula ou valor individual é enviado ao modelo.',
    iconName: 'activity',
    actions: `<a class="btn btn-sm" href="${routeHref('indicadores')}" data-nav>${icon('book', 'icon icon-sm')} Indicadores</a>`,
  }) + '<div data-region="status"></div><div data-region="chat" style="margin-top:14px"></div>';

  const statusRegion = el.querySelector('[data-region="status"]');
  const chatRegion = el.querySelector('[data-region="chat"]');
  let disposeStatus = null;
  let mensagens = [];
  let enviando = false;

  const limparChat = () => {
    mensagens = [];
    chatRegion.innerHTML = '';
  };

  const montarChat = (ativo) => {
    chatRegion.innerHTML = `<section class="panel">
      <div class="panel-head">
        <div class="panel-title">${icon('activity', 'icon icon-sm')} Conversa
          <span class="panel-sub">não persistida no navegador</span>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" data-limpar>${icon('refresh', 'icon icon-sm')} Limpar</button>
      </div>
      <div class="panel-body">
        ${ativo
          ? `<div data-mensagens class="copilot-thread" aria-live="polite"></div>
             <form data-form class="copilot-form">
               <label class="sr-only" for="copilot-input">Pergunta para o Rio Copilot</label>
               <textarea id="copilot-input" data-input rows="3" maxlength="2000" placeholder="Ex.: como evoluiu a folha nos últimos 12 meses? Quais órgãos tiveram maior variação?"></textarea>
               <div class="copilot-actions">
                 <span class="analytics-note">O contexto global (competência e conjunto) é enviado junto.</span>
                 <button type="submit" class="btn btn-sm" data-enviar>${icon('arrow-right', 'icon icon-sm')} Enviar</button>
               </div>
             </form>`
          : `<div class="callout" style="margin:0">${icon('info', 'icon icon-sm')}<span>Ative o Copilot na configuração acima para conversar. A aplicação continua funcionando normalmente sem ele.</span></div>`}
      </div>
    </section>`;

    const thread = chatRegion.querySelector('[data-mensagens]');
    const form = chatRegion.querySelector('[data-form]');
    const input = chatRegion.querySelector('[data-input]');
    const botao = chatRegion.querySelector('[data-enviar]');
    const renderThread = () => {
      if (!thread) return;
      thread.innerHTML = mensagens.length
        ? mensagens.map((m) => bolhaHtml(m.role, m.content, m.ferramentas ?? [])).join('')
        : `<p class="state-hint">Pergunte sobre agregados: evolução da folha, órgãos, anomalias, teto, qualidade ou indicadores.</p>`;
      thread.scrollTop = thread.scrollHeight;
    };
    renderThread();

    chatRegion.querySelector('[data-limpar]')?.addEventListener('click', () => {
      limparChat();
      montarChat(ativo);
    });

    form?.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (enviando) return;
      const texto = String(input?.value ?? '').trim();
      if (!texto) return;
      enviando = true;
      if (botao) botao.disabled = true;
      const anterior = mensagens.slice(-6).map((m) => ({ role: m.role, content: m.content }));
      mensagens.push({ role: 'user', content: texto });
      input.value = '';
      renderThread();
      const filtros = getFilters();
      try {
        const resposta = await api.copilotChat({
          mensagem: texto,
          historico: anterior,
          competencia: filtros.competencia || null,
          conjunto: filtros.conjunto || null,
        });
        mensagens.push({
          role: 'assistant',
          content: resposta?.resposta ?? 'Sem resposta.',
          ferramentas: Array.isArray(resposta?.ferramentas) ? resposta.ferramentas : [],
        });
        renderThread();
        const limitacoes = Array.isArray(resposta?.limitacoes) ? resposta.limitacoes : [];
        if (limitacoes.length) {
          thread.insertAdjacentHTML('beforeend', `<p class="analytics-note">${escapeHtml(limitacoes.join(' '))}</p>`);
        }
      } catch (error) {
        mensagens.push({ role: 'assistant', content: `Não foi possível responder: ${error?.message ?? 'erro desconhecido'}` });
        renderThread();
        showToast(error?.message ?? 'Falha ao consultar o Copilot.', { type: 'error' });
      } finally {
        enviando = false;
        if (botao) botao.disabled = false;
        input?.focus();
      }
    });
  };

  const carregarStatus = () => {
    disposeStatus?.();
    disposeStatus = createAsyncPanel(statusRegion, {
      skeleton: 'cards',
      delay: 700,
      loadingText: 'Consultando configuração do Copilot…',
      load: () => api.getCopilotStatus(),
      render: (target, status) => {
        const ativo = Boolean(status?.ativo);
        target.innerHTML = `<section class="panel">
          <div class="panel-head">
            <div class="panel-title">${icon('shield', 'icon icon-sm')} Configuração local
              <span class="panel-sub">${ativo ? '<span class="badge badge-ok">ativo</span>' : '<span class="badge badge-neutral">desligado</span>'} · versão ${escapeHtml(status?.versao ?? 0)}</span>
            </div>
            <a class="btn btn-ghost btn-sm" href="${routeHref('metodologia')}" data-nav>${icon('book', 'icon icon-sm')} Metodologia</a>
          </div>
          <div class="panel-body">
            <div class="callout" style="margin:0 0 14px">
              ${icon('info', 'icon icon-sm')}
              <span><strong>Privacidade:</strong> por padrão, apenas endpoints locais (127.0.0.1/localhost). O modelo recebe agregados; nome e matrícula nunca entram no contexto. A resposta não substitui análise humana.</span>
            </div>
            <form data-config class="copilot-config">
              <label class="field field-check">
                <input type="checkbox" name="ativo" ${ativo ? 'checked' : ''}>
                <span>Ativar o Rio Copilot</span>
              </label>
              <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(230px,1fr))">
                ${CAMPOS_CONFIG.map((campo) => campoHtml(campo, status?.[campo.nome])).join('')}
              </div>
              <label class="field field-check">
                <input type="checkbox" name="permitir_remoto" ${status?.permitir_remoto ? 'checked' : ''}>
                <span>Permitir endpoint remoto (não recomendado; pode expor dados a terceiros)</span>
              </label>
              <label class="field field-check">
                <input type="checkbox" name="limpar_api_key">
                <span>Remover a chave de API salva</span>
              </label>
              <div class="copilot-actions">
                <span class="analytics-note">Chave configurada: ${status?.api_key_configurada ? 'sim' : 'não'} · endpoint local: ${status?.endpoint_local ? 'sim' : 'não'}</span>
                <button type="submit" class="btn btn-sm" data-salvar>${icon('check', 'icon icon-sm')} Salvar configuração</button>
              </div>
            </form>
            <div class="chips" style="margin-top:12px">
              ${(status?.ferramentas ?? []).map((nome) => `<span class="chip chip-muted mono" title="Ferramenta disponível">${escapeHtml(nome)}</span>`).join('')}
            </div>
          </div>
        </section>`;

        const form = target.querySelector('[data-config]');
        form?.addEventListener('submit', async (event) => {
          event.preventDefault();
          const dados = new FormData(form);
          const payload = {
            ativo: dados.get('ativo') === 'on',
            base_url: String(dados.get('base_url') ?? '').trim(),
            modelo: String(dados.get('modelo') ?? '').trim(),
            api_key: String(dados.get('api_key') ?? '').trim() || null,
            limpar_api_key: dados.get('limpar_api_key') === 'on',
            timeout_s: Number(dados.get('timeout_s') ?? 60),
            temperatura: Number(dados.get('temperatura') ?? 0.2),
            max_tokens: Number(dados.get('max_tokens') ?? 800),
            max_iteracoes: Number(dados.get('max_iteracoes') ?? 4),
            permitir_remoto: dados.get('permitir_remoto') === 'on',
          };
          try {
            const salvo = await api.putCopilotConfig(payload);
            showToast('Configuração do Copilot salva.', { type: 'success' });
            carregarStatus();
            montarChat(Boolean(salvo.ativo));
          } catch (error) {
            showToast(error?.message ?? 'Não foi possível salvar a configuração.', { type: 'error' });
          }
        });

        montarChat(ativo);
      },
    });
  };

  carregarStatus();
  return () => {
    disposeStatus?.();
  };
}
