from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from tests.ids_externos import CASOS, CLIENTES_ACEITOS, COBRANCAS_ACEITAS, MARCADOR, fora_do_formato
from vesper_cobranca.asaas.modelos import (
    ClienteAsaas,
    CobrancaAsaas,
    RegistroInvalido,
    cliente_de_json,
    cobranca_de_json,
)
from vesper_cobranca.dinheiro import json_sem_float


def _cobranca(**alteracoes):
    base = {
        "object": "payment",
        "id": "pay_1",
        "customer": "cus_1",
        "value": Decimal("129.9"),
        "dueDate": "2026-03-13",
        "status": "PENDING",
        "deleted": False,
    }
    base.update(alteracoes)
    return base


def test_cobranca_de_json_valida():
    assert cobranca_de_json(_cobranca()) == CobrancaAsaas(
        asaas_id="pay_1",
        cliente_asaas_id="cus_1",
        valor_centavos=12990,
        vencimento=date(2026, 3, 13),
        status_asaas="PENDING",
        apagada=False,
    )


def test_cobranca_de_json_sem_status_vira_none():
    dados = _cobranca()
    del dados["status"]
    assert cobranca_de_json(dados).status_asaas is None


def test_cobranca_de_json_status_null_vira_none():
    assert cobranca_de_json(_cobranca(status=None)).status_asaas is None


def test_cobranca_sem_campo_deleted_nao_esta_apagada():
    dados = _cobranca()
    del dados["deleted"]
    assert cobranca_de_json(dados).apagada is False


def test_cobranca_apagada():
    assert cobranca_de_json(_cobranca(deleted=True)).apagada is True


def _sem(campo):
    dados = _cobranca()
    del dados[campo]
    return dados


@pytest.mark.parametrize(
    "dados",
    [
        _sem("id"),
        _cobranca(id=""),
        _cobranca(id=123),
        _sem("customer"),
        _cobranca(customer=None),
        _sem("value"),
        _cobranca(value="10.00"),
        _cobranca(value=True),
        _cobranca(value=Decimal("1.005")),
        _cobranca(value=0),
        _cobranca(value=-1),
        _sem("dueDate"),
        _cobranca(dueDate="13/03/2026"),
        _cobranca(dueDate="20260313"),
        _cobranca(dueDate="2026-02-30"),
        _cobranca(dueDate=None),
        _cobranca(deleted="sim"),
        _cobranca(deleted=None),
        _cobranca(status=7),
    ],
    ids=[
        "sem-id", "id-vazio", "id-numero", "sem-customer", "customer-null", "sem-value",
        "value-texto", "value-bool", "value-3-casas", "value-zero", "value-negativo",
        "sem-dueDate", "dueDate-br", "dueDate-compacto", "dueDate-inexistente", "dueDate-null",
        "deleted-texto", "deleted-null", "status-numero",
    ],
)
def test_cobranca_invalida_e_rejeitada(dados):
    with pytest.raises(RegistroInvalido):
        cobranca_de_json(dados)


@pytest.mark.parametrize("dados", [None, [], "pay_1", 1])
def test_registro_que_nao_e_objeto_e_invalido(dados):
    with pytest.raises(RegistroInvalido):
        cobranca_de_json(dados)
    with pytest.raises(RegistroInvalido):
        cliente_de_json(dados)


def test_cliente_usa_mobile_phone_e_ignora_phone():
    dados = {
        "id": "cus_1",
        "name": "Ana",
        "phone": "4733334444",
        "mobilePhone": "47999998888",
        "email": "ana@example.com",
    }
    assert cliente_de_json(dados) == ClienteAsaas(
        asaas_id="cus_1", nome="Ana", telefone="47999998888", email="ana@example.com"
    )


def test_cliente_so_com_telefone_fixo_fica_sem_telefone():
    dados = {"id": "cus_1", "name": "Ana", "phone": "4733334444", "mobilePhone": None, "email": None}
    assert cliente_de_json(dados) == ClienteAsaas("cus_1", "Ana", None, None)


def test_cliente_com_contatos_vazios_fica_sem_contato():
    dados = {"id": "cus_1", "name": "Ana", "mobilePhone": "  ", "email": ""}
    assert cliente_de_json(dados) == ClienteAsaas("cus_1", "Ana", None, None)


@pytest.mark.parametrize(
    "dados",
    [
        {"name": "Ana"},
        {"id": "cus_1"},
        {"id": "cus_1", "name": "  "},
        {"id": "cus_1", "name": "Ana", "email": 5},
        {"id": "cus_1", "name": "Ana", "mobilePhone": 47999998888},
    ],
    ids=["sem-id", "sem-nome", "nome-vazio", "email-numero", "celular-numero"],
)
def test_cliente_invalido_e_rejeitado(dados):
    with pytest.raises(RegistroInvalido):
        cliente_de_json(dados)


# Revisão final I2: texto com caractere nulo derrubava a gravação (Postgres recusa NUL em text).
@pytest.mark.parametrize("campo", ["id", "name", "mobilePhone", "email"])
def test_cliente_com_caractere_nulo_e_rejeitado(campo):
    registro = {"object": "customer", "id": "cus_1", "name": "Ana", "mobilePhone": "11999990000",
                "email": "ana@example.com"}
    registro[campo] = "a\x00b"
    with pytest.raises(RegistroInvalido, match="caractere nulo"):
        cliente_de_json(registro)


@pytest.mark.parametrize("campo", ["id", "customer", "status"])
def test_cobranca_com_caractere_nulo_e_rejeitada(campo):
    with pytest.raises(RegistroInvalido, match="caractere nulo"):
        cobranca_de_json(_cobranca(**{campo: "PEN\x00DING"}))


def test_cobranca_com_valor_fora_do_bigint_e_rejeitada():
    with pytest.raises(RegistroInvalido, match="value inválido"):
        cobranca_de_json(_cobranca(value=Decimal("1E+20")))


def test_cobranca_le_invoice_url():
    modelo = Path(__file__).parents[1] / "fakes" / "respostas" / "cobranca.json"
    cobranca = cobranca_de_json(json_sem_float(modelo.read_bytes()))
    assert cobranca.link_fatura == "https://sandbox.asaas.com/i/exemplo"


@pytest.mark.parametrize("valor", [123, {}, [], True, None, "", "https://x\x00"])
def test_invoice_url_estranho_nao_rejeita_a_cobranca(valor):
    # O link só é usado no envio (que barra link ausente); o planejamento não pode mudar por ele.
    cobranca = cobranca_de_json(_cobranca(invoiceUrl=valor))
    assert cobranca.link_fatura is None
    assert cobranca.asaas_id == "pay_1"


def test_invoice_url_ausente_vira_none():
    assert cobranca_de_json(_cobranca()).link_fatura is None


# Segurança, PR dos ids: `id` e `customer` fora do formato rejeitam o registro, e a mensagem
# nunca repete o valor.
def _cliente(**alteracoes):
    base = {"object": "customer", "id": "cus_1", "name": "Ana", "mobilePhone": "11999990000",
            "email": "ana@example.com"}
    base.update(alteracoes)
    return base


def _mensagem_do_formato(campo: str, caso: str) -> str:
    """O NUL já era recusado, com a mensagem própria; a conferência dele vem antes da do formato."""
    return f"{campo} contém caractere nulo" if caso == "nulo" else f"{campo} fora do formato"


def _textos_do_erro(erro: pytest.ExceptionInfo) -> str:
    return str(erro.value) + repr(erro.value) + repr(erro.value.args)


@pytest.mark.parametrize("caso", CASOS)
def test_cliente_com_id_fora_do_formato_e_rejeitado(caso):
    with pytest.raises(RegistroInvalido) as erro:
        cliente_de_json(_cliente(id=fora_do_formato("cus_")[caso]))

    assert str(erro.value) == _mensagem_do_formato("id", caso)
    assert MARCADOR not in _textos_do_erro(erro)


@pytest.mark.parametrize("caso", CASOS)
def test_cobranca_com_id_fora_do_formato_e_rejeitada(caso):
    with pytest.raises(RegistroInvalido) as erro:
        cobranca_de_json(_cobranca(id=fora_do_formato("pay_")[caso]))

    assert str(erro.value) == _mensagem_do_formato("id", caso)
    assert MARCADOR not in _textos_do_erro(erro)


@pytest.mark.parametrize("caso", CASOS)
def test_cobranca_com_customer_fora_do_formato_e_rejeitada(caso):
    with pytest.raises(RegistroInvalido) as erro:
        cobranca_de_json(_cobranca(customer=fora_do_formato("cus_")[caso]))

    assert str(erro.value) == _mensagem_do_formato("customer", caso)
    assert MARCADOR not in _textos_do_erro(erro)


@pytest.mark.parametrize(
    "valor, mensagem",
    [
        ("pay_", "id fora do formato"),
        ("cus_", "id fora do formato"),
        (".", "id fora do formato"),
        ("..", "id fora do formato"),
        ("", "id ausente ou inválido"),
        ("   ", "id ausente ou inválido"),
    ],
    ids=["so_pay", "so_cus", "ponto", "dois_pontos", "vazio", "so_espacos"],
)
def test_id_sem_marcador_e_rejeitado(valor, mensagem):
    with pytest.raises(RegistroInvalido) as erro_da_cobranca:
        cobranca_de_json(_cobranca(id=valor))
    with pytest.raises(RegistroInvalido) as erro_do_cliente:
        cliente_de_json(_cliente(id=valor))
    with pytest.raises(RegistroInvalido) as erro_do_customer:
        cobranca_de_json(_cobranca(customer=valor))

    assert str(erro_da_cobranca.value) == mensagem
    assert str(erro_do_cliente.value) == mensagem
    assert str(erro_do_customer.value) == mensagem.replace("id ", "customer ", 1)


@pytest.mark.parametrize("valor", COBRANCAS_ACEITAS)
def test_cobrancas_conhecidas_sao_convertidas(valor):
    cobranca = cobranca_de_json(_cobranca(id=valor, customer="cus_000010298402"))

    assert (cobranca.asaas_id, cobranca.cliente_asaas_id) == (valor, "cus_000010298402")


@pytest.mark.parametrize("valor", CLIENTES_ACEITOS)
def test_clientes_conhecidos_sao_convertidos(valor):
    assert cliente_de_json(_cliente(id=valor)).asaas_id == valor
    assert cobranca_de_json(_cobranca(customer=valor)).cliente_asaas_id == valor


# P2 (mutmut): o motivo da rejeição vai para o terminal (`registro_rejeitado | <motivo>`) e para
# o log. Os testes abaixo conferem o texto exato dos motivos que nenhum teste conferia.
@pytest.mark.parametrize("dados", [None, [], "pay_1", 1], ids=["nulo", "lista", "texto", "numero"])
def test_registro_que_nao_e_objeto_diz_o_motivo(dados):
    for converter in (cobranca_de_json, cliente_de_json):
        with pytest.raises(RegistroInvalido) as erro:
            converter(dados)
        assert str(erro.value) == "registro não é um objeto JSON"


@pytest.mark.parametrize(
    "alteracoes, motivo",
    [
        ({"status": 7}, "status inválido"),
        ({"status": "PEN\x00DING"}, "status contém caractere nulo"),
        ({"deleted": "sim"}, "deleted inválido"),
        ({"deleted": None}, "deleted inválido"),
        ({"dueDate": None}, "dueDate ausente ou fora do formato AAAA-MM-DD"),
        ({"dueDate": "13/03/2026"}, "dueDate ausente ou fora do formato AAAA-MM-DD"),
        ({"dueDate": "2026-02-30"}, "dueDate não é uma data válida"),
    ],
    ids=[
        "status_numero", "status_com_nulo", "deleted_texto", "deleted_nulo",
        "vencimento_nulo", "vencimento_br", "vencimento_inexistente",
    ],
)
def test_motivo_da_cobranca_rejeitada(alteracoes, motivo):
    with pytest.raises(RegistroInvalido) as erro:
        cobranca_de_json(_cobranca(**alteracoes))
    assert str(erro.value) == motivo


@pytest.mark.parametrize(
    "alteracoes, motivo",
    [
        ({"email": 5}, "email inválido"),
        ({"mobilePhone": 47999998888}, "mobilePhone inválido"),
        ({"email": "a\x00b"}, "email contém caractere nulo"),
        ({"mobilePhone": "a\x00b"}, "mobilePhone contém caractere nulo"),
    ],
    ids=["email_numero", "celular_numero", "email_com_nulo", "celular_com_nulo"],
)
def test_motivo_do_cliente_rejeitado(alteracoes, motivo):
    with pytest.raises(RegistroInvalido) as erro:
        cliente_de_json(_cliente(**alteracoes))
    assert str(erro.value) == motivo
