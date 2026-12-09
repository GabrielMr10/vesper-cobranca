"""CA3: os 14 status documentados do Asaas, um por um; desconhecido ou ausente bloqueia.

A tabela ESPERADO é escrita à mão a partir da decisão B (é a especificação); não é importada
do código. Fonte dos 14 status: docs.asaas.com/reference/retrieve-a-single-payment (2026-12-08).
"""

import logging

import pytest

from vesper_cobranca.saneamento import FormatoDeLogSaneado
from vesper_cobranca.status import MAPA_STATUS_ASAAS, StatusInterno, StatusMapeado, mapear_status

EM_ABERTO = StatusInterno.EM_ABERTO
VENCIDA = StatusInterno.VENCIDA
PAGA = StatusInterno.PAGA
CANCELADA = StatusInterno.CANCELADA
BLOQUEADA = StatusInterno.BLOQUEADA

ESPERADO = {
    "PENDING": EM_ABERTO,
    "OVERDUE": VENCIDA,
    "RECEIVED": PAGA,
    "CONFIRMED": PAGA,
    "RECEIVED_IN_CASH": PAGA,
    "DUNNING_RECEIVED": PAGA,
    "REFUNDED": CANCELADA,
    "REFUND_REQUESTED": BLOQUEADA,
    "REFUND_IN_PROGRESS": BLOQUEADA,
    "CHARGEBACK_REQUESTED": BLOQUEADA,
    "CHARGEBACK_DISPUTE": BLOQUEADA,
    "AWAITING_CHARGEBACK_REVERSAL": BLOQUEADA,
    "DUNNING_REQUESTED": BLOQUEADA,
    "AWAITING_RISK_ANALYSIS": BLOQUEADA,
}


def _registros_de_alerta(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_tabela_cobre_exatamente_os_14_status_documentados():
    assert len(ESPERADO) == 14
    assert set(MAPA_STATUS_ASAAS) == set(ESPERADO)


@pytest.mark.parametrize("status, interno", sorted(ESPERADO.items()))
def test_cada_status_documentado(status, interno, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    resultado = mapear_status(status, apagada=False, cobranca_id="pay_1")
    assert resultado == StatusMapeado(interno, desconhecido=False)
    alertas = _registros_de_alerta(caplog)
    if interno is BLOQUEADA:
        assert [r.levelname for r in alertas] == ["WARNING"]
        assert "status_conhecido_nao_cobravel" in alertas[0].getMessage()
        assert "cobranca=pay_1" in alertas[0].getMessage()
        assert status in alertas[0].getMessage()
    else:
        assert alertas == []


@pytest.mark.parametrize(
    "status",
    ["PAGO_POR_MARCIANOS", None, "", "pending", " PENDING", "PENDING "],
    ids=["inventado", "ausente", "vazio", "minusculo", "espaco-antes", "espaco-depois"],
)
def test_desconhecido_ou_ausente_bloqueia_com_alerta(status, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    resultado = mapear_status(status, apagada=False, cobranca_id="pay_9")
    assert resultado == StatusMapeado(BLOQUEADA, desconhecido=True)
    alertas = _registros_de_alerta(caplog)
    assert [r.levelname for r in alertas] == ["ERROR"]
    mensagem = alertas[0].getMessage()
    assert "status_desconhecido" in mensagem
    assert "cobranca=pay_9" in mensagem


def test_status_ausente_aparece_como_ausente_no_log(caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    mapear_status(None, apagada=False, cobranca_id="pay_9")
    assert "status=<ausente>" in caplog.text


@pytest.mark.parametrize("status", ["PENDING", "OVERDUE", "RECEIVED", "PAGO_POR_MARCIANOS", None])
def test_apagada_no_asaas_e_cancelada_sem_alerta(status, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    resultado = mapear_status(status, apagada=True, cobranca_id="pay_1")
    assert resultado == StatusMapeado(CANCELADA, desconhecido=False)
    assert _registros_de_alerta(caplog) == []


@pytest.mark.parametrize(
    ("status", "mensagem"),
    [
        ("PAGO_POR_MARCIANOS", "status_desconhecido cobranca=pay_9 status='PAGO_POR_MARCIANOS'"),
        (" PENDING", "status_desconhecido cobranca=pay_9 status=' PENDING'"),
        (None, "status_desconhecido cobranca=pay_9 status=<ausente>"),
    ],
)
def test_mensagem_exata_do_alerta_de_desconhecido(status, mensagem, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    mapear_status(status, apagada=False, cobranca_id="pay_9")
    assert [r.getMessage() for r in _registros_de_alerta(caplog)] == [mensagem]


def test_status_desconhecido_sai_escapado_uma_vez_so_no_log(caplog):
    # N2: só o formatador do log escapa. Um repr antes dele faria o U+202E de verdade sair com
    # duas barras, igual ao texto literal com a barra.
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    mapear_status("PEND\u202eING", apagada=False, cobranca_id="pay_9")
    [registro] = _registros_de_alerta(caplog)
    assert FormatoDeLogSaneado("%(message)s").format(registro) == (
        r"status_desconhecido cobranca=pay_9 status='PEND\u202eING'"
    )


def test_mensagem_exata_do_aviso_de_conhecido_nao_cobravel(caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    mapear_status("CHARGEBACK_REQUESTED", apagada=False, cobranca_id="pay_9")
    assert [r.getMessage() for r in _registros_de_alerta(caplog)] == [
        "status_conhecido_nao_cobravel cobranca=pay_9 status=CHARGEBACK_REQUESTED"
    ]
