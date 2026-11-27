# DATA_MODEL.md — Modelo conceitual e físico do Rio Transparência

> **Status:** proposta de modelo, 2026-11-26. Companheiro de `docs/ARCHITECTURE.md`
> (camadas, contratos, idempotência). Baseado nos fatos de `docs/DATA_SOURCES.md` e nas
> decisões D001–D011. **Nada aqui está implementado.**
>
> **Revisão de 2026-11-26:** substitui as hipóteses de unicidade de chave e de identidade
> contábil por medições (`DATA_SOURCES.md` §6.1–6.3) e ajusta o schema físico e as decisões
> D024/D027/D032, com D034 e D035 novas.
>
> Convenção: **[FATO]** verificado · **[HIPÓTESE]** a verificar na Fase 3 ·
> **[DECISÃO]** escolha justificada, proposta ao DECISION_LOG em §22.
>
> **Privacidade:** nenhum nome, matrícula ou valor real aparece neste documento. Os exemplos
> de identificadores são sintéticos.

---

## 1. Limites da fonte (o que o modelo não pode afirmar)

| Limitação | Consequência no modelo |
| --- | --- |
| Não existe coluna de competência | competência vem do nome do arquivo e é materializada + validada |
| Não existe cargo, categoria, função, situação funcional | não há dimensão correspondente; módulos declaram limitação |
| Não existe data de admissão/desligamento | linha do tempo é presença/ausência de registro, nunca vínculo empregatício |
| Não existem rubricas individuais | só 6 totais; composição remuneratória limitada a bruto/descontos/líquido |
| `TIPO_FOLHA` truncado em 20 caracteres na fonte | valor é a identidade; nunca expandir nem "decodificar" |
| `SIGLA_UA` é texto livre (≈5 mil valores/competência) | órgão/área é mapeamento versionado, não fato da fonte |
| `MATRICULA` é identificador da folha | não prova pessoa natural; não é chave de pessoa |
| Uma linha não é pessoa, vínculo nem pagamento consolidado | grão explícito e contagens separadas |
| `TIPO_FOLHA` sobrepõe populações | métrica declara conjunto de tipos e modo de agregação |
| `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` não é única (1.013 / 1.574 excedentes) | identidade do registro é física: `competência` + `source_line` + SHA-256 |
| A identidade `bruto − descontos = líquido` não fecha (68,25% / 32,77%) | bruto, líquido e cada desconto são valores oficiais independentes; o desvio é diagnóstico |
| Sem quoting e com aspas soltas | parsing estrito + flag por linha; nunca truncar linha |

> **Regra editorial:** o modelo não cria campo, entidade ou relacionamento que a fonte não
> sustente. Onde a fonte cala, o sistema declara a lacuna.

---

## 2. Entidades conceituais

```text
      ┌──────────────────┐        ┌───────────────────────┐
      │ Competencia      │        │ FonteArquivo          │
      │ YYYYMM           │1      n│ competencia, sha256,  │
      └────────┬─────────┘────────│ versão, origem        │
               │ 1                └───────────────────────┘
               │ n
      ┌────────▼─────────────────────────────────────────────┐
      │ RegistroPagamento                                    │
      │ (competencia, source_line)  PK lógica                │
      │ matricula, nome, sigla_ua, tipo_folha, 6 valores     │
      └───┬───────────┬───────────────┬───────────────┬──────┘
          │ n         │ n             │ n             │ 0..1
          │           │               │               │
          │ 1         │ 1             │ 1             ▼
   ┌──────▼─────┐ ┌───▼──────────┐ ┌──▼───────────┐ ┌──────────────┐
   │ Matricula  │ │ Unidade      │ │ TipoFolha    │ │ GrupoDup     │
   │ (oficial)  │ │ (sigla_ua)   │ │ (bruto)      │ │ (exata)      │
   └──────┬─────┘ └───┬──────────┘ └──┬───────────┘ └──────────────┘
          │ n         │ n              │ n
          │ 1         │ 0..1           │ n
   ┌──────▼─────┐ ┌───▼──────────┐ ┌──▼───────────────┐
   │ Vinculo    │ │ Mapeamento   │ │ ConjuntoFolha    │
   │ observado  │ │ UA→Órgão     │ │ (versionado)     │
   │ (mat+ua)   │ │ (versionado) │ └──────────────────┘
   └────────────┘ └──────────────┘

   Ortogonal (SQLite): PossivelCorrespondencia, Investigacao, Evidencia,
                       SerieIPCA (arquivo versionado), Indicador
```

### 2.1 Entidades e cardinalidade

| Entidade | Definição | Cardinalidade | Status |
| --- | --- | --- | --- |
| `Competencia` | mês de referência YYYYMM | 1 — n registros | derivada do arquivo |
| `FonteArquivo` | versão imutável de um CSV (SHA-256) | 1 — n competências? não: 1 competência, n versões | metadado |
| `RegistroPagamento` | linha do CSV normalizada | n — 1 competência | fato |
| `Matricula` | identificador oficial da folha | 1 — n registros | fato |
| `Unidade` | `sigla_ua` distinta por competência | 1 — n registros | fato |
| `TipoFolha` | `tipo_folha` distinto por competência | 1 — n registros | fato (domínio aberto) |
| `VinculoObservado` | par `(matricula, sigla_ua)` | 1 — n registros | derivado |
| `GrupoDup` | conjunto de registros idênticos na competência | 1 — n registros | derivado |
| `MapeamentoUA` | `sigla_ua → orgao/área` | 1 — 1 unidade por versão | configuração versionada |
| `ConjuntoFolha` | conjunto nomeado de `tipo_folha` | n — n tipos | configuração versionada |
| `SerieIPCA` | índice mensal oficial | 1 — n meses | dado externo versionado |
| `PossivelCorrespondencia` | hipótese de mesma pessoa entre matrículas | n — n | operacional (SQLite) |
| `Investigacao`/`Evidencia` | trabalho humano e lastro | — | operacional (SQLite) |

**Não existem** entidades `Pessoa`, `Cargo`, `Funcao`, `SituacaoFuncional`, `Rubrica` ou
`Teto` neste modelo — pela ausência de dado na fonte (§1).

---

## 3. Grão e identidade

> **Uma linha do fato = um registro de pagamento de uma matrícula, em uma unidade
> administrativa, para um tipo de folha, dentro de uma competência.**

Consequências:
- não é pessoa; uma pessoa pode ter várias matrículas (não demonstrável) e uma matrícula pode
  ter várias linhas;
- não é vínculo; `(matrícula, UA)` é uma **observação**, não um contrato;
- não é pagamento consolidado; somar linhas de tipos diferentes agrega folhas distintas;
- a única chave garantidamente única é a posição física na origem
  (`competencia`, `source_line`).

**[FATO — medido]** A tripla `(competencia, matricula, sigla_ua, tipo_folha)` **não é
única**:

| Competência | Linhas | Chaves distintas | Linhas excedentes |
| --- | ---: | ---: | ---: |
| 202111 | 231.789 | 230.776 | **1.013** |
| 202610 | 282.099 | 280.525 | **1.574** |

Portanto a identidade do registro é **física**: `(competencia, arquivo_sha256, source_line)`.
A tripla é uma *chave de negócio aproximada*: serve para agrupar e para detectar
multiplicidade, **nunca** para identificar uma linha.

Não é possível decidir pela fonte se os excedentes são pagamentos distintos com os mesmos
atributos ou repetição de registro (`DATA_SOURCES.md` §6.1). Consequência para o modelo:
existem **duas categorias distintas** de repetição, tratadas separadamente (§15):

1. **duplicidade exata de linha** — todos os 10 campos iguais;
2. **multiplicidade de chave de negócio** — mesma tripla, registros diferentes.

Nenhuma das duas é resolvida por exclusão.

---

## 4. Chaves e identificadores estáveis

### 4.1 `competencia`

- tipo: `INTEGER` (YYYYMM), ex.: `202610` (competência, não data);
- origem: nome do arquivo `ArquivoTC<YYYYMM>.csv`, validado contra a URL do catálogo;
- materializada na linha **e** usada no path da partição;
- nunca inferida do conteúdo (a fonte não tem coluna de competência).

### 4.2 `registro_id` (identidade do registro)

```text
registro_id = '<competencia>:<sha8>:<source_line>'
exemplo sintético: 209912:deadbeef:42
```

- **derivado**, não armazenado (economia e consistência);
- `sha8` = 8 primeiros hex do SHA-256 do CSV de origem;
- `source_line` = linha física no CSV (cabeçalho = 1; primeiro dado = 2);
- propriedades: único dentro da base publicada; muda se o arquivo de origem mudar
  (o que é correto: o registro passou a ser outro); permite localizar a linha exata;
- formato textual facilita uso em URL, evidência e log de auditoria.

### 4.3 `vinculo_id` (vínculo observado)

```text
vinculo_id = 'v' || substr(md5(matricula || chr(31) || sigla_ua), 1, 12)
exemplo sintético: v0123456789ab
```

- **derivado**, não armazenado;
- estável entre competências enquanto `(matricula, sigla_ua)` não mudar;
- independente de versão de mapeamento (não usa órgão);
- usa `sigla_ua` **bruta** (sem trim): nenhuma normalização silenciosa; a medição mostra que
  não há variantes triviais de caixa/espaço (`DATA_SOURCES.md` §6.3), mas o princípio é não
  normalizar a identidade; variações reais de digitação geram vínculos distintos e aparecem
  como anomalia de cadastro;
- **não é** vínculo empregatício, cargo ou lotação formal — é coocorrência observada.

### 4.4 `matricula`

- tipo: `BIGINT` (a fonte entrega inteiro; sem zeros à esquerda);
- identificador **oficial** da folha; chave do histórico individual;
- nunca convertida para texto com zeros à esquerda;
- não é chave de pessoa: duas matrículas podem ser da mesma pessoa (não demonstrável) e a
  mesma matrícula pode, em tese, ser reutilizada ao longo dos anos (não demonstrável).

### 4.5 Identificadores de configuração

| Identificador | Forma | Estabilidade |
| --- | --- | --- |
| `orgao_id` | slug estável (`sms`, `sme`, …) definido no mapeamento | estável entre versões de mapeamento |
| `area_id` | slug de agrupamento analítico (`saude`, `educacao`, …) | estável |
| `conjunto_folha` | `id@versao` (`folha_mensal@1`) | imutável por versão |
| `mapeamento_ua` | `id@versao` | imutável por versão |
| `serie_ipca` | `id@versao` | imutável por versão |
| `indicador` | `id@versao` | imutável por versão |

### 4.6 Garantias de unicidade

| Chave | Única? | Observação |
| --- | --- | --- |
| `(competencia, source_line)` | **sim**, por construção | chave física |
| `(competencia, arquivo_sha256, source_line)` | **sim** | identidade completa do registro |
| `registro_id` | **sim** | derivada das anteriores |
| `(competencia, matricula, sigla_ua, tipo_folha)` | **não** (medido: 1.013 / 1.574 excedentes) | chave de negócio aproximada; agrupa e detecta multiplicidade, não identifica linha (§3, §15.4) |
| `matricula` sozinha | não | várias linhas por competência e por UA |
| `vinculo_id` | não (aparece em várias competências) | identifica o par, não a ocorrência |

> A unicidade do registro **não depende** da chave de negócio. `source_line` + SHA-256 é a
> identidade; qualquer rotina que use a tripla como chave precisa tratar a multiplicidade
> explicitamente (`registros_na_chave`, §11).

---

## 5. Pessoa ↔ identificador ↔ vínculo ↔ pagamento

### 5.1 Três níveis de afirmação

| Nível | Nome | Evidência | O que o sistema pode dizer |
| --- | --- | --- | --- |
| N1 | **Identificador oficial** | `MATRICULA` da fonte | "a matrícula X teve estes registros" |
| N2 | **Vínculo observado** | `(matricula, sigla_ua)` na competência | "a matrícula X aparece nesta unidade nesta competência" |
| N3 | **Possível correspondência** | nome + atributos, com score | "possivelmente a mesma pessoa" — sempre rotulado como hipótese |

**Nunca** existe o nível "pessoa confirmada". O modelo não tem entidade `Pessoa`.

### 5.2 Regras obrigatórias

1. Nenhum registro de matrículas diferentes é unificado no fato.
2. Nenhuma tela exibe "pessoa" sem qualificador; o rótulo padrão é
   **"matrícula (identificador oficial)"**.
3. Nomes iguais **não** são usados como chave, índice ou agrupamento.
4. `NOME` pode variar ao longo do tempo para a mesma matrícula (ex.: alteração de nome);
   a UI mostra o nome mais recente com a competência de referência, não o "nome da pessoa".
5. Correspondências N3 vivem em tabela própria (`possivel_correspondencia`), com:
   `matricula_a`, `matricula_b`, `metodo`, `score`, `evidencias` (que atributos coincidiram),
   `criado_em`, `revisado_por`, `decisao` (`pendente|confirmada|rejeitada`).
   Só a decisão humana `confirmada` pode ser usada em relatório — e mesmo assim rotulada como
   associação revisada, não como identidade civil.
6. Nenhuma correspondência é criada automaticamente em produção para nomes comuns; a rotina
   N3 é uma ferramenta de investigação acionada pelo usuário.

### 5.3 Múltiplos vínculos (o que é demonstrável)

| Observação | Leitura permitida | Leitura proibida |
| --- | --- | --- |
| Mesma matrícula em 2+ `SIGLA_UA` na **mesma** competência | "registros em mais de uma unidade no mesmo mês" | "dois empregos" |
| Mesma matrícula em `SIGLA_UA` diferentes em competências diferentes | "mobilidade observada entre unidades" | "transferência formal" |
| Matrículas diferentes com nomes iguais | "possível correspondência (N3)" | "mesma pessoa" |
| Presença em tipos de folha disjuntos (ex.: `NORMAL` × `TSVE`) | "populações de tipos diferentes" | "vínculo empregatício vs sem vínculo" |

> **[FATO]** 102 matrículas de `NORMAL` aparecem em mais de uma unidade na mesma competência
> (202610). Isso prova coocorrência administrativa, **não** prova dupla jornada.

### 5.4 Trajetória individual

A "linha do tempo" de uma matrícula é a sequência de competências em que ela aparece, com:
unidades, tipos de folha, valores e flags. Lacunas significam **ausência de registro**, não
desligamento. A UI deve dizer "sem registros entre AAAAMM e AAAAMM", nunca "desligado".

---

## 6. Competência

- unidade temporal única do modelo; não há data dentro da competência (nem dia, nem mês de
  pagamento distinto do mês de referência);
- usada como partição física e como filtro primário de toda consulta;
- comparação entre competências só é válida dentro do mesmo conjunto de folha e da mesma
  política de duplicidade;
- competências fora da janela publicada (backfill D010) recebem `source_origin='fora_janela'`
  e são tratadas igualmente na análise, com o rótulo disponível nos metadados.

---

## 7. `TIPO_FOLHA`

### 7.1 Representação

- coluna `tipo_folha` do tipo `VARCHAR`, **valor bruto**, sem trim, sem uppercase;
- comprimento máximo observado: 20 caracteres — **[FATO]** a própria fonte trunca nesse
  limite; 3 valores (202111) e 5 (202610) têm exatamente 20 caracteres, compatíveis com
  truncamento (`FOLHA DE GRATIFICAÇÃ`, `FOLHA DE ADIANTAMENT`, `FOLHA NORMAL (Gari T`,
  `DATA_SOURCES.md` §6.3); esses valores são marcados em
  `v_tipo_folha_catalogo.possivel_truncamento`;
- domínio **aberto**: 22 valores em 202111, 27 em 202610. Nunca `ENUM`, nunca lista fechada
  no código;
- valores novos em uma competência são um evento normal, não um erro;
- **nunca** expandir o texto truncado, traduzir ou inferir significado pelo nome. Nomes como
  `PREVNORMAL` ou `SUPLEMENTO 18` são sugestivos, não definições;
- normalização diagnóstica (`upper` + `strip` + colapso de espaços) serve para **detectar
  colisões**, nunca para fundir valores. Se dois rótulos distintos colidirem após
  normalização, o fato é registrado no relatório de qualidade e os valores permanecem
  separados.

### 7.2 `dim_tipo_folha` (view, não arquivo)

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| `competencia` | INTEGER | competência em que o valor apareceu |
| `tipo_folha` | VARCHAR | valor bruto |
| `comprimento` | SMALLINT | `length(tipo_folha)` |
| `possivel_truncamento` | BOOLEAN | `comprimento = 20` |
| `n_registros` | BIGINT | contagem (agregado, não dimensão) |

Cardinalidade pequena (< 30), derivada do fato por `GROUP BY`; não vale materializar.

### 7.3 Conjuntos de folha (configuração versionada)

```json
{
  "id": "folha_mensal",
  "versao": 1,
  "status": "proposto",
  "modo_agregacao": "soma_de_pagamentos",
  "tipos_incluidos": ["NORMAL"],
  "tipos_excluidos": [],
  "sobreposicao_declarada": false,
  "nivel_uso": ["institucional", "individual"],
  "justificativa": "texto curto e rastreável",
  "evidencia": [{"tipo": "documento_oficial|analise_local", "ref": "…"}],
  "autor": "…",
  "criado_em": "AAAA-MM-DD",
  "substitui": null
}
```

Regras de validação:

1. todo `tipo_incluido` deve existir em **pelo menos uma** competência da base;
2. tipo que não aparece em uma competência específica → contribuição zero + aviso, não erro;
3. `modo_agregacao = "um_registro_por_chave"` exige que o conjunto seja mutuamente exclusivo
   por `(matrícula, competência)`; se houver mais de um registro, o resultado marca
   `multiplos_registros=true` e **não soma**;
4. `modo_agregacao = "soma_de_pagamentos"` admite sobreposição, mas exige
   `sobreposicao_declarada=true` e a resposta informa quantas matrículas aparecem em mais de
   um tipo do conjunto;
5. conjunto em `status="aprovado"` é imutável; alteração cria nova versão com `substitui`;
6. todo indicador declara `conjunto_id@versao`; não existe indicador sem conjunto.

### 7.4 Conjuntos iniciais propostos (pendentes de decisão do usuário)

| Conjunto | Tipos | Modo | Situação |
| --- | --- | --- | --- |
| `todos_os_registros@1` | todos | `soma_de_pagamentos` | disponível **apenas** para diagnóstico; rótulo obrigatório "não é folha mensal" |
| `folha_mensal@1` | **[a decidir]** | `soma_de_pagamentos` | proposta: `NORMAL`; `FOLHA NORMAL` é população disjunta e precisa de decisão |
| `complementos@1` | **[a decidir]** | `soma_de_pagamentos` | candidatos observados: `PREVNORMAL`, `SUPLEMENTO 18`; semântica não documentada |
| `eventuais@1` | **[a decidir]** | `soma_de_pagamentos` | rescisão/férias/13º — nomes sugestivos, significado não confirmado |
| `remuneracao_individual@1` | **[a decidir]** | `um_registro_por_chave` | exige um único tipo principal por matrícula/competência |

**[FATO]** sobreposições medidas em 202610: `NORMAL` ∩ `PREVNORMAL` (5.064 matrículas) e
`NORMAL` ∩ `SUPLEMENTO 18` (59.209); `FOLHA NORMAL` e `TSVE` disjuntos de `NORMAL`.
**[DECISÃO DE NEGÓCIO PENDENTE]**: quais tipos formam a "folha principal".

**Como decidir com evidência (proposta):** gerar um relatório local **agregado** por
`tipo_folha` com: n registros, n matrículas, n matrículas presentes em `NORMAL`, soma e
participação percentual no total. Nenhum nome ou valor individual. O usuário escolhe o
conjunto; a escolha vira `folha_mensal@1`.

### 7.5 Regra de métrica

> Nenhum número de folha é exibido sem o conjunto que o define. O conjunto aparece no título,
> no tooltip e no envelope da API.

Distinções obrigatórias na UI:
- **folha agregada** (soma de pagamentos de um conjunto) ≠ **remuneração individual**
  (registro único por matrícula/competência);
- **bruto** ≠ **líquido**; ambos do mesmo conjunto;
- **contagem de registros** ≠ **contagem de matrículas** ≠ **contagem de vínculos observados**.

---

## 8. `SIGLA_UA` → órgão/área

### 8.1 Representação

- `sigla_ua` `VARCHAR` bruto, sem trim/normalização;
- **[FATO]** 4.870 valores em 202111 e 5.071 em 202610; texto livre, exemplos documentados em
  `DATA_SOURCES.md` (`RS/PRE/NG-HMRG`, `RS/PRE/Fortalecimento Hospitalar - HMSA`);
- **[FATO]** não há variantes triviais de caixa/espaço: aplicar `upper` + `strip` + colapso de
  espaços não altera a contagem de valores distintos (4.870 / 5.071, `DATA_SOURCES.md` §6.3).
  A normalização é diagnóstica; a chave do mapeamento continua sendo o valor bruto;
- não existe dimensão oficial de órgão na fonte;
- nenhuma interpretação automática do texto (split por `/` ou `-` é heurística e não vira
  fato sem revisão).

### 8.2 Arquivo de mapeamento versionado

```text
data/metadata/mappings/sigla_ua_orgao/v001/mapping.csv
data/metadata/mappings/sigla_ua_orgao/v001/meta.json
```

`mapping.csv`:

| Coluna | Obrigatória | Descrição |
| --- | --- | --- |
| `sigla_ua_raw` | sim | valor exato como aparece na fonte |
| `orgao_id` | sim | slug estável do órgão |
| `orgao_nome` | sim | nome exibível |
| `area_id` | sim | agrupamento analítico (`saude`, `educacao`, `administracao`, …) |
| `metodo` | sim | `literal` \| `prefixo` \| `manual` \| `nao_mapeado` |
| `evidencia_tipo` | sim | `documento_oficial` \| `estrutura_publicada` \| `analise_local` |
| `evidencia_ref` | sim | URL, ato ou nota que sustenta a linha |
| `confianca` | sim | `alta` \| `media` \| `baixa` \| `nao_mapeado` |
| `vigencia_inicio` | não | AAAAMM a partir do qual vale |
| `vigencia_fim` | não | AAAAMM até o qual vale (null = vigente) |
| `observacao` | não | ambiguidades e ressalvas |

`meta.json`: `id`, `versao`, `status` (`proposto|aprovado|depreciado`), `autor`, `criado_em`,
`aprovado_em`, `fonte_principal`, `cobertura` (`registros_mapeados_%`,
`valores_distintos_mapeados_%`), `hash_sha256` do CSV, `substitui`.

### 8.3 Regras

1. **Casamento apenas por igualdade exata** de `sigla_ua_raw`. Sem fuzzy, sem `LIKE`,
   sem normalização automática.
2. Valor sem linha no mapeamento ⇒ `nao_mapeado`. Nunca inferido.
3. Valor ambíguo ⇒ linha com `confianca='baixa'` e `observacao`; se não houver base, fica
   `nao_mapeado`.
4. `metodo='prefixo'` só é aceito quando o prefixo é documentado e revisado; o mapeamento
   guarda a regra explicitamente por valor (o arquivo continua 1:1 com `sigla_ua_raw`).
5. Priorização de esforço: mapear primeiro os valores que concentram mais **registros**,
   não os mais frequentes em número de valores distintos. O relatório de cobertura é por
   registros e por valores.
6. Toda resposta que agrupa por órgão/área informa `mapeamento_id@versao` e a cobertura;
   comparações entre áreas com cobertura baixa são bloqueadas ou exibidas com aviso forte.
7. Filtro padrão: `incluir_nao_mapeado=true` em totais gerais (nada desaparece);
   `false` em comparações entre órgãos (com contagem explícita do que foi excluído).

### 8.4 Duas camadas de agrupamento

- **unidade** = `sigla_ua` bruta (fato);
- **órgão** e **área** = mapeamento (interpretação declarada).

A UI nunca apresenta "órgão" como se fosse campo da fonte; o rodapé do gráfico informa
"agrupamento por mapeamento vN; cobertura X%".

---

## 9. Rubricas e componentes remuneratórios

**[FATO]** A fonte entrega apenas 6 totais monetários. Não há rubrica, vencimento-base,
gratificação, adicional, hora extra, retroativo ou indenização individual.

| Coluna da fonte | Campo no modelo | Papel |
| --- | --- | --- |
| `REMUNERAÇÃO BRUTA` | `valor_bruto` | total bruto do registro |
| `DESCONTOS DE PREVIDÊNCIA` | `desc_prev` | desconto |
| `DESCONTOS DE IR` | `desc_ir` | desconto |
| `OUTROS DESCONTOS` | `outros_desc` | desconto agregado (composição desconhecida) |
| `DESCONTOS EXCEDENTE DE TETO` | `desc_teto` | desconto; semântica não documentada |
| `REMUNERAÇÃO LÍQUIDA` | `valor_liquido` | total líquido do registro |

Regras:

1. O módulo de "composição remuneratória" mostra **bruto, descontos por bloco e líquido**.
   Não decompõe `OUTROS DESCONTOS` nem reconstrói rubricas.
2. `desc_teto` **não** é o valor do teto constitucional e não prova conformidade. É um
   desconto. O módulo de teto (§9.9 do prompt mestre) será **inconclusivo por desenho**
   enquanto a natureza das parcelas não puder ser determinada.
3. Nenhuma coluna derivada soma descontos de registros diferentes para "fechar" composição.
4. **[FATO — medido]** A identidade `bruto − (prev + ir + outros + teto) = líquido`
   **não se verifica**: falha em 68,25% (202111) e 32,77% (202610) das linhas; o desvio é
   sempre negativo (líquido ≥ bruto − descontos), com maior diferença absoluta de
   R$ 104.028,06 e R$ 213.359,32 e mediana de R$ 654,26 e R$ 2.164,46 na parcela divergente.
   Nas linhas sem nenhum desconto (35.561 e 131.491) a identidade fecha em 100%, o que
   confirma o parsing (`DATA_SOURCES.md` §6.2). Logo, bruto, líquido e cada desconto são
   **valores oficiais independentes**: o modelo não deriva um do outro e não corrige o
   resíduo. O desvio é diagnóstico, calculado em consulta; qualquer indicador que some
   descontos declara que a soma **não** reproduz o líquido.

---

## 10. Modelo físico — staging

**Arquivo:** `data/processed/staging/competencia=<YYYYMM>/sha=<sha8>/registros.parquet`
**Grão:** 1 linha = 1 linha de dados do CSV · **Ordem:** ordem de origem.

| # | Coluna | Tipo (DuckDB) | Nulo | Observação |
| --- | --- | --- | --- | --- |
| 1 | `competencia` | `INTEGER` | não | YYYYMM |
| 2 | `source_line` | `INTEGER` | não | linha física (cabeçalho = 1) |
| 3 | `arquivo_sha256` | `VARCHAR(64)` | não | constante no arquivo |
| 4 | `nome` | `VARCHAR` | não | `NOME` pós-transcode |
| 5 | `matricula_raw` | `VARCHAR` | não | texto original |
| 6 | `sigla_ua` | `VARCHAR` | não | bruto |
| 7 | `tipo_folha` | `VARCHAR` | não | bruto |
| 8 | `bruto_raw` | `VARCHAR` | não | `^\d+,\d{2}$` |
| 9 | `prev_raw` | `VARCHAR` | não | idem |
| 10 | `ir_raw` | `VARCHAR` | não | idem |
| 11 | `outros_raw` | `VARCHAR` | não | idem |
| 12 | `teto_raw` | `VARCHAR` | não | idem |
| 13 | `liquido_raw` | `VARCHAR` | não | idem |
| 14 | `matricula` | `BIGINT` | não | valor tipado |
| 15 | `valor_bruto` | `DECIMAL(12,2)` | não | valor tipado |
| 16 | `desc_prev` | `DECIMAL(12,2)` | não | |
| 17 | `desc_ir` | `DECIMAL(12,2)` | não | |
| 18 | `outros_desc` | `DECIMAL(12,2)` | não | |
| 19 | `desc_teto` | `DECIMAL(12,2)` | não | |
| 20 | `valor_liquido` | `DECIMAL(12,2)` | não | |
| 21 | `aspa_literal` | `BOOLEAN` | não | a linha contém `"` em algum campo |

Notas:
- `DECIMAL(12,2)` comporta o máximo observado (largura 9, `999999,99`) com folga;
- guardar texto **e** valor tipado é o que permite auditar o parsing sem reler o CSV;
- `aspa_literal` existe porque a fonte tem aspas soltas: o valor é preservado literalmente
  (D008) e a linha fica identificável para inspeção.

---

## 11. Modelo físico — fato analítico

**Arquivo:** `data/parquet/fact_pagamento/competencia=<YYYYMM>/run=<etl_run_id>/data.parquet`
**Grão:** 1 linha = 1 registro publicado · **Ordem:** `source_line` crescente.

| # | Coluna | Tipo (DuckDB) | Parquet | Nulo | Origem | Observação |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `competencia` | `INTEGER` | INT32 | não | nome do arquivo | materializada + partição |
| 2 | `source_line` | `INTEGER` | INT32 | não | posição física | linhagem por linha |
| 3 | `arquivo_sha256` | `VARCHAR(64)` | UTF8 | não | ingest | constante por arquivo |
| 4 | `etl_run_id` | `VARCHAR(16)` | UTF8 | não | build | constante por arquivo |
| 5 | `matricula` | `BIGINT` | INT64 | não | `MATRICULA` | identificador oficial |
| 6 | `nome` | `VARCHAR` | UTF8 | não | `NOME` | dado pessoal |
| 7 | `sigla_ua` | `VARCHAR` | UTF8 | não | `SIGLA_UA` | bruto |
| 8 | `tipo_folha` | `VARCHAR` | UTF8 | não | `TIPO_FOLHA` | bruto, ≤ 20 |
| 9 | `valor_bruto` | `DECIMAL(12,2)` | DECIMAL | não | `REMUNERAÇÃO BRUTA` | |
| 10 | `desc_prev` | `DECIMAL(12,2)` | DECIMAL | não | `DESCONTOS DE PREVIDÊNCIA` | |
| 11 | `desc_ir` | `DECIMAL(12,2)` | DECIMAL | não | `DESCONTOS DE IR` | |
| 12 | `outros_desc` | `DECIMAL(12,2)` | DECIMAL | não | `OUTROS DESCONTOS` | |
| 13 | `desc_teto` | `DECIMAL(12,2)` | DECIMAL | não | `DESCONTOS EXCEDENTE DE TETO` | |
| 14 | `valor_liquido` | `DECIMAL(12,2)` | DECIMAL | não | `REMUNERAÇÃO LÍQUIDA` | |
| 15 | `registros_na_chave` | `SMALLINT` | INT32 | não | derivado | registros com a mesma `(competencia, matricula, sigla_ua, tipo_folha)`; 1 = chave simples |
| 16 | `dup_exata_grupo` | `VARCHAR(16)` | UTF8 | sim | derivado | null = registro único |
| 17 | `dup_primario` | `BOOLEAN` | BOOLEAN | sim | derivado | true = membro escolhido na consolidação |
| 18 | `aspa_literal` | `BOOLEAN` | BOOLEAN | não | staging | propagado |

### 11.1 Por que `DECIMAL` e não centavos inteiros

- exatidão decimal preservada em soma e comparação;
- legível em qualquer ferramenta (DuckDB, Polars, Excel);
- `DECIMAL(12,2)` é armazenado como inteiro de 128 bits ou INT64 no Parquet, com compressão
  comparável à de centavos;
- a alternativa "centavos como `INTEGER`" foi descartada por exigir conversão em toda
  leitura/exportação e por dificultar auditoria manual. Se a medição da Fase 3 mostrar
  ganho relevante, a mudança exige `LAYOUT_VERSION` novo.

### 11.2 Colunas constantes e custo de linhagem

`arquivo_sha256` e `etl_run_id` têm **um único valor por arquivo**. Com dicionário Parquet,
o custo é o de uma entrada + índices RLE — próximo de zero. `source_line` é crescente na
ordem de escrita, o que o codificador delta transforma em sequências de incremento 1
(também quase grátis).

**[estimativa]** overhead total de linhagem < 1% do arquivo. Critério de aceitação da Fase 3:
se o overhead medido passar de 5%, reavaliar (a alternativa é remover `source_line` e
derivar a linha por manifesto — perde-se a verificação direta).

### 11.3 Partição e nomes

```text
data/parquet/fact_pagamento/
  competencia=202610/
    run=3f2a9c01d4b7e856/
      data.parquet
      manifest.json
  competencia=202609/
    run=…
```

- diretório de partição **não** é lido como coluna (`hive_partitioning=false`);
- o nome do diretório é organizacional e serve à poda manual/observação;
- a poda do DuckDB usa a coluna `competencia` (estatísticas de row group).

### 11.4 Derivados armazenados × derivados calculados

Regra: **só é materializado o derivado que exige contexto global** (janela sobre o arquivo
inteiro). Cálculo local por linha fica na view.

| Atributo | Precisa de contexto global? | Onde vive |
| --- | --- | --- |
| `registros_na_chave` | sim (`count` por tripla de negócio) | coluna |
| `dup_exata_grupo` / `dup_primario` | sim (agrupamento por conteúdo) | colunas |
| `liquido_confere` | não (expressão por linha) | calculado na view |
| `desvio_liquido` | não (expressão por linha) | calculado na view |

Assim o flag contábil continua disponível para filtros e relatórios sem ocupar espaço, e a
multiplicidade de chave — que não pode ser recalculada barato por linha — é servida pronta.
`registros_na_chave` é um inteiro pequeno (1 na esmagadora maioria), com custo de compressão
desprezível.

---

## 12. Tabelas meta e dimensões derivadas

### 12.1 `_meta/competencia/data.parquet`

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| `competencia` | INTEGER | YYYYMM |
| `arquivo_sha256` | VARCHAR(64) | SHA da versão vigente |
| `etl_run_id` | VARCHAR(16) | run publicado |
| `layout_version` | INTEGER | versão do layout |
| `etl_version` | VARCHAR | versão das regras |
| `rows` | BIGINT | linhas publicadas |
| `built_at` | VARCHAR | UTC ISO-8601 |
| `source_origin` | VARCHAR | `catalogo` \| `fora_janela` \| `manual` |
| `manifest_path` | VARCHAR | caminho do manifest |

> **Nota de implementação (2026-11-26, D050/D058/D062).** O ponteiro publicado ganhou a
> coluna aditiva `build_fingerprint` (VARCHAR), usada para decidir idempotência
> sem abrir o Parquet. O fato ganhou `multiplos_registros` (BOOLEAN), derivado de
> `registros_na_chave`. `LAYOUT_VERSION` permanece 1. As views previstas nesta
> seção foram implementadas em `etl/views.py` (D051/D058); `v_tipo_folha_catalogo`
> ainda não existe. O SQLite operacional ganhou a tabela `configuracoes`
> (chave, valor JSON, versão, timestamps) para parâmetros versionados (D062).

70 linhas. Escrito de forma atômica na publicação. É o **ponteiro de versão** (§D014) e a
ponte entre SQLite e as views.

### 12.2 Dimensões derivadas (views, sem armazenamento)

| Nome | Grão | Fonte |
| --- | --- | --- |
| `v_tipo_folha_catalogo` | `(competencia, tipo_folha)` | **pendente** (D058) |
| `v_unidade` | `(competencia, conjunto_id, conjunto_versao, sigla_ua)` | `GROUP BY` em `v_folha_conjunto`; mapeamento aplicado no serviço (D058) |
| `v_vinculo_competencia` | `(competencia, conjunto_id, conjunto_versao, matricula, sigla_ua)` | `GROUP BY (matricula, sigla_ua)` + flag de chave múltipla |
| `v_matricula_competencia` | `(competencia, conjunto_id, conjunto_versao, matricula)` | `GROUP BY matricula` + `vinculos_distintos` e flags |
| `v_competencia` | competência | `_meta` |

As views de apoio **não** fazem join com `mapeamento_ua`: o mapeamento é aplicado no
SQL do serviço analítico para evitar dependência circular `etl → analytics` (D058).
Nenhuma delas materializa dados.

Dimensões de domínio pequeno ou derivável não são materializadas: evita arquivo
desatualizado e reduz a superfície de rebuild.

---

## 13. Views semânticas

| View | Grão | Papel |
| --- | --- | --- |
| `fact_pagamento` | registro | fato filtrado pelo ponteiro `_meta` |
| `v_conjunto_tipo` | conjunto × tipo | membership versionada |
| `v_pagamento_conjunto` | registro | fato ⋈ conjunto declarado |
| `v_pagamento_consolidado` | registro | aplica `dup_primario` quando política = consolidar; **não** consolida multiplicidade de chave |
| `v_duplicidade_grupo` | grupo | membros, tamanho, impacto |
| `v_chave_registro` | chave de negócio | agrupa `(competencia, matricula, sigla_ua, tipo_folha)` e expõe `registros_na_chave` |
| `v_desvio_liquido` | registro | desvio contábil derivado (`bruto − descontos − líquido`), sem armazenamento |
| `v_ipca` | mês | série versionada |
| `v_pagamento_real` | registro | valor nominal + fator IPCA para um mês de referência |
| `v_qualidade_competencia` | competência | resumo vindo dos relatórios |

> **Nota de implementação (2026-11-26, D051/D058/D061).** Já existem:
> `fact_pagamento`, `v_pagamento`, `v_chave_registro`, `v_desvio_liquido`,
> `v_folha_conjunto` (equivalente operacional de `v_pagamento_conjunto`),
> `v_unidade`, `v_vinculo_competencia` e `v_matricula_competencia`. A correção
> pelo IPCA é aplicada no serviço (`_corrigir_pontos`), não por `v_ipca`/
> `v_pagamento_real`; essas views e `v_conjunto_tipo`, `v_pagamento_consolidado`,
> `v_duplicidade_grupo` e `v_qualidade_competencia` permanecem planejadas.

Exemplo de consulta (sem resultado real):

```sql
-- folha agregada do conjunto declarado, com política de duplicidade explícita
WITH base AS (
    SELECT p.*
    FROM v_pagamento_conjunto AS p
    WHERE p.conjunto_id = 'folha_mensal' AND p.conjunto_versao = 1
      AND p.competencia = 202610
)
SELECT count(*)                    AS registros_considerados,
       count(DISTINCT matricula)   AS matriculas_distintas,
       sum(valor_bruto)            AS folha_bruta,
       sum(valor_liquido)          AS folha_liquida
FROM base
WHERE dup_exata_grupo IS NULL OR dup_primario;  -- política "consolidar"
```

Contagens que **nunca** podem ser rotuladas como "pessoas":
`count(DISTINCT matricula)`, `count(DISTINCT vinculo_id)`, `count(*)`.

---

## 13.1 Investigações (SQLite operacional)

O trabalho humano da Fase 7 vive no SQLite operacional, nunca no Parquet:

| Tabela | Conteúdo | Observação |
| --- | --- | --- |
| `investigacoes` | título, assunto, categoria, prioridade, status, responsável, observações, conclusões, timestamps | sem exclusão automática; `arquivada` é status |
| `investigacao_evidencias` | competência, `arquivo_sha256`, `source_line`, `etl_run_id`, critério, resultado, valor opcional, base, `revalidado_sha256` | referência, não cópia da linha |
| `investigacao_comentarios` | autor, texto, data | histórico de trabalho |
| `investigacao_documentos` | título, caminho relativo (`data/reports/` ou `data/documents/`), SHA opcional, descrição | metadados; documento não é copiado |
| `investigacao_historico` | campo, valor anterior/novo, autor, detalhe, data | criação, mudanças, comentários, evidências, revalidações |

`revalidado_sha256` é comparado ao build publicado atual (`etl_competencia`; fallback
`files`). Status possíveis: `ok`, `alterado`, `ausente`, `sem_referencia`, `indisponivel`
(quando as tabelas de ingestão/ETL não existem). `revalidado_em` é preenchido na criação como
“SHA vigente no registro”; a revalidação explícita atualiza esse par e registra histórico.
A revalidação não altera conclusões. O dossiê HTML/CSV usa apenas a biblioteca padrão; PDF
(`reportlab`) e XLSX (`openpyxl`) foram autorizados e instalados (D067).

---

## 13.2 Monitoramento, regras e alertas (SQLite operacional)

| Tabela | Conteúdo | Observação |
| --- | --- | --- |
| `favoritos` | tipo (`matricula`/`orgao`), alvo, rótulo, data | matrícula é dado pessoal local; sem URL/storage |
| `regras_alerta` | chave, nome, ativo, parâmetros JSON, versão | versionada; `PUT` incrementa a versão |
| `regras_alerta_historico` | versão, ativo, parâmetros, data | histórico de parâmetros |
| `alertas` | regra/versão, tipo, competência, alvo, título, critério, valor, referência, severidade, status | upsert por `(regra_chave, competencia, alvo)` |

A avaliação é sob demanda (`POST /api/monitoramento/alertas/avaliar`). A Central
(`GET /api/monitoramento/central`) compõe achados de analytics + fonte + alertas e não
persiste conclusões; cada achado propõe uma investigação, sem criá-la automaticamente.

---

## 14. Linhagem

### 14.1 Cadeia completa

```text
URL da fonte
  → arquivo bruto + SHA-256 + versão (file_versions)
    → inspeção (inspection_<YYYYMM>.json)
      → staging (competencia=…/sha=…/registros.parquet)
        → build (etl_run_id) + manifest.json
          → linha (source_line; registro_id derivado)
            → view/consulta (indicador@versao + parâmetros)
              → resposta da API (envelope `meta`)
                → gráfico / tabela / exportação / dossiê
                  → evidência de investigação (referência SHA/linha em SQLite)
```

### 14.2 Onde cada metadado vive

| Metadado | Onde | Por linha? |
| --- | --- | --- |
| competência | coluna + path | sim (constante por arquivo) |
| arquivo, SHA-256 | coluna constante + manifest + `file_versions` | coluna constante |
| linha de origem | `source_line` | sim |
| `etl_run_id` | coluna constante + manifest + `parquet_builds` | coluna constante |
| versão do ETL / layout | manifest + KV metadata + SQLite | não (por build) |
| versão de staging schema | manifest | não |
| fingerprint de conteúdo | manifest + SQLite | não |
| `parquet_sha256` | manifest + SQLite | não |
| mapeamento / conjunto / IPCA | envelope da resposta + registry | não |

### 14.3 Metadados KV do Parquet

```json
{
  "layout_version": "1",
  "etl_version": "3.0.0",
  "staging_schema_version": "1",
  "etl_run_id": "…",
  "competencia": "YYYYMM",
  "arquivo_nome": "ArquivoTC<YYYYMM>.csv",
  "arquivo_sha256": "…",
  "source_rows": "…",
  "content_fingerprint": "…",
  "built_at": "…"
}
```

Permite auditar um arquivo isolado com `parquet_kv_metadata()`, sem consultar o SQLite.

### 14.4 Rastreabilidade de indicador → linha

Toda resposta com detalhamento inclui, por linha, `registro_id` (ou permite derivá-lo de
`competencia` + `sha8` + `source_line`). Investigações guardam:
`competencia`, `sha256`, `source_line`, `registro_id`, e um **snapshot dos valores** no momento
da coleta da evidência. Se o arquivo de origem mudar, o SHA atual difere do SHA da evidência
e a investigação é marcada como possivelmente desatualizada — sem sobrescrever a conclusão.

---

## 15. Duplicidades

### 15.1 Definição

Dois registros são **duplicados exatos** quando os 10 campos da fonte são idênticos
(byte a byte, após transcode UTF-8) **dentro da mesma competência**. Não se usa
`source_line` na comparação.

**[FATO]** 202111: 60 linhas em 30 grupos. 202610: 850 linhas em 425 grupos.

### 15.2 Representação

```text
dup_exata_grupo =
  substr(md5(competencia | nome | matricula_raw | sigla_ua | tipo_folha |
             bruto_raw | prev_raw | ir_raw | outros_raw | teto_raw | liquido_raw), 1, 16)
```

- calculado sobre o **texto bruto** (não sobre o valor tipado): preserva diferenças de
  formatação que o tipo esconderia;
- aplicado somente a grupos com 2+ membros (registros únicos ficam `NULL`);
- todos os membros recebem o mesmo `dup_exata_grupo` e `dup_primario`:
  `true` para o de menor `source_line`, `false` para os demais;
- a escolha do "primário" é arbitrária e determinística — os registros são idênticos, então
  não há perda semântica em consolidar; serve apenas para somas não infladas.

### 15.3 Política (nunca exclusão silenciosa)

| Política | Efeito | Uso |
| --- | --- | --- |
| `preservar` | usa todos os registros | contagens de registros, auditoria, qualidade |
| `consolidar` | usa 1 registro por grupo | métricas monetárias e individuais |

Regras:
1. a política é campo obrigatório do indicador e aparece na resposta;
2. a resposta informa `{grupos, linhas_extra, valor_afetado}` do recorte;
3. **nenhum registro é apagado do Parquet** em nenhuma hipótese;
4. a UI permite alternar a política e mostra a diferença;
5. `valor_afetado` é agregado — nunca um valor individual.

### 15.4 Multiplicidade de chave de negócio (medida)

**[FATO — medido]** A tripla `(competencia, matricula, sigla_ua, tipo_folha)` tem mais de um
registro em parte das linhas:

| Competência | Linhas | Chaves distintas | Linhas excedentes |
| --- | ---: | ---: | ---: |
| 202111 | 231.789 | 230.776 | **1.013** |
| 202610 | 282.099 | 280.525 | **1.574** |

Isso é **categoria própria**, distinta da duplicidade exata (§15.1): os registros têm a mesma
chave de negócio, mas não são necessariamente idênticos. Todo grupo de duplicidade exata é
também um caso de multiplicidade de chave; o inverso não vale.

A fonte não permite decidir se são pagamentos distintos com os mesmos atributos ou repetição
de registro (`DATA_SOURCES.md` §6.1). Regras:

1. **Nunca consolidar** multiplicidade de chave: consolidar apagaria valores oficiais que
   podem ser pagamentos distintos. A política de duplicidade exata (§15.3) pode reduzir dois
   registros **idênticos** da mesma chave a um; isso é consolidação de duplicidade exata, não
   de multiplicidade de chave — que só se aplica a registros com valores diferentes.
2. `registros_na_chave` é calculado no build e armazenado (§11); é a forma barata de detectar
   o caso em consulta. Ele conta **linhas de origem** e não muda com a política de
   duplicidade: é um fato sobre o arquivo, não sobre a consulta.
3. Métrica individual (`um_registro_por_chave`) sobre chave com `registros_na_chave > 1`:
   marca `multiplos_registros=true`, **não soma**, exibe os registros com seus `registro_id`
   e deixa a decisão para o humano. Se o conjunto declarar um tipo principal e ainda assim
   houver mais de um registro, o resultado permanece marcado.
4. Métrica agregada soma todos os registros (são registros oficiais), mas informa
   `{chaves_multiplas, linhas_em_chaves_multiplas}` no envelope de proveniência.
5. Contagem de **registros** e de **chaves de negócio** são reportadas separadamente; nenhuma
   das duas é "pessoas".
6. O relatório de qualidade registra a distribuição de `registros_na_chave` por competência.

---

## 16. Qualidade e flags

### 16.1 Atributos por registro

| Atributo | Tipo | Armazenado? | Significado |
| --- | --- | --- | --- |
| `aspa_literal` | BOOLEAN | sim | campo contém `"` literal (fonte sem quoting) |
| `registros_na_chave` | SMALLINT | sim | nº de registros com a mesma tripla de negócio; 1 = chave simples |
| `dup_exata_grupo` | VARCHAR? | sim | pertence a grupo de duplicidade exata |
| `dup_primario` | BOOLEAN? | sim | representante do grupo |
| `liquido_confere` | BOOLEAN | não (view) | `desvio = 0`; **falso é o caso majoritário (68,25% / 32,77%) e não é defeito** |
| `desvio_liquido` | DECIMAL(14,2) | não (view) | `(bruto − descontos) − líquido`; ≤ 0 nos registros medidos |

> `desvio_liquido` usa o mesmo sinal da medição: negativo significa líquido **maior** que
> `bruto − descontos`; zero significa identidade fechada. É diagnóstico — nunca usado para
> corrigir nem para derivar um valor do outro.

### 16.2 Por competência (relatório JSON + SQLite)

- linhas lidas / publicadas; campos por linha; encoding detectado;
- nulos e vazios por coluna; conformidade de regex por coluna monetária;
- duplicidade exata: grupos e linhas extras;
- multiplicidade de chave: distribuição de `registros_na_chave`, chaves com 2+ registros e
  linhas excedentes;
- desvio contábil: % `desvio = 0`, % `desvio < 0`, % `desvio > 0`, máximo absoluto e mediana
  na parcela divergente;
- normalização de rótulos (diagnóstica): colisões após `upper` + `strip` + colapso de espaços
  em `SIGLA_UA` e `TIPO_FOLHA` — contadas e registradas, nunca unificadas;
- `TIPO_FOLHA` com exatamente 20 caracteres (possível truncamento): quantidade por competência;
- schema: colunas, ordem, tipos, comparação com a competência anterior;
- totais de controle: soma por `tipo_folha` antes (staging) e depois (fato);
- `integrity_ok` (da inspeção) e `content_fingerprint`.

### 16.3 Invariantes × diagnósticos

| Classe | Regras | Efeito |
| --- | --- | --- |
| **Invariante** (fail-closed) | encoding cp1252 estrito; 10 campos/linha; contagem de linhas; regex monetário; `MATRICULA` inteiro; nomes/ordem das colunas | competência **não** é publicada |
| **Diagnóstico** (não bloqueia) | identidade contábil; duplicidade exata; multiplicidade de chave; truncamento de rótulo; colisão de normalização; `aspa_literal` | registrado no relatório e no envelope; publicação segue com `status='warn'` quando aplicável |

> A identidade contábil **não** é invariante: falha na maioria das linhas e o parsing está
> correto (evidência das linhas sem desconto). Tratá-la como bloqueio impediria a publicação
> de toda a base.

### 16.4 Score de confiabilidade

Se houver score, ele é **composto e decomposto**: cada dimensão (completude, validade,
unicidade, estabilidade de schema) tem fórmula, peso e valor exibidos. Desvio contábil e
truncamento de rótulo são **características do dado**, não penalidades de qualidade: entram
como descrição e limitação, não no score.

### 16.5 O que nunca é "corrigido"

- valor fora do padrão monetário → falha a competência, não vira `null`;
- linha com número de campos errado → falha, não é truncada;
- desvio contábil → reportado e calculado, nunca recalculado nem "fechado";
- rótulo truncado em 20 caracteres → preservado, nunca completado por inferência;
- nome com caractere estranho → preservado literalmente, sinalizado;
- `SIGLA_UA` desconhecida → `nao_mapeado`, não aproximada.

---

## 17. Correção pelo IPCA

### 17.1 Princípio

A correção é **opcional**, **derivada em tempo de consulta** e **nunca armazenada**. O
funcionamento nominal não depende do IPCA.

### 17.2 Série

```text
data/metadata/ipca/<serie_id>/v001/serie.csv
data/metadata/ipca/<serie_id>/v001/meta.json
```

| Coluna | Tipo | Descrição |
| --- | --- | --- |
| `mes` | `INTEGER` | YYYYMM |
| `indice` | `DECIMAL(18,6)` | número-índice mensal |
| `variacao_mensal` | `DECIMAL(9,6)` | opcional, informativa |

`meta.json`: `serie_id`, `versao`, `fonte` (órgão), `tabela`/`variavel`/`unidade` quando
aplicável, `url`, `obtido_em`, `hash_sha256`, `status`, `observacoes` (revisões da série).

> **Nota de implementação (2026-11-26, D061).** A primeira entrega grava um único
> `data/metadata/ipca/serie.json` com `id`, `fonte`, `url`, `obtido_em`, `sha256`,
> `periodo` e o dicionário `serie` (`AAAAMM -> índice`). O diretório versionado
> `ipca/<serie_id>/v001/{serie.csv,meta.json}` permanece como evolução planejada;
> o `sha256` do conteúdo cumpre o papel de identidade da versão enquanto não houver
> histórico de revisões da série. A correção é derivada em consulta e nunca
> armazenada no fato.

Regra de proveniência: a origem exata (IBGE/SIDRA, tabela e variável) é registrada **no
momento da coleta**, não presumida aqui. Nenhum endpoint ou número de tabela é fixado neste
documento sem verificação.

### 17.3 Fator

```text
fator(competencia, mes_ref) = indice[mes_ref] / indice[competencia]
valor_real = valor_nominal * fator
```

- `mes_ref` é parâmetro explícito; padrão = competência mais recente publicada, registrado
  na resposta;
- corrigir **cada registro** e depois agregar (para percentis, médias e concentração);
- para um total mensal, o total corrigido equivale à soma dos registros corrigidos com o
  mesmo fator do mês.

### 17.4 Disponibilidade

| Situação | Comportamento |
| --- | --- |
| Série ausente | indicador opera em nominal; `correcao.tipo='nominal'`; aviso explícito |
| Mês sem índice na série | ponto ausente da série real (com nota); nunca zero, nunca nominal disfarçado |
| Série revisada | nova versão; respostas antigas continuam citando a versão usada |
| Comparação nominal × real | proibida na mesma série sem rótulo por ponto |

### 17.5 Por que não pré-calcular

- a série é revisável e o mês de referência é escolha do usuário;
- pré-calcular multiplicaria o Parquet e criaria um segundo conjunto de valores para manter;
- o custo de join com ~800 linhas no DuckDB é desprezível.

---

## 18. Histórico e versionamento

| Objeto | Estratégia | Retenção |
| --- | --- | --- |
| CSV bruto | versão por SHA em `versions/` | permanente |
| Staging | endereçado por SHA | último por competência (configurável) |
| Build Parquet | run imutável + ponteiro `_meta` | vigente + janela de graça; depois `parquet_archive/` |
| Mapeamento UA | arquivo versionado + registry | permanente |
| Conjunto de folha | JSON versionado + registry | permanente |
| Série IPCA | arquivo versionado | permanente |
| Indicador | spec versionada | permanente |
| Investigação/evidência | SQLite + snapshot de valores | permanente (backup diário) |

Regra: nada que já foi publicado é reescrito. Correção = nova versão.

---

## 19. Exemplos de consulta (ilustrativos, sem resultados)

```sql
-- 1) quantos registros, matrículas e vínculos há por competência (contagens distintas)
SELECT competencia,
       count(*)                                              AS registros,
       count(DISTINCT matricula)                             AS matriculas,
       count(DISTINCT vinculo_id(matricula, sigla_ua))       AS vinculos_observados
FROM fact_pagamento
GROUP BY competencia
ORDER BY competencia;

-- 2) histórico de uma matrícula (modo detalhado)
SELECT competencia, sigla_ua, tipo_folha, valor_bruto, valor_liquido,
       registro_id(competencia, arquivo_sha256, source_line) AS registro_id
FROM fact_pagamento
WHERE matricula = :matricula
ORDER BY competencia, source_line;

-- 3) matrículas em mais de uma unidade na mesma competência
SELECT competencia, matricula, count(DISTINCT sigla_ua) AS unidades
FROM fact_pagamento
GROUP BY competencia, matricula
HAVING count(DISTINCT sigla_ua) > 1;

-- 4) impacto de duplicidades no recorte
SELECT count(*) FILTER (WHERE dup_exata_grupo IS NOT NULL) AS linhas_em_grupos,
       count(DISTINCT dup_exata_grupo)                     AS grupos,
       count(*) FILTER (WHERE dup_exata_grupo IS NOT NULL) - count(DISTINCT dup_exata_grupo) AS linhas_extra
FROM fact_pagamento
WHERE competencia = :competencia;

-- 5) multiplicidade da chave de negócio (categoria distinta da duplicidade exata)
SELECT competencia,
       count(*) FILTER (WHERE registros_na_chave > 1) AS linhas_em_chaves_multiplas,
       count(DISTINCT CASE WHEN registros_na_chave > 1
             THEN concat_ws(chr(31), matricula, sigla_ua, tipo_folha) END) AS chaves_multiplas,
       count(*) - count(DISTINCT concat_ws(chr(31), matricula, sigla_ua, tipo_folha))
             AS linhas_excedentes
FROM fact_pagamento
GROUP BY competencia;

-- 6) desvio contábil por competência (diagnóstico; nunca correção)
SELECT competencia,
       count(*) FILTER (WHERE valor_bruto - desc_prev - desc_ir - outros_desc - desc_teto
                              = valor_liquido)                   AS desvio_zero,
       count(*) FILTER (WHERE valor_bruto - desc_prev - desc_ir - outros_desc - desc_teto
                              < valor_liquido)                   AS liquido_maior,
       max(abs(valor_bruto - desc_prev - desc_ir - outros_desc - desc_teto
               - valor_liquido))                                 AS maior_desvio_abs
FROM fact_pagamento
GROUP BY competencia;
```

---

## 20. Migrações e evolução

| Mudança | Procedimento |
| --- | --- |
| coluna nova opcional no fato | aditiva; `LAYOUT_VERSION` +1; rebuild sob demanda |
| remoção/renomeação/tipo | `LAYOUT_VERSION` +1; rebuild total obrigatório |
| mudança de regra (flag, duplicidade) | `ETL_VERSION` +1; novos runs substituem os antigos |
| mudança de staging | `STAGING_SCHEMA_VERSION` +1; staging descartado e refeito |
| mudança de mapeamento/conjunto/IPCA | nova versão do artefato; sem rebuild |
| mudança de `DECIMAL(12,2)` para centavos | `LAYOUT_VERSION` +1; rebuild total; só com ganho medido |

Compatibilidade: arquivos antigos e novos convivem via `union_by_name` **apenas** em
mudanças aditivas; o build valida colunas obrigatórias e falha se faltarem.

---

## 21. Pendências de decisão do usuário

| # | Decisão | Por que não pode ser inferida | Proposta padrão |
| --- | --- | --- | --- |
| 1 | Quais `TIPO_FOLHA` compõem `folha_mensal@1` | a fonte não documenta a natureza de cada tipo; alguns são disjuntos, outros sobrepõem | `NORMAL` apenas, com relatório de impacto e revisão |
| 2 | `FOLHA NORMAL` entra na folha mensal? | população disjunta de `NORMAL`; somar as duas muda a base | tratar como conjunto separado até decisão |
| 3 | Política padrão de **duplicidade exata** em métricas monetárias | duplicidade exata pode ser artefato de origem ou pagamento repetido; a multiplicidade de chave não tem escolha (nunca é consolidada) | `consolidar` com impacto sempre exibido |
| 4 | `mes_ref` padrão do IPCA | escolha analítica, não técnica | competência mais recente publicada |
| 5 | Aprovação do `mapeamento_ua` v001 | exige fonte oficial para nomes de órgãos | mapear só os prefixos inequívocos; resto `nao_mapeado` |
| 6 | Vínculo = `(matrícula, UA)` ou mobilidade de UA não cria vínculo novo | a fonte não tem contrato/lotação formal | manter `(matrícula, UA)` como observação e derivar trajetória |
| 7 | Retenção de builds antigos | custo de disco vs reprodutibilidade | manter os referenciados por investigação + 1 anterior |
| 8 | Limiar `k` de agregação mínima | política de privacidade | 5 |

### 21.1 O que permanece não verificado

As três hipóteses anteriores — unicidade da chave de negócio, identidade contábil e
normalização de rótulos — foram **medidas** em 2026-11-26 e incorporadas em §3, §9, §15.4 e
§16. Permanecem em aberto:

| Item | Por que importa | Como resolver |
| --- | --- | --- |
| Schema das competências ainda não inspecionadas (58 das 70) | coluna/ordem divergente quebraria o parse | `inspect` a cada lote coletado, com comparação registrada |
| Tamanho real do staging/fato e overhead de `source_line` | capacidade de disco | medir na Fase 3; critério em §11.2 |
| Identificador exato da série IPCA (tabela/variável/unidade) | correção reproduzível | registrar na coleta, com URL, data e hash (§17.2) |
| Semântica dos valores de `TIPO_FOLHA`, inclusive os truncados | define o que é "folha principal" | documento oficial; até lá, conjuntos ficam `proposto` (§7.4) |
| Natureza dos excedentes de chave (pagamentos distintos × repetição) | interpretação de totais | **indecidível pela fonte**; permanece como limitação declarada (§15.4) |
| Estabilidade da grafia de `SIGLA_UA` ao longo do tempo | continuidade do vínculo observado | comparar catálogos entre competências; mapeamento com vigência |

---

## 22. Decisões propostas para o DECISION_LOG

> Numeração contínua em relação a `ARCHITECTURE.md` §23 (D012–D023). O orquestrador pode
> renumerar. Formato: **ID — data — decisão — consequência**. D034 e D035 nascem da medição
> de 2026-11-26 (`DATA_SOURCES.md` §6.1–6.3) e complementam D024/D027/D032.

### D024 — 2026-11-26 — Identificadores do modelo
Decisão: `matricula` (oficial, BIGINT) como identificador individual; `registro_id` derivado
(`competencia:sha8:source_line`) como identidade de registro; `vinculo_id` derivado
(`md5(matricula‖UA)`) como vínculo observado; `competencia` INTEGER YYYYMM materializada.
**[FATO — medido]** `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` **não é única** (1.013 / 1.574 linhas
excedentes), logo `source_line` + SHA-256 são **obrigatórios** na identidade e a tripla é
apenas chave de negócio aproximada.
Consequência: nenhuma chave surrogate aleatória; toda identidade é reproduzível a partir da
origem e sobrevive a rebuild; nenhuma rotina pode assumir unicidade da tripla.

### D025 — 2026-11-26 — Não existe entidade "pessoa"
Decisão: o modelo para no identificador oficial e no vínculo observado; correspondências por
nome existem apenas como hipótese revisável em tabela operacional (N3), sem merge automático.
Consequência: a UI rotula "matrícula"; relatórios não afirmam identidade civil; múltiplos
vínculos são descritos como coocorrência observada.

### D026 — 2026-11-26 — `TIPO_FOLHA` como domínio aberto + conjuntos versionados
Decisão: valor bruto sem decodificação; nenhum enum; toda métrica de folha referencia um
conjunto `id@versao` com `modo_agregacao` (`soma_de_pagamentos` ou `um_registro_por_chave`).
Consequência: novas competências não quebram o pipeline; a definição da métrica viaja com o
resultado; a decisão de "folha principal" fica explícita e auditável.

### D027 — 2026-11-26 — Duas categorias de repetição, preservadas e marcadas
Decisão: (a) **duplicidade exata** → `dup_exata_grupo` + `dup_primario`, consolidável por
política explícita do indicador; (b) **multiplicidade de chave de negócio** (medida: 1.013 /
1.574 linhas excedentes) → `registros_na_chave`, **nunca consolidada**, porque os registros
podem ser pagamentos distintos. Nenhuma linha é removida do Parquet.
Consequência: somas não inflam por artefato de origem sem que o usuário saiba; métricas
individuais marcam `multiplos_registros` em vez de somar; a auditoria vê todos os registros.

### D028 — 2026-11-26 — `SIGLA_UA` bruta + mapeamento versionado com confiança
Decisão: casamento exato por `sigla_ua_raw`; arquivo versionado com `metodo`, `evidencia`,
`confianca` e `cobertura`; sem fuzzy automático; não mapeado permanece não mapeado.
Consequência: agrupamentos por órgão/área são interpretação declarada; comparações exibem
cobertura; nenhum órgão é inventado.

### D029 — 2026-11-26 — Sem reconstrução de rubricas, cargo ou situação
Decisão: o modelo expõe apenas os 6 totais; módulos de composição, cargo e linha do tempo
funcional declaram a limitação. `desc_teto` é desconto, não teto constitucional.
Consequência: nenhuma composição salarial artificial; módulo de teto inconclusivo por
desenho; a UI não oferece filtros que a fonte não sustenta.

### D030 — 2026-11-26 — IPCA opcional e derivado em consulta
Decisão: série oficial versionada com SHA; fator calculado no join; `mes_ref` declarado;
ausência de série ou de mês não é preenchida. Nenhum valor corrigido é armazenado.
Consequência: revisão da série não exige rebuild; nominal funciona sem IPCA; comparações
reais e nominais nunca se misturam sem rótulo.

### D031 — 2026-11-26 — Histórico de versões do arquivo no SQLite
Decisão: criar `file_versions` (SHA, path, etag, last_modified, origem, superseded_at) e
adicionar `source_origin` a `files`.
Consequência: responde "qual SHA gerou este Parquet" após múltiplas atualizações; distingue
competência de catálogo, de backfill e de importação manual. Lacuna atual da Fase 2.

### D032 — 2026-11-26 — Schema físico do staging e do fato
Decisão: staging 1:1 com texto bruto + valores tipados; fato com 18 colunas e
`DECIMAL(12,2)`; derivados armazenados **apenas quando exigem contexto global**
(`registros_na_chave`, `dup_exata_grupo`, `dup_primario`); derivados locais
(`liquido_confere`, `desvio_liquido`) calculados na view, não armazenados; `aspa_literal`
propagado do staging.
Consequência: parsing auditável; overhead de linhagem < 1% (a medir); o flag contábil não
ocupa espaço e não sugere que a divergência seja defeito.

### D033 — 2026-11-26 — `_meta/competencia` como ponte SQLite ↔ DuckDB
Decisão: snapshot Parquet de 70 linhas, escrito atomicamente na publicação, é a única fonte
do ponteiro de versão nas views; divergência com o SQLite é erro explícito na inicialização.
Consequência: publicação e rollback atômicos; nenhuma dependência da extensão `sqlite` do
DuckDB; estado inconsistente nunca é resolvido em silêncio.

### D034 — 2026-11-26 — Identidade contábil não é invariante; valores oficiais independentes
Decisão: `bruto − (previdência + IR + outros + teto) = líquido` falha em 68,25% (202111) e
32,77% (202610) das linhas; o desvio é sempre negativo (o líquido é maior ou igual a
bruto − descontos) e nas linhas sem desconto a identidade fecha em 100%. Bruto, líquido e
cada desconto passam a ser tratados como **valores oficiais independentes**: nenhum é
derivado ou corrigido a partir dos outros. O desvio é diagnóstico, calculado em consulta
(`(bruto − descontos) − líquido`) e resumido no relatório de qualidade.
Consequência: a identidade não bloqueia publicação; nenhum indicador "fecha" a conta; o
módulo de composição exibe o resíduo em vez de omiti-lo; a maior diferença medida vira
limitação declarada.

### D035 — 2026-11-26 — Normalização de rótulos é diagnóstica, não identitária
Decisão: `SIGLA_UA` e `TIPO_FOLHA` são usados como texto bruto. Normalização
(`upper` + `strip` + colapso de espaços) serve apenas para diagnóstico: em `SIGLA_UA` ela não
altera a contagem distinta (4.870 / 5.071), confirmando que não há variantes triviais; em
`TIPO_FOLHA`, 3 (202111) e 5 (202610) valores têm exatamente 20 caracteres e são tratados
como possivelmente truncados, **nunca completados**. Colisões após normalização são
detectadas e registradas; nunca unificadas.
Consequência: nenhuma fusão silenciosa de unidades ou tipos; rótulos truncados permanecem
distintos; a limitação fica visível no catálogo e no relatório de qualidade.
