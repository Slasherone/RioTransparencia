# REFERENCIAS_EXTERNAS.md — Evidências externas e lacunas documentais

Pesquisa realizada em **2026-11-26**. Cada afirmação indica a fonte e o grau de
confiança. **Fato documentado** e **interpretação** estão separados de propósito:
o produto não deve transformar hipótese em rótulo de dado.

> Nenhuma linha dos CSVs foi acessada nesta pesquisa. Todas as fontes são
> institucionais (portais, legislação, API do IBGE).

## 1. Dicionário de dados: não existe publicação oficial

Consultados: página do catálogo (`jeap.rio.rj.gov.br/contrachequeapi/transparencia`),
Portal da Transparência (início, "Servidor Municipal", "Remuneração", FAQ, Dados
Abertos), SICI/Casa Civil, Controladoria e o rodapé do sistema
("Versão 1.7.38 - IPLANRIO/PRE/DSI/GDS").

| Campo | Situação documental |
| --- | --- |
| `NOME`, `MATRICULA` | sem dicionário; semântica óbvia pelo rótulo |
| `SIGLA_UA` | **sem formato documentado**. O SICI define oficialmente "UA — Unidade Administrativa", mas publica árvore com código numérico (`4100 GBP`, `1100 CASA CIVIL`), diferente do formato `RS/PRE/NG-HMRG` do CSV |
| `TIPO_FOLHA` | **sem lista de domínio nem definição**; os 22–27 valores observados não são explicados pela fonte |
| 6 colunas monetárias | sem dicionário; a identidade `bruto − descontos = líquido` não se verifica nos dados (ver `DATA_SOURCES.md` §6.2) |

**Consequência para o produto:** não existe "verdade oficial" para agrupar
`TIPO_FOLHA` em "folha mensal" nem para nomear órgãos a partir de `SIGLA_UA`.
Isso precisa ser um **conjunto nomeado, versionado e exibido** ao usuário
(D026/D028), nunca uma inferência silenciosa.

**Caminho formal para resolver:** pedido LAI à Casa Civil / Subsecretaria de
Gestão de Pessoas e à IplanRio solicitando (a) layout/dicionário dos 10 campos,
(b) lista de domínio de `TIPO_FOLHA`, (c) explicação do formato de `SIGLA_UA`,
(d) nota metodológica sobre o que compõe a folha divulgada. Pedir metadados, não
linhas.

### 1.1 Indícios sobre os tipos de folha (parciais, não conclusivos)

- **"Normal" e "suplementar"** aparecem como categorias operacionais em
  documentos municipais: RioSaúde usa `65 - Normal`, `67 - Suplementar`,
  `68 - Suplementar (Complemento…)`; a Controladoria usa "FOLHA NORMAL".
  Fontes distintas do CSV — **não** provam o significado dos rótulos do arquivo.
- **`TSVE`**: o eSocial (S-2300) define "Trabalhador Sem Vínculo de
  Emprego/Estatutário", incluindo estagiários. Equivalência com o rótulo
  municipal é **interpretação**, não fato.
- **`PREVNORMAL`** e **`SUPLEMENTO 18`**: **nenhuma** documentação encontrada.
  `PREVNORMAL` sugere folha previdenciária (PREVI-RIO) e `SUPLEMENTO 18` sugere
  código interno de folha suplementar — ambas **hipóteses**.

Confiança: **alta** de que não há dicionário público; **baixa** quanto ao
significado de `PREVNORMAL`, `SUPLEMENTO 18` e ao uso municipal de `TSVE`.

## 2. Teto constitucional municipal

Regra: CF/1988 art. 37, XI (redação da EC 41/2003) e EC 41/2003 art. 8º — nos
Municípios, o limite é o **subsídio do Prefeito**, não o do desembargador e não
diretamente o do STF.

| Vigência | Norma | Subsídio do Prefeito |
| --- | --- | --- |
| até 13/12/2023 | Lei 3.881/2004 (81,22% do STF de R$ 39.293,32) | **R$ 31.914,03** |
| a partir de 13/12/2023 | Lei 8.227/2023 | **R$ 33.828,87** |
| a partir de 01/02/2024 | Lei 8.227/2023 | **R$ 35.743,71** |
| a partir de 01/02/2025 | Lei 8.227/2023 | **R$ 37.658,61** |
| 2026 | sem norma nova localizada | R$ 37.658,61 *(*presumido)* |

- STF por lei federal: R$ 39.293,32 (Lei 13.752/2018), R$ 41.650,92 (01/04/2023),
  R$ 44.008,52 (01/02/2024), R$ 46.366,19 (01/02/2025) — Lei 14.520/2023.
- **Procuradores do Município** podem ter subteto de 100% do STF (relato de
  orientação da PGM em artigo de opinião) — **não confirmado em fonte primária**.
- **Ressalvas**: o texto integral da Lei 8.227/2023 não foi obtido em fonte
  primária (valores corroborados por TCMRio e por anteprojeto reproduzido na
  imprensa); não há ato localizado que defina a base de cálculo da rubrica
  `DESCONTOS EXCEDENTE DE TETO`.

**Consequência:** o módulo de teto deve usar **tabela de vigência** (nunca valor
único fixo), declarar a base usada e classificar como **inconclusivo** quando a
natureza da parcela não for determinável — a coluna `DESCONTOS EXCEDENTE DE
TETO` é um desconto reportado, não o teto.

## 3. IPCA (correção monetária)

| Item | Valor |
| --- | --- |
| Série | SIDRA **tabela 1737**, variável **2266** — "IPCA - Número-índice (base: dez/1993 = 100)" |
| Periodicidade | mensal (1979-12 até **2026-10**) |
| Última observação | 202610 = **7706,59** (variação mensal +0,14%, variável 63) |
| Consulta | `https://sidra.ibge.gov.br/tabela/1737` (SIDRA) |
| API | `https://servicodados.ibge.gov.br/api/v3/agregados/1737/periodos/-12/variaveis/2266?localidades=N1[all]` |

- A variável **2266 (número-índice)** é a adequada para deflacionar/encadear;
  a **63** é variação percentual e **não** serve como índice.
- Correção pelo IPCA é escolha metodológica do projeto; não há norma municipal
  que a imponha.
- Confiança: **alta** (dados da API oficial do IBGE, com metadados de período).

## 4. `SIGLA_UA`: vocabulário próprio, não o do SICI (pesquisa 2026-11-26)

**Achado crítico:** o SICI (Sistema Integrado de Codificação Institucional, Casa Civil/IplanRio)
publica 60 órgãos com código e sigla oficial (`1851=RIOSAÚDE`, `3931=GM-RIO`, `4351=COMLURB`,
`1800=SMS`, `1600=SME`, `2200=PGM`…). **Nenhuma dessas siglas aparece como prefixo de
`SIGLA_UA`** — o CSV usa um vocabulário próprio do sistema de folha, sem dicionário público,
com 226 prefixos e 9.139 unidades.

Evidência estrutural (forte): a **interface pública de consulta por órgão** expõe uma árvore de
**5.426 UAs** com nomes por extenso, e o caminho confere com o CSV em dois casos verificáveis:
`RS/PRE/NG-HMRG` ↔ RioSaúde → Presidência → "Núcleo de Gestão do Hospital Municipal Ronaldo
Gazolla"; `GM/IG/...` ↔ Guarda Municipal → "Inspetoria Geral". A interface mostra **apenas nomes**,
nunca a sigla, então não é possível derivar o mapa completo por leitura da tela.

| prefixo | leitura | área | confiança | base |
| --- | --- | --- | --- | --- |
| `SMS`, `FUNPREVI (SMS)` | Secretaria Municipal de Saúde | Saúde | **alta** (o próprio rótulo nomeia) | ~7% das linhas |
| `FUNPREVI (SME)` | Secretaria Municipal de Educação | Educação | **alta** (rótulo) | 24,7% |
| `COMLURB` | Companhia Municipal de Limpeza Urbana | Outros | **alta** (nome = sigla) | 9,8% |
| `RS` | RioSaúde | Saúde | **alta** | árvore pública + SICI |
| `GM` | Guarda Municipal | Administração/Segurança | **alta** | árvore pública + SICI |
| `FP`, `PG`, `SUB` | FPJ, PGM, Subprefeituras | Outros/Administração | média (sigla do CSV difere da oficial) | SICI/decretos |
| `E` | rede escolar (SME) | Educação | **baixa-média — inferência** | 2.023 unidades, sem documento |
| `S` | rede de saúde (SMS) | Saúde | **baixa-média — inferência** | 1.478 unidades, sem documento |
| `AS`, `SC`, `CVL` | **não mapeado** | — | — | nenhuma correspondência |

Ressalvas obrigatórias:

- `SIGLA_UA` é caminho de **UA**, não de órgão: o Hospital Municipal Ronaldo Gazolla aparece como
  UA da SMS **e** da RioSaúde. Contar linhas por prefixo mede lotação em UA, não força de trabalho.
- A estrutura mudou ao menos três vezes no período (Decretos 48.340/2021, 53.302/2023,
  58.003 e 58.515/2026): um prefixo pode significar órgãos diferentes em competências diferentes.
- `E` e `S` só podem entrar como **classificação própria, sinalizada**, nunca como fato oficial.

**Para fechar a lacuna:** pedido SIC/LAI à Casa Civil/CGGI pelo export da árvore de UAs do SICI
(código, sigla completa, sigla reduzida, UA superior, ato e vigência) — cobre os 226 prefixos e a
dimensão temporal de uma vez.

## 5. Lacunas e quem poderia respondê-las

| Lacuna | Órgão |
| --- | --- |
| Layout/dicionário dos 10 campos | IplanRio (PRE/DSI/GDS) / Casa Civil |
| Domínio e semântica de `TIPO_FOLHA` | Casa Civil / Subsecretaria de Gestão de Pessoas / IplanRio |
| Formato de `SIGLA_UA` | Casa Civil / SICI / IplanRio |
| Nota metodológica da "folha" divulgada | CGM-Rio / Casa Civil |
| Texto da Lei 8.227/2023 e cronologia | Câmara Municipal / D.O. Rio |
| Base de cálculo de "excedente de teto" | Casa Civil / PGM / IplanRio |
| Subteto de procuradores | PGM-Rio |

## 6. Fontes consultadas

- Catálogo: <https://jeap.rio.rj.gov.br/contrachequeapi/transparencia>
- Portal da Transparência: <https://transparencia.prefeitura.rio/> · `/servidor-municipal/` · `/perguntas-frequentes/` · `/dados-abertos/`
- SICI: <https://sici.rio.rj.gov.br/>
- eSocial, Manual WEB Geral (S-2300): <https://www.gov.br/esocial/pt-br/empresas/manual-web-geral>
- EC 41/2003: <https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc41.htm>
- Lei 3.881/2004 (Câmara Municipal): <https://mail.camara.rj.gov.br/APL/Legislativos/contlei.nsf>
- Lei 13.752/2018: <https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13752.htm>
- Lei 14.520/2023: <https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14520.htm>
- SIDRA 1737: <https://sidra.ibge.gov.br/tabela/1737> · API: <https://servicodados.ibge.gov.br/api/v3/agregados/1737/metadados>

Trechos de TCMRio, RioSaúde e Controladoria foram obtidos por *snippet* de busca
(PDF não legível pela ferramenta) e estão identificados como tal no corpo do
documento.

Fontes adicionais da §4 (SIGLA_UA), consultadas em 2026-11-26:

- SICI — glossário e árvore de 60 órgãos: <https://sici.rio.rj.gov.br>
- Interface pública de consulta por órgão (árvore de 5.426 UAs, 60 órgãos):
  <https://contrachequeapi.rio.gov.br/contrachequeapi/transparencia>
- Decretos de estrutura: 48.340/2021; 48.610/2021 (alterado pelo 58.077/2026);
  53.302/2023; 58.003/2026; 58.515/2026 (PDF em `controladoria.prefeitura.rio`)
- Hospital Federal do Andaraí municipalizado:
  <https://www.gov.br/saude/pt-br/composicao/saes/dgh/hfa>
