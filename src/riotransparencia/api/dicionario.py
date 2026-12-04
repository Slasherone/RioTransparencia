"""Dicionário de dados versionado (Fase 8).

O dicionário é derivado do schema real do pipeline:

- ``fonte``: as 10 colunas oficiais do CSV;
- ``staging``: colunas internas de leitura + linhagem + flags;
- ``fato``: colunas publicadas no Parquet analítico;
- ``semantico``: campos derivados usados por indicadores (conjunto, órgão,
  área, registro_id).

Ele não inventa campo nem promete semântica que a fonte não possui. Campos
sensíveis (nome, matrícula) são marcados e nunca aparecem em rotas agregadas.
"""

from __future__ import annotations

from riotransparencia.api.schemas_qualidade import CampoDicionario, DicionarioResponse

VERSAO_DICIONARIO = 1


def _campo(
    campo: str,
    rotulo: str,
    camada: str,
    tipo: str,
    origem: str,
    *,
    transformacoes: tuple[str, ...] = (),
    limitacoes: tuple[str, ...] = (),
    sensivel: bool = False,
    obrigatorio: bool = True,
) -> CampoDicionario:
    return CampoDicionario(
        campo=campo,
        rotulo=rotulo,
        camada=camada,  # type: ignore[arg-type]
        tipo=tipo,
        origem=origem,
        transformacoes=list(transformacoes),
        limitacoes=list(limitacoes),
        sensivel=sensivel,
        obrigatorio=obrigatorio,
    )


CAMPOS: tuple[CampoDicionario, ...] = (
    # ---------------------------------------------------------------- fonte
    _campo(
        "NOME",
        "Nome",
        "fonte",
        "texto",
        "CSV oficial (coluna 1)",
        limitacoes=(
            "Dado pessoal: nunca é exposto em rotas agregadas.",
            "Pode conter grafias diferentes para a mesma pessoa; não é chave.",
        ),
        sensivel=True,
    ),
    _campo(
        "MATRICULA",
        "Matrícula",
        "fonte",
        "texto",
        "CSV oficial (coluna 2)",
        transformacoes=("Lida como texto; zeros à esquerda preservados (D044).",),
        limitacoes=(
            "Identificador da folha, não prova pessoa natural.",
            "Pode ter mais de um registro por competência e por unidade.",
            "Dado pessoal: não vai para URL, storage do navegador ou logs.",
        ),
        sensivel=True,
    ),
    _campo(
        "SIGLA_UA",
        "Sigla da unidade administrativa",
        "fonte",
        "texto",
        "CSV oficial (coluna 3)",
        limitacoes=(
            "Texto livre; o mapeamento para órgão/área é próprio e não oficial.",
            "Mede lotação na UA, não força de trabalho.",
        ),
    ),
    _campo(
        "TIPO_FOLHA",
        "Tipo de folha",
        "fonte",
        "texto",
        "CSV oficial (coluna 4)",
        limitacoes=(
            "Domínio aberto, sem dicionário oficial; pode estar truncado em 20 caracteres.",
            "Tipos de naturezas diferentes não devem ser somados sem declarar o conjunto.",
        ),
    ),
    _campo(
        "REMUNERAÇÃO BRUTA",
        "Remuneração bruta",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 5)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
        limitacoes=("Valor oficial independente; não é a base do teto.",),
    ),
    _campo(
        "DESCONTOS DE PREVIDÊNCIA",
        "Desconto de previdência",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 6)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
    ),
    _campo(
        "DESCONTOS DE IR",
        "Desconto de IR",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 7)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
    ),
    _campo(
        "OUTROS DESCONTOS",
        "Outros descontos",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 8)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
    ),
    _campo(
        "DESCONTOS EXCEDENTE DE TETO",
        "Desconto excedente de teto",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 9)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
        limitacoes=("É um desconto reportado, não o valor do teto constitucional.",),
    ),
    _campo(
        "REMUNERAÇÃO LÍQUIDA",
        "Remuneração líquida",
        "fonte",
        "decimal (texto com vírgula)",
        "CSV oficial (coluna 10)",
        transformacoes=("Convertida para Decimal(14,2) no staging.",),
        limitacoes=(
            "Pode ser negativa (valor válido medido na fonte; preservado, D048).",
            "bruto − descontos = líquido não fecha em parte dos registros.",
        ),
    ),
    # ---------------------------------------------------------------- staging
    _campo(
        "competencia",
        "Competência",
        "staging",
        "inteiro AAAAMM",
        "nome do arquivo, validado contra o catálogo",
        transformacoes=("Materializada na linha e no path da partição.",),
        limitacoes=("Nunca inferida do conteúdo; a fonte não tem coluna de competência.",),
    ),
    _campo(
        "source_line",
        "Linha de origem",
        "staging",
        "inteiro",
        "posição física no CSV (cabeçalho = 1)",
        transformacoes=("Preservada sem alteração.",),
        limitacoes=("É a identidade física do registro junto com o SHA do arquivo.",),
    ),
    _campo(
        "arquivo_sha256",
        "SHA-256 do arquivo",
        "staging",
        "texto (64 hex)",
        "hash do CSV bruto",
        limitacoes=("Muda se a fonte substituir o arquivo; a evidência fica desatualizada.",),
    ),
    _campo(
        "arquivo_nome",
        "Nome do arquivo",
        "staging",
        "texto",
        "nome do CSV oficial",
    ),
    _campo(
        "matricula",
        "Matrícula (staging)",
        "staging",
        "texto",
        "cópia de MATRICULA",
        limitacoes=("Mesma semântica do campo de origem; não é chave única.",),
    ),
    _campo(
        "matricula_raw",
        "Matrícula bruta",
        "staging",
        "texto",
        "cópia literal de MATRICULA",
        limitacoes=("Preserva zeros à esquerda e eventuais formatos inválidos.",),
    ),
    _campo(
        "valor_bruto",
        "Valor bruto",
        "staging",
        "decimal(14,2)",
        "REMUNERAÇÃO BRUTA",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
    ),
    _campo(
        "desc_prev",
        "Desconto previdenciário",
        "staging",
        "decimal(14,2)",
        "DESCONTOS DE PREVIDÊNCIA",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
    ),
    _campo(
        "desc_ir",
        "Desconto de IR",
        "staging",
        "decimal(14,2)",
        "DESCONTOS DE IR",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
    ),
    _campo(
        "outros_desc",
        "Outros descontos",
        "staging",
        "decimal(14,2)",
        "OUTROS DESCONTOS",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
    ),
    _campo(
        "desc_teto",
        "Desconto excedente de teto",
        "staging",
        "decimal(14,2)",
        "DESCONTOS EXCEDENTE DE TETO",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
        limitacoes=("Desconto reportado, não o teto.",),
    ),
    _campo(
        "valor_liquido",
        "Valor líquido",
        "staging",
        "decimal(14,2)",
        "REMUNERAÇÃO LÍQUIDA",
        transformacoes=("Vírgula decimal convertida para ponto; tipagem Decimal.",),
        limitacoes=("Pode ser negativo; o valor é preservado.",),
    ),
    _campo(
        "matricula_formato_invalido",
        "Matrícula com formato inválido",
        "staging",
        "booleano",
        "flag derivada",
        transformacoes=("Marcada quando MATRICULA não casa com o padrão esperado.",),
        limitacoes=("O valor original é preservado; a flag não corrige nada.",),
        obrigatorio=False,
    ),
    _campo(
        "aspa_literal",
        "Aspa literal",
        "staging",
        "booleano",
        "flag derivada",
        transformacoes=("Marcada quando o texto contém aspas da fonte.",),
        limitacoes=("A fonte não usa quoting; aspas são texto literal.",),
        obrigatorio=False,
    ),
    # ---------------------------------------------------------------- fato
    _campo(
        "etl_run_id",
        "Run do ETL",
        "fato",
        "texto",
        "build publicado",
        limitacoes=("Identifica o build; não é dado da fonte.",),
    ),
    _campo(
        "registros_na_chave",
        "Registros na chave de negócio",
        "fato",
        "inteiro",
        "derivado de (competencia, matricula, sigla_ua, tipo_folha)",
        limitacoes=("Chave aproximada; não identifica uma linha.",),
    ),
    _campo(
        "multiplos_registros",
        "Múltiplos registros na chave",
        "fato",
        "booleano",
        "derivado",
        limitacoes=("Preservado e sinalizado; nenhum registro é removido.",),
    ),
    _campo(
        "dup_exata_grupo",
        "Grupo de duplicidade exata",
        "fato",
        "texto",
        "hash dos 10 campos brutos",
        limitacoes=("Só existe para grupos com 2+ membros; preservado.",),
        obrigatorio=False,
    ),
    _campo(
        "dup_primario",
        "Registro primário da duplicidade",
        "fato",
        "booleano",
        "menor source_line do grupo",
        limitacoes=("Escolha determinística para somas não infladas; não remove linhas.",),
        obrigatorio=False,
    ),
    # ---------------------------------------------------------------- semântico
    _campo(
        "conjunto_id",
        "Conjunto de folha",
        "semantico",
        "texto versionado",
        "etl/versions.py",
        limitacoes=("A semântica dos tipos não é oficial; o conjunto é nomeado e versionado.",),
    ),
    _campo(
        "conjunto_versao",
        "Versão do conjunto",
        "semantico",
        "inteiro",
        "etl/versions.py",
    ),
    _campo(
        "orgao",
        "Órgão",
        "semantico",
        "texto versionado",
        "mapeamento_ua@1",
        limitacoes=("Mapeamento próprio, não oficial; inferências são sinalizadas.",),
    ),
    _campo(
        "area",
        "Área analítica",
        "semantico",
        "texto versionado",
        "mapeamento_ua@1",
        limitacoes=("Recorte analítico, não classificação administrativa oficial.",),
    ),
)


def dicionario() -> DicionarioResponse:
    """Dicionário completo, com a versão vigente."""
    return DicionarioResponse(
        versao=VERSAO_DICIONARIO,
        fonte="Schema real do pipeline (fonte, staging, fato e semântico).",
        campos=list(CAMPOS),
        avisos=[
            ("Campos sensíveis (nome, matrícula) são metadados de schema; "
            "nenhum valor é exposto por esta rota.")
        ],
    )


__all__ = ["CAMPOS", "VERSAO_DICIONARIO", "dicionario"]
