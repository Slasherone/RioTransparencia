# DATA_SOURCES.md — Fontes de dados do Rio Transparência

> Documento vivo da Fase 2 (Coleta e armazenamento). Todos os fatos abaixo foram
> verificados diretamente contra a fonte em **2026-11-25/26** (coleta real).
> Este documento NÃO contém dados pessoais: apenas metadados agregados
> (nomes de colunas, contagens, taxas, hashes e tamanhos de arquivo).

## 1. Fonte oficial

| Item | Valor |
| --- | --- |
| Página de catálogo | `https://jeap.rio.rj.gov.br/contrachequeapi/transparencia` |
| Repositório dos CSVs | `https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC<YYYYMM>.csv` |
| Tecnologia da página | JSF/PrimeFaces (âncoras `<a href>` estáticas no HTML — parseáveis sem navegador) |
| Autenticação | Nenhuma para o catálogo e para os CSVs |
| Paginação | Não há — todos os links ficam na mesma página |
| Domínios acessados pelo código | Somente os dois acima (allowlist em `ingest/catalog.py`) |

**Não existe dicionário de dados oficial** dos campos do CSV — nem para
`TIPO_FOLHA`, nem para `SIGLA_UA` (pesquisa em `docs/REFERENCIAS_EXTERNAS.md` §1).
A semântica das colunas precisa ser inferida com evidência e declarada como
limitação em cada indicador.

### 1.1 Como a fonte funciona (observado)

- A página lista os links com o texto: os arquivos "contêm a base consolidada
  dos **últimos 60 meses** de salários dos servidores da Prefeitura do Rio",
  ficam "disponíveis a partir do **dia 7 de cada mês**, ocorrendo
  **atualizações nos dias 12 e 20** de cada mês".
- Consequência 1 — **janela deslizante**: competências muito antigas saem do
  catálogo com o tempo. Em 2026-11 a janela é 2021-11..2026-10 (60 arquivos).
  O que coletarmos localmente pode deixar de estar disponível na fonte.
- Consequência 2 — **arquivos históricos podem mudar** (dias 12 e 20). O
  coletor trata isso com ETag/SHA-256 e versionamento em `data/raw/<ano>/<mes>/versions/`.
- Cada âncora tem `href` absoluto para o repositório, além de `download`/`title`
  com nome amigável (ex.: `Salarios_Nov_21.csv`). O parser usa o `href`
  (padrão `ArquivoTC<YYYYMM>.csv`) e não depende do nome amigável.
- O servidor do repositório (IIS) envia `ETag`, `Last-Modified`,
  `Accept-Ranges: bytes` e honra GET condicional (**304 verificado**) e Range
  (**206 verificado**).
- O servidor é **instável**: observados resets de conexão no meio do stream
  (`ConnectionReset 10054`), read timeouts e `503 Service Unavailable`
  intermitentes (F5/BIG-IP na frente). O downloader usa retry com backoff e
  **retomada via Range/If-Range**; o fetch do catálogo também tem retry.
- **Taxa de transferência é imprevisível**: 37–46 KB/s em 2026-11-25 e
  1,1–2,6 MB/s por conexão em 2026-11-26 (mesmos ETags, mesmos SHAs), com
  3,2–4,1 MB/s em 4 conexões e **zero** 503/resets no dia 26. Planejar pelo pior
  caso e medir a cada lote; nenhum prazo deve ser prometido a partir de uma
  medição isolada.

## 2. Catálogo coletado (2026-11-26)

| Métrica | Valor |
| --- | --- |
| Arquivos listados | 60 |
| Competência mais antiga | 202111 |
| Competência mais nova | 202610 |
| Lacunas na série | nenhuma (60 meses consecutivos) |
| Catálogo local | `data/metadata/catalog_<timestamp>.json` + `catalog_latest.json` |
| Fora da janela publicada | **10 competências** (202101–202110) verificadas por HEAD direto em 2026-11-26: todas `200`, 244.318.823 B → `data/metadata/catalog_extra.json` |

O catálogo publicado e o backfill ficam em **arquivos separados**: o snapshot
oficial nunca é poluído com entradas obtidas por URL direta, e `update` faz o
merge dando precedência ao oficial. Total do escopo decidido (70 competências):
**1.791.361.900 bytes**.

### 2.1 Tamanhos observados (Content-Length via HEAD)

| Competência | Bytes | MiB | Last-Modified |
| --- | ---: | ---: | --- |
| 202111 | 23.802.168 | 22.7 | Fri. 20 Nov 2026 07:21:01 GMT |
| 202112 | 43.420.206 | 41.4 | Fri. 20 Nov 2026 07:30:54 GMT |
| 202201 | 21.072.224 | 20.1 | Fri. 20 Nov 2026 07:31:04 GMT |
| 202202 | 20.975.510 | 20.0 | Fri. 20 Nov 2026 07:31:13 GMT |
| 202203 | 20.678.753 | 19.7 | Fri. 20 Nov 2026 07:31:28 GMT |
| 202204 | 20.657.132 | 19.7 | Fri. 20 Nov 2026 07:31:38 GMT |
| 202205 | 20.697.621 | 19.7 | Fri. 20 Nov 2026 07:31:48 GMT |
| 202206 | 21.222.367 | 20.2 | Fri. 20 Nov 2026 07:31:57 GMT |
| 202207 | 39.161.839 | 37.3 | Fri. 20 Nov 2026 07:41:15 GMT |
| 202208 | 20.123.498 | 19.2 | Fri. 20 Nov 2026 07:41:24 GMT |
| 202209 | 20.345.588 | 19.4 | Fri. 20 Nov 2026 07:41:33 GMT |
| 202210 | 22.887.567 | 21.8 | Fri. 20 Nov 2026 07:41:44 GMT |
| 202211 | 25.573.387 | 24.4 | Fri. 20 Nov 2026 07:41:57 GMT |
| 202212 | 47.466.513 | 45.3 | Fri. 20 Nov 2026 07:51:28 GMT |
| 202301 | 20.806.460 | 19.8 | Fri. 20 Nov 2026 07:51:38 GMT |
| 202302 | 20.628.233 | 19.7 | Fri. 20 Nov 2026 07:51:46 GMT |
| 202303 | 36.863.098 | 35.2 | Fri. 20 Nov 2026 08:01:11 GMT |
| 202304 | 20.641.347 | 19.7 | Fri. 20 Nov 2026 08:01:20 GMT |
| 202305 | 20.542.575 | 19.6 | Fri. 20 Nov 2026 08:01:30 GMT |
| 202306 | 20.797.887 | 19.8 | Fri. 20 Nov 2026 08:01:37 GMT |
| 202307 | 38.082.307 | 36.3 | Fri. 20 Nov 2026 08:10:45 GMT |
| 202308 | 21.159.099 | 20.2 | Fri. 20 Nov 2026 08:10:54 GMT |
| 202309 | 21.422.444 | 20.4 | Fri. 20 Nov 2026 08:11:03 GMT |
| 202310 | 29.954.249 | 28.6 | Fri. 20 Nov 2026 08:12:43 GMT |
| 202311 | 24.328.454 | 23.2 | Fri. 20 Nov 2026 08:12:53 GMT |
| 202312 | 43.645.763 | 41.6 | Fri. 20 Nov 2026 08:22:06 GMT |
| 202401 | 21.193.968 | 20.2 | Fri. 20 Nov 2026 08:22:16 GMT |
| 202402 | 20.820.070 | 19.9 | Fri. 20 Nov 2026 08:22:26 GMT |
| 202403 | 22.406.008 | 21.4 | Fri. 20 Nov 2026 08:22:35 GMT |
| 202404 | 21.940.608 | 20.9 | Fri. 20 Nov 2026 08:22:44 GMT |
| 202405 | 21.986.712 | 21.0 | Fri. 20 Nov 2026 08:22:54 GMT |
| 202406 | 21.458.511 | 20.5 | Fri. 20 Nov 2026 08:23:03 GMT |
| 202407 | 38.772.744 | 37.0 | Fri. 20 Nov 2026 08:32:39 GMT |
| 202408 | 21.683.229 | 20.7 | Fri. 20 Nov 2026 08:32:50 GMT |
| 202409 | 21.774.820 | 20.8 | Fri. 20 Nov 2026 08:33:01 GMT |
| 202410 | 31.706.604 | 30.2 | Fri. 20 Nov 2026 08:40:41 GMT |
| 202411 | 24.632.467 | 23.5 | Fri. 20 Nov 2026 08:40:54 GMT |
| 202412 | 42.929.978 | 40.9 | Fri. 20 Nov 2026 08:49:21 GMT |
| 202501 | 22.262.372 | 21.2 | Fri. 20 Nov 2026 08:49:34 GMT |
| 202502 | 21.116.149 | 20.1 | Fri. 20 Nov 2026 08:49:43 GMT |
| 202503 | 22.472.621 | 21.4 | Fri. 20 Nov 2026 08:49:56 GMT |
| 202504 | 22.397.922 | 21.4 | Fri. 20 Nov 2026 08:50:08 GMT |
| 202505 | 21.892.783 | 20.9 | Fri. 20 Nov 2026 08:50:20 GMT |
| 202506 | 21.934.857 | 20.9 | Fri. 20 Nov 2026 08:50:32 GMT |
| 202507 | 38.552.083 | 36.8 | Fri. 20 Nov 2026 09:04:45 GMT |
| 202508 | 22.675.611 | 21.6 | Fri. 20 Nov 2026 09:04:58 GMT |
| 202509 | 21.214.936 | 20.2 | Fri. 20 Nov 2026 09:05:12 GMT |
| 202510 | 22.301.756 | 21.3 | Fri. 20 Nov 2026 09:05:24 GMT |
| 202511 | 24.814.913 | 23.7 | Fri. 20 Nov 2026 09:05:37 GMT |
| 202512 | 49.045.489 | 46.8 | Fri. 20 Nov 2026 09:18:59 GMT |
| 202601 | 21.461.715 | 20.5 | Fri. 20 Nov 2026 09:19:10 GMT |
| 202602 | 21.700.264 | 20.7 | Fri. 20 Nov 2026 09:19:21 GMT |
| 202603 | 23.690.563 | 22.6 | Fri. 20 Nov 2026 09:19:32 GMT |
| 202604 | 21.783.725 | 20.8 | Fri. 20 Nov 2026 09:19:42 GMT |
| 202605 | 21.807.197 | 20.8 | Fri. 20 Nov 2026 09:19:52 GMT |
| 202606 | 19.370.011 | 18.5 | Fri. 20 Nov 2026 09:20:01 GMT |
| 202607 | 37.340.106 | 35.6 | Fri. 20 Nov 2026 09:29:13 GMT |
| 202608 | 19.700.292 | 18.8 | Fri. 20 Nov 2026 09:29:20 GMT |
| 202609 | 21.363.533 | 20.4 | Fri. 20 Nov 2026 09:29:28 GMT |
| 202610 | 28.882.171 | 27.5 | Fri. 20 Nov 2026 09:30:39 GMT |

**Total: 60 arquivos. 1.546.043.077 bytes (1474.4 MiB)** — média de 24.6 MiB por arquivo.

## 3. Coleta de diagnóstico (2 competências)

Conforme decisão do orquestrador, foram baixadas apenas as competências
extremas para diagnóstico: **202111** (mais antiga) e **202610** (mais recente).
Nenhum arquivo excedeu o limite de 1 GiB do downloader, portanto não houve
necessidade de download parcial.

As duas foram baixadas com sucesso e verificadas por SHA-256 contra o
`Content-Length` anunciado pelo servidor.

| Competência | Bytes | SHA-256 (8 primeiros) | Tentativas registradas | HTTP final | Status |
| --- | ---: | --- | ---: | ---: | --- |
| 202111 | 23.802.168 | `7ab2e6fa` | 2 (1 `ConnectionReset 10054`, depois sucesso) | 206 (retomada via `Range`) | `downloaded` |
| 202610 | 28.882.171 | `19cff697` | 2 (1 `ReadTimeout`, depois sucesso) | 206 (retomada via `Range`) | `downloaded` |

- Tempo observado em 2026-11-25: **8m35s** para 202111 (~46 KB/s) e **12m58s**
  para 202610 (~37 KB/s). Em 2026-11-26 a mesma fonte entregou os mesmos arquivos
  (mesmo SHA-256) em **9,5 s** e **11,0 s** (~2,5 MB/s por conexão), e 202512
  (49,0 MB) em 12,1 s com 4 conexões (4,06 MB/s). A taxa varia por mais de uma
  ordem de grandeza; o prazo da coleta depende da fonte no momento.
- Ambas as transferências de 2026-11-25 só terminaram após retomada de `.part`:
  a fonte derrubou a conexão no meio do stream.
- Registro operacional: 2 linhas em `files` e 4 em `download_history`
  (2 falhas de rede + 2 sucessos `206`).

## 4. Formato físico dos CSVs

| Propriedade | 202111 | 202610 |
| --- | --- | --- |
| Encoding | cp1252 (`strict-decode`, sem BOM) | idem |
| Delimitador | `;` | idem |
| Terminador de linha | CRLF | idem |
| Cabeçalho | 1ª linha, 10 colunas | idem |
| Linhas físicas | 231.790 | 282.100 |
| Registros de dados | 231.789 | 282.099 |
| Campos por linha | 10 em **100%** das linhas | idem |
| Quoting | **nenhum** | nenhum |
| Coluna de competência | **ausente** | ausente |

**Achado crítico (2026-11-26) — aspas soltas.** Cada arquivo contém exatamente
**2 caracteres de aspas duplas**, sozinhos em campos de texto (202111: linhas
físicas 55.456 e 160.597; 202610: 28.822 e 119.993). Com o quoting padrão do
Polars, a primeira aspa abre uma região citada e dezenas de milhares de linhas
são absorvidas → `ComputeError: CSV malformed: expected 4520 rows, actual 95691
rows`. O fallback `truncate_ragged_lines=True` **não** resolve o problema.
A inspeção (v1.1.0) agora lê com `quote_char=None` e confere o total de registros
contra uma varredura estrutural em bytes: 231.789 e 282.099, exatamente as
linhas físicas menos o cabeçalho. `integrity_ok=true` nas duas competências.

## 5. Schema por competência

### 5.1 Competência 202111 (mais antiga do catálogo)

**231.789 registros**, 0 ausentes em todas as colunas, 60 linhas duplicadas
exatas (30 grupos → 30 linhas redundantes).

| # | Coluna | Tipo inferido | Únicos | Formato observado |
| ---: | --- | --- | ---: | --- |
| 0 | `NOME` | String | 177.917 | texto, acentuação cp1252 |
| 1 | `MATRICULA` | Int64 (inferido) | 191.455 | **identificador**: 49.008 valores têm zero à esquerda — deve ser tratado como texto |
| 2 | `SIGLA_UA` | String | 4.870 | código/texto livre de unidade administrativa |
| 3 | `TIPO_FOLHA` | String | 22 | domínio aberto; valores truncados em 20 caracteres na fonte |
| 4 | `REMUNERAÇÃO BRUTA` | String | 65.082 | 100% `^\d+,\d{2}$` (sem separador de milhar, sem negativo) |
| 5 | `DESCONTOS DE PREVIDÊNCIA` | String | 28.316 | 100% `^\d+,\d{2}$` · 40,2% são `0,00` |
| 6 | `DESCONTOS DE IR` | String | 47.907 | 100% `^\d+,\d{2}$` · 31,8% são `0,00` |
| 7 | `OUTROS DESCONTOS` | String | 71.207 | 100% `^\d+,\d{2}$` · 16,6% são `0,00` |
| 8 | `DESCONTOS EXCEDENTE DE TETO` | String | 662 | 100% `^\d+,\d{2}$` · 99,6% são `0,00` |
| 9 | `REMUNERAÇÃO LÍQUIDA` | String | 90.881 | 100% `^\d+,\d{2}$` ou negativo · 0,5% são `0,00` · **118 negativos (0,05%)** |

### 5.2 Competência 202610 (mais recente do catálogo)

**282.099 registros**, 0 ausentes em todas as colunas, 850 linhas duplicadas
exatas (425 grupos → 425 linhas redundantes).

| # | Coluna | Tipo inferido | Únicos | Formato observado |
| ---: | --- | --- | ---: | --- |
| 0 | `NOME` | String | 182.746 | texto, acentuação cp1252 |
| 1 | `MATRICULA` | Int64 (inferido) | 197.484 | **identificador**: 43.691 valores têm zero à esquerda — deve ser tratado como texto |
| 2 | `SIGLA_UA` | String | 5.071 | código/texto livre de unidade administrativa |
| 3 | `TIPO_FOLHA` | String | 27 | domínio aberto; valores truncados em 20 caracteres na fonte |
| 4 | `REMUNERAÇÃO BRUTA` | String | 119.992 | 100% `^\d+,\d{2}$` (sem separador de milhar, sem negativo) |
| 5 | `DESCONTOS DE PREVIDÊNCIA` | String | 34.845 | 100% `^\d+,\d{2}$` · 54,2% são `0,00` |
| 6 | `DESCONTOS DE IR` | String | 40.611 | 100% `^\d+,\d{2}$` · 67,3% são `0,00` |
| 7 | `OUTROS DESCONTOS` | String | 60.682 | 100% `^\d+,\d{2}$` · 57,6% são `0,00` |
| 8 | `DESCONTOS EXCEDENTE DE TETO` | String | 749 | 100% `^\d+,\d{2}$` · 99,6% são `0,00` |
| 9 | `REMUNERAÇÃO LÍQUIDA` | String | 134.121 | 100% `^\d+,\d{2}$` ou negativo · 0,5% são `0,00` · **107 negativos (0,04%)** |

### 5.3 Diferenças de schema entre 202111 e 202610

**Nenhuma diferença estrutural entre 202111 e 202610**: mesmas 10 colunas, na
mesma ordem, com os mesmos tipos inferidos, mesmo encoding, delimitador, EOL e
estratégia de quoting (`inspection_compare_202111_vs_202610.json`:
`columns_only_in_a=[]`, `columns_only_in_b=[]`, `dtype_changes=[]`,
`common_columns_same_order=true`).

Diferenças de **conteúdo** (não de schema):

| Métrica | 202111 | 202610 | Variação |
| --- | ---: | ---: | ---: |
| Registros | 231.789 | 282.099 | +21,7% |
| Valores distintos de `TIPO_FOLHA` | 22 | 27 | +5 |
| Valores distintos de `SIGLA_UA` | 4.870 | 5.071 | +201 |
| Duplicidades exatas | 60 linhas / 30 grupos | 850 linhas / 425 grupos | ~14× |

Consequência para o ETL: **um único schema normalizado atende às duas
competências**, mas `TIPO_FOLHA` e `SIGLA_UA` devem ser tratados como domínios
abertos — cada competência pode introduzir valores novos. Nenhum campo pode ser
tipado como enum fechado.

> Ressalva metodológica: schema idêntico em duas competências **não prova** que
> todas as 60 são idênticas. A inspeção deve ser executada a cada lote coletado e
> a comparação registrada.

### 5.4 Cobertura real: as 70 competências

Inspeção completa executada em 2026-11-26 (202101–202610):

| Métrica | Valor |
| --- | ---: |
| Competências inspecionadas | 70 |
| Registros somados | 17.304.627 |
| Reprovadas em integridade | **0** |
| Assinaturas de schema distintas | 2 (69 competências iguais + 202405) |
| Competências em `latin-1` (fallback) | 2 (`202206`, `202604`) |
| Linhas em branco removidas da leitura | 810, em 9 arquivos |
| `SIGLA_UA` distintos (min–max) | 4.521–5.071 |
| `TIPO_FOLHA` distintos (min–max) | 15–31 |

**202405 é a única competência com schema diferente**: `MATRICULA` é `String`,
porque **1 registro em 213.892** tem matrícula malformada (padrão "dígitos + `-`").
Um único valor fora do padrão muda o tipo da coluna — é exatamente por isso que a
matrícula deve ser **texto em todo o pipeline**, nunca inteiro.

`MATRICULA` como inteiro **funde identificadores distintos**: 202111 tem 191.455
matrículas como texto e 190.741 como inteiro (714 colisões); 202610 tem 197.484 e
196.956 (528 colisões). A chave de negócio `(matrícula, UA, tipo)` não muda de
contagem, mas qualquer métrica por pessoa muda.

## 6. Grão do arquivo (o que representa uma linha)

Uma linha é um **registro de pagamento** de uma matrícula, em uma unidade
administrativa (`SIGLA_UA`), para um `TIPO_FOLHA`, dentro da competência.
Não é uma pessoa, não é um vínculo e não é um pagamento consolidado.

Evidências agregadas (202610 — nenhum dado individual):

| Verificação | Resultado |
| --- | ---: |
| Linhas | 282.099 |
| Matrículas distintas | 197.484 |
| Máximo de linhas por matrícula | 7 |
| Matrículas com mais de um `TIPO_FOLHA` | 78.695 |
| `TIPO_FOLHA = NORMAL`: linhas / matrículas / pares (`SIGLA_UA`, matrícula) | 99.841 / 99.739 / 99.841 |
| Matrículas `NORMAL` em mais de uma `SIGLA_UA` | 102 |
| `NORMAL` ∩ `PREVNORMAL` | 5.064 matrículas |
| `NORMAL` ∩ `SUPLEMENTO 18` | 59.209 matrículas |
| `FOLHA NORMAL` e `TSVE` ∩ `NORMAL` | 0 (populações disjuntas) |

Somar `REMUNERAÇÃO BRUTA` de **todas** as linhas não produz a folha total: em
202610 a soma é R$ 1.654.553.945,79, agregando folhas de naturezas diferentes
(normal, previdenciária, suplementos, rescisão, férias, 13º…). Todo indicador
deve declarar **quais `TIPO_FOLHA` compõem a métrica** e exibir essa definição no
próprio resultado.

Relação `MATRICULA` ↔ pessoa: 102 matrículas de `NORMAL` aparecem em mais de uma
unidade administrativa na mesma competência. Matrícula igual não prova mesma
pessoa; matrícula diferente não prova pessoas diferentes — daí o modelo em três
níveis (pessoa ↔ vínculo ↔ pagamento) e a separação entre "identificação
confirmada" e "possível correspondência".

Valores monetários: as 6 colunas usam vírgula decimal, **sem separador de milhar**,
sem vazios e largura máxima 9 (`999999,99`). Cinco colunas são estritamente
`^\d+,\d{2}$`. **`REMUNERAÇÃO LÍQUIDA` tem valores negativos**: 10.349 linhas na
base inteira (0,0598%), presentes nas 70 competências (118 em 202111, 107 em
202610), sempre nessa coluna. O formato é `^-\d+,\d{2}$` e o sinal **não é
erro**: pode representar desconto maior que o líquido (ex.: empréstimo,
pensão). O ETL preserva o valor, marca (`liquido_negativo`) e relata — nunca
corrige nem descarta. Qualquer outro formato fora desses dois padrões deve gerar
erro registrado, nunca `null` silencioso.

### 6.1 A chave natural NÃO é única

A combinação `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` **não identifica uma linha**:

| Competência | Linhas | Chaves distintas | Linhas excedentes |
| --- | ---: | ---: | ---: |
| 202111 | 231.789 | 230.776 | 1.013 |
| 202610 | 282.099 | 280.525 | 1.574 |

Consequência: nenhum código pode assumir unicidade dessa chave. O ETL precisa
de `source_line` (e do SHA-256 do arquivo) como parte da identidade do registro,
e a duplicidade de chave deve ser sinalizada separadamente da duplicidade exata
de linha (60/30 e 850/425). Investigue-se se são pagamentos distintos com os
mesmos atributos ou repetição de registro — **não é possível decidir pela
fonte**.

Na base inteira (70 competências, 17.304.627 registros), medidas no ETL:

| Métrica | Valor |
| --- | ---: |
| Grupos de duplicidade exata de linha | **104.036** (227.827 linhas envolvidas) |
| Linhas extras (não primárias) | **123.791** |
| Competências afetadas por duplicidade exata | **53 de 70** |
| Chaves com mais de um registro | **191.786** (presentes nas 70 competências) |
| Registros com aspa dupla literal | 141 |

Nenhuma linha foi removida: todas estão marcadas (`dup_exata_grupo`,
`dup_primario`, `registros_na_chave`, `multiplos_registros`) e somam exatamente
o total de registros. Política de uso (D027): métricas monetárias devem declarar
se consolidam duplicidade exata e **nunca** consolidam multiplicidade de chave.

### 6.2 A identidade contábil `bruto − descontos = líquido` NÃO se verifica

Testada linha a linha com `Decimal` nas 4 colunas de desconto somadas:

| Competência | `diff = 0` | `diff < 0` (líquido **maior**) | `diff > 0` | maior diferença |
| --- | ---: | ---: | ---: | ---: |
| 202111 | 31,75% | **68,25%** | 0,00% | R$ 104.028,06 |
| 202610 | 67,23% | **32,77%** | 0,00% | R$ 213.359,32 |

O desvio é **sempre negativo** (o líquido é maior ou igual a bruto − descontos),
com mediana de R$ 654,26 / R$ 2.164,46 na parcela divergente. Controle de
sanidade: nas linhas **sem nenhum desconto** (35.561 e 131.491), a identidade
fecha em **100%** — o que confirma que a leitura está correta e que o desvio não
é artefato de parsing.

Interpretação possível (não conclusiva): as colunas de desconto não representam
o total efetivamente deduzido do valor bruto reportado, ou existem verbas de
ganho não presentes no arquivo. **Não se deve "corrigir" nada**: bruto, líquido e
cada desconto são valores oficiais reportados; a diferença é um resíduo
inexplicado pela fonte e deve ser exibida como tal.

### 6.3 Normalização de rótulos e truncamento

- `SIGLA_UA`: aplicar `upper` + `strip` + colapso de espaços **não altera** a
  contagem de valores distintos (4.870 e 5.071) — não há variantes triviais de
  caixa/espaço. Variações reais existem (códigos hierárquicos x nomes por
  extenso) e exigem mapeamento documentado.
- `TIPO_FOLHA`: 3 valores (202111) e 5 (202610) têm exatamente 20 caracteres,
  compatível com **truncamento na origem** (`FOLHA DE GRATIFICAÇÃ`,
  `FOLHA DE ADIANTAMENT`, `FOLHA NORMAL (Gari T`, `FOLHA DE ESTAGIARIOS`).
  Rótulos truncados não devem ser "completados" por inferência; se dois valores
  distintos colidirem após qualquer normalização, o fato precisa ser registrado.

### 6.4 Teto: o que os dados mostram (medido, `folha_mensal`)

Comparando `REMUNERAÇÃO BRUTA` com o teto vigente (`teto_municipal@1`) e a própria
coluna `DESCONTOS EXCEDENTE DE TETO`:

| Competência | Teto | Bruto acima do teto | `desc_teto` > 0 | `desc_teto` > 0 **com bruto ≤ teto** | Acima do teto **sem** `desc_teto` |
| --- | ---: | ---: | ---: | ---: | ---: |
| 202111 | 31.914,03 | 699 | 375 | 13 | 337 |
| 202312 | 33.828,87 | 757 | 379 | 20 | 398 |
| 202402 | 35.743,71 | 645 | 372 | 36 | 309 |
| 202610 | 37.658,61 | 759 | 344 | 47 | 462 |

Duas leituras importantes, e nenhuma delas prova irregularidade:

1. Há registros **acima do teto sem qualquer desconto de teto** (462 em 202610). A
   explicação mais provável é que o limite incida sobre uma base diferente do valor
   bruto reportado (parcelas excluídas), mas a fonte **não informa** qual base usa.
2. Há registros **com desconto de teto e bruto abaixo do teto** (47 em 202610), o que
   reforça a suspeita de base distinta — ou de competência de cálculo diferente da de
   pagamento.

Consequência (D055): o módulo de teto classifica com três marcas **sobreponíveis** e
declara o resultado como **indicativo**. Nunca "irregular", nunca "ilegal".

### 6.5 Cobertura do mapeamento `SIGLA_UA` (medido na base inteira)

Aplicando `mapeamento_ua@1` (`docs/REFERENCIAS_EXTERNAS.md` §4) sobre as 9.139 unidades e
17.304.627 registros:

| Área | Linhas | % | Composição |
| --- | ---: | ---: | --- |
| Educação | 8.989.110 | 51,95% | `E` (27,23%, **inferida**) + `FUNPREVI (SME)` (24,71%, alta) |
| Saúde | 4.109.030 | 23,75% | `RS` 8,67% + `S` 8,21% (**inferida**) + `FUNPREVI (SMS)` 6,19% + `SMS` 0,68% |
| Outros | 2.017.620 | 11,66% | empresas e fundações (`COMLURB`, `CET-RIO`, `RIOLUZ`…) |
| Administração | 1.100.704 | 6,36% | `PG`, `GM`, `PREVI-RIO`, `IPLANRIO`, `PCRJ`… |
| **Não classificado** | 1.088.163 | **6,29%** | 3.983 unidades (`AS`, `SC`, `CVL`, códigos curtos) |

Por confiança: **alta 57,27%**, média 1,00%, baixa 41,73% — quase toda a baixa é inferência
de `E`/`S` (35,44%) mais o não mapeado (6,29%).

Consequência para o produto: o recorte "Saúde" existe e é útil (23,75%), mas **15,54 pontos
são de confiança alta** e **8,21 são inferência**. A interface deve dizer isso no próprio
filtro, e nunca apresentar "Saúde" como classificação oficial.

## 7. Rastreabilidade e armazenamento local

- Arquivo bruto imutável: `data/raw/<yyyy>/<mm>/ArquivoTC<YYYYMM>.csv`.
- Versões anteriores (quando a fonte substitui o arquivo):
  `data/raw/<yyyy>/<mm>/versions/ArquivoTC<YYYYMM>.<sha8>.<timestamp>.csv`.
- Registro operacional no SQLite (`data/operacional.sqlite3`, WAL + `busy_timeout`):
  - `files`: url (única), competencia, path, sha256, size_bytes, collected_at,
    etag, last_modified, status (`pending|downloaded|updated|unchanged|skipped_too_large|failed`).
  - `download_history`: uma linha por tentativa de coleta (inclusive checks sem download),
    com started_at/finished_at, http_status, bytes_downloaded, error.
- Inspeções: `data/metadata/inspection_<YYYYMM>.json` (+ comparação
  `inspection_compare_<A>_vs_<B>.json`). Quando a versão do arquivo muda, a
  inspeção anterior é preservada como `inspection_<YYYYMM>_<sha8>.json`.
- Catálogos datados: `data/metadata/catalog_<timestamp>.json`; competências
  obtidas fora da janela publicada: `data/metadata/catalog_extra.json`
  (`origin: "direct-probe"`, `verified_at`, `etag`, `content_length`).
- Logs: `data/logs/app.log` (rotativo).
- Temporários de inspeção: `data/tmp/` (nunca o `%TEMP%` do sistema — o arquivo
  transcodificado contém dados pessoais).

### 7.1 O que a inspeção garante (v1.2.0)

`integrity_checks` é um dicionário explícito; `integrity_ok` é `all(checks)`:

| Check | Verifica |
| --- | --- |
| `rows_match_structure` | registros lidos == linhas físicas − cabeçalho |
| `columns_match_structure` | colunas lidas == campos por linha |
| `no_ragged_lines` | todas as linhas físicas têm o mesmo número de campos |
| `no_truncation` | `truncate_ragged_lines` não foi usado |
| `encoding_clean` | transcode estrito, sem `errors="replace"` |
| `header_plausible` | nenhum nome de coluna parece valor de dado |
| `sha_matches_registry` / `size_matches_registry` | (quando via registry) disco == banco |

Privacidade da inspeção: **nunca** são publicados `numeric_min/max` de colunas
identificadoras ou monetárias (matrícula + remuneração reidentificam pessoa);
`distinct_values` só aparece para colunas cujos valores são todos datas. O
caminho no JSON é relativo a `data/`.

Tratamento da fonte (D045): a cópia de leitura remove linhas em branco
(contadas em `structure.blank_lines` e em nota) e, quando cp1252 falha em algum
byte, o arquivo inteiro é lido como `latin-1` (sem perda byte→codepoint). Nenhum
arquivo bruto é alterado e nenhum caractere é substituído por U+FFFD.

## 8. Como executar a coleta

```powershell
.\.venv\Scripts\python.exe -m riotransparencia.ingest catalog
.\.venv\Scripts\python.exe -m riotransparencia.ingest backfill --from 202101 --to 202110
.\.venv\Scripts\python.exe -m riotransparencia.ingest update --concurrency 4
.\.venv\Scripts\python.exe -m riotransparencia.ingest inspect --compare
```

`update` sem `--competencias` verifica todo o catálogo (oficial + backfill) de
forma incremental: HEAD + GET condicional; só baixa o que é novo ou mudou.
`--concurrency N` (1..8, padrão 4) baixa cada arquivo em faixas `Range`
paralelas, com verificação de `Content-Range`, tamanho total e SHA-256; se a
fonte ignorar `Range` ou não anunciar tamanho, cai para sequencial e registra o
modo. Após 2 falhas de rede consecutivas a execução recua para 1 conexão.
`--force` re-baixa ignorando ETag/Last-Modified (ainda versiona se o conteúdo
mudar). Limite de segurança por arquivo: `--max-size-bytes` (padrão 1 GiB).

`backfill` só faz `HEAD` (não baixa nada): grava existentes, ausentes (404) e
inconclusivos (falha de rede) em `catalog_extra.json` e retorna 1 se restar
inconclusivo.

`inspect` confere a contagem de registros contra a varredura estrutural do
arquivo e imprime aviso quando `integrity_ok` é falso. O código de saída do CLI
é confiável para agendamento (logs vão para stdout e arquivo, não para stderr —
ver `DECISION_LOG` D009). O que a inspeção garante (e o que não garante) está em
§7.1.

### 8.1 Série do IPCA (correção monetária opcional)

```powershell
.\scripts\update_ipca.ps1   # baixa e grava a série oficial
.\scripts\ipca_status.ps1   # período, competências e hash
```

- Fonte: `servicodados.ibge.gov.br` — SIDRA tabela 1737, variável 2266
  (número-índice; base dez/1993 = 100). A variável 63 é variação percentual e
  não serve como índice.
- Armazenamento: `data/metadata/ipca/serie.json`, com `fonte`, `url`,
  `obtido_em`, `periodo`, `sha256` do conteúdo e `serie` (`AAAAMM → índice`).
- Nenhum dado da folha é enviado; a requisição é apenas de leitura à fonte oficial.
- As rotas `serie`, `evolucao-tipo` e `evolucao-orgao` aceitam
  `precos=real` e `referencia=AAAAMM`. Sem série local, a resposta é nominal com
  `correcao.observacao="serie_ipca_indisponivel"` e aviso `ipca_indisponivel`.
- A série foi baixada para a base real em 2026-11-27: 240 competências (200611–202610),
  SHA-256 `94079da4564519dc40e4f65a71955af43409235f7c2933162ed8a265175f7585`.
  Atualizações posteriores devem ser feitas pelo operador.

## 9. Limitações e riscos conhecidos

1. **Janela publicada de 60 meses, retenção real maior.** A página lista apenas
   as 60 competências mais recentes, mas o repositório ainda serve URLs diretas
   mais antigas: verificado em 2026-11-26 que **202101–202110 retornam 200** e
   **202001 retorna 404**. Ou seja, há margem para *backfill* de ~5 anos, mas
   arquivos fora do catálogo podem desaparecer sem aviso — devem ser coletados
   cedo e registrados como "fora da janela publicada".
2. **Servidor instável e de taxa imprevisível**: 37–46 KB/s em 2026-11-25 e
   1,1–2,6 MB/s por conexão em 2026-11-26; resets (`ConnectionReset 10054`),
   read timeouts e `503` intermitentes (F5/BIG-IP). Em 2026-11-26 não houve
   nenhuma falha em 10 downloads completos (~218 MB). Retry/backoff/retomada
   continuam obrigatórios, e nenhum prazo deve ser prometido sem medição.
3. **Substituição silenciosa de arquivos**: a fonte atualiza nos dias 7/12/20
   sem changelog. Evidência: `Last-Modified` de 202111 é **2026-11-20**, isto é,
   competências antigas também são substituídas. Sem ETag/SHA-256 + versionamento,
   análises anteriores ficariam irreproduzíveis.
4. **Aspas duplas soltas (quoting)**: 2 linhas por arquivo contêm `"` isolado.
   Parser com quoting padrão perde dezenas de milhares de linhas — a leitura deve
   usar `quote_char=None` e conferir a contagem de registros.
5. **Encoding legado (cp1252)**: acentuação em cp1252; o Polars lê UTF-8, então o
   ETL precisa transcodificar. Um arquivo futuro em outro encoding é detectado
   pela inspeção a cada rodada.
6. **Sem coluna de competência**: a competência vive no nome do arquivo/URL; o
   ETL deve materializá-la e vinculá-la ao SHA-256 de origem.
7. **`TIPO_FOLHA` truncado em 20 caracteres na própria fonte** e `SIGLA_UA` como
   texto livre (4.870–5.071 valores por competência): não existe dimensão oficial
   de órgão. Qualquer agrupamento (Saúde, Educação, etc.) é **mapeamento
   documentado**, não fato da fonte — e precisa de versionamento próprio.
8. **Sem cargo, categoria, função, situação funcional ou data de admissão**: os
   módulos que dependem desses campos devem declarar a limitação em vez de
   aproximá-los.
9. **Somar linhas não é a folha total**: `TIPO_FOLHA` cobre folhas de naturezas
   diferentes, com sobreposição de matrículas. Cada indicador precisa declarar os
   tipos incluídos.
10. **Linhas são dados pessoais**: nomes + matrículas + valores. Tudo fica local;
    relatórios e docs usam apenas agregados.
