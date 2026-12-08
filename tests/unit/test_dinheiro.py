from decimal import Decimal

import pytest

from vesper_cobranca.dinheiro import ValorInvalido, formatar_reais, json_sem_float, para_centavos


def test_json_sem_float_le_numero_como_decimal():
    dados = json_sem_float('{"value": 0.1, "outro": 129.9}')
    assert dados["value"] == Decimal("0.1")
    assert type(dados["value"]) is Decimal
    assert dados["outro"] == Decimal("129.9")


def test_json_sem_float_mantem_inteiro_como_int():
    dados = json_sem_float(b'{"value": 100}')
    assert dados["value"] == 100
    assert type(dados["value"]) is int


@pytest.mark.parametrize("constante", ["NaN", "Infinity", "-Infinity"])
def test_json_sem_float_recusa_constantes_nao_numericas(constante):
    with pytest.raises(ValueError):
        json_sem_float('{"value": %s}' % constante)


@pytest.mark.parametrize(
    "entrada, centavos",
    [
        (Decimal("129.9"), 12990),
        (Decimal("0.1") + Decimal("0.2"), 30),
        (Decimal("10.00"), 1000),
        (Decimal("1E+2"), 10000),
        (10, 1000),
        (Decimal("0.01"), 1),
        (Decimal("123456789.99"), 12345678999),
    ],
)
def test_para_centavos_exato(entrada, centavos):
    resultado = para_centavos(entrada)
    assert resultado == centavos
    assert type(resultado) is int


@pytest.mark.parametrize(
    "ruim",
    [
        Decimal("1.005"),
        Decimal("0.001"),
        Decimal("0"),
        Decimal("-5"),
        Decimal("-0.01"),
        0,
        -1,
        True,
        False,
        "10.00",
        None,
        Decimal("NaN"),
        Decimal("Infinity"),
        10.0,  # float existe só aqui, no teste: src/ é proibido de usar float
    ],
)
def test_para_centavos_recusa(ruim):
    with pytest.raises(ValorInvalido):
        para_centavos(ruim)


@pytest.mark.parametrize(
    "centavos, texto",
    [
        (1, "R$ 0,01"),
        (10, "R$ 0,10"),
        (12990, "R$ 129,90"),
        (123456, "R$ 1.234,56"),
        (123456789, "R$ 1.234.567,89"),
    ],
)
def test_formatar_reais(centavos, texto):
    assert formatar_reais(centavos) == texto


# Mensagens exatas: viram o motivo do registro rejeitado no relatório (P2: mutmut).
@pytest.mark.parametrize(
    ("ruim", "mensagem"),
    [
        ("10.00", "tipo de valor não aceito: str"),
        (10.0, "tipo de valor não aceito: float"),
        (True, "tipo de valor não aceito: bool"),
        (Decimal("NaN"), "valor não finito"),
        (Decimal("Infinity"), "valor não finito"),
        (Decimal("1.005"), "valor com mais de 2 casas decimais"),
        (0, "valor deve ser positivo"),
        (Decimal("-1.00"), "valor deve ser positivo"),
    ],
)
def test_para_centavos_mensagem_exata(ruim, mensagem):
    with pytest.raises(ValorInvalido) as erro:
        para_centavos(ruim)
    assert str(erro.value) == mensagem


@pytest.mark.parametrize("constante", ["NaN", "Infinity", "-Infinity"])
def test_json_sem_float_mensagem_exata_da_constante(constante):
    with pytest.raises(ValueError) as erro:
        json_sem_float(f'{{"value": {constante}}}')
    assert str(erro.value) == f"constante JSON não numérica: {constante}"


# Revisão final I2: valor acima do que cabe em BIGINT (centavos) é rejeitado, sem estourar o Decimal.
MAIOR_EM_REAIS = Decimal("92233720368547758.07")  # (2**63 - 1) centavos


def test_para_centavos_aceita_o_maior_valor_do_bigint():
    assert para_centavos(MAIOR_EM_REAIS) == 2**63 - 1


@pytest.mark.parametrize(
    "enorme",
    [MAIOR_EM_REAIS + Decimal("0.01"), Decimal("1E+20"), 10**18, Decimal("1E+999999"), Decimal("-1E+999999")],
)
def test_para_centavos_recusa_valor_fora_do_limite(enorme):
    with pytest.raises(ValorInvalido) as erro:
        para_centavos(enorme)
    assert str(erro.value) == "valor fora do limite"
