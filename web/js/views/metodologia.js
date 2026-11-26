import { routeHref } from '../state.js';
import { icon, pageHeader } from '../ui.js';

const COLUNAS = [
  ['NOME', 'Texto (cp1252)', 'Nome informado na fonte. Não é usado em agregações.'],
  ['MATRICULA', 'Texto', 'Identificador funcional. Existem zeros à esquerda; nunca é lida como inteiro.'],
  ['SIGLA_UA', 'Texto', 'Unidade administrativa em domínio aberto, sem dicionário oficial.'],
  ['TIPO_FOLHA', 'Texto', 'Tipo de folha em domínio aberto; valores podem estar truncados em 20 caracteres.'],
  ['REMUNERAÇÃO BRUTA', 'Decimal (texto)', 'Valor oficial reportado.'],
  ['DESCONTOS DE PREVIDÊNCIA', 'Decimal (texto)', 'Desconto oficial reportado.'],
  ['DESCONTOS DE IR', 'Decimal (texto)', 'Desconto oficial reportado.'],
  ['OUTROS DESCONTOS', 'Decimal (texto)', 'Desconto oficial reportado.'],
  ['DESCONTOS EXCEDENTE DE TETO', 'Decimal (texto)', 'Desconto reportado; não é o teto constitucional.'],
  ['REMUNERAÇÃO LÍQUIDA', 'Decimal (texto)', 'Aceita sinal negativo; o valor é preservado.'],
];

const CONJUNTOS = [
  {
    id: 'folha_mensal@1',
    definicao: 'TIPO_FOLHA = NORMAL',
    status: 'Aprovado',
    variant: 'ok',
    nota: 'Conjunto padrão da folha mensal. Não inclui complementos nem eventos.',
  },
  {
    id: 'complementos@1',
    definicao: 'TIPO_FOLHA ≠ NORMAL',
    status: 'Proposto',
    variant: 'warn',
    nota: 'Partição por exclusão: garante cobertura total, mas não afirma que os tipos tenham a mesma natureza.',
  },
];

const LIMITACOES = [
  {
    titulo: 'Sem cargo, categoria, função ou situação funcional',
    texto: 'A fonte não entrega esses campos. Nenhuma tela os exibe ou os estima. Comparações por cargo são impossíveis com esta base.',
  },
  {
    titulo: 'TIPO_FOLHA sem dicionário oficial',
    texto: 'São 22 valores em 202111 e 27 em 202610. Três e cinco valores, respectivamente, têm exatamente 20 caracteres, compatível com truncamento na origem. Os rótulos não são completados por inferência.',
  },
  {
    titulo: 'Somar todas as linhas não produz a folha total',
    texto: 'Em 202610, a soma bruta de todas as linhas é R$ 1.654.553.945,79, mas agrega folhas de naturezas diferentes (normal, previdenciária, suplementos, rescisão, férias, 13º). Todo indicador declara o conjunto usado.',
  },
  {
    titulo: 'A chave natural não é única',
    texto: 'Em 202111 há 231.789 linhas para 230.776 chaves (1.013 excedentes); em 202610, 282.099 linhas para 280.525 chaves (1.574 excedentes). A identidade do registro é física: competência + SHA-256 + linha de origem.',
  },
  {
    titulo: 'Duplicidade preservada, nunca removida',
    texto: 'Na base inteira: 104.036 grupos de duplicidade exata (227.827 linhas envolvidas, 123.791 linhas extras) em 53 de 70 competências; 191.786 chaves com mais de um registro. Todas as linhas estão marcadas e somam o total.',
  },
  {
    titulo: 'Remuneração líquida pode ser negativa',
    texto: 'São 10.349 linhas (0,0598%) em todas as 70 competências — 118 em 202111 e 107 em 202610. O sinal não é erro: pode representar desconto maior que o líquido. O valor é preservado e contabilizado, sem correção.',
  },
  {
    titulo: 'A identidade contábil não fecha',
    texto: 'Bruto menos a soma dos descontos não reproduz o líquido em 68,25% das linhas de 202111 e 32,77% de 202610; o desvio é sempre negativo (mediana de R$ 654,26 e R$ 2.164,46 na parcela divergente). Nas linhas sem desconto a identidade fecha em 100%, o que confirma o parsing. Bruto, líquido e cada desconto são valores oficiais independentes.',
  },
  {
    titulo: 'Teto constitucional é inconclusivo',
    texto: 'A fonte não informa a natureza de cada parcela. A coluna DESCONTOS EXCEDENTE DE TETO é um desconto reportado, não o limite legal. O módulo de teto deve usar tabela de vigência e classificar como inconclusivo o que não for determinável.',
  },
  {
    titulo: 'SIGLA_UA exige mapeamento',
    texto: 'São 4.870 valores distintos em 202111 e 5.071 em 202610, misturando códigos hierárquicos e nomes por extenso. Agrupar por órgão é aproximação documentada, com cobertura exibida — não um fato da fonte.',
  },
];

export function render(ctx) {
  const { el } = ctx;

  el.innerHTML = pageHeader({
    eyebrow: 'Referência',
    title: 'Metodologia e limitações',
    description: 'O que a base oficial contém, como os conjuntos de folha são definidos e o que não pode ser afirmado a partir dela. Números agregados reproduzidos de docs/DATA_SOURCES.md §6.',
    iconName: 'book',
    actions: `<a class="btn btn-sm" href="${routeHref('qualidade')}" data-nav>${icon('shield', 'icon icon-sm')} Qualidade dos dados</a>`,
  }) + `
  <div class="grid grid-main-side">
    <article class="prose">
      <div class="callout">
        ${icon('info', 'icon icon-sm')}
        <span><strong>Fonte:</strong> catálogo público da Prefeitura da Cidade do Rio de Janeiro — <span class="mono">jeap.rio.rj.gov.br</span>, arquivos <span class="mono">ArquivoTC&lt;AAAAMM&gt;.csv</span>. A base local preserva os arquivos originais e não os altera.</span>
      </div>

      <h2>1. O que é a base</h2>
      <p>Cada arquivo cobre uma competência (AAAAMM) e tem 10 colunas fixas, encoding cp1252, separador <code>;</code>, fim de linha CRLF e nenhuma coluna de competência. São <strong>70 competências</strong>, de 202101 a 202610, e <strong>17.304.627 registros</strong> na base tratada.</p>
      <p><strong>Uma linha não é uma pessoa, nem um vínculo, nem um pagamento consolidado.</strong> É um registro de pagamento de uma matrícula, em uma unidade administrativa, para um tipo de folha, na competência. A mesma matrícula pode aparecer várias vezes — por tipo de folha e por unidade.</p>
      <div class="table-wrap" style="margin:14px 0 6px;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Coluna</th><th scope="col">Tipo</th><th scope="col">Observação</th></tr></thead>
          <tbody>
            ${COLUNAS.map(([nome, tipo, obs]) => `<tr>
              <td class="mono strong">${nome}</td>
              <td>${tipo}</td>
              <td class="cell-wrap" style="color:var(--text-mute)">${obs}</td>
            </tr>`).join('')}
          </tbody>
        </table>
      </div>
      <p class="analytics-note">A competência 202405 tem 1 registro em 213.892 com matrícula malformada (dígitos + hífen). O valor é preservado como diagnóstico; por isso MATRICULA é texto em todo o pipeline.</p>

      <h2>2. Como ler os números</h2>
      <p>A interface separa conceitos que não devem ser confundidos:</p>
      <div class="legend" style="margin:10px 0 14px">
        <span class="legend-item legend-fato"><span class="legend-swatch"></span>Fato oficial — valor ou contagem publicada pela fonte</span>
        <span class="legend-item legend-indicador"><span class="legend-swatch"></span>Indicador — cálculo determinístico do backend, com conjunto declarado</span>
        <span class="legend-item legend-alerta"><span class="legend-swatch"></span>Alerta estatístico — sinaliza atenção, não irregularidade</span>
        <span class="legend-item legend-hipotese"><span class="legend-swatch"></span>Hipótese — interpretação a validar, nunca conclusão</span>
      </div>
      <p>O navegador <strong>não calcula</strong> somas, médias, percentis, Gini ou variações. Ele apenas formata os valores devolvidos pela API. Todo resultado analítico deve carregar um envelope de proveniência; a seção “Fonte e metodologia” de cada painel abre esse envelope.</p>

      <h2>3. Conjuntos de folha</h2>
      <p>Nenhuma métrica existe sem declarar quais tipos de folha a compõem. Os conjuntos são versionados e imutáveis: mudar a definição exige uma nova versão.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Conjunto</th><th scope="col">Definição</th><th scope="col">Status</th><th scope="col">Observação</th></tr></thead>
          <tbody>
            ${CONJUNTOS.map((c) => `<tr>
              <td class="mono strong">${c.id}</td>
              <td>${c.definicao}</td>
              <td><span class="badge badge-${c.variant}">${c.status}</span></td>
              <td class="cell-wrap" style="color:var(--text-mute)">${c.nota}</td>
            </tr>`).join('')}
          </tbody>
        </table>
      </div>
      <p>Em 202610, 78.695 matrículas aparecem em mais de um TIPO_FOLHA e 59.209 matrículas de NORMAL também estão em SUPLEMENTO 18. Somar tipos diferentes sem declarar o conjunto infla totais e mistura populações.</p>

      <h2>4. O que não está disponível na fonte</h2>
      <div class="limit-grid">
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Cargo, categoria, função</h3>
          <p>Não existem nas 10 colunas. A UI não exibe, não aproxima e não infere.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Situação funcional e admissão</h3>
          <p>Não disponíveis. Ausência de registro em uma competência não prova desligamento.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Rubricas individuais</h3>
          <p>Só existem seis totais monetários. A composição por verba não pode ser reconstruída.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Dicionário de domínio</h3>
          <p>Não há dicionário oficial de TIPO_FOLHA nem de SIGLA_UA. Rótulos truncados não são completados.</p>
        </div>
      </div>

      <h2>5. Limitações conhecidas</h2>
      <div class="limit-grid">
        ${LIMITACOES.map((item) => `<div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} ${item.titulo}</h3>
          <p>${item.texto}</p>
        </div>`).join('')}
      </div>

      <h2>6. Proveniência e reprodutibilidade</h2>
      <ul>
        <li>Arquivos brutos imutáveis, organizados por ano/mês; versões anteriores preservadas em <code>versions/</code>.</li>
        <li>SHA-256 registrado por arquivo e ligado ao build analítico; a identidade do registro é <code>(competência, SHA-256, linha de origem)</code>.</li>
        <li>Builds versionados por competência, com publicação atômica e reconciliação entre SQLite e o ponteiro <code>_meta</code>.</li>
        <li>Toda resposta analítica deve trazer conjunto, política de duplicidade, correção, base e limitações no envelope.</li>
        <li>Filtros ficam na URL: uma tela pode ser reproduzida e citada em uma investigação.</li>
      </ul>

      <h2>7. Privacidade</h2>
      <p>O processamento é local. Nenhum nome, matrícula, valor individual ou contracheque é enviado a serviços externos, telemetria ou fontes de imagem. Rankings e detalhes individualizados são exibidos sob demanda, apenas neste navegador, e não alimentam logs.</p>

      <h2>8. Referências internas</h2>
      <p><code>docs/DATA_SOURCES.md</code> §6 (grão, chave, identidade contábil, normalização) · <code>docs/DECISION_LOG.md</code> D046, D048, D049 · <code>docs/ARCHITECTURE.md</code> §12 · <code>docs/DATA_MODEL.md</code>. Esta página reproduz apenas agregados; nenhuma linha individual é citada.</p>
    </article>

    <aside>
      <section class="panel">
        <div class="panel-head"><div class="panel-title">${icon('activity', 'icon icon-sm')} A base em números</div></div>
        <div class="panel-body">
          <dl class="metric-list">
            <div class="metric-item"><dt>Competências</dt><dd>70</dd></div>
            <div class="metric-item"><dt>Período</dt><dd>202101–202610</dd></div>
            <div class="metric-item"><dt>Registros tratados</dt><dd>17.304.627</dd></div>
            <div class="metric-item"><dt>Volume bruto</dt><dd>1,79 GB</dd></div>
            <div class="metric-item"><dt>Grupos duplicados</dt><dd>104.036</dd></div>
            <div class="metric-item"><dt>Linhas redundantes</dt><dd>123.791</dd></div>
            <div class="metric-item"><dt>Chaves múltiplas</dt><dd>191.786</dd></div>
            <div class="metric-item"><dt>Líquido negativo</dt><dd>10.349</dd></div>
          </dl>
          <p class="analytics-note" style="margin-top:10px">Números agregados medidos no ETL e registrados em <span class="mono">DATA_SOURCES.md</span>. Não são estimativas da interface.</p>
        </div>
      </section>

      <section class="panel" style="margin-top:14px">
        <div class="panel-head"><div class="panel-title">${icon('scale', 'icon icon-sm')} Distinções obrigatórias</div></div>
        <div class="panel-body">
          <dl class="metric-list">
            <div class="metric-item"><dt>Pessoa</dt><dd>≠ vínculo</dd></div>
            <div class="metric-item"><dt>Vínculo</dt><dd>≠ pagamento</dd></div>
            <div class="metric-item"><dt>Pagamento</dt><dd>≠ registro</dd></div>
            <div class="metric-item"><dt>Valor elevado</dt><dd>≠ irregularidade</dd></div>
            <div class="metric-item"><dt>Outlier</dt><dd>≠ ilegalidade</dd></div>
            <div class="metric-item"><dt>Hipótese</dt><dd>≠ conclusão</dd></div>
          </dl>
          <div class="callout callout-warn" style="margin-top:12px">
            ${icon('alert', 'icon icon-sm')}
            <span>Remuneração elevada ou anomalia estatística, isoladamente, não comprova irregularidade.</span>
          </div>
        </div>
      </section>
    </aside>
  </div>`;

  return undefined;
}

