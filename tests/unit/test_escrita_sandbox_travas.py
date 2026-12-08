"""Travas da escrita no sandbox (roda no CI, sem rede): só sandbox, nunca receiveInCash, dados fictícios."""

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from tests.sandbox.escrita_sandbox import EscritaSandbox, gerar_cpf_ficticio
from vesper_cobranca.config import URL_SANDBOX, Segredo


class Gravador:
    def __init__(self, resposta: dict | None = None):
        self.requisicoes: list[httpx.Request] = []
        self.resposta = resposta or {"id": "x_1"}

    def transporte(self) -> httpx.MockTransport:
        def responder(request: httpx.Request) -> httpx.Response:
            self.requisicoes.append(request)
            return httpx.Response(200, json=self.resposta)

        return httpx.MockTransport(responder)


def _escrita(gravador: Gravador) -> EscritaSandbox:
    return EscritaSandbox(URL_SANDBOX, Segredo("chave-de-teste"), transporte=gravador.transporte())


@pytest.mark.parametrize(
    "url",
    ["https://api.asaas.com/v3", "https://www.asaas.com/api/v3", "http://api-sandbox.asaas.com/v3", ""],
)
def test_recusa_url_de_producao(url):
    with pytest.raises(ValueError, match="sandbox"):
        EscritaSandbox(url, Segredo("chave-de-teste"))


@pytest.mark.parametrize(
    "caminho", ["/payments/pay_1/receiveInCash", "/payments/pay_1/RECEIVEINCASH", "/receiveincash"]
)
def test_recusa_receive_in_cash(caminho):
    gravador = Gravador()
    escrita = _escrita(gravador)
    with pytest.raises(ValueError, match="dinheiro"):
        escrita._requisitar("POST", caminho)
    assert gravador.requisicoes == []


def _cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or not cpf.isdigit() or len(set(cpf)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(d) * peso for d, peso in zip(cpf[:tamanho], range(tamanho + 1, 1, -1)))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


def test_cpf_ficticio_tem_digitos_validos():
    cpfs = {gerar_cpf_ficticio() for _ in range(300)}
    assert len(cpfs) > 250  # aleatório
    assert all(_cpf_valido(cpf) for cpf in cpfs)


def test_validador_do_teste_reconhece_cpf_invalido():
    assert _cpf_valido("52998224725")  # CPF de exemplo público, dígitos corretos
    assert not _cpf_valido("52998224726")
    assert not _cpf_valido("11111111111")


def test_criar_cliente_desliga_notificacoes_e_marca_teste_vesper():
    gravador = Gravador({"id": "cus_teste"})
    cliente_id = _escrita(gravador).criar_cliente(
        "TESTE-VESPER fulano", "52998224725", "teste@example.com", "11900000000"
    )
    assert cliente_id == "cus_teste"
    [requisicao] = gravador.requisicoes
    corpo = json.loads(requisicao.content)
    assert (requisicao.method, requisicao.url.path) == ("POST", "/v3/customers")
    assert corpo["notificationDisabled"] is True
    assert corpo["externalReference"].startswith("TESTE-VESPER-")
    assert corpo["name"].startswith("TESTE-VESPER")
    assert requisicao.headers["access_token"] == "chave-de-teste"


def test_criar_cobranca_envia_valor_como_numero_json_sem_float():
    gravador = Gravador({"id": "pay_teste"})
    cobranca_id = _escrita(gravador).criar_cobranca("cus_teste", date(2026, 3, 13), 12990)
    assert cobranca_id == "pay_teste"
    [requisicao] = gravador.requisicoes
    assert b'"value": 129.90' in requisicao.content
    corpo = json.loads(requisicao.content, parse_float=Decimal)
    assert corpo["value"] == Decimal("129.90")
    assert corpo["billingType"] == "BOLETO"
    assert corpo["dueDate"] == "2026-03-13"
    assert corpo["externalReference"].startswith("TESTE-VESPER-")


def test_confirmar_pagamento_usa_o_endpoint_do_sandbox():
    gravador = Gravador({"id": "pay_teste", "status": "RECEIVED"})
    _escrita(gravador).confirmar_pagamento("pay_teste")
    [requisicao] = gravador.requisicoes
    assert (requisicao.method, requisicao.url.path) == ("POST", "/v3/sandbox/payment/pay_teste/confirm")


def test_apagar_com_resposta_estranha_registra_erro_sem_interromper_a_limpeza():
    # Revisão final M7 (promovido): a limpeza do sandbox tem de rodar até o fim e relatar.
    transporte = httpx.MockTransport(lambda request: httpx.Response(200, content=b"<html>ok</html>"))
    escrita = EscritaSandbox(URL_SANDBOX, Segredo("chave-de-teste"), transporte=transporte)
    assert escrita.apagar_cobranca("pay_1") is False
    assert escrita.apagar_cliente("cus_1") is False
    assert set(escrita.erros) == {"apagar_cobranca pay_1", "apagar_cliente cus_1"}
