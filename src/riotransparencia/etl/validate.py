"""Validação do build: invariantes bloqueiam, diagnósticos apenas relatam.

Invariantes (fail-closed, competência não é publicada):

1. schema do Parquet exatamente igual a ``build.FACT_COLUMNS`` (nomes + ordem);
2. linhas publicadas == linhas do staging == linhas lidas do CSV;
3. nenhum nulo em coluna obrigatória;
4. totais monetários idênticos entre staging e fato (nada foi arredondado,
   filtrado ou reordenado em termos de valor);
5. ``source_line`` única e estritamente crescente (ordem de origem).

Diagnósticos (apenas relatório; nunca bloqueiam, D027/D034):

- duplicidade exata (grupos/linhas extras) e multiplicidade de chave;
- identidade contábil: ``desvio = (bruto − descontos) − líquido`` — contagem de
  zero/negativo/positivo e mediana da parte divergente. Nunca corrige nem
  deriva valor;
- ``aspa_literal`` e ``TIPO_FOLHA`` com exatamente 20 caracteres;
- soma por ``TIPO_FOLHA`` antes (staging) e depois (fato), como controle de
  agregação.

Privacidade: o relatório guarda apenas contagens, taxas, somas agregadas por
tipo de folha e a mediana do desvio. Não guarda máximo absoluto do desvio
(seria o valor de um registro — D036) nem qualquer identificador individual.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from riotransparencia.etl.build import FACT_COLUMNS
from riotransparencia.etl.errors import ValidationError
from riotransparencia.etl.versions import MONEY_COLUMNS


@dataclass(frozen=True)
class ValidationOutcome:
    """Relatório de validação + indicador de bloqueio."""

    report: dict[str, Any]
    checks: dict[str, bool]

    @property
    def ok(self) -> bool:
        return all(self.checks.values())


def _check_schema(frame: pl.DataFrame) -> bool:
    return tuple(frame.columns) == FACT_COLUMNS


def _totals(frame: pl.DataFrame) -> dict[str, str]:
    """Soma por coluna monetária, como texto (evita float na serialização)."""
    return {
        typed: str(frame[typed].sum())
        for _raw, typed in MONEY_COLUMNS
        if typed in frame.columns
    }


def _desvio_diagnostics(fact: pl.DataFrame) -> dict[str, Any]:
    expression = (
        pl.col("valor_bruto")
        - pl.col("desc_prev")
        - pl.col("desc_ir")
        - pl.col("outros_desc")
        - pl.col("desc_teto")
        - pl.col("valor_liquido")
    )
    desvio = fact.select(expression.alias("desvio"))["desvio"]
    zero = int((desvio == 0).sum())
    negative = int((desvio < 0).sum())
    positive = int((desvio > 0).sum())
    divergent = desvio.filter(desvio != 0).abs()
    median = divergent.median() if divergent.len() else None
    total = desvio.len()
    return {
        "registros": total,
        "desvio_zero": zero,
        "desvio_negativo_liquido_maior": negative,
        "desvio_positivo": positive,
        "liquido_negativo": int((fact["valor_liquido"] < 0).sum()),
        "taxa_desvio_zero": round(zero / total, 6) if total else 0.0,
        "taxa_desvio_negativo": round(negative / total, 6) if total else 0.0,
        "taxa_desvio_positivo": round(positive / total, 6) if total else 0.0,
        "mediana_desvio_absoluto_divergente": str(median) if median is not None else None,
        "observacao": (
            "diagnóstico, não invariante: o desvio é característica do dado "
            "(D034), nunca corrigido nem usado para derivar um valor"
        ),
    }


def _tipo_folha_diagnostics(fact: pl.DataFrame) -> dict[str, Any]:
    grouped = fact.group_by("tipo_folha").agg(
        pl.len().alias("registros"), pl.col("valor_bruto").sum().alias("soma_bruto")
    ).sort("tipo_folha")
    lengths = fact["tipo_folha"].str.len_chars()
    return {
        "valores_distintos": grouped.height,
        "rotulos_com_20_caracteres": int((lengths == 20).sum()),
        "rotulos_distintos_com_20_caracteres": int(
            fact.filter(lengths == 20)["tipo_folha"].n_unique()
        ),
        "registros_e_soma_bruta_por_tipo": [
            {"tipo_folha": row[0], "registros": row[1], "soma_bruto": str(row[2])}
            for row in grouped.iter_rows()
        ],
    }


def _duplicate_diagnostics(fact: pl.DataFrame) -> dict[str, Any]:
    in_group = int(fact["dup_exata_grupo"].is_not_null().sum())
    groups = int(fact["dup_exata_grupo"].drop_nulls().n_unique())
    primaries = int(
        fact["dup_primario"].fill_null(False).sum()
    )
    return {
        "linhas_em_grupos": in_group,
        "grupos": groups,
        "linhas_extra": in_group - groups,
        "primarios_marcados": primaries,
        "linhas_chave_multipla": int((fact["registros_na_chave"] > 1).sum()),
        "chaves_multiplas": int(
            fact.group_by(["matricula", "sigla_ua", "tipo_folha"])
            .agg(pl.len().alias("n"))
            .filter(pl.col("n") > 1)
            .height
        ),
        "distribuicao_registros_na_chave": {
            str(row[0]): row[1]
            for row in fact.group_by("registros_na_chave")
            .agg(pl.len())
            .sort("registros_na_chave")
            .iter_rows()
        },
    }


def validate_build(
    *,
    competencia: str,
    fact_path: Path,
    staging_path: Path,
    expected_rows: int,
) -> ValidationOutcome:
    """Verifica o Parquet escrito e devolve relatório + checks.

    Lê o fato do disco (não o DataFrame em memória): valida exatamente o que
    será publicado. Levanta ``ValidationError`` é responsabilidade do chamador;
    aqui os checks são devolvidos para que o relatório seja gravado antes.
    """
    try:
        fact = pl.read_parquet(fact_path)
        staging = pl.read_parquet(staging_path)
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(
            f"Parquet ilegível na validação ({type(exc).__name__})"
        ) from None

    schema_ok = _check_schema(fact)
    rows_ok = fact.height == expected_rows == staging.height
    nulls = {
        column: int(fact[column].null_count())
        for column in FACT_COLUMNS
        if column not in ("dup_exata_grupo", "dup_primario") and column in fact.columns
    }
    nulls_ok = not any(nulls.values())

    staging_totals = _totals(staging)
    fact_totals = _totals(fact)
    totals_ok = staging_totals == fact_totals

    lines = fact["source_line"]
    source_line_ok = (
        int(lines.n_unique()) == fact.height
        and bool(lines.is_sorted())
        and int(lines.min() or 0) >= 2
    )
    competencia_ok = bool((fact["competencia"] == int(competencia)).all())

    checks = {
        "schema_canonico": schema_ok,
        "linhas_esperadas": rows_ok,
        "sem_nulos_em_obrigatorios": nulls_ok,
        "totais_staging_iguais_ao_fato": totals_ok,
        "source_line_unica_e_crescente": source_line_ok,
        "competencia_constante": competencia_ok,
    }

    report: dict[str, Any] = {
        "competencia": competencia,
        "rows": fact.height,
        "rows_staging": staging.height,
        "rows_esperadas": expected_rows,
        "checks": checks,
        "colunas_com_nulo": {k: v for k, v in nulls.items() if v},
        "totais": {"staging": staging_totals, "fato": fact_totals},
        "nulos": nulls,
        "duplicidade_exata": _duplicate_diagnostics(fact),
        "identidade_contabil": _desvio_diagnostics(fact),
        "tipo_folha": _tipo_folha_diagnostics(fact),
        "aspas_literais": int(fact["aspa_literal"].sum()),
    }
    return ValidationOutcome(report=report, checks=checks)


def validate_or_raise(
    *, competencia: str, fact_path: Path, staging_path: Path, expected_rows: int
) -> dict[str, Any]:
    """Executa ``validate_build`` e levanta ``ValidationError`` se algo falhar."""
    outcome = validate_build(
        competencia=competencia,
        fact_path=fact_path,
        staging_path=staging_path,
        expected_rows=expected_rows,
    )
    if not outcome.ok:
        failed = [name for name, ok in outcome.checks.items() if not ok]
        raise ValidationError(
            "invariante do fato violado: " + ", ".join(failed), relatorio=outcome.report
        )
    return outcome.report


__all__ = ["ValidationOutcome", "validate_build", "validate_or_raise"]
