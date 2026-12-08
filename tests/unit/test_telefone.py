"""Telefone: só celular brasileiro, normalizado para E.164 (+55DD9XXXXXXXX)."""

import pytest

from vesper_cobranca.envio.telefone import DDDS_VALIDOS, celular_e164


@pytest.mark.parametrize(
    "telefone",
    [
        "11999990000",
        "(11) 99999-0000",
        "+55 11 99999-0000",
        "55 11 99999 0000",
        "5511999990000",
        "11.99999.0000",
        "+5511999990000",
        "  11999990000  ",
    ],
)
def test_formatos_aceitos(telefone):
    assert celular_e164(telefone) == "+5511999990000"


def test_outro_ddd():
    assert celular_e164("21987654321") == "+5521987654321"


def test_ddd_55_sem_codigo_do_pais():
    # 11 dígitos começando por 55 = DDD 55 (RS), não o código do país.
    assert celular_e164("55999998888") == "+5555999998888"


@pytest.mark.parametrize(
    "telefone",
    [
        None,
        "",
        "   ",
        "1133334444",  # fixo (10 dígitos)
        "11899990000",  # terceiro dígito não é 9
        "20999990000",  # DDD 20 não existe
        "+1 415 555 0100",  # estrangeiro
        "011999990000",  # zero à esquerda
        "119999900001",  # 12 dígitos
        "11 99999-000a",  # letra
        "５５11999990000",  # dígitos de largura total
        "11999990000 ramal 2",  # texto extra
        "++5511999990000",  # + repetido
        "11+999990000",  # + fora do início
        "5411999990000",  # 13 dígitos sem o 55 do Brasil
        "551199999000",  # 12 dígitos começando por 55
        "55551199999000",  # 14 dígitos
        "11/99999-0000",  # pontuação não aceita
        "+11999990000",  # "+" sem o código do Brasil (seria válido sem o "+")
    ],
)
def test_formatos_recusados(telefone):
    assert celular_e164(telefone) is None


def test_lista_de_ddds():
    assert len(DDDS_VALIDOS) == 67
    inexistentes = {"20", "23", "25", "26", "29", "30", "36", "39", "40", "50", "52", "56", "60",
                    "70", "72", "76", "78", "80", "90"}
    assert inexistentes.isdisjoint(DDDS_VALIDOS)
    assert {"11", "55", "99"} <= DDDS_VALIDOS
    esperados = (
        [str(d) for d in range(11, 20)] + ["21", "22", "24", "27", "28"]
        + ["31", "32", "33", "34", "35", "37", "38"] + [str(d) for d in range(41, 50)]
        + ["51", "53", "54", "55"] + [str(d) for d in range(61, 70)]
        + ["71", "73", "74", "75", "77", "79"] + [str(d) for d in range(81, 90)]
        + [str(d) for d in range(91, 100)]
    )
    assert DDDS_VALIDOS == frozenset(esperados)
