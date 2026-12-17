/**
 * Passagem temporária de matrícula entre telas — apenas em memória.
 *
 * Decisão D064: a matrícula nunca entra na URL da aplicação (hash),
 * localStorage, sessionStorage, console ou log. Ao navegar do
 * ranking/análise para o Perfil, a matrícula fica em uma variável de módulo e
 * é consumida uma única vez pela tela de Perfil. A consulta seguinte à API
 * local ainda usa a rota detalhada GET /api/analytics/perfil?matricula=...
 * (visível no histórico de rede local e coberta por --no-access-log; migração
 * para corpo/POST é evolução registrada em D064). Recarregar a página descarta
 * o alvo e volta ao formulário de busca.
 */

let perfilAlvo = null;

export function setPerfilAlvo(matricula) {
  const value = String(matricula ?? '').trim();
  perfilAlvo = value || null;
}

export function consumirPerfilAlvo() {
  const value = perfilAlvo;
  perfilAlvo = null;
  return value;
}

export function limparPerfilAlvo() {
  perfilAlvo = null;
}

export function abrirPerfil(navigate, matricula) {
  setPerfilAlvo(matricula);
  if (typeof navigate === 'function') navigate('perfil');
  else window.location.hash = '#/perfil';
}
