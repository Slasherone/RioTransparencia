"""Funções puras de IQR/z-score: limites, contagens e índices."""

from __future__ import annotations

from decimal import Decimal

import pytest

from riotransparencia.analytics.anomalias import iqr, quantile_linear, zscore


def test_quantil_por_interpolacao_linear() -> None:
    valores = list(range(1, 101))
    assert quantile_linear(valores, "0.25") == Decimal("25.75")
    assert quantile_linear(valores, "0.5") == Decimal("50.5")
    assert quantile_linear(valores, "0.75") == Decimal("75.25")
    assert quantile_linear([], "0.5") is None
    assert quantile_linear([7], "0.9") == Decimal(7)


def test_quantil_fora_do_intervalo() -> None:
    with pytest.raises(ValueError):
        quantile_linear([1, 2], "-0.1")
    with pytest.raises(ValueError):
        quantile_linear([1, 2], "1.1")


def test_iqr_limites_calculaveis_a_mao() -> None:
    # [1,2,3,4,5,6]: q1=2,25; q3=4,75; iqr=2,50; limites -1,50 e 8,50.
    resultado = iqr([1, 2, 3, 4, 5, 6])
    assert resultado.n == 6
    assert resultado.referencia["q1"] == Decimal("2.25")
    assert resultado.referencia["q3"] == Decimal("4.75")
    assert resultado.referencia["iqr"] == Decimal("2.50")
    assert resultado.limite_inferior == Decimal("-1.50")
    assert resultado.limite_superior == Decimal("8.50")
    assert resultado.outliers == 0
    assert resultado.indices == ()


def test_iqr_marca_apenas_o_valor_extremo() -> None:
    resultado = iqr(["1000.00", "2000.00", "3000.00", "4000.00", "5000.00", "100000.00"])
    assert resultado.referencia["q1"] == Decimal("2250.00")
    assert resultado.referencia["q3"] == Decimal("4750.00")
    assert resultado.limite_inferior == Decimal("-1500.00")
    assert resultado.limite_superior == Decimal("8500.00")
    assert resultado.outliers == 1
    assert resultado.outliers_superiores == 1
    assert resultado.outliers_inferiores == 0
    assert resultado.indices == (5,)
    assert resultado.valores == (Decimal("100000.00"),)


def test_iqr_limite_exato_nao_e_outlier() -> None:
    # q3=4,75; iqr=2,50; limite superior=8,50. O valor 8,50 é o próprio limite.
    resultado = iqr([1, 2, 3, 4, 5, "8.50"])
    assert resultado.limite_superior == Decimal("8.50")
    assert resultado.outliers == 0


def test_iqr_conta_as_duas_caudas() -> None:
    resultado = iqr([0, 10, 10, 10, 10, 10, 20], k=1)
    # q1=10, q3=10, iqr=0: limites 10 e 10; 0 e 20 ficam fora.
    assert resultado.outliers_inferiores == 1
    assert resultado.outliers_superiores == 1
    assert resultado.indices == (0, 6)


def test_iqr_monotonico_ao_subir_k() -> None:
    valores = [1, 2, 3, 4, 5, 6, 1000]
    contagens = [iqr(valores, k=k).outliers for k in ("0.5", "1.0", "1.5", "3.0")]
    assert contagens == sorted(contagens, reverse=True)
    assert contagens[0] >= contagens[-1]


def test_zscore_media_e_desvio_calculaveis_a_mao() -> None:
    # [2,4,4,4,5,5,7,9]: média 5 e desvio populacional 2.
    resultado = zscore([2, 4, 4, 4, 5, 5, 7, 9], limiar=2)
    assert resultado.referencia["media"] == Decimal(5)
    assert resultado.referencia["desvio_padrao"] == Decimal(2)
    assert resultado.limite_inferior == Decimal(1)
    assert resultado.limite_superior == Decimal(9)
    # |z| = 2 no valor 9 é exatamente o limiar: não marca (estrito).
    assert resultado.outliers == 0


def test_zscore_marca_acima_do_limiar() -> None:
    resultado = zscore([2, 4, 4, 4, 5, 5, 7, 9], limiar="1.5")
    assert resultado.limite_inferior == Decimal(2)
    assert resultado.limite_superior == Decimal(8)
    assert resultado.outliers == 1
    assert resultado.outliers_superiores == 1
    assert resultado.outliers_inferiores == 0
    assert resultado.indices == (7,)
    assert resultado.valores == (Decimal(9),)


def test_zscore_monotonico_ao_subir_limiar() -> None:
    valores = [1, 2, 3, 4, 5, 6, 1000]
    contagens = [zscore(valores, limiar=limiar).outliers for limiar in (1, 1.5, 2, 3, 5)]
    assert contagens == sorted(contagens, reverse=True)


def test_zscore_desvio_zero_nao_marca() -> None:
    resultado = zscore([5, 5, 5, 5], limiar=1)
    assert resultado.outliers == 0
    assert resultado.limite_inferior == resultado.limite_superior == Decimal(5)
    assert resultado.referencia["desvio_padrao"] == Decimal(0)


def test_sequencia_vazia() -> None:
    vazio_iqr = iqr([])
    assert vazio_iqr.n == 0
    assert vazio_iqr.outliers == 0
    assert vazio_iqr.limite_inferior is None

    vazio_z = zscore([], limiar=3)
    assert vazio_z.n == 0
    assert vazio_z.outliers == 0
    assert vazio_z.limite_superior is None


def test_parametros_invalidos() -> None:
    with pytest.raises(ValueError):
        iqr([1, 2, 3], k=-1)
    with pytest.raises(ValueError):
        zscore([1, 2, 3], limiar=0)


def test_precisao_decimal_com_centavos() -> None:
    resultado = iqr(["0.01", "0.02", "0.03", "0.04", "0.05", "999.99"])
    assert resultado.outliers == 1
    # Float perderia centavos na comparação; Decimal preserva o valor.
    assert resultado.valores == (Decimal("999.99"),)
