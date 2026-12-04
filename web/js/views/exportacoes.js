import { api, exportarIndicador } from '../api.js';
import { createAsyncPanel, icon, pageHeader, showToast } from '../ui.js';
import { escapeHtml, nInt } from '../utils.js';

const PARAMETROS = [
  { nome: 'competencia', rotulo: 'Competência (AAAAMM)', placeholder: '202610' },
  { nome: 'conjunto', rotulo: 'Conjunto', placeholder: 'folha_mensal@1' },
  { nome: 'area', rotulo: 'Área', placeholder: 'Saúde (opcional)' },
  { nome: 'metrica', rotulo: 'Métrica da série', placeholder: 'soma_bruto' },
  { nome: 'de', rotulo: 'De (AAAAMM)', placeholder: '202501' },
  { nome: 'ate', rotulo: 'Até (AAAAMM)', placeholder: '202610' },
  { nome: 'metodo', rotulo: 'Método de anomalia', placeholder: 'iqr' },
  { nome: 'limiar', rotulo: 'Limiar', placeholder: '1.5' },
  { nome: 'faixas', rotulo: 'Faixas', placeholder: '20000-30000,30000+' },
  { nome: 'precos', rotulo: 'Preços', placeholder: 'nominal' },
  { nome: 'referencia', rotulo: 'Referência IPCA', placeholder: '202610' },
];

export function render(ctx) {
  const { el } = ctx;
  el.innerHTML = pageHeader({
    eyebrow: 'Referência',
    title: 'Exportações',
    description: 'Baixe tabelas agregadas em CSV, Excel ou PDF. Todo arquivo inclui título, filtros, fonte, data de geração, fórmula e limitações. Indicadores detalhados (ranking/perfil) não são exportados por esta rota.',
    iconName: 'download',
  }) + '<div data-region="conteudo"></div>';

  const region = el.querySelector('[data-region="conteudo"]');
  let dispose = null;

  dispose = createAsyncPanel(region, {
    skeleton: 'cards',
    delay: 700,
    loadingText: 'Carregando catálogo de exportações…',
    load: () => Promise.resolve(null),
    render: (target) => {
      // O catálogo de exportação é fechado e independente do registro geral.
      const indicadores = [
        ['base.resumo', 'Resumo da folha'],
        ['base.serie', 'Série temporal'],
        ['base.distribuicao', 'Distribuição por faixas'],
        ['base.orgaos', 'Resumo por órgão/área'],
        ['base.anomalias', 'Anomalias estatísticas'],
        ['base.teto', 'Teto constitucional'],
        ['base.concentracao', 'Concentração'],
        ['base.composicao', 'Composição bruta'],
        ['qualidade.indicadores', 'Indicadores de qualidade'],
        ['qualidade.colunas', 'Qualidade por coluna'],
        ['etl.runs', 'Auditoria ETL — execuções'],
        ['registro.indicadores', 'Registro de indicadores'],
      ];
      target.innerHTML = `<section class="panel">
        <div class="panel-head">
          <div class="panel-title">${icon('download', 'icon icon-sm')} Nova exportação
            <span class="panel-sub">${nInt(indicadores.length)} indicadores agregados</span>
          </div>
        </div>
        <div class="panel-body">
          <div class="callout" style="margin:0 0 14px">
            ${icon('shield', 'icon icon-sm')}
            <span><strong>Privacidade:</strong> a exportação é local e contém apenas agregados. Nome, matrícula e valores individuais não fazem parte destes documentos.</span>
          </div>
          <form data-form class="copilot-config">
            <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(240px,1fr))">
              <label class="field">
                <span>Indicador</span>
                <select name="indicador">
                  ${indicadores.map(([id, titulo]) => `<option value="${id}">${escapeHtml(titulo)} — ${id}</option>`).join('')}
                </select>
              </label>
              <label class="field">
                <span>Formato</span>
                <select name="formato">
                  <option value="csv">CSV</option>
                  <option value="xlsx">Excel (XLSX)</option>
                  <option value="pdf">PDF</option>
                </select>
              </label>
              ${PARAMETROS.map((p) => `<label class="field">
                <span>${escapeHtml(p.rotulo)}</span>
                <input name="${p.nome}" placeholder="${escapeHtml(p.placeholder)}" autocomplete="off">
              </label>`).join('')}
            </div>
            <div class="copilot-actions">
              <span class="analytics-note">Preencha apenas os parâmetros do indicador escolhido. Campos vazios são ignorados.</span>
              <button type="submit" class="btn btn-sm" data-baixar>${icon('download', 'icon icon-sm')} Baixar</button>
            </div>
          </form>
          <p class="analytics-note" style="margin-top:10px">A rota da API é <span class="mono">POST /api/exportacoes</span>; o catálogo está em <span class="mono">GET /api/exportacoes/indicadores</span>.</p>
        </div>
      </section>`;

      const form = target.querySelector('[data-form]');
      const botao = target.querySelector('[data-baixar]');
      form?.addEventListener('submit', async (event) => {
        event.preventDefault();
        const dados = new FormData(form);
        const parametros = {};
        for (const [chave, valor] of dados.entries()) {
          if (chave === 'indicador' || chave === 'formato') continue;
          const texto = String(valor ?? '').trim();
          if (texto) parametros[chave] = texto;
        }
        if (botao) botao.disabled = true;
        try {
          const nome = await exportarIndicador({
            indicador: String(dados.get('indicador') ?? ''),
            formato: String(dados.get('formato') ?? 'csv'),
            parametros,
          });
          showToast(`Exportação gerada: ${nome}`, { type: 'success' });
        } catch (error) {
          showToast(error?.message ?? 'Falha ao exportar.', { type: 'error' });
        } finally {
          if (botao) botao.disabled = false;
        }
      });
    },
  });

  return () => {
    dispose?.();
  };
}
