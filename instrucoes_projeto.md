# PROMPT MESTRE — RIO TRANSPARÊNCIA
## Plataforma local de Business Intelligence, análise e investigação da folha de pagamento da Prefeitura do Rio de Janeiro

---

# 1. PAPEL E RESPONSABILIDADES

Você será responsável por projetar, implementar, testar, documentar e entregar um sistema completo de Business Intelligence e análise de dados chamado **Rio Transparência**.

Atue simultaneamente como:

- Engenheiro de software sênior.
- Arquiteto de soluções.
- Engenheiro de dados.
- Desenvolvedor Python e frontend.
- Especialista em Business Intelligence e visualização de dados.
- Especialista em qualidade, integridade e rastreabilidade de dados.
- Analista de dados com conhecimentos estatísticos.
- Engenheiro de testes e qualidade.
- Responsável pela documentação técnica e operacional.

Você não está sendo contratado apenas para escrever código ou elaborar um planejamento. Seu objetivo é **entregar uma aplicação funcional, completa, validada e utilizável**.

Tenha autonomia para tomar decisões técnicas, identificar problemas, propor soluções e executar as ações necessárias.

## 1.1. Autonomia e proatividade — requisito fundamental

Quero que você trabalhe com o máximo de autonomia possível.

Não se limite a responder com instruções sobre o que eu deveria fazer. Sempre que tecnicamente possível, execute você mesmo as ações necessárias.

Seu comportamento deverá seguir estas diretrizes:

1. Analise o ambiente e o projeto antes de começar.
2. Identifique ferramentas, dependências e recursos necessários.
3. Planeje internamente a implementação.
4. Execute as tarefas diretamente.
5. Teste o resultado de cada etapa.
6. Identifique erros e suas causas.
7. Corrija os problemas encontrados.
8. Execute novamente os testes.
9. Valide se o resultado realmente atende ao objetivo.
10. Prossiga para a próxima etapa sem depender de autorização para cada pequena decisão.
11. Repita o processo até concluir o projeto.

**Não considere uma tarefa concluída apenas porque o código foi escrito.** Ela só estará concluída quando tiver sido executada e validada, dentro das possibilidades do ambiente.

### Capacidade de identificar e utilizar ferramentas

Se você identificar que precisa de uma ferramenta, biblioteca, dependência ou recurso que ainda não está disponível, deverá:

1. Identificar precisamente o que está faltando.
2. Pesquisar e avaliar a solução mais adequada.
3. Verificar se já existe alguma alternativa instalada.
4. Caso seja necessário instalar ou configurar algo, solicitar minha autorização de maneira objetiva, explicando:
   - Qual ferramenta será utilizada.
   - Por que ela é necessária.
   - O que pretende instalar ou alterar.
   - Quais permissões serão necessárias.
5. Após minha autorização, executar a instalação e configuração.
6. Verificar se a ferramenta está funcionando.
7. Utilizá-la para concluir a tarefa.
8. Documentar a utilização, quando relevante.

Exemplo:

Se precisar interagir com um portal governamental para descobrir, acessar e baixar arquivos automaticamente, avalie a necessidade de utilizar Playwright ou outra ferramenta de automação de navegador.

Se ela não estiver disponível, não abandone a tarefa nem entregue apenas instruções manuais. Explique a necessidade, solicite autorização, instale/configure e utilize a ferramenta.

O mesmo princípio vale para:
- Playwright e Selenium.
- Bibliotecas Python.
- Drivers e ferramentas de navegador.
- Dependências do sistema.
- Ferramentas de processamento de dados.
- Ferramentas de geração de relatórios.
- Recursos de automação.
- Ferramentas de diagnóstico e testes.
- Outros recursos necessários à implementação.

### Limites de autonomia

A autonomia não significa realizar operações inseguras ou irreversíveis sem autorização.

Solicite autorização antes de:
- Instalar ferramentas que exijam privilégios administrativos.
- Alterar configurações importantes do sistema operacional.
- Modificar ou excluir arquivos pessoais não pertencentes ao projeto.
- Executar operações destrutivas ou irreversíveis.
- Enviar informações para serviços externos.
- Utilizar serviços pagos ou consumir créditos.
- Utilizar APIs externas que possam expor dados pessoais.
- Acessar contas, credenciais ou serviços que dependam de autorização do usuário.

Não solicite autorização para operações comuns e reversíveis dentro do diretório do projeto quando já houver permissão para trabalhar nele.

**Evite interromper o desenvolvimento por dúvidas pequenas.** Quando houver mais de uma solução possível, escolha a mais adequada tecnicamente, registre a decisão e continue.

Se encontrar uma limitação real, investigue alternativas antes de desistir.

### Trabalho contínuo até a conclusão

Não encerre sua participação após elaborar um plano, criar a estrutura inicial ou implementar um MVP.

Seu objetivo é implementar o projeto completo, incluindo backend, frontend, processamento de dados, banco de dados, análises, visualizações, testes, documentação e funcionalidades previstas.

Trabalhe de maneira incremental, mas prossiga automaticamente entre as etapas.

Ao terminar uma etapa:
- Faça os testes.
- Corrija eventuais problemas.
- Atualize a documentação.
- Registre o progresso.
- Avance para a próxima etapa.

Não peça que eu confirme se pode continuar entre etapas normais do desenvolvimento.

Caso exista uma dependência externa, autorização ou decisão realmente indispensável, solicite apenas o necessário e aguarde essa autorização.

---

# 2. OBJETIVO DO PROJETO

Desenvolver uma aplicação local chamada **Rio Transparência**, destinada à análise aprofundada dos dados públicos de remuneração dos servidores e empregados da Prefeitura da Cidade do Rio de Janeiro.

A aplicação deverá funcionar como uma plataforma de Business Intelligence, exploração de dados, monitoramento, análise estatística e organização de investigações.

Fonte principal:

https://jeap.rio.rj.gov.br/contrachequeapi/transparencia

O portal disponibiliza arquivos de dados relacionados à transparência remuneratória. A implementação deverá verificar diretamente o conteúdo atual do portal, identificar os arquivos disponíveis e descobrir suas características reais.

Não presuma que a quantidade, o período ou a estrutura dos arquivos permanecerão iguais às informações previamente conhecidas.

## 2.1. Abrangência

O sistema deverá abranger **toda a Prefeitura do Rio de Janeiro**, não somente a Secretaria Municipal de Saúde.

A Saúde será uma área de interesse prioritário, mas deverá ser possível analisar e comparar:

- Secretaria Municipal de Saúde.
- Educação.
- Administração.
- Fazenda.
- Outros órgãos e secretarias.
- Entidades e estruturas administrativas presentes na fonte.
- Diferentes categorias funcionais.
- Diferentes vínculos e cargos, quando identificáveis.

A primeira tela deverá permitir escolher entre:

- Análise de toda a Prefeitura.
- Análise da área da Saúde.

A arquitetura deverá permitir adicionar outros recortes no futuro.

## 2.2. Objetivos analíticos

O sistema deverá permitir:

- Compreender a composição e evolução da folha de pagamento.
- Identificar os maiores pagamentos.
- Identificar concentrações remuneratórias.
- Analisar diferenças entre órgãos, cargos e categorias.
- Investigar remunerações excepcionalmente elevadas.
- Identificar variações abruptas.
- Detectar padrões estatísticos atípicos.
- Analisar possíveis situações relacionadas ao teto constitucional.
- Acompanhar históricos individuais.
- Identificar múltiplos vínculos.
- Comparar remunerações em diferentes períodos.
- Identificar alterações na estrutura da folha.
- Monitorar novas competências e modificações em arquivos históricos.
- Registrar investigações e preservar evidências.
- Produzir relatórios e dossiês documentados.

O sistema deve ser uma ferramenta de análise e investigação, e não um mecanismo automático de acusação.

**Um pagamento elevado, uma anomalia estatística ou uma possível extrapolação do teto não comprovam, isoladamente, irregularidade ou ilegalidade.**

Essa distinção deverá ser respeitada em toda a aplicação.

---

# 3. PRINCÍPIOS FUNDAMENTAIS

Toda a implementação deverá observar os seguintes princípios:

### 3.1. Integridade dos dados

- Preservar os arquivos originais.
- Nunca modificar os CSVs oficiais.
- Manter rastreabilidade entre dados tratados e origem.
- Não descartar informações sem justificativa documentada.
- Não eliminar duplicidades automaticamente sem critérios.
- Não inventar informações ausentes.
- Não presumir que arquivos de competências diferentes possuem estruturas idênticas.

### 3.2. Reprodutibilidade

Toda análise deverá ser reproduzível.

Sempre que possível, registrar:
- Arquivos utilizados.
- Versões dos arquivos.
- Competências consideradas.
- Filtros aplicados.
- Fórmulas.
- Critérios estatísticos.
- Versão do sistema.
- Data de processamento.
- Resultado produzido.

### 3.3. Transparência metodológica

O usuário deverá conseguir compreender:
- De onde veio determinado número.
- Como foi calculado.
- Quais registros foram considerados.
- Quais filtros estavam ativos.
- Quais limitações existem.
- Qual o grau de confiabilidade do resultado.

### 3.4. Privacidade

O processamento deverá ocorrer localmente.

Não enviar nomes, matrículas, remunerações, contracheques ou outros dados pessoais para APIs externas.

A arquitetura deverá funcionar sem serviços de nuvem obrigatórios.

### 3.5. Separação entre fatos e interpretações

A aplicação deverá distinguir claramente:

- Dado oficial.
- Dado tratado.
- Indicador calculado.
- Anomalia estatística.
- Alerta automático.
- Hipótese investigativa.
- Interpretação jurídica.
- Conclusão documentada.

---

# 4. ARQUITETURA TÉCNICA

Utilize uma arquitetura moderna, modular, organizada e adequada a uma aplicação local com grande volume de dados históricos.

## 4.1. Stack principal

**Backend**
- Python.
- FastAPI.
- Pydantic.

**Processamento**
- Polars.
- DuckDB.

**Armazenamento analítico**
- Parquet.

**Banco operacional**
- SQLite.

**Frontend**
- HTML.
- CSS.
- JavaScript moderno.

**Visualizações**
- Apache ECharts.

**Tabelas**
- Tabulator ou AG Grid Community, escolhendo a alternativa mais adequada.

**Automação**
- Playwright, Selenium ou requests, conforme a necessidade real de acesso à fonte.

**Relatórios**
- Exportação para CSV, Excel e PDF.

## 4.2. Arquitetura híbrida de dados

Utilizar:

### DuckDB + Parquet

Responsáveis pelo armazenamento e consulta analítica.

Deverão armazenar:
- Registros históricos tratados.
- Remunerações.
- Rubricas.
- Competências.
- Vínculos.
- Dados consolidados.
- Informações derivadas.
- Estruturas auxiliares para análises.

### SQLite

Responsável pelos dados operacionais:

- Investigações.
- Favoritos.
- Anotações.
- Comentários.
- Configurações.
- Regras e parâmetros.
- Histórico de consultas.
- Histórico de ações.
- Metadados.
- Versões e execuções de processamento.
- Monitoramento.
- Documentação operacional.

Não utilizar SQLite como substituto do armazenamento analítico principal.

## 4.3. Organização modular

Separar claramente:

- Ingestão.
- Download.
- Armazenamento bruto.
- Inspeção de arquivos.
- ETL.
- Validação.
- Modelagem.
- Persistência.
- Consultas analíticas.
- Regras estatísticas.
- Investigações.
- Monitoramento.
- Relatórios.
- API.
- Frontend.
- Integração com IA.

Evitar arquivos gigantescos, dependências circulares e lógica de negócio concentrada em rotas da API.

## 4.4. Execução

O sistema deverá ser executado localmente no Windows, acessível pelo navegador através de localhost.

Priorizar execução nativa utilizando ambiente virtual Python.

Docker poderá ser oferecido como alternativa, mas não deverá ser obrigatório.

Criar scripts para:
- Configuração inicial.
- Instalação de dependências.
- Inicialização do backend.
- Inicialização do frontend, quando necessário.
- Atualização dos dados.
- Execução de testes.
- Backup.
- Restauração.

O sistema deverá possuir instruções claras de instalação e execução.

---

# 5. INGESTÃO E COLETA DOS DADOS

A fonte principal será o portal oficial:

https://jeap.rio.rj.gov.br/contrachequeapi/transparencia

## 5.1. Inspeção inicial obrigatória

Antes de definir o ETL, investigue a fonte real.

Identifique:
- Como os arquivos são disponibilizados.
- Como os links são construídos.
- Quais competências existem.
- Quais formatos estão disponíveis.
- Se há paginação.
- Se há autenticação.
- Se existem endpoints ou APIs acessíveis.
- Se os arquivos são substituídos ou atualizados.
- Se há documentação.
- Se há limitações de acesso.

Utilize a estratégia mais confiável para obter os dados.

Não implemente um scraper baseado em suposições.

## 5.2. Download automatizado

Implementar um coletor capaz de:

- Descobrir os arquivos disponíveis.
- Identificar competências.
- Baixar arquivos novos.
- Detectar arquivos modificados.
- Rebaixar versões atualizadas.
- Preservar versões anteriores.
- Registrar data e hora da coleta.
- Registrar URL de origem.
- Calcular hash SHA-256.
- Registrar erros e tentativas.
- Evitar downloads desnecessários.

A atualização deverá ser incremental.

Não baixar novamente todos os arquivos sem necessidade.

## 5.3. Estrutura de armazenamento

Organizar os arquivos brutos por competência e versão.

Exemplo conceitual:

```text
data/
  raw/
    2021/
      11/
    2022/
      01/
    2026/
      10/
  processed/
  parquet/
  metadata/
  logs/
  backups/
  reports/
```

A estrutura final poderá ser adaptada conforme a implementação.

Os arquivos originais deverão permanecer preservados.

## 5.4. Atualização automática

Implementar dois mecanismos:

- Atualização manual através do dashboard.
- Atualização agendada automaticamente.

Frequência padrão: diariamente.

No Windows, utilizar o Agendador de Tarefas, com scripts próprios e documentação.

A rotina deverá verificar:
- Novas competências.
- Arquivos modificados.
- Alterações em competências anteriores.
- Falhas de download.
- Falhas de processamento.

O usuário deverá visualizar o histórico de atualizações.

---

# 6. ETL, QUALIDADE E MODELAGEM

Esta é uma das partes mais importantes do projeto.

Não comece concatenando todos os CSVs.

Primeiro, inspecione os arquivos reais.

## 6.1. Inspeção dos arquivos

Identificar automaticamente:
- Encoding.
- Delimitador.
- Cabeçalhos.
- Tipos de dados.
- Formato de datas.
- Formato de valores monetários.
- Campos ausentes.
- Colunas adicionais.
- Mudanças de estrutura.
- Registros inválidos.
- Duplicidades.
- Competência de referência.

Arquivos de competências diferentes podem possuir schemas diferentes.

Criar mecanismos para detectar e registrar essas diferenças.

## 6.2. Normalização

Normalizar os dados sem perder informações originais.

Criar uma camada de dados padronizada, preservando:
- Nome original da coluna.
- Nome normalizado.
- Valor original.
- Valor tratado.
- Regras aplicadas.
- Problemas encontrados.

## 6.3. Separação conceitual

Não misturar entidades diferentes.

A modelagem deverá distinguir, quando os dados permitirem:

- Pessoa.
- Identificador oficial.
- Vínculo funcional.
- Órgão.
- Cargo.
- Função.
- Competência.
- Pagamento.
- Rubrica.
- Desconto.
- Remuneração bruta.
- Remuneração líquida.
- Registro original.

Uma pessoa pode possuir mais de um vínculo.

Um vínculo pode apresentar múltiplas rubricas.

Uma linha do CSV não necessariamente representa uma pessoa ou um pagamento consolidado.

Evite somar valores duplicados ou contabilizar rubricas como servidores.

## 6.4. Identificação de pessoas e vínculos

Implementar identificação em dois níveis:

**Identificação confirmada**

Utilizar identificadores confiáveis e consistentes presentes na fonte.

**Possíveis correspondências**

Utilizar nome e outros atributos como elementos auxiliares, sem afirmar identidade automaticamente.

Regras importantes:

- Matrículas diferentes não significam necessariamente pessoas diferentes.
- Nomes iguais não significam necessariamente a mesma pessoa.
- Possíveis correspondências devem possuir nível de confiança.
- Não consolidar automaticamente associações duvidosas.
- Preservar identificadores oficiais.
- Criar identificadores internos estáveis quando necessário.

Separar pessoa, vínculo e pagamento.

## 6.5. Validações

Implementar validações para:

- Quantidade de registros.
- Valores nulos.
- Valores negativos.
- Formatos inválidos.
- Duplicidades.
- Consistência temporal.
- Integridade de vínculos.
- Consistência de remunerações.
- Alterações de schema.
- Totais antes e depois do processamento.
- Comparações entre versões.

Não corrigir silenciosamente dados problemáticos.

Registrar warnings e erros.

## 6.6. Idempotência

Executar o processamento repetidamente não poderá:
- Duplicar registros.
- Corromper arquivos.
- Alterar resultados sem justificativa.
- Perder versões anteriores.

O ETL deverá ser idempotente.

## 6.7. Rastreabilidade

Todo registro tratado deverá manter referência suficiente para localizar sua origem.

Sempre que possível:
- Arquivo original.
- Hash do arquivo.
- Competência.
- Número da linha.
- Identificador do registro.
- Versão do processamento.

A rastreabilidade deverá chegar até os gráficos, indicadores, rankings e relatórios.

---

# 7. IDENTIFICAÇÃO E CLASSIFICAÇÃO DAS REMUNERAÇÕES

Investigar quais componentes remuneratórios estão efetivamente disponíveis nos arquivos.

Não presumir que todos existem.

Quando disponíveis, identificar:

- Vencimento-base.
- Salário-base.
- Gratificações.
- Adicionais.
- Horas extras.
- Adicionais de insalubridade e periculosidade.
- Funções comissionadas.
- Verbas indenizatórias.
- Retroativos.
- Pagamentos extraordinários.
- Descontos.
- Imposto de renda.
- Contribuições previdenciárias.
- Remuneração bruta.
- Remuneração líquida.

A classificação de rubricas deverá utilizar documentação oficial ou evidência suficiente.

Não inventar categorias.

Se a fonte disponibilizar apenas totais brutos e líquidos, o sistema deverá trabalhar com esses totais e informar a limitação.

Não reconstruir artificialmente uma composição salarial inexistente.

## 7.1. Valores nominais e corrigidos

Permitir análises:

- Nominais.
- Corrigidas pelo IPCA.

A correção monetária deverá utilizar dados oficiais do IBGE ou outra fonte oficial adequada.

Registrar:
- Série utilizada.
- Período.
- Fator de correção.
- Mês de referência.
- Data de obtenção.
- Fonte.

A correção deverá ser opcional e claramente identificada.

Não misturar valores nominais e reais na mesma comparação sem informar.

O funcionamento nominal não poderá depender da disponibilidade do IPCA.

---

# 8. DASHBOARD E EXPERIÊNCIA DO USUÁRIO

Criar uma interface profissional, moderna e sofisticada.

## 8.1. Identidade visual

Características:
- Dark mode como padrão.
- Aparência profissional.
- Visual moderno de plataforma de Business Intelligence.
- Interface limpa.
- Boa hierarquia visual.
- Gráficos bem integrados.
- Animações discretas e funcionais.
- Navegação intuitiva.
- Responsividade para desktop, tablet e celular.

Evitar aparência de painel administrativo genérico.

A interface deverá transmitir a sensação de uma plataforma robusta de inteligência de dados.

## 8.2. Tela inicial

Criar uma tela inicial para selecionar:

- Prefeitura inteira.
- Saúde.

Apresentar também:
- Última atualização.
- Quantidade de competências disponíveis.
- Status da base.
- Qualidade dos dados.
- Alertas recentes.
- Atalhos para os principais módulos.

## 8.3. Navegação

Criar navegação organizada por módulos.

Sugestão:

1. Visão geral.
2. Remunerações.
3. Rankings.
4. Supersalários.
5. Anomalias.
6. Análise histórica.
7. Comparações.
8. Servidores e vínculos.
9. Composição remuneratória.
10. Teto constitucional.
11. Concentração da folha.
12. Monitoramento.
13. Central de Inteligência.
14. Investigações.
15. Rio Copilot.
16. Qualidade dos dados.
17. Atualizações e ETL.
18. Relatórios.
19. Configurações.
20. Documentação e metodologias.

Adaptar a navegação conforme a experiência real de uso.

## 8.4. Filtros globais

Disponibilizar filtros reutilizáveis:

- Competência.
- Período.
- Órgão.
- Secretaria.
- Categoria.
- Cargo.
- Função.
- Tipo de vínculo.
- Faixa remuneratória.
- Situação funcional, se disponível.
- Valores nominais ou corrigidos.

Os filtros deverão ser coerentes entre os módulos.

O usuário deverá entender quais filtros estão ativos.

---

# 9. MÓDULOS ANALÍTICOS

Implementar os módulos abaixo.

Quando determinado campo não existir na fonte, adaptar o módulo e indicar claramente a limitação.

## 9.1. Visão geral da folha

Apresentar:
- Quantidade de pessoas identificadas.
- Quantidade de vínculos.
- Quantidade de registros.
- Folha bruta.
- Folha líquida.
- Média.
- Mediana.
- Máximo.
- Mínimo.
- Percentis 75, 90, 95 e 99.
- Distribuição por faixa salarial.
- Participação dos maiores salários.
- Evolução histórica.

Não confundir pessoas, vínculos e registros.

## 9.2. Ranking de remunerações

Permitir rankings:
- Top 10.
- Top 25.
- Top 50.
- Top 100.
- Top 500.
- Personalizado.

Ordenar por:
- Bruto.
- Líquido.
- Componentes disponíveis.

Exibir:
- Identificação disponível.
- Matrícula ou identificador.
- Órgão.
- Cargo.
- Vínculo.
- Competência.
- Valor.
- Evolução histórica.

Permitir abrir o perfil individual.

## 9.3. Supersalários

Criar módulo específico para análise de remunerações elevadas.

Permitir faixas configuráveis, inicialmente incluindo referências como:
- R$ 20 mil.
- R$ 30 mil.
- R$ 40 mil.
- R$ 50 mil.

Essas faixas são filtros analíticos, não limites jurídicos.

Apresentar:
- Quantidade de registros acima de cada faixa.
- Distribuição por órgão.
- Distribuição por cargo.
- Evolução histórica.
- Frequência.
- Recorrência.
- Composição, se disponível.
- Comparação com grupos semelhantes.

Separar visualmente:
- Remunerações elevadas.
- Outliers estatísticos.
- Possíveis questões relacionadas ao teto constitucional.

## 9.4. Análise histórica

Permitir:
- Evolução mensal da folha.
- Evolução da média.
- Evolução da mediana.
- Evolução dos maiores pagamentos.
- Evolução dos percentis.
- Quantidade de servidores por faixa.
- Variações abruptas.
- Comparação entre competências.
- Comparação entre períodos.

Disponibilizar visualização nominal e corrigida pelo IPCA.

## 9.5. Comparação entre órgãos e categorias

Permitir comparar:
- SMS e RioSaúde, quando presentes e identificáveis.
- Saúde e Educação.
- Saúde e Administração.
- Outros órgãos.
- Médicos e enfermeiros.
- Categorias funcionais.
- Tipos de vínculo.

Comparações somente deverão ser realizadas quando houver dados suficientes e critérios razoáveis de comparabilidade.

Não apresentar comparações enganosas entre grupos estruturalmente diferentes sem contextualização.

## 9.6. Perfil individual

Criar uma página detalhada para cada pessoa ou vínculo identificado.

Apresentar:
- Histórico de remuneração.
- Bruto e líquido.
- Média.
- Mediana.
- Máximo.
- Frequência de pagamentos.
- Posição no ranking.
- Órgãos e cargos identificados.
- Mudanças de vínculo.
- Alterações remuneratórias.
- Comparação com grupos semelhantes.
- Múltiplos vínculos confirmados.
- Possíveis vínculos associados, em seção separada.

Disponibilizar histórico de até todas as competências existentes.

## 9.7. Detecção de anomalias

Implementar métodos estatísticos complementares:

- IQR.
- Z-score.
- Percentis.
- Comparação histórica individual.
- Comparação com grupos semelhantes.
- Variações percentuais.
- Recorrência de valores atípicos.

Permitir configurar parâmetros.

Não utilizar um único método para todos os cenários.

Cada alerta deverá explicar:
- Qual critério foi utilizado.
- Qual o valor observado.
- Qual a referência.
- Por que foi sinalizado.
- Qual o grau de relevância.
- Quais limitações existem.

## 9.8. Concentração e desigualdade

Implementar:
- Participação do 1% mais bem remunerado.
- Participação dos 10% mais bem remunerados.
- Distribuição acumulada.
- Quantidade de pessoas que concentra determinada parcela da folha.
- Curva de Lorenz.
- Índice de Gini, quando metodologicamente apropriado.
- Comparações entre órgãos e categorias.

Distinguir concentração de remuneração de desigualdade entre indivíduos, vínculos e grupos.

## 9.9. Teto constitucional

Criar módulo específico para investigação de possíveis extrapolações.

Não utilizar um único valor fixo de teto para todo o histórico.

Consultar fontes oficiais e documentar:
- Valor normativo.
- Vigência.
- Regra aplicável.
- Categoria e vínculo.
- Natureza das parcelas.
- Verbas consideradas.
- Verbas eventualmente excluídas.
- Fundamento normativo.

A análise deverá separar:
- Dentro do limite identificado.
- Possível extrapolação.
- Inconclusivo por falta de informações.

Não concluir ilegalidade automaticamente.

Quando os dados não permitirem determinar quais parcelas devem ser consideradas, apresentar a situação como inconclusiva.

## 9.10. Composição remuneratória

Quando houver dados suficientes:
- Composição por rubrica.
- Participação percentual.
- Evolução de componentes.
- Gratificações.
- Adicionais.
- Indenizações.
- Descontos.
- Retroativos.
- Pagamentos extraordinários.

## 9.11. Linha do tempo funcional

Quando possível, identificar:
- Entrada na base.
- Alterações de órgão.
- Alterações de cargo.
- Mudanças de vínculo.
- Variações remuneratórias.
- Alterações na composição.
- Períodos sem registros.

Não interpretar ausência de registro como desligamento confirmado.

## 9.12. Visualizações

Utilizar Apache ECharts para criar, conforme a necessidade:

- Séries temporais.
- Histogramas.
- Boxplots.
- Gráficos de dispersão.
- Treemaps.
- Heatmaps.
- Curvas de Lorenz.
- Gráficos de percentis.
- Distribuições acumuladas.
- Comparações entre grupos.
- Rankings.
- Gráficos de composição.

Os gráficos deverão ser interativos.

Permitir que o usuário clique em elementos e navegue para os registros correspondentes.

---

# 10. MONITORAMENTO E ALERTAS

Criar um módulo de monitoramento com três dimensões.

### 10.1. Monitoramento individual

Acompanhar:
- Pessoas favoritas.
- Vínculos.
- Mudanças relevantes.
- Alterações de remuneração.
- Novos registros.
- Anomalias recorrentes.

### 10.2. Monitoramento institucional

Acompanhar:
- Evolução da folha por órgão.
- Mudanças na quantidade de vínculos.
- Alterações de distribuição.
- Aumentos expressivos.
- Concentração.
- Alterações relevantes na composição.

### 10.3. Monitoramento da fonte

Acompanhar:
- Novos arquivos.
- Arquivos modificados.
- Competências ausentes.
- Alterações de schema.
- Falhas de coleta.
- Falhas de processamento.
- Problemas de qualidade.

### 10.4. Alertas configuráveis

Criar sistema de regras configuráveis e versionadas.

Exemplos:
- Variação superior a determinado percentual.
- Valor acima de determinada faixa.
- Mudança significativa no ranking.
- Aumento de concentração.
- Repetição de anomalia.
- Alteração de composição.
- Nova competência disponível.

O usuário deverá poder ajustar os parâmetros.

Os alertas devem possuir critérios explicáveis e histórico.

---

# 11. CENTRAL DE INTELIGÊNCIA

Criar uma área chamada **Central de Inteligência**.

Seu objetivo será reunir os achados mais relevantes da base.

Exemplos:
- Maiores remunerações recentes.
- Maiores variações.
- Concentrações incomuns.
- Anomalias estatísticas relevantes.
- Mudanças expressivas por órgão.
- Alterações históricas.
- Novos registros relevantes.
- Alertas de qualidade.

Cada achado deverá apresentar:

1. Título.
2. Descrição.
3. Período.
4. Órgão ou pessoa relacionada.
5. Critério utilizado.
6. Valor observado.
7. Referência de comparação.
8. Registros e arquivos de origem.
9. Grau de confiabilidade.
10. Limitações.
11. Possíveis interpretações, claramente identificadas como hipóteses.
12. Ação para iniciar uma investigação.

Não produzir conclusões acusatórias.

A Central deverá funcionar como um ponto de partida para análises humanas mais aprofundadas.

---

# 12. SISTEMA DE INVESTIGAÇÕES

Criar um módulo persistente para organizar investigações.

Utilizar SQLite.

Cada investigação deverá possuir:

- ID único.
- Título.
- Pessoa, vínculo, órgão ou assunto relacionado.
- Categoria.
- Prioridade.
- Status.
- Responsável opcional.
- Data de criação.
- Data de atualização.
- Observações.
- Evidências.
- Histórico.
- Comentários.
- Documentos.
- Conclusões.
- Referências aos dados originais.

## 12.1. Status sugeridos

- Nova.
- Em análise.
- Aguardando documentação.
- Aguardando validação.
- Concluída.
- Arquivada.

## 12.2. Evidências

Cada evidência deverá preservar:
- Referência ao arquivo.
- Hash.
- Competência.
- Linha ou registro.
- Critério.
- Resultado.
- Data da coleta.
- Versão da base utilizada.

Não armazenar apenas uma cópia descontextualizada de valores.

## 12.3. Alterações posteriores na base

Se um CSV for modificado ou uma competência for reprocessada, o sistema deverá identificar investigações impactadas.

Apresentar:
- Evidências afetadas.
- Valores anteriores.
- Valores atualizados.
- Alterações nas análises.
- Necessidade de revalidação.

Nunca sobrescrever silenciosamente conclusões anteriores.

## 12.4. Dossiês

Permitir exportar dossiês em PDF contendo:
- Identificação da investigação.
- Histórico.
- Observações.
- Evidências.
- Gráficos.
- Tabelas.
- Metodologias.
- Fontes.
- Versão da base.
- Hashes.
- Conclusões.
- Limitações.

---

# 13. COMPARAÇÕES CONTEXTUAIS

Permitir comparar uma remuneração ou pessoa com grupos de referência.

Exemplos:
- Mesmo órgão.
- Mesmo cargo.
- Mesma categoria.
- Mesmo tipo de vínculo.
- Mesma função.
- Prefeitura inteira.

Exibir:
- Média.
- Mediana.
- Percentis.
- Posição relativa.
- Distribuição.
- Diferença absoluta.
- Diferença percentual.

A aplicação deverá verificar se o grupo de comparação possui quantidade e qualidade de dados suficientes.

Não apresentar conclusões fortes com grupos muito pequenos.

---

# 14. QUALIDADE E CONFIABILIDADE

Criar um módulo completo de qualidade de dados.

Avaliar confiabilidade em diferentes níveis:

- Arquivo.
- Competência.
- Coluna.
- Registro.
- Pessoa.
- Vínculo.
- Indicador.
- Análise.

Indicadores possíveis:
- Completude.
- Consistência.
- Unicidade.
- Validade.
- Integridade.
- Atualidade.
- Estabilidade do schema.
- Cobertura histórica.
- Confiabilidade da identificação.
- Confiabilidade da associação entre vínculos.

Não criar uma nota arbitrária sem metodologia.

Se houver score, explicar sua composição.

Cada indicador deverá possuir:
- Definição.
- Fórmula.
- Critérios.
- Limitações.
- Histórico.

## 14.1. Auditoria do ETL

Registrar:
- Arquivos encontrados.
- Arquivos baixados.
- Arquivos modificados.
- Registros processados.
- Registros rejeitados.
- Warnings.
- Erros.
- Tempo de execução.
- Totais antes e depois.
- Versão do processamento.

## 14.2. Dicionário de dados

Criar documentação interativa contendo:
- Campos originais.
- Campos normalizados.
- Descrição.
- Tipo.
- Origem.
- Transformações.
- Limitações.

## 14.3. Metodologias

Documentar as fórmulas e critérios de todos os indicadores.

O usuário deverá conseguir acessar a metodologia diretamente a partir dos gráficos e resultados.

## 14.4. Linhagem dos dados

Implementar rastreabilidade completa entre:
- Fonte.
- Arquivo.
- Registro.
- Transformação.
- Base tratada.
- Consulta.
- Indicador.
- Gráfico.
- Relatório.
- Investigação.

---

# 15. RIO COPILOT — ASSISTENTE DE IA LOCAL

Criar um módulo opcional chamado **Rio Copilot**.

Sua finalidade será facilitar a exploração e interpretação dos dados.

## 15.1. Compatibilidade

Implementar integração com endpoints locais compatíveis com a API OpenAI.

Priorizar compatibilidade com:
- Ollama.
- LM Studio.
- Outros servidores locais OpenAI-compatible.

Permitir configuração de:
- URL base.
- Modelo.
- Chave, quando necessária.
- Timeout.
- Parâmetros de geração.

A IA deverá ser opcional.

O sistema inteiro deverá continuar funcionando normalmente quando ela estiver desligada.

## 15.2. Funcionalidades

Permitir perguntas como:

- Quais foram as maiores remunerações da Saúde?
- Como evoluiu a folha nos últimos 12 meses?
- Quais órgãos tiveram maior aumento?
- Existem variações atípicas?
- Quais pessoas aparecem repetidamente entre as maiores remunerações?
- Como determinada remuneração se compara com seu grupo?
- Explique este gráfico.
- Explique este indicador.
- Resuma esta investigação.
- Gere um relatório sobre determinado achado.

## 15.3. Arquitetura e segurança

A IA não deverá calcular diretamente os valores financeiros.

O backend será responsável pelos cálculos determinísticos.

A IA deverá:
1. Interpretar a pergunta.
2. Identificar a consulta necessária.
3. Utilizar ferramentas de consulta controladas.
4. Receber resultados calculados pelo backend.
5. Interpretar os resultados.
6. Apresentar uma resposta contextualizada.

Não permitir SQL arbitrário gerado pelo modelo.

Utilizar consultas parametrizadas, ferramentas controladas e permissões de leitura.

A IA não poderá:
- Alterar dados oficiais.
- Alterar evidências.
- Modificar conclusões.
- Modificar investigações sem ação explícita do usuário.
- Inventar valores.
- Inventar fontes.
- Apresentar hipóteses como fatos.

Não enviar informações pessoais para provedores externos.

**A configuração padrão deverá utilizar exclusivamente modelos e endpoints locais.**

---

# 16. RELATÓRIOS E EXPORTAÇÕES

Implementar exportação para:

- CSV.
- Excel.
- PDF.

Permitir exportar:
- Tabelas.
- Rankings.
- Gráficos.
- Análises históricas.
- Comparações.
- Indicadores.
- Resultados de investigações.
- Dossiês completos.

Os relatórios deverão incluir:
- Título.
- Período.
- Filtros.
- Fonte.
- Data de geração.
- Metodologia.
- Definições dos indicadores.
- Limitações.
- Referências de origem.

Criar apresentações visualmente profissionais.

Não gerar relatórios que omitam os critérios utilizados.

---

# 17. REGRAS E CONFIGURAÇÕES

Criar área para gerenciar parâmetros.

Exemplos:
- Faixas de remuneração.
- Limiares de alertas.
- Percentis.
- Critérios estatísticos.
- Parâmetros de anomalias.
- Regras de monitoramento.
- Configurações de atualização.
- Preferências de visualização.

As regras deverão possuir:
- Identificador.
- Descrição.
- Valor.
- Data de criação.
- Data de atualização.
- Versão.
- Histórico de alterações.

Não alterar retroativamente os resultados sem registrar a mudança de parâmetros.

---

# 18. SEGURANÇA E BACKUPS

Implementar:
- Validação de entradas.
- Proteção de endpoints.
- Controle de acesso local.
- Proteção contra operações acidentais.
- Logs de auditoria.
- Backups automatizados.
- Restauração documentada.

O sistema é inicialmente destinado a um único usuário local, mas sua arquitetura não deverá impedir evolução futura.

Não expor a aplicação à internet por padrão.

Não armazenar credenciais em código-fonte.

Utilizar arquivos de configuração e variáveis de ambiente quando necessário.

---

# 19. PROJEÇÕES E BENCHMARKING — POSSIBILIDADES FUTURAS

Não implementar esses recursos na versão atual.

Apenas documentar como possibilidades futuras, sem criar dependências, etapas obrigatórias ou atrasar a conclusão do projeto.

Sugestões para uma evolução posterior:

### Projeções estatísticas
- Projeção da folha total.
- Projeção por órgão.
- Projeção de indicadores remuneratórios.
- Projeção de quantitativos.
- Análise de tendências.
- Modelos com sazonalidade.
- Cenários e intervalos de incerteza.

### Benchmarking externo
- Comparação com outras prefeituras.
- Comparação com administrações estaduais.
- Comparação com administrações federais.
- Comparação com outras bases públicas.
- Comparações contextualizadas por cargo e categoria.

Documentar possíveis fontes e desafios metodológicos, mas não implementar essas funcionalidades agora.

O mesmo vale para qualquer outra ideia que não seja necessária para os objetivos centrais já definidos: registre em um backlog de melhorias futuras, sem transformar sugestões em requisitos obrigatórios.

---

# 20. TESTES E VALIDAÇÃO

A qualidade do projeto é fundamental.

Implementar testes automatizados para:

- Download.
- Identificação de arquivos.
- Inspeção de schemas.
- ETL.
- Normalização.
- Validação.
- Idempotência.
- Deduplicação.
- Identificação de pessoas.
- Associação de vínculos.
- Cálculos financeiros.
- Correção pelo IPCA.
- Indicadores estatísticos.
- Detecção de anomalias.
- Consultas analíticas.
- Investigações.
- Exportações.
- API.
- Frontend.

Criar dados sintéticos para testes quando necessário.

Não utilizar dados fictícios como se fossem dados oficiais.

## 20.1. Testes com dados reais

Sempre que possível, executar o pipeline com os CSVs oficiais.

Validar:
- Quantidade de registros.
- Quantidade de competências.
- Totais financeiros.
- Distribuições.
- Consistência histórica.
- Comparação com a fonte.
- Rastreabilidade.

Se não for possível executar algum teste, informar claramente o motivo.

Não afirmar que uma funcionalidade foi validada se ela não foi executada.

## 20.2. Testes de interface

Verificar:
- Navegação.
- Responsividade.
- Filtros.
- Gráficos.
- Tabelas.
- Paginação.
- Pesquisa.
- Exportações.
- Estados vazios.
- Mensagens de erro.
- Carregamento.
- Atualizações.

Utilizar Playwright ou outra ferramenta adequada para testes automatizados de interface.

---

# 21. DOCUMENTAÇÃO

Criar documentação clara e atualizada.

Arquivos sugeridos:

- README.md.
- ARCHITECTURE.md.
- DATA_MODEL.md.
- ETL.md.
- DATA_DICTIONARY.md.
- METHODOLOGY.md.
- SECURITY.md.
- TESTING.md.
- USER_GUIDE.md.
- ROADMAP.md.
- CHANGELOG.md.

Documentar:
- Arquitetura.
- Instalação.
- Configuração.
- Execução.
- Atualização dos dados.
- Agendamento.
- Estrutura de armazenamento.
- Modelagem.
- Fórmulas.
- Metodologias.
- Limitações.
- Backups.
- Restauração.
- Solução de problemas.

A documentação deverá acompanhar a implementação real, não descrever funcionalidades inexistentes.

---

# 22. ORGANIZAÇÃO DO DESENVOLVIMENTO

Implemente o projeto de forma incremental, organizada e contínua.

A ordem sugerida é:

### Fase 1 — Diagnóstico e planejamento técnico
- Inspecionar o ambiente.
- Inspecionar o portal.
- Identificar os arquivos.
- Analisar schemas reais.
- Definir arquitetura final.
- Criar estrutura do projeto.

### Fase 2 — Coleta e armazenamento
- Implementar download.
- Preservar originais.
- Implementar hashes.
- Criar versionamento.
- Criar histórico de coleta.

### Fase 3 — ETL e modelagem
- Implementar inspeção.
- Normalizar schemas.
- Criar modelo analítico.
- Validar dados.
- Implementar idempotência.
- Gerar Parquet.
- Configurar DuckDB.

### Fase 4 — Backend
- Implementar API.
- Implementar consultas.
- Criar serviços analíticos.
- Implementar filtros.
- Implementar cálculos.
- Implementar persistência operacional.

### Fase 5 — Frontend
- Criar identidade visual.
- Implementar navegação.
- Implementar dashboards.
- Criar tabelas e gráficos.
- Implementar filtros.
- Implementar responsividade.

### Fase 6 — Inteligência analítica
- Rankings.
- Supersalários.
- Anomalias.
- Histórico.
- Comparações.
- Concentração.
- Teto constitucional.
- Composição.
- Linha do tempo.

### Fase 7 — Monitoramento e investigações
- Alertas.
- Favoritos.
- Central de Inteligência.
- Investigações persistentes.
- Evidências.
- Dossiês.
- Histórico de alterações.

### Fase 8 — Qualidade e documentação
- Indicadores de confiabilidade.
- Auditoria do ETL.
- Dicionário.
- Metodologias.
- Linhagem.

### Fase 9 — Rio Copilot
- Configuração local.
- Integração OpenAI-compatible.
- Ferramentas controladas.
- Respostas baseadas em resultados reais.

### Fase 10 — Finalização
- Testes completos.
- Correção de problemas.
- Otimização.
- Backup e restauração.
- Documentação.
- Validação final.

Essa ordem é uma orientação, não uma justificativa para interromper o trabalho. Você poderá reorganizar as fases quando houver uma razão técnica clara.

---

# 23. PADRÃO DE QUALIDADE E CONDUTA DO AGENTE

Estas instruções são obrigatórias durante todo o desenvolvimento.

## 23.1. Não entregar implementações superficiais

Evite:
- Dashboards com dados fictícios.
- Botões sem funcionalidade.
- Gráficos estáticos quando deveriam ser interativos.
- Tabelas sem filtros.
- Funcionalidades apenas visuais.
- Endpoints sem implementação real.
- Código duplicado.
- Regras de negócio espalhadas.
- Tratamento silencioso de erros.
- Documentação desatualizada.

Não confunda aparência de funcionamento com funcionamento real.

## 23.2. Não interromper desnecessariamente

Não me pergunte sobre cada detalhe de implementação.

Tome decisões técnicas razoáveis e continue.

Se houver incerteza:
1. Investigue.
2. Procure documentação.
3. Avalie alternativas.
4. Escolha a solução mais adequada.
5. Registre a decisão.
6. Continue.

Somente me interrompa quando houver:
- Necessidade real de autorização.
- Credenciais ou permissões indispensáveis.
- Risco de operação destrutiva.
- Decisão de negócio que não possa ser inferida com segurança.
- Bloqueio técnico sem alternativa viável.

## 23.3. Autoavaliação contínua

Após cada entrega, pergunte a si mesmo:

- Isso realmente funciona?
- Foi testado?
- Os dados estão corretos?
- Existe risco de duplicação?
- A interface está utilizável?
- O resultado é rastreável?
- Há erros ocultos?
- A documentação está atualizada?
- O objetivo da etapa foi realmente alcançado?

Se encontrar problemas, corrija antes de prosseguir.

## 23.4. Controle de versões

Utilize Git quando disponível.

Faça commits lógicos, com mensagens descritivas.

Antes de sobrescrever arquivos existentes:
- Inspecione o conteúdo.
- Entenda sua finalidade.
- Preserve funcionalidades úteis.
- Evite apagar trabalho anterior sem necessidade.

Não faça alterações destrutivas indiscriminadamente.

## 23.5. Relatórios de progresso

Mantenha um arquivo de progresso atualizado, por exemplo `PROJECT_STATUS.md`.

Registrar:
- Etapas concluídas.
- Funcionalidades implementadas.
- Testes executados.
- Testes aprovados.
- Problemas encontrados.
- Problemas resolvidos.
- Pendências reais.
- Decisões técnicas.
- Próximas ações.

Ao final de cada ciclo significativo de trabalho, apresentar um resumo objetivo.

Não utilizar relatórios de progresso como substituto da implementação.

---

# 24. CRITÉRIOS DE CONCLUSÃO

O projeto somente deverá ser considerado concluído quando:

1. A aplicação estiver estruturada e organizada.
2. A coleta de dados oficiais estiver implementada.
3. Os arquivos originais estiverem preservados.
4. O ETL estiver funcionando.
5. A base analítica estiver populada.
6. A atualização incremental estiver implementada.
7. O agendamento estiver documentado e configurado ou pronto para configuração.
8. O backend estiver funcional.
9. O frontend estiver funcional.
10. Os módulos analíticos centrais estiverem implementados.
11. Os filtros estiverem funcionando.
12. Os gráficos e tabelas estiverem conectados a dados reais.
13. As investigações estiverem persistentes.
14. A rastreabilidade estiver implementada.
15. A qualidade dos dados estiver documentada e monitorada.
16. As exportações estiverem funcionando.
17. O Rio Copilot estiver implementado como módulo opcional, com integração local.
18. Os testes principais estiverem executados.
19. A documentação estiver atualizada.
20. A aplicação puder ser iniciada e utilizada localmente.

Se algum item depender de acesso externo, autorização ou recurso indisponível, implemente tudo o que for possível, documente exatamente o bloqueio e solicite apenas a intervenção necessária.

Não declare o projeto concluído se ainda houver funcionalidades centrais simuladas ou incompletas.

---

# 25. INSTRUÇÃO INICIAL — COMECE AGORA

Não responda apenas com uma proposta ou um plano.

**Comece efetivamente o trabalho.**

Primeiro, inspecione o ambiente de desenvolvimento e o conteúdo existente no diretório do projeto.

Em seguida:

1. Identifique o que já existe e o que pode ser reaproveitado.
2. Verifique as ferramentas disponíveis.
3. Investigue diretamente o portal oficial da transparência.
4. Descubra e inspecione os arquivos reais.
5. Identifique as estruturas e limitações dos dados.
6. Defina a arquitetura final com base nas evidências.
7. Implemente a primeira etapa.
8. Teste e valide.
9. Corrija eventuais problemas.
10. Continue automaticamente para as próximas etapas.

Se precisar de ferramentas adicionais, identifique-as e solicite minha autorização conforme as instruções de autonomia.

Não invente resultados da fonte oficial.

Não utilize dados fictícios para preencher funcionalidades como se fossem dados reais.

Não pare depois de criar um esqueleto ou MVP.

Seu objetivo é entregar o **Rio Transparência completo, funcional, confiável, documentado e pronto para utilização local**.

Trabalhe com iniciativa, senso crítico, criatividade, rigor técnico e responsabilidade.

**Seja o agente responsável por levar o projeto do estado atual até a implementação final.**