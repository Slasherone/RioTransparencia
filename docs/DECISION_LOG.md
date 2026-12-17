# DECISION_LOG

Formato: **ID — data — decisão** (contexto e consequências).

## D001 — 2026-11-25 — Convenções de idioma
Interface e documentação em português; identificadores de código em inglês; commits em português.

## D002 — 2026-11-25 — Dados fora do Git
Todo dado (bruto, tratado, analítico, metadados, logs, backups) vive em `data/`, ignorado pelo Git.
Motivo: volume grande e dado pessoal não deve ser versionado nem retransmitido. Caminho
configurável via `RIO_DATA_DIR`. Padrão: `<raiz do repositório>/data`.

## D003 — 2026-11-25 — Estratégia de coleta via requests
Verificado em 2026-11-25 que a página do portal já contém, no HTML inicial, os links diretos
`https://contrachequedoc.rio.gov.br/repositorio/ArquivoTCYYYYMM.csv` (60 competências,
2021-11 a 2026-10, janela de 60 meses). O coletor usa `requests` + parsing de HTML, sem
hardcode de lista. Playwright fica como fallback apenas se a descoberta mudar. A página informa
atualizações nos dias 7/12/20 de cada mês — o monitor da fonte considerará esse ritmo.

## D004 — 2026-11-25 — Layout do código
Pacote único `src/riotransparencia` com módulos `core`, `ingest`, `etl`, `analytics`, `db`, `api`.
Frontend estático em `web/` servido pelo FastAPI. Testes em `tests/` (pytest).

## D005 — 2026-11-25 — SQLite operacional único
`data/operacional.sqlite3` concentra os dados operacionais (registro de arquivos/versões,
histórico de coleta; posteriormente investigações, regras, alertas, configurações). O
armazenamento analítico permanece em Parquet consultado por DuckDB — SQLite não é substituto
do analítico.

## D006 — 2026-11-25 — AGENTS.md desde o início
Criado no início da execução, conforme plano validado, para tornar obrigatórias a todos os
agentes as regras de privacidade, integridade, evidência de execução e escopo.

## D007 — 2026-11-26 — Coleta retomável e versionada
Download em `.part` com SHA-256 incremental, retomada por `Range`/`If-Range` e verificação contra
`Content-Length`. Conteúdo alterado na fonte move a versão vigente para
`data/raw/<ano>/<mês>/versions/` antes de substituir. Cada tentativa (inclusive as que não
baixaram nada) vira linha em `download_history`. Motivo: a fonte derruba conexões no meio do
stream, é lenta (~40 KB/s) e substitui arquivos antigos sem changelog
(`Last-Modified` de 202111 = 2026-11-20).

## D008 — 2026-11-26 — Inspeção com quoting desabilitado + verificação de integridade
Os CSVs da fonte contêm 2 aspas duplas soltas por arquivo. Com o quoting padrão do Polars, a
aspa abre uma região citada e ~91 mil linhas são absorvidas (`ComputeError: CSV malformed`).
Decisão: ler com `quote_char=None`, varrer o arquivo em bytes antes do parse (linhas físicas,
distribuição de campos/linha, aspas) e comparar `rows` com `rows_expected`. `truncate_ragged_lines`
passa a ser último recurso registrado, nunca comportamento silencioso (`integrity_ok`).
Consequência: `inspect` v1.1.0 reprova (`integrity_ok=false`) em vez de truncar.

## D009 — 2026-11-26 — Logs do CLI em stdout
No Windows PowerShell 5.1, comando nativo que escreve em stderr gera `NativeCommandError` e faz a
sessão terminar com código 1 mesmo quando o processo retorna 0. O `setup_logging` passou a enviar
o console para stdout (`use_stderr` disponível), preservando o arquivo rotativo. Consequência:
código de saída do CLI é confiável para o Agendador de Tarefas.

## D010 — 2026-11-26 — Escopo da coleta: 70 competências (5 anos)
Decisão do usuário: coletar 202101–202610, além das 60 do catálogo publicado. Evidência
(2026-11-26): URLs diretas de 202101–202110 respondem 200; 202001 responde 404 — ou seja, existe
retenção maior que a janela listada, mas não infinita. As 10 competências extras serão registradas
com origem "fora da janela publicada" e coletadas em ordem cronológica crescente. O download
completo usa concorrência limitada, calibrada por medição (1 vs 2 vs 4 conexões), com recuo para 1
conexão se a fonte responder com 503/reset em série.

## D011 — 2026-11-26 — Scripts PowerShell em ASCII puro
O Windows PowerShell 5.1 lê `.ps1` como ANSI e interpreta aspas curvas (produzidas por editores em
UTF-8) como delimitador de string, quebrando o script. Todos os `.ps1` do projeto usam apenas
ASCII. Mensagens acentuadas ficam na documentação e na saída do Python (UTF-8), não nos scripts.

## D012–D035 — 2026-11-26 — Arquitetura e modelo de dados (adotados em bloco)
Textos normativos em `docs/ARCHITECTURE.md` §23 (D012–D023) e `docs/DATA_MODEL.md` §22
(D024–D035): camadas e fronteiras, Parquet por competência com builds imutáveis e publicação
atômica por `_meta`, linhagem por `source_line` + SHA (sem inflar o arquivo), idempotência lógica,
DuckDB apenas com views, fail-closed por competência (exceto a identidade contábil), conjuntos de
folha versionados, duplicidades preservadas e marcadas, ausência de entidade "pessoa", mapeamento
`SIGLA_UA` versionado, IPCA derivado em consulta, envelope de proveniência obrigatório e duas
portas de leitura. Refinamentos posteriores (D034/D035) incorporados aos próprios documentos.
Alteração de qualquer um desses pontos exige nova entrada neste log.

## D036 — 2026-11-26 — Inspeção não publica extremos de identificador nem de dinheiro
Achado de revisão: `inspection_<YYYYMM>.json` gravava `numeric_min`/`numeric_max` de `MATRICULA`
e das colunas monetárias — matrícula + valor reidentificam pessoa, contrariando `AGENTS.md`.
Decisão: extremos numéricos são suprimidos para colunas cujo nome indique identificador ou valor
(`_SENSITIVE_NAME_HINTS`) e para colunas com nome sintético (`column_N`, caso de CSV sem
cabeçalho). `numeric_extremes_suppressed` registra a decisão por coluna. `distinct_values` só é
publicado quando **todos** os valores casam com padrão de data. O caminho no JSON passa a ser
relativo a `data/` e o transcode temporário vive em `data/tmp/`, nunca no `%TEMP%`.
Consequência: as inspeções existentes foram regeradas (v1.2.0) sem os extremos.

## D037 — 2026-11-26 — Integridade da inspeção é explícita e verificável
`integrity_ok` deixou de ser uma condição única e virou `all(integrity_checks)` com seis
verificações: registros vs. linhas físicas, colunas vs. campos por linha, ausência de linhas
irregulares, ausência de truncamento, decoding sem `replace` e cabeçalho plausível; quando a
inspeção vem do registro operacional, somam-se `sha_matches_registry` e `size_matches_registry`.
Motivo: a checagem anterior era auto-referente e podia dar "ok" para arquivo truncado, decodificado
com perda ou com a 1ª linha virando nome de coluna. `has_header` passou a ser repassado ao Polars.

## D038 — 2026-11-26 — Taxa da fonte é imprevisível; concorrência limitada a 4
Medição em 2026-11-26 contradisse a de 2026-11-25: a fonte entregou 1,1–2,6 MB/s por conexão
(3,2–4,1 MB/s com 4 conexões), sem 503/reset, contra 37–46 KB/s no dia anterior — mesmos ETags e
mesmos SHA-256. Decisão: nenhum prazo é prometido a partir de uma medição isolada; o CLI usa
`--concurrency 4` (8 conexões mediram pior), cada arquivo é baixado em faixas `Range` com
`Content-Range`, tamanho total e SHA-256 conferidos, e a execução recua para 1 conexão após 2
falhas de rede consecutivas. Default das funções de biblioteca permanece 1.

## D039 — 2026-11-26 — Backfill separado do catálogo oficial
As 10 competências fora da janela publicada (202101–202110) foram verificadas por HEAD (todas 200)
e registradas em `data/metadata/catalog_extra.json` com `origin="direct-probe"`, `verified_at`,
`etag` e `content_length`. O snapshot oficial nunca é poluído; `update` faz o merge dando
precedência ao oficial. Escopo total: 70 competências, 1.791.361.900 bytes.

## D040 — 2026-11-26 — SQLite operacional com WAL e upsert atômico
Coleta manual e tarefa agendada podem coincidir. `get_conn()` passou a usar `timeout=15`,
`journal_mode=WAL`, `busy_timeout=15000` e `synchronous=NORMAL`; `upsert_file` usa
`INSERT ... ON CONFLICT(url) DO UPDATE ... RETURNING id` em vez de SELECT+INSERT. Consequência:
duas execuções simultâneas não geram `database is locked` nem `UNIQUE constraint failed`.

## D041 — 2026-11-26 — `TIPO_FOLHA` sem dicionário oficial: conjuntos versionados e LAI
Pesquisa em fontes institucionais não localizou dicionário de dados nem lista de domínio de
`TIPO_FOLHA`/`SIGLA_UA` (`docs/REFERENCIAS_EXTERNAS.md`). Decisão: nenhum agrupamento de tipos é
tratado como fato; a "folha" é um conjunto nomeado e versionado, exibido junto de cada indicador, e
`SIGLA_UA` recebe mapeamento versionado com confiança e evidência. A lacuna será endereçada por
pedido LAI à Casa Civil/IplanRio, solicitando metadados (layout, domínio, formato), nunca linhas.

## D042 — 2026-11-26 — Teto constitucional por vigência, nunca valor único
O limite municipal é o subsídio do Prefeito (CF art. 37, XI, redação da EC 41/2003), com valores
por período (R$ 31.914,03 até 13/12/2023; R$ 33.828,87; R$ 35.743,71 a partir de 02/2024;
R$ 37.658,61 a partir de 02/2025). O módulo de teto deve usar tabela de vigência, declarar a base
aplicada e classificar como inconclusivo quando a natureza da parcela não for determinável.
`DESCONTOS EXCEDENTE DE TETO` é um desconto reportado, não o teto.

## D043 — 2026-11-26 — IPCA pela tabela 1737 do SIDRA (variável 2266)
Correção monetária usa o número-índice do IPCA (SIDRA 1737, variável 2266, mensal, base
dez/1993=100), nunca a variação percentual (variável 63). A série é coletada e versionada com
SHA-256, o fator é calculado em consulta e o mês de referência é declarado no resultado. Correção é
opcional e jamais obrigatória.

## D044 — 2026-11-26 — `MATRICULA` é texto, nunca inteiro
Medido nas 70 competências: 49.008 (202111) e 43.691 (202610) matrículas têm zero à esquerda, e
202405 tem 1 registro em 213.892 com matrícula malformada (dígitos + `-`), o que faz o Polars
inferir `String` só naquela competência. Ler como inteiro funde identificadores distintos (714 e
528 colisões nas duas competências medidas). Decisão: `MATRICULA` é string em todo o pipeline
(inclusive na chave e na linhagem), sem normalização de zeros; o valor malformado é preservado e
marcado como diagnóstico, nunca corrigido. `leading_zero_int` na inspeção sinaliza a condição.

## D045 — 2026-11-26 — Linhas em branco e bytes indefinidos não viram dado
Duas condições reais da fonte: 810 linhas em branco em 9 competências (o Polars as contava como
registros nulos, inflando a contagem) e 2 competências com bytes indefinidos em cp1252
(`0x81`/`0x8D`/`0x8F`/`0x90`/`0x9D`). Decisão: a **cópia de leitura** (nunca o arquivo bruto)
remove linhas em branco, contando-as, e a detecção de encoding valida o arquivo inteiro e cai para
`latin-1` (mapeamento byte→codepoint sem perda) quando cp1252 falha. `errors="replace"` continua
proibido: se ocorrer, `encoding_clean=false`. Consequência: 70/70 competências com
`integrity_ok=true` e nenhum caractere substituído.

## D046 — 2026-11-26 — `folha_mensal@1` = `TIPO_FOLHA 'NORMAL'`
Decisão do usuário, diante da ausência de dicionário oficial (D041): o conjunto padrão da folha
mensal contém apenas registros com `TIPO_FOLHA = 'NORMAL'`. Complementos e eventos
(`PREVNORMAL`, `SUPLEMENTO 18`, 13º, férias, rescisão e demais valores do domínio) vivem em
conjuntos próprios, nomeados e versionados, que **acompanham** todo indicador. Nenhuma métrica
soma tipos de naturezas diferentes sem declarar o conjunto. Alterações exigem nova versão do
conjunto, nunca redefinição silenciosa.

## D047 — 2026-11-26 — API só expõe metadados e agregados
As rotas `/api/competencias`, `/api/atualizacoes`, `/api/base/resumo` e `/api/qualidade` leem
SQLite em `mode=ro` (com `PRAGMA query_only`) e os JSONs de inspeção, devolvendo contagens, somas,
taxas, hashes e nomes de coluna — nunca nome, matrícula ou valor individual. Falha de arquivo ou
JSON corrompido não derruba a rota: aparece em `avisos`. Qualquer rota com registro individual
exige decisão explícita do usuário (porta detalhada, D023).

## D048 — 2026-11-26 — Líquido negativo é valor válido, não erro
Correção de uma medição anterior (que verificou negativos apenas em `REMUNERAÇÃO BRUTA`): a base
tem **10.349 linhas com `REMUNERAÇÃO LÍQUIDA` negativa** (0,0598%), em todas as 70 competências,
e **nenhum** negativo nas outras cinco colunas. Decisão: o padrão aceito de líquido admite sinal
negativo; o valor é preservado e **contabilizado** por competência (`liquido_negativo` no relatório
de qualidade, com aviso), sem correção e sem descarte. As demais colunas continuam estritamente
`^\d+,\d{2}$` e violação é fail-closed.

## D049 — 2026-11-26 — `complementos@1` é partição por exclusão
O conjunto `complementos@1` (status `proposto`) contém todos os `TIPO_FOLHA != 'NORMAL'` e existe
para garantir que nada fique fora de qualquer conjunto. **Não** afirma que os tipos tenham a mesma
natureza nem os classifica semanticamente — isso depende do dicionário oficial (D041). `folha_mensal@1`
é `aprovado` (D046); `complementos@1` precisa de validação do usuário antes de ser `aprovado`.

## D050 — 2026-11-26 — Identidade de build, `--run-id` e campos aditivos
`etl_run_id = fingerprint[:16]`, derivado de (competência, SHA-256 do CSV, versão do ETL, versões de
layout/staging/conjuntos). `--run-id` identifica a **invocação** (auditoria), não o build — repetir
com o mesmo conteúdo retorna `unchanged`. Dois campos foram acrescentados ao modelo: `build_fingerprint`
no ponteiro de `_meta` (para decidir idempotência sem ler o Parquet) e `multiplos_registros` no fato
(derivado de `registros_na_chave`). `LAYOUT_VERSION` permanece 1.

## D051 — 2026-11-26 — Views DuckDB implementadas em `etl/views.py`
`v_pagamento`, `v_chave_registro`, `v_desvio_liquido` e `v_folha_conjunto` vivem em
`etl/views.py` (sessão única + lock + spill em `data/tmp/duckdb`), e não em `db/` como a
arquitetura previa. Motivo: evitar dependência circular entre `etl` e `db` na primeira entrega.
Mover depois exige ajuste de imports e nenhum consumidor externo usa as views hoje.

## D052 — 2026-11-26 — Concentração é percentual populacional, não top-N de registros
A primeira implementação devolvia a participação dos **maiores registros individuais** (1, 5 e 10),
o que não atende ao prompt mestre (§9.8). Correção: `top1_pct`, `top5_pct` e `top10_pct` são a
participação dos registros com valor bruto ≥ p99, ≥ p95 e ≥ p90, calculada em uma única consulta
agregada; `maior_registro_pct`, `top5_registros_pct` e `top10_registros_pct` permanecem como
métricas **separadas** para o gráfico de maiores pagamentos. O contrato expõe `base="registros"`,
`rotulo_semantica`, `n` e `n_registros_top1/5/10`, porque empates no limiar entram inteiros.
202610 (`folha_mensal`): 6,00% / 17,47% / 27,18% (antes 0,015% / 0,069% / 0,131%). A unidade é
registro de pagamento, nunca pessoa.

## D053 — 2026-11-26 — `mapeamento_ua` v001 por prefixo, com confiança explícita
Pesquisa em fontes oficiais (`docs/REFERENCIAS_EXTERNAS.md` §4) mostrou que `SIGLA_UA` **não usa as
siglas do SICI**: é vocabulário do sistema de folha, com 226 prefixos e 9.139 unidades, sem
dicionário público. Decisão: o mapeamento é **nosso**, versionado e por prefixo, com `confianca`
(`alta|media|baixa`) e `base` (rótulo que nomeia o órgão, árvore pública, SICI, decreto ou
inferência). `SMS`, `FUNPREVI (SMS)`, `FUNPREVI (SME)`, `COMLURB`, `RS` e `GM` entram como alta;
`FP`, `PG` e `SUB` como média; `E` e `S` entram **somente** como classificação própria sinalizada
(`inferida: true`), nunca como fato; `AS`, `SC` e `CVL` ficam `nao_mapeado`. O recorte "Saúde" do
produto declara quais prefixos inclui e se algum é inferido. `SIGLA_UA` mede **lotação em UA**, não
força de trabalho do órgão, e a estrutura mudou ao menos três vezes no período coberto.

## D054 — 2026-11-26 — Agendamento e inspeção incremental ficam como decisão futura
Por decisão do usuário, **não** se cria tarefa no Agendador de Tarefas nesta fase. A coleta é
manual, e a otimização para inspecionar apenas competências novas/alteradas fica registrada como
melhoria pendente (`docs/OPERATIONS.md` §3). Motivo: a inspeção atual relê as 70 competências
(~1,7 GB) a cada execução, o que seria desperdício em regime diário.

## D055 — 2026-11-26 — Teto: tabela por vigência, base no valor bruto e classificação indicativa
O módulo de teto usa `teto_municipal@1`: R$ 31.914,03 até 12/12/2023 (Lei 3.881/2004), R$ 33.828,87
a partir de 13/12/2023, R$ 35.743,71 a partir de 02/2024 e R$ 37.658,61 a partir de 02/2025 — este
último marcado `valor_presumido` nas competências de 2026, porque não foi localizada norma nova. A
regra é o valor vigente no **último dia da competência**; meses com virada no meio são ambíguos pelo
grão mensal e isso é declarado no envelope. A classificação usa o `valor_bruto` e três marcas
**sobreponíveis**: `acima_do_teto` (bruto > teto), `com_desconto_excedente_teto` (`DESCONTOS
EXCEDENTE DE TETO` > 0, sinal da própria fonte) e `dentro`. Como a fonte não informa quais parcelas
considera no teto, o resultado é **indicativo**, nunca conclusão jurídica. Em 202610 (`folha_mensal`):
759 acima do teto e 344 com desconto excedente; **462 acima do teto sem qualquer desconto** e **47
com desconto e bruto abaixo do teto** — evidência de que a base do teto não é o valor bruto
reportado (`docs/DATA_SOURCES.md` §6.4).

## D056 — 2026-11-26 — Anomalias: IQR e z-score sobre registros, com limites explícitos
Métodos implementados como funções puras e espelhados no SQL (quantil por interpolação linear,
desvio populacional): IQR com limiar padrão 1,5 e z-score com 3, ambos configuráveis. As duas caudas
são contadas e o limite exato não é marcado. A unidade é **registro de pagamento**: múltiplos
vínculos e multiplicidade de chave não são consolidados, e o resultado é diagnóstico — outlier não
prova irregularidade. As rotas agregadas devolvem contagens, taxas e distribuições; a listagem
individual é porta detalhada (D023) e não alimenta o Copilot nem exportações agregadas.

## D057 — 2026-11-26 — `git push` autorizado pelo usuário; remoto é público
Por decisão explícita do usuário, o repositório passa a ser publicado em
`https://github.com/Slasherone/RioTransparencia` (público). A regra anterior (“push proibido”) é
substituída por: **push apenas com autorização explícita do usuário**, nunca automático. Consequência
de segurança: todo commit é leitura externa; `data/` permanece ignorado e nenhum dado pessoal,
amostra ou arquivo bruto pode ser versionado. Antes do primeiro push foi verificado: `git ls-files
data` vazio, nenhum `.env` rastreado, nenhum arquivo acima de 1 MB além das bibliotecas vendorizadas
e nenhuma credencial em arquivo rastreado.

## D058 — 2026-11-26 — Views de apoio sobre `v_folha_conjunto`, sem mapeamento no DuckDB
`v_unidade`, `v_vinculo_competencia` e `v_matricula_competencia` foram criadas em `etl/views.py`
sobre `v_folha_conjunto`, preservando `conjunto_id`/`conjunto_versao` no grão. As views **não**
fazem join com `mapeamento_ua`: importar `analytics.mapeamento` em `etl` criaria dependência
circular (`etl → analytics → etl.views`). O mapeamento por prefixo continua aplicado no SQL do
serviço analítico (D053). Nenhuma view materializa dados; atualizar o ponteiro reflete de imediato.
`v_tipo_folha_catalogo` permanece pendente.

## D059 — 2026-11-26 — Comparação contextual com supressão por `k`
`GET /api/analytics/comparacao` compara o **maior registro da matrícula** na competência com um
grupo de referência (`orgao`, `area` ou `geral`), na métrica bruta ou líquida. A unidade é o
registro de pagamento; a posição é `count(valor <= alvo)` (empates compartilham posição) e a
diferença é calculada em relação à **mediana** do grupo. Em empate no valor máximo entre
unidades, a unidade de referência é o menor `SIGLA_UA` (determinístico, não a ordem de varredura).
Grupos com menos de `k` registros **e** de `k` matrículas distintas têm as estatísticas
suprimidas — só registros não bastam, porque várias linhas da mesma matrícula produziriam
percentis de uma única pessoa. Uma mediana não positiva não gera diferença percentual (apenas
absoluta), para não inverter o sinal. A resposta nunca inclui nome ou matrícula de terceiros.
Limitação declarada: a fonte não traz cargo, função ou situação funcional, então o grupo não
controla esses atributos. O rótulo `geral` é o **conjunto declarado inteiro**, não a Prefeitura
completa.

## D060 — 2026-11-26 — Linha do tempo é observacional; ausência nunca é desligamento
`GET /api/analytics/timeline` deriva eventos apenas do que está publicado: primeira/última
observação, mudança no conjunto de `SIGLA_UA`, mudança no conjunto de `tipo_folha`, lacunas entre
observações, variação percentual acima de limiar configurável (padrão 30%) e múltiplos vínculos na
mesma competência. Valores por competência são a **soma bruta/líquida dos registros da matrícula**,
incluindo múltiplos vínculos; nada é consolidado entre matrículas. Lacuna é ausência de registro,
**nunca** desligamento confirmado; a fonte não tem admissão, exoneração ou situação funcional.
O evento `multiplos_vinculos` é emitido na primeira observação com ≥2 unidades e na transição
<2 → ≥2; o resumo conta **todas** as competências com ≥2 unidades, então pode ser maior que o
número de eventos.

## D061 — 2026-11-26 — IPCA via SIDRA 1737/2266, em JSON local e com fallback nominal
A série oficial é obtida de `servicodados.ibge.gov.br` (tabela 1737, variável 2266 — número-índice;
a variável 63 é variação e não serve como índice) e gravada em
`data/metadata/ipca/serie.json` com fonte, URL, data de obtenção, período e SHA-256 do conteúdo.
O fator é `índice(referência) / índice(competência)`, com 12 casas, e o valor corrigido é arredondado
em centavos. A referência padrão é o fim do intervalo consultado. Se a série não existir, estiver
incompleta ou a competência faltar, a resposta volta **nominal** com `correcao.observacao` e aviso
`ipca_indisponivel` — nenhuma rota depende de rede para funcionar. Métricas de contagem não são
corrigidas. A coleta é manual (`python -m riotransparencia.analytics.ipca atualizar`), permitida
apenas para o domínio oficial do IBGE.

> Execução real em 2026-11-27: 240 competências (200611–202610), SHA-256
> `94079da4564519dc40e4f65a71955af43409235f7c2933162ed8a265175f7585`.
> A correção real foi conferida contra o fator não arredondado em 70 competências,
> com delta máximo de 0 centavo.

## D062 — 2026-11-26 — Faixas analíticas configuráveis com versão no SQLite
As faixas de remuneração passam a ser persistidas na tabela operacional `configuracoes`
(`chave="faixas_remuneracao"`, valor JSON, `versao`, timestamps), com padrão
`20000, 30000, 40000, 50000`. `PUT /api/configuracoes/faixas` exige 1 a 10 valores positivos,
estritamente crescentes e com até 2 casas; cada escrita incrementa a versão e atualiza
`updated_at`. Nenhum resultado é alterado retroativamente: novas consultas usam a versão vigente
e o envelope registra os filtros aplicados. As faixas são recortes analíticos, não limites legais.

## D063 — 2026-11-26 — Rotas novas mantêm o prefixo `/api` (sem migração para `/api/v1`)
A arquitetura previa `/api/v1`, mas a aplicação já publica `/api` e o frontend estável depende
disso. As rotas de comparação, timeline e configurações foram adicionadas em `/api` para não
quebrar contratos existentes. A migração para `/api/v1`, se necessária, será uma decisão própria,
com alias temporário e atualização conjunta de backend, frontend e testes.

## D064 — 2026-11-26 — Portas detalhadas sem cache HTTP e sem access log
As rotas que devolvem matrícula/valores individuais (`perfil`, `comparacao`, `timeline`,
`ranking`, `anomalias/registros`) recebem `Cache-Control: no-store` por middleware. O script
`run_backend.ps1` sobe o uvicorn com `--no-access-log` para não gravar a query string com
matrícula no log de acesso. A interface também nunca coloca a matrícula no hash da URL nem em
`localStorage`/`sessionStorage`. Limitação: o histórico de rede do navegador e o log do proxy
local (se houver) ainda veem a requisição; uma evolução futura pode trocar as rotas detalhadas
por `POST` com corpo e/ou token opaco.

## D065 — 2026-11-26 — Investigações persistentes com referências, não cópias de linhas
O módulo de investigações usa tabelas operacionais no SQLite (`investigacoes`,
`investigacao_evidencias`, `investigacao_comentarios`, `investigacao_documentos`,
`investigacao_historico`). Uma evidência guarda **referência** (competência, SHA-256 do
arquivo, `source_line`, `etl_run_id`, critério, resultado e valor observado opcional), nunca
uma cópia da linha da folha. O histórico registra criação, mudanças de campo, comentários,
evidências, revalidações e documentos. Nenhuma investigação é excluída automaticamente;
arquivamento é status. O módulo é local e não envia conteúdo a serviços externos.

## D066 — 2026-11-26 — Revalidação explícita quando o arquivo publicado muda
Cada evidência registra o SHA-256 vigente no momento da criação (`revalidado_sha256`). Ao
consultar, o serviço compara esse valor com o build publicado mais recente da competência
(`etl_competencia`, fallback `files`). O resultado é `ok`, `alterado`, `ausente`,
`sem_referencia` ou `indisponivel` (quando as tabelas de ingestão/ETL não existem). `POST /investigacoes/{id}/evidencias/{eid}/revalidar` atualiza a referência
para o SHA atual e registra histórico — sempre por ação explícita. **Nenhuma conclusão é
sobrescrita**; a UI/dossiê mostram “revalidação pendente” e preservam o texto anterior. O
endpoint `/api/investigacoes/impactos` agrega as investigações afetadas. O módulo **não**
consulta automaticamente o valor atual da linha: mostrar valores anteriores/atualizados exigiria
ler a folha sob demanda e foi deliberadamente deixado para uma decisão futura; por ora o dossiê
mostra o SHA registrado e o SHA atual, e o operador decide se revalida.

## D067 — 2026-11-26 — Dossiê HTML/CSV/PDF/XLSX local
O dossiê é gerado localmente com identificação, observações, evidências (SHA completo, base e
build), comentários, documentos, histórico, conclusões, metodologia e limitações. HTML e CSV usam
apenas a biblioteca padrão; PDF usa `reportlab` e Excel usa `openpyxl`, ambos instalados no
ambiente virtual e declarados no `pyproject.toml` após autorização do usuário. Em uma instalação
sem essas bibliotecas, a rota correspondente responde **503** com aviso explícito e a interface
desabilita o formato. O PDF é textual (sem gráficos/tabelas renderizadas); o Excel traz abas de
identificação, evidências, comentários, documentos, histórico e limitações.

## D068 — 2026-11-26 — Monitoramento operacional com favoritos, regras e alertas
A Fase 7 acrescenta `favoritos`, `regras_alerta`, `regras_alerta_historico` e `alertas` ao SQLite
operacional. Favoritos guardam apenas tipo (`matricula`/`orgao`), alvo e rótulo local; matrícula é
dado pessoal e o painel individual reutiliza a porta detalhada existente. Regras são versionadas
(`versao` incrementada a cada `PUT`) e têm histórico. Alertas são upsert por
`(regra_chave, competencia, alvo)`, preservando o status (`novo|lido|arquivado`) em reavaliações.
Nenhum alerta copia linha da folha.

## D069 — 2026-11-26 — Avaliação de alertas por regras explícitas
As regras padrão são: variação institucional por órgão (limiar percentual e mínimo de registros),
falha de coleta (janela em dias), falha de ETL (janela em dias) e qualidade/integridade
(`integrity_ok=false`). `POST /api/monitoramento/alertas/avaliar` avalia apenas regras ativas,
compara a competência com a anterior quando aplicável e grava alertas com critério, valor
observado, referência e severidade (`info|atencao|alta`). A avaliação é **sob demanda**; não há
loop de fundo nem envio externo. Variação/alerta é sinal para revisão humana, não irregularidade.
Alertas não são apagados automaticamente quando a condição desaparece: o status
(`novo|lido|arquivado`) é manual e o histórico permanece.

## D070 — 2026-11-26 — Central de Inteligência calculada, sem conclusões automáticas
`GET /api/monitoramento/central` compõe achados sob demanda a partir de: variação institucional,
supersalários (faixa >= R$ 50 mil), anomalias IQR, saúde da fonte e alertas novos. Cada achado
traz critério, valor observado, referência, confiança, limitações, hipóteses e parâmetros para
abrir uma investigação. A Central **não** persiste conclusões nem cria investigação sozinha: a
ação explícita do operador abre o drawer pré-preenchido. Achado não é acusação.

## D071 — 2026-12-04 — Registro versionado de indicadores como fonte única
A Fase 8 cria `analytics/indicators.py` com `IndicadorSpec` imutável (`id@versao`,
título, nível, categoria, unidade, fórmula, conjunto, política de duplicidade,
tratamento de IPCA, limitações, rotas). `GET /api/indicadores` expõe o registro e
`docs/METHODOLOGY.md` é derivado dele. Motivo: a metodologia deixa de ser texto
paralelo e passa a ser verificável no código. Mudança de fórmula/critério exige
nova versão; não há redefinição silenciosa.

## D072 — 2026-12-04 — Qualidade sem nota única e com status explícito
`GET /api/qualidade` passa a avaliar indicadores de integridade, completude,
unicidade, consistência contábil, atualidade, estabilidade de schema e cobertura
histórica. Cada indicador tem status `avaliado|parcial|nao_avaliavel`, taxa ou
contagem, referência, detalhe e limitações. Não existe score agregado arbitrário.
`colunas` complementa a visão por coluna sem alterar `missing_por_coluna`
(compatibilidade com consumidores anteriores).

## D073 — 2026-12-04 — Auditoria do ETL é somente leitura e confere o ponteiro
`GET /api/etl/auditoria` lê `etl_runs`/`etl_competencia` e
`GET /api/etl/auditoria/{run_id}` compara o ponteiro publicado
(`parquet/_meta/competencia/data.parquet`) com o registro SQLite. A rota não
dispara ETL, não recalcula e não altera nada. Banco/tabelas/ponteiro ausentes
viram `avisos`, nunca 500.

## D074 — 2026-12-04 — Dicionário e linhagem derivados do schema real
O dicionário (`GET /api/dicionario`) descreve fonte, staging, fato e camada
semântica a partir do schema efetivamente usado pelo pipeline; campos sensíveis
são marcados, mas nenhum valor é exposto. A linhagem
(`GET /api/linhagem?competencia=AAAAMM`) resolve a cadeia física
fonte → bruto → inspeção → staging → build → publicação → SQLite, com caminhos
relativos a `data/`. Nenhum dos dois lê linhas da folha.

## D075 — 2026-12-04 — Fase 8 mantém `/api` sem migrar para `/api/v1`
As novas rotas (`/api/indicadores`, `/api/etl/auditoria`, `/api/dicionario`,
`/api/linhagem`) seguem o prefixo real `/api`, como as rotas das Fases 4–7. A
migração para `/api/v1` continua pendente (D063) e não foi antecipada para não
quebrar o frontend atual.

## D076 — 2026-12-04 — Copilot local-only e desligado por padrão
O Rio Copilot é opcional. A configuração vive no SQLite operacional
(`configuracoes.copilot_config`, versionada) e o padrão é `ativo=false`. A URL
base só aceita `127.0.0.1`, `localhost` ou `::1`; endpoint remoto exige
`permitir_remoto=true` explícito, com aviso na UI. Motivo: o assistente pode
receber agregados; o padrão deve ser estritamente local. A chave de API, quando
usada, fica apenas no banco local e nunca é devolvida pela API.

## D077 — 2026-12-04 — Ferramentas do Copilot são catálogo fechado e agregado
O modelo só pode chamar 11 ferramentas de leitura agregada: resumo, série,
órgãos, anomalias, teto, concentração, composição, qualidade, fonte e registro
de indicadores. Não existem ferramentas de ranking, perfil, comparação,
timeline ou registros individuais; não há SQL livre, escrita ou acesso ao modo
detalhado. O backend calcula os valores; o modelo apenas interpreta. Resultados
passam por uma rede de segurança que remove chaves de dado pessoal.

## D078 — 2026-12-04 — Histórico do Copilot é limitado e não persistido
`POST /api/copilot/chat` aceita no máximo 6 mensagens de histórico, apenas
papéis `user`/`assistant`, com limite de caracteres. A conversa não é gravada
no SQLite nem no navegador. Motivo: reduzir risco de vazamento e manter o
assistente como ferramenta de consulta, não de armazenamento de conteúdo
humano.

## D079 — 2026-12-04 — Validação do Copilot com modelo real fica condicionada ao ambiente
A implementação e os testes usam cliente mock (decisão 3c do usuário). A
validação ponta a ponta com modelo real depende de Ollama/LM Studio ativo e
modelo baixado; sem isso, o status permanece desligado e a aplicação funciona
normalmente. Nenhum dado é enviado a serviços externos.

## D080 — 2026-12-04 — Exportações gerais só de indicadores agregados
`POST /api/exportacoes` aceita apenas um catálogo fechado de 12 indicadores
agregados (`base.*` sem ranking/perfil, qualidade, ETL e registro). Ranking,
perfil, comparação, timeline e registros individuais são rejeitados. Todo
arquivo (CSV/XLSX/PDF) inclui título, indicador, filtros, fonte, data, fórmula e
limitações. Motivo: evitar que uma exportação genérica contorne a porta
detalhada (D023) e vaze dado pessoal para um arquivo.

## D081 — 2026-12-04 — Backup WAL-safe e restauração sem sobrescrita
O backup usa `sqlite3.Connection.backup` (consistente com WAL) e copia
metadata, `parquet/_meta`, reports e documents; `raw` é opcional. O manifesto
registra SHA-256 dos arquivos pequenos. A restauração valida manifesto/hashes e
`PRAGMA integrity_check` e grava em `data/restore_<timestamp>`; nunca
sobrescreve a base viva. Motivo: evitar perda de transações e restauração
acidental sobre dados bons.

## D082 — 2026-12-04 — GC conservador de builds/staging
O GC mantém o run publicado no ponteiro `_meta`, o staging do SHA vigente em
`files` e os N builds/stagings mais recentes. `_meta` nunca é tocado e o padrão
é dry-run (`aplicar=False`). Motivo: liberar espaço sem quebrar a linhagem do
build publicado. Se o ponteiro estiver ilegível, preserva os mais recentes e
registra aviso.

## D083 — 2026-12-04 — E2E Playwright com base sintética em thread
Os testes E2E sobem a API em thread com `Settings(data_dir=tmp)` e base
sintética (`analytics_fixtures`), sem dados reais. Cobrem navegação, telas da
Fase 8, Copilot desligado e exportação CSV. Exceções JavaScript falham o teste.
Motivo: validar a interface real sem depender de rede, de dados pessoais ou de
um servidor externo.

## D084 — 2026-12-04 — Refatoração do serviço analítico em mixins
`api/services/analytics.py` (≈3,3 mil linhas) foi dividido em
`analytics_common.py` (constantes/helpers/cache) e cinco mixins por domínio
(`analytics_base`, `analytics_agregados`, `analytics_orgaos`,
`analytics_risco`, `analytics_individuo`). `AnalyticsService` permanece a API
pública e reexporta as constantes usadas por routers/testes. Motivo: reduzir o
arquivo monolítico sem alterar contrato ou comportamento; os testes analíticos
passam sem mudança de expectativa.

## D085 — 2026-12-17 — Navegação em hubs/abas e rota inicial Rankings
A Sidebar passa a ser recolhível em trilho (desktop) e a barra de filtros
globais recolhível em resumo compacto. Grupos são expansíveis; por padrão
apenas Análise e Indivíduo estão abertos. A rota inicial passa a ser
`#/rankings`. Telas relacionadas são agrupadas em hubs com abas internas
(remunerações/distribuição, remuneração elevada, base/qualidade,
monitoramento/central, documentação/dados), preservando todas as rotas
antigas. Preferências visuais ficam em `localStorage` (`rio:ui:v1`) sem dado
pessoal. Motivo: reduzir carga visual e priorizar Análise/Indivíduo.

## D086 — 2026-12-17 — Portas detalhadas paginadas no servidor
Ranking (`GET /api/analytics/ranking`), anomalias (`/anomalias/registros`),
concentração (`/concentracao/registros`) e supersalários
(`POST /supersalarios/registros`) usam `limite`/`offset` no servidor, com
`total` na resposta e ordenação por dicionário fechado (`bruto`, `liquido`,
`nome`, `unidade`, `tipo_folha`, com sentidos inversos; anomalias têm `desvio`
como padrão). O desempate é `source_line`. As novas rotas detalhadas recebem
`Cache-Control: no-store` em `_DETAIL_PATHS` e continuam fora do Copilot e das
exportações agregadas. Motivo: permitir ver todos os registros sem carregar
a base inteira no DOM e sem ordenar apenas a página atual.

## D087 — 2026-12-17 — Concentração aceita recorte de área
`GET /api/analytics/concentracao` e `/concentracao/registros` aceitam `area`
opcional do `mapeamento_ua@1`; percentis, Gini, Lorenz e registros são
recalculados no recorte, com aviso de classificação inferida quando aplicável.
A rota `concentracao` passa a integrar `AREA_ROUTES`. O detalhe reutiliza
exatamente o limiar do agregado e inclui empates inteiros no limiar. Motivo:
consistência com Rankings/Supersalários e leitura de quem compõe o 1%/5%/10%.

## D088 — 2026-12-17 — Perfil com nome observado e handoff em memória
`GET /api/analytics/perfil` passa a expor `nome` (observado mais recente) e
`nomes_observados` (para leitura de variação entre competências), mantendo a
porta detalhada e `no-store`. O clique em linhas detalhadas abre o Perfil via
variável de módulo em memória (`web/js/handoff.js`); a matrícula nunca entra
em URL, `localStorage`, `sessionStorage`, console ou log. Recarregar descarta
o alvo. Motivo: ligar análises ao indivíduo sem flexibilizar D064.

## D089 — 2026-12-17 — Busca livre em Supersalários via POST em corpo JSON
A busca por nome, matrícula ou unidade no detalhe de Supersalários é enviada
por `POST /api/analytics/supersalarios/registros` em corpo JSON, combinável com
piso, área, tipo de folha, ordenação e paginação. O termo não vai em query
string, não é ecoado nos metadados da resposta e não é persistido pelo
frontend. A rota recebe `no-store` e permanece fora do Copilot/exportações.
Motivo: atender à busca local sem ampliar a exposição em URL/histórico.

## D090 — 2026-12-17 — Tabelas sem scroll interno fixo e teclado roving
As tabelas Tabulator deixam de fixar altura em `vh` e passam a usar a página
como único scroll vertical; listas grandes usam paginação no servidor. As
linhas passam a usar roving tabindex (uma parada de Tab por tabela; setas,
Home/End movem; Enter/Espaço abrem o Perfil quando aplicável). Motivo: eliminar
o scroll interno "agarrado" e melhorar navegação por teclado.




