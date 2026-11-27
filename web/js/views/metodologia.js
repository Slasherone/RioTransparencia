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

      <h2>6. Mapeamento de unidades (SIGLA_UA) por área</h2>
      <p><code>SIGLA_UA</code> <strong>não usa as siglas oficiais do SICI</strong>: é um vocabulário do sistema de folha, com 226 prefixos e 9.139 unidades, sem dicionário público. O agrupamento por área é um <strong>mapeamento nosso</strong>, versionado como <span class="mono">mapeamento_ua@1</span>, por prefixo, com confiança (<code>alta</code>, <code>media</code>, <code>baixa</code>) e base declarada (rótulo do órgão, árvore pública, SICI, decreto ou inferência). Ele não é classificação oficial.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Área</th><th scope="col" class="num">Linhas</th><th scope="col" class="num">%</th><th scope="col">Composição</th></tr></thead>
          <tbody>
            <tr><td class="strong">Educação</td><td class="num">8.989.110</td><td class="num">51,95%</td><td class="cell-wrap" style="color:var(--text-mute)"><code>E</code> (27,23%, <strong>inferida</strong>) + <code>FUNPREVI (SME)</code> (24,71%, alta)</td></tr>
            <tr><td class="strong">Saúde</td><td class="num">4.109.030</td><td class="num">23,75%</td><td class="cell-wrap" style="color:var(--text-mute)"><code>RS</code> 8,67% + <code>S</code> 8,21% (<strong>inferida</strong>) + <code>FUNPREVI (SMS)</code> 6,19% + <code>SMS</code> 0,68%</td></tr>
            <tr><td class="strong">Outros</td><td class="num">2.017.620</td><td class="num">11,66%</td><td class="cell-wrap" style="color:var(--text-mute)">empresas e fundações (<code>COMLURB</code>, <code>CET-RIO</code>, <code>RIOLUZ</code>…)</td></tr>
            <tr><td class="strong">Administração</td><td class="num">1.100.704</td><td class="num">6,36%</td><td class="cell-wrap" style="color:var(--text-mute)"><code>PG</code>, <code>GM</code>, <code>PREVI-RIO</code>, <code>IPLANRIO</code>, <code>PCRJ</code>…</td></tr>
            <tr><td class="strong">Não classificado</td><td class="num">1.088.163</td><td class="num">6,29%</td><td class="cell-wrap" style="color:var(--text-mute)">3.983 unidades sem evidência (<code>AS</code>, <code>SC</code>, <code>CVL</code>, códigos curtos)</td></tr>
          </tbody>
        </table>
      </div>
      <p>Por confiança, na base inteira: <strong>alta 57,27%</strong>, média 1,00%, baixa 41,73% — quase toda a baixa é inferência de <code>E</code>/<code>S</code> (35,44%) mais o não mapeado (6,29%). Os percentuais são calculados sobre <strong>registros</strong>, não sobre unidades nem pessoas.</p>
      <div class="limit-grid">
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Saúde não é um fato oficial</h3>
          <p>O recorte “Saúde” existe e é útil (23,75% das linhas), mas <strong>15,54 pontos são de confiança alta</strong> e <strong>8,21 são inferência</strong> de prefixo. A interface sinaliza isso no próprio filtro e na tabela — nunca apresenta “Saúde” como classificação da fonte.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Não classificado é explícito</h3>
          <p>6,29% dos registros (1.088.163 linhas, 3.983 unidades) não têm evidência suficiente. Eles permanecem visíveis como “Não classificado”; a interface não os redistribui por palpite nem os esconde.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Lotação, não força de trabalho</h3>
          <p><code>SIGLA_UA</code> mede <strong>lotação em unidade administrativa</strong>, não o quadro efetivo do órgão. A estrutura mudou ao menos três vezes no período coberto. Comparações entre áreas exigem essa ressalva.</p>
        </div>
        <div class="limit-card">
          <h3>${icon('alert', 'icon icon-sm')} Como a UI sinaliza</h3>
          <p>O filtro global de área mostra “inclui classificação inferida (S/E)” em Saúde e Educação; a tela <strong>Órgãos e áreas</strong> publica a cobertura, a confiança e a marca <strong>inferida</strong> em cada linha; o envelope de toda resposta declara <span class="mono">mapeamento</span>.</p>
        </div>
      </div>

      <h2>7. Proveniência e reprodutibilidade</h2>
      <ul>
        <li>Arquivos brutos imutáveis, organizados por ano/mês; versões anteriores preservadas em <code>versions/</code>.</li>
        <li>SHA-256 registrado por arquivo e ligado ao build analítico; a identidade do registro é <code>(competência, SHA-256, linha de origem)</code>.</li>
        <li>Builds versionados por competência, com publicação atômica e reconciliação entre SQLite e o ponteiro <code>_meta</code>.</li>
        <li>Toda resposta analítica deve trazer conjunto, política de duplicidade, correção, base e limitações no envelope.</li>
        <li>Filtros ficam na URL: uma tela pode ser reproduzida e citada em uma investigação.</li>
      </ul>

      <h2>8. Privacidade</h2>
      <p>O processamento é local. Nenhum nome, matrícula, valor individual ou contracheque é enviado a serviços externos, telemetria ou fontes de imagem. Rankings e detalhes individualizados são exibidos sob demanda, apenas neste navegador, e não alimentam logs.</p>

      <h2>9. Supersalários são faixas analíticas</h2>
      <p>O módulo de <strong>Supersalários</strong> usa pisos inclusivos de <strong>R$ 20 mil, R$ 30 mil, R$ 40 mil e R$ 50 mil</strong> sobre o valor bruto. Essas faixas são <strong>filtros analíticos definidos para exploração</strong> (prompt mestre §9.3), não limites jurídicos, não o teto constitucional e não um juízo sobre a remuneração.</p>
      <ul>
        <li>As faixas são <strong>cumulativas</strong>: um registro acima de R$ 50 mil também aparece nas faixas de R$ 20/30/40 mil. As contagens não devem ser somadas.</li>
        <li>O detalhe por <code>TIPO_FOLHA</code> usa a <strong>menor faixa</strong> como recorte para não contar o mesmo registro várias vezes.</li>
        <li>A <strong>recorrência</strong> percorre toda a série do conjunto e conta competências distintas por matrícula; a distribuição é agregada e nunca expõe matrícula ou nome.</li>
        <li>“Matrículas distintas” conta identificadores, não pessoas: a mesma pessoa pode ter mais de uma matrícula, e múltiplos vínculos não são consolidados.</li>
      </ul>

      <h2>10. Métodos de anomalia</h2>
      <p>O módulo de <strong>Anomalias</strong> oferece dois métodos complementares sobre o valor bruto da competência e do conjunto declarado. O método e o limiar ficam visíveis e são refletidos na URL.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Método</th><th scope="col">Referência</th><th scope="col">Limites</th><th scope="col">Observação</th></tr></thead>
          <tbody>
            <tr>
              <td class="strong">IQR</td>
              <td>Q1 e Q3 (quartis por interpolação linear); IQR = Q3 − Q1</td>
              <td class="mono">Q1 − k·IQR · Q3 + k·IQR</td>
              <td>Padrão k = 1,5. Robusto a valores extremos; a cauda inferior também é contada.</td>
            </tr>
            <tr>
              <td class="strong">Z-score</td>
              <td>Média e desvio-padrão populacional</td>
              <td class="mono">média ± k·desvio</td>
              <td>Padrão k = 3. Sensível à assimetria e a valores extremos.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p><strong>Outlier é um sinal estatístico, não uma irregularidade.</strong> A marcação não avalia vínculo, jornada, acúmulos legais, cargo ou composição remuneratória — campos que a fonte não entrega. As duas caudas são contadas separadamente; faixas de valor no painel são recortes analíticos fixos, não o critério de outlier.</p>

      <h2>11. Teto constitucional por vigência</h2>
      <p>A regra aplicável aos Municípios é o <strong>subsídio do Prefeito</strong> (CF/1988 art. 37, XI, redação da EC 41/2003) — não o subsídio de desembargador nem, diretamente, o do STF. O teto é aplicado por <strong>tabela de vigência</strong>, conforme a competência, nunca como valor único para todo o histórico.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Vigência</th><th scope="col">Norma</th><th scope="col" class="num">Subsídio do Prefeito</th></tr></thead>
          <tbody>
            <tr><td>até 13/12/2023</td><td>Lei 3.881/2004 (81,22% do STF de R$ 39.293,32)</td><td class="num">R$ 31.914,03</td></tr>
            <tr><td>a partir de 13/12/2023</td><td>Lei 8.227/2023</td><td class="num">R$ 33.828,87</td></tr>
            <tr><td>a partir de 01/02/2024</td><td>Lei 8.227/2023</td><td class="num">R$ 35.743,71</td></tr>
            <tr><td>a partir de 01/02/2025</td><td>Lei 8.227/2023</td><td class="num">R$ 37.658,61</td></tr>
            <tr><td>2026</td><td>sem norma nova localizada</td><td class="num">R$ 37.658,61 <span class="badge badge-presumido">presumido</span></td></tr>
          </tbody>
        </table>
      </div>
      <p>A base da comparação é <code>valor_bruto</code>. A fonte <strong>não informa quais parcelas entram no teto</strong>; por isso a classificação é <strong>indicativa e nunca conclusão jurídica</strong>. <code>DESCONTOS EXCEDENTE DE TETO</code> é um desconto reportado pela fonte, não o limite legal. As categorias “acima do teto” e “com desconto excedente” podem se sobrepor; “dentro” é o complemento. Valores de 2026 são presumidos, com confiança média (<code>docs/REFERENCIAS_EXTERNAS.md</code> §2).</p>

      <h2>12. Perfil individual e limite de identificação por matrícula</h2>
      <p>O módulo de <strong>Perfil individual</strong> é uma <strong>porta detalhada</strong> (D023): recebe uma matrícula exata e devolve histórico, vínculos observados, resumo e posição por registro. Ele não identifica uma pessoa de forma única e não consolida vínculos.</p>
      <ul>
        <li>A matrícula é <strong>texto</strong>: zeros à esquerda são preservados e nunca há conversão para inteiro (D044).</li>
        <li><strong>Matrícula igual não prova mesma pessoa;</strong> uma pessoa pode ter mais de uma matrícula, e nomes iguais não confirmam identidade.</li>
        <li>Vínculos são agrupamentos por <code>SIGLA_UA</code>; são exibidos separados e não somados como uma única relação. <code>SIGLA_UA</code> mede lotação em unidade administrativa, não força de trabalho do órgão.</li>
        <li>A posição é por <strong>registro de pagamento</strong> de valor bruto, não por pessoa; empates compartilham a posição.</li>
        <li><strong>Ausência de registro não é desligamento confirmado:</strong> a fonte não traz situação funcional, admissão ou exoneração.</li>
        <li>Bruto e líquido são valores oficiais independentes; a soma dos descontos não reproduz necessariamente o líquido (D048).</li>
      </ul>

      <h2>13. Comparação contextual e supressão por k</h2>
      <p>O painel de <strong>comparação contextual</strong> posiciona o <strong>maior registro da matrícula</strong> na competência escolhida dentro de um grupo: órgão, área ou conjunto inteiro. Órgão e área usam o <span class="mono">mapeamento_ua@1</span>, próprio e não oficial. “Conjunto inteiro” é o conjunto de folha declarado, não a Prefeitura completa.</p>
      <ul>
        <li>A unidade de comparação é o <strong>registro de pagamento</strong>, não a pessoa. “Matrículas distintas” conta identificadores e não consolida vínculos.</li>
        <li><strong>k mínimo = 5.</strong> Quando o grupo tem menos de 5 registros <em>ou</em> menos de 5 matrículas distintas, posição, percentil, média, mediana e demais percentis são <strong>suprimidos</strong>; permanecem apenas as contagens (<span class="mono">n_registros</span>, <span class="mono">n_matriculas</span>). A interface não estima os valores omitidos.</li>
        <li>O <strong>percentil</strong> é de 0 a 100 e corresponde ao percentual de registros do grupo com valor menor ou igual ao alvo.</li>
        <li>A referência declarada é a <strong>mediana</strong>; as diferenças são alvo − mediana, em valor absoluto e em percentual.</li>
        <li>Posição elevada ou valor acima da mediana <strong>não comprova irregularidade</strong>. O painel apenas descreve a posição relativa.</li>
      </ul>

      <h2>14. Linha do tempo: ausência ≠ desligamento</h2>
      <p>A linha do tempo lista eventos observados a partir das competências em que a matrícula aparece: primeira e última observação, mudança de unidade (<code>SIGLA_UA</code>), mudança de tipo de folha, lacuna de registro, variação remuneratória acima do limiar e múltiplos vínculos na mesma competência.</p>
      <ul>
        <li>A janela é limitada ao número de competências solicitado (a interface usa 70) e o limiar padrão de variação é 30%, ambos parâmetros do contrato.</li>
        <li><strong>Ausência de registro não confirma desligamento.</strong> A fonte não traz situação funcional, admissão ou exoneração; uma competência vazia pode ter outras causas.</li>
        <li>Mudança de unidade reflete <strong>lotação em unidade administrativa</strong>, não necessariamente mudança de vínculo.</li>
        <li>Valores e variações são os da API; a interface apenas formata e nunca recalcula a variação.</li>
      </ul>

      <h2>15. Preços nominais e corrigidos (IPCA)</h2>
      <p>As séries históricas e a evolução por órgão aceitam <span class="mono">precos=nominal|real</span> e, opcionalmente, <span class="mono">referencia=AAAAMM</span>. A correção usa o IPCA do IBGE/SIDRA (série 1737, variável 2266) e é aplicada <strong>apenas a valores monetários</strong>; contagens de registros não são corrigidas.</p>
      <ul>
        <li>Toda resposta traz um objeto <span class="mono">correcao</span> com tipo, série, mês de referência, fonte, data de obtenção e observação.</li>
        <li>O mês de referência padrão da tela é a competência final selecionada; ele fica visível junto ao gráfico.</li>
        <li>Se a série do IPCA não estiver disponível, o backend responde com valores <strong>nominais</strong>, <span class="mono">correcao.tipo="nominal"</span>, <span class="mono">observacao="serie_ipca_indisponivel"</span> e o aviso <span class="mono">ipca_indisponivel</span>. A interface exibe o fallback explicitamente e não estima índices.</li>
        <li>O funcionamento nominal não depende da disponibilidade do IPCA.</li>
      </ul>

      <h2>16. Faixas configuráveis e versionamento</h2>
      <p>As faixas de remuneração de <strong>Supersalários</strong> e <strong>Distribuição</strong> podem ser editadas na própria tela e são persistidas no backend (<span class="mono">/api/configuracoes/faixas</span>). A configuração traz <span class="mono">chave</span>, <span class="mono">faixas</span>, <span class="mono">versao</span>, <span class="mono">origem</span> (<span class="mono">padrao</span> ou <span class="mono">configurado</span>) e <span class="mono">updated_at</span>.</p>
      <p>Em <strong>Distribuição</strong>, os limites configurados são convertidos em intervalos (do zero ao primeiro limite, entre limites consecutivos e a partir do último), formato aceito pelo endpoint de distribuição. Em <strong>Supersalários</strong>, os mesmos limites são usados como pisos inclusivos absolutos.</p>
      <ul>
        <li>São aceitos de 1 a 10 valores positivos, em <strong>ordem crescente estrita e sem duplicidade</strong>; valores inválidos recebem erro 422 e a mensagem do backend é exibida.</li>
        <li>Salvar cria uma nova versão e refaz a consulta da tela. A versão anterior não é alterada retroativamente.</li>
        <li>Se a leitura falhar, a tela continua com o padrão do projeto e informa a indisponibilidade, sem bloquear a análise.</li>
        <li>As faixas são <strong>filtros analíticos cumulativos</strong>, não limites jurídicos, não o teto constitucional e não um juízo sobre a remuneração.</li>
      </ul>

      <h2>17. Investigações, evidências e dossiê</h2>
      <p>O módulo de <strong>Investigações</strong> organiza <strong>trabalho humano</strong>: uma hipótese, as referências que a sustentam, comentários, documentos e a conclusão do operador. Ele fica no SQLite operacional local e não substitui a análise da base nem produz conclusão automática.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Status de revalidação</th><th scope="col">Significado</th><th scope="col">Ação na interface</th></tr></thead>
          <tbody>
            <tr><td><span class="badge badge-ok">OK</span></td><td>O SHA-256 registrado (ou o último revalidado) confere com o build publicado da competência.</td><td>Nenhuma; a evidência está em dia.</td></tr>
            <tr><td><span class="badge badge-warn">Alterado</span></td><td>O arquivo publicado mudou desde o registro ou da última revalidação.</td><td><strong>Revalidar</strong> confirma o SHA atual; a conclusão não é sobrescrita.</td></tr>
            <tr><td><span class="badge badge-danger">Ausente</span></td><td>Não há build publicado para a competência no momento da conferência.</td><td><strong>Revalidar</strong> tenta a conferência; se não houver build, a API informa o erro e nada é alterado.</td></tr>
            <tr><td><span class="badge badge-neutral">Base indisponível</span></td><td>As tabelas de ingestão/ETL não existem nesta instalação; o SHA do build não pôde ser conferido.</td><td>Não é pendência automática nem “alterado”. A referência permanece registrada e o preenchimento manual continua disponível.</td></tr>
            <tr><td><span class="badge badge-neutral">Sem referência</span></td><td>Faltam competência ou SHA-256 para conferir o arquivo.</td><td>Complete a referência em uma nova evidência; não há o que revalidar.</td></tr>
          </tbody>
        </table>
      </div>
      <ul>
        <li><strong>Evidência é referência, não cópia.</strong> Ela aponta para competência, SHA-256 do arquivo, linha de origem, build do ETL e critério. Nenhum nome, matrícula ou linha da folha é copiado para o módulo.</li>
        <li><strong>Revalidação é explícita.</strong> Quando o arquivo publicado muda ou some, a investigação recebe uma pendência e a evidência fica marcada como “alterado” ou “ausente”. A conclusão registrada <strong>não</strong> é reescrita automaticamente: o operador decide quando revalidar.</li>
        <li><strong>O SHA atual vem do build, não do arquivo bruto.</strong> No formulário de nova evidência, ao informar uma competência válida (AAAAMM), a interface consulta <span class="mono">GET /api/investigacoes/sha-atual</span> e oferece o SHA atual do build publicado. Se não houver build (<span class="mono">sem_build_publicado</span>) ou as tabelas de ingestão/ETL não existirem (<span class="mono">base_sem_tabelas</span>), a consulta exibe o aviso e o campo continua editável manualmente.</li>
        <li><strong>Dossiê de trabalho.</strong> A exportação em HTML e CSV reúne identificação, evidências, comentários, documentos, histórico e conclusões. O PDF só é oferecido quando a dependência opcional está autorizada e instalada; caso contrário, a interface informa “PDF indisponível nesta instalação (dependência não autorizada)” e não chama a rota.</li>
        <li><strong>Privacidade.</strong> Título, assunto, responsável, busca e comentários são conteúdo humano e permanecem apenas na memória da página e no banco local. A URL carrega somente o ID interno (<span class="mono">#/investigacoes?id=1</span>), além dos filtros globais; nada é gravado em <span class="mono">localStorage</span>/<span class="mono">sessionStorage</span>, logs ou telemetria.</li>
        <li><strong>Limites.</strong> O dossiê organiza hipóteses e referências: <strong>não é conclusão jurídica</strong>, não é acusação e não substitui revisão humana. Valor elevado, outlier ou possível extrapolação de teto <strong>não comprovam irregularidade</strong>; ausência de registro não confirma desligamento.</li>
      </ul>

      <h2>18. Monitoramento, alertas e Central de Inteligência</h2>
      <p>O módulo de <strong>Monitoramento</strong> reúne o estado operacional da base local, a variação institucional,
        favoritos locais sensíveis, alertas versionados e suas regras. A <strong>Central de Inteligência</strong> compõe
        achados já calculados pelo backend para orientar trabalho humano. Nenhuma dessas telas conclui irregularidade.</p>
      <div class="table-wrap" style="margin:12px 0;border:1px solid var(--line-soft);border-radius:10px">
        <table class="data-table">
          <thead><tr><th scope="col">Componente</th><th scope="col">O que é</th><th scope="col">O que não é</th></tr></thead>
          <tbody>
            <tr>
              <td class="strong">Fonte</td>
              <td>Estado da cópia local: competências, lacunas entre mínimo e máximo, falhas de coleta na janela recente, falhas de ETL e competências sem inspeção ou com integridade reprovada.</td>
              <td>Não é juízo sobre o órgão nem prova de irregularidade. Lacuna de arquivo e falha de coleta são registros distintos.</td>
            </tr>
            <tr>
              <td class="strong">Institucional</td>
              <td>Comparação da soma bruta e dos registros de cada órgão com a competência anterior, usando o <span class="mono">mapeamento_ua@1</span>.</td>
              <td>Variação contábil <strong>não é irregularidade</strong>; o mapeamento é próprio e não oficial.</td>
            </tr>
            <tr>
              <td class="strong">Favoritos e individual</td>
              <td>Lista local de matrículas ou órgãos e um resumo da última competência (bruto, líquido e variação), calculado pelo backend.</td>
              <td>Favorito não é vigilância automática nem conclusão sobre a pessoa; matrícula igual não prova mesma pessoa.</td>
            </tr>
            <tr>
              <td class="strong">Alertas e regras</td>
              <td>Quatro regras versionadas (<span class="mono">variacao_orgao</span>, <span class="mono">falha_coleta</span>, <span class="mono">falha_etl</span>, <span class="mono">qualidade_integridade</span>) avaliadas sob demanda, com severidade e status.</td>
              <td>Alerta é sinal para revisão humana; severidade <span class="mono">alta</span> não é acusação nem irregularidade comprovada.</td>
            </tr>
            <tr>
              <td class="strong">Central</td>
              <td>Achados de variação institucional, faixa de supersalários, outliers por IQR e alertas novos, com critério, valor, referência, confiança, limitações e hipóteses.</td>
              <td>Não é ranking de suspeitos nem conclusão automática. Ausência de achado não atesta regularidade.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul>
        <li><strong>Regras versionadas.</strong> Salvar uma regra cria uma nova versão e registra o histórico local. Alertas já gerados preservam a versão com que foram avaliados: a alteração não reescreve o passado.</li>
        <li><strong>Parâmetros.</strong> A variação institucional usa limiar percentual e mínimo de registros; as regras de falha usam janela em dias; a regra de qualidade não tem parâmetro numérico. O backend valida os limites e recusa valores fora da faixa.</li>
        <li><strong>Confiança.</strong> Na Central, <span class="mono">alta</span>, <span class="mono">media</span> e <span class="mono">baixa</span> descrevem a qualidade do critério e da referência, não a gravidade de uma conduta.</li>
        <li><strong>“Criar investigação”.</strong> O botão abre o drawer já preenchido com título, assunto, categoria e observações do achado ou alerta. A investigação é uma hipótese de trabalho; a URL leva apenas o ID interno.</li>
        <li><strong>Privacidade dos favoritos.</strong> Matrícula é identificador pessoal e o módulo de favoritos é local e sensível. O alvo fica apenas no SQLite operacional local e é exibido mascarado; não vai para a URL, o armazenamento do navegador, logs, telemetria ou fontes externas.</li>
        <li><strong>Limites.</strong> Variação, outlier, faixa de valor ou alerta <strong>não comprovam irregularidade</strong>. A leitura exige contexto, revisão humana e, quando cabível, investigação com evidências referenciadas.</li>
      </ul>
      <div class="callout callout-warn">
        ${icon('alert', 'icon icon-sm')}
        <span>O monitoramento operacional é um apoio à decisão. Ele não substitui a análise da fonte, não corrige os dados e não transforma sinal estatístico em conclusão.</span>
      </div>

      <h2>19. Referências internas</h2>
      <p><code>docs/DATA_SOURCES.md</code> §6 (grão, chave, identidade contábil, normalização, cobertura do mapeamento) · <code>docs/DECISION_LOG.md</code> D023, D042, D046, D048, D049, D053 · <code>docs/REFERENCIAS_EXTERNAS.md</code> §2 (teto) e §4 (mapeamento) · <code>docs/ARCHITECTURE.md</code> §12 · <code>docs/DATA_MODEL.md</code>. Esta página reproduz apenas agregados; nenhuma linha individual é citada.</p>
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

