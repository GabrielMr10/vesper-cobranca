r"""Formato dos ids do Asaas: `pay_` ou `cus_` seguido de 1 a 64 de `[A-Za-z0-9_]`.

Os três cuidados da regex têm teste aqui e mutante na P1 (`ids-d` a `ids-g`). Todo caractere
invisível ou parecido com outro é escrito como escape.
"""

import pytest

from tests.ids_externos import (
    CASOS,
    CLIENTES_ACEITOS,
    COBRANCAS_ACEITAS,
    NAO_TEXTO,
    NAO_TEXTO_IDS,
    SEM_MARCADOR,
    fora_do_formato,
)
from vesper_cobranca.asaas.ids import id_de_cliente_valido, id_de_cobranca_valido


@pytest.mark.parametrize("valor", COBRANCAS_ACEITAS)
def test_cobrancas_conhecidas_sao_aceitas(valor):
    assert id_de_cobranca_valido(valor) is True


@pytest.mark.parametrize("valor", CLIENTES_ACEITOS)
def test_clientes_conhecidos_sao_aceitos(valor):
    assert id_de_cliente_valido(valor) is True


def test_um_tipo_nao_vale_pelo_outro():
    assert id_de_cobranca_valido("cus_1") is False
    assert id_de_cliente_valido("pay_1") is False


@pytest.mark.parametrize("caso", CASOS)
def test_fora_do_formato_e_recusado(caso):
    assert id_de_cobranca_valido(fora_do_formato("pay_")[caso]) is False
    assert id_de_cliente_valido(fora_do_formato("cus_")[caso]) is False


@pytest.mark.parametrize(
    "valor", [*SEM_MARCADOR, "pay_", "cus_"], ids=["vazio", "ponto", "dois_pontos", "so_pay", "so_cus"]
)
def test_sem_marcador_e_recusado(valor):
    assert id_de_cobranca_valido(valor) is False
    assert id_de_cliente_valido(valor) is False


@pytest.mark.parametrize("valor", NAO_TEXTO, ids=NAO_TEXTO_IDS)
def test_nao_texto_e_recusado(valor):
    assert id_de_cobranca_valido(valor) is False
    assert id_de_cliente_valido(valor) is False


@pytest.mark.parametrize(
    "sufixo, esperado",
    [("", False), ("a", True), ("a" * 64, True), ("a" * 65, False)],
    ids=["zero", "um", "sessenta_e_quatro", "sessenta_e_cinco"],
)
def test_limite(sufixo, esperado):
    assert id_de_cobranca_valido("pay_" + sufixo) is esperado
    assert id_de_cliente_valido("cus_" + sufixo) is esperado


@pytest.mark.parametrize(
    "sufixo",
    [
        "1\n",  # `$` casa antes de uma quebra de linha no fim; `fullmatch` não
        "\u00e9",  # `\w` casa letra acentuada
        "\uff41",  # `\w` casa a letra de largura total
        "\u0661",  # `\d` casa o dígito arábico-índico
        "\u212a",  # com IGNORECASE, `[a-z]` casa o sinal de Kelvin
        "\u017f",  # com IGNORECASE, `[a-z]` casa o s longo
    ],
    ids=["cifrao", "w_acento", "w_largura_total", "d_unicode", "ignorecase_kelvin", "ignorecase_s_longo"],
)
def test_cuidados_da_regex(sufixo):
    assert id_de_cobranca_valido("pay_" + sufixo) is False
    assert id_de_cliente_valido("cus_" + sufixo) is False


@pytest.mark.parametrize(
    "cobranca, cliente",
    [("PAY_1", "CUS_1"), ("Pay_1", "Cus_1")],
    ids=["prefixo_maiusculo", "prefixo_misto"],
)
def test_prefixo_e_sensivel_a_maiusculas(cobranca, cliente):
    assert id_de_cobranca_valido(cobranca) is False
    assert id_de_cliente_valido(cliente) is False
