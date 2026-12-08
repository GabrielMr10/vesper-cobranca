"""Autorização de WhatsApp por cliente: autorizar, revogar, isolamento por empresa e log sem contato."""

import logging
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from vesper_cobranca.autorizacao import (
    ClienteNaoEncontrado,
    ResultadoAutorizacao,
    autorizar_whatsapp,
    revogar_whatsapp,
)

AGORA = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
DEPOIS = datetime(2026, 3, 12, 9, 30, tzinfo=UTC)


def _cliente(engine, empresa_id, asaas_id="cus_1"):
    with engine.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, :a, 'Ana', '11987654321', 'ana@exemplo.com', :t)"
            ),
            {"e": empresa_id, "a": asaas_id, "t": AGORA},
        )


def _autorizacao(engine, empresa_id, asaas_id="cus_1"):
    with engine.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text(
                    "SELECT autorizado_whatsapp, autorizado_whatsapp_em FROM clientes "
                    "WHERE empresa_id = :e AND asaas_id = :a"
                ),
                {"e": empresa_id, "a": asaas_id},
            ).one()
        )


def test_autorizar_grava_flag_e_instante(banco, vesper_id):
    _cliente(banco, vesper_id)
    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    assert resultado == ResultadoAutorizacao("cus_1", True, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, AGORA)


def test_autorizar_de_novo_mantem_a_data_original(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", DEPOIS)
    assert resultado == ResultadoAutorizacao("cus_1", False, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, AGORA)


def test_revogar_apaga_flag_e_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    resultado = revogar_whatsapp(banco, vesper_id, "cus_1")
    assert resultado == ResultadoAutorizacao("cus_1", True, None)
    assert _autorizacao(banco, vesper_id) == (False, None)


def test_revogar_quem_nao_esta_autorizado_nao_muda_nada(banco, vesper_id):
    _cliente(banco, vesper_id)
    assert revogar_whatsapp(banco, vesper_id, "cus_1") == ResultadoAutorizacao("cus_1", False, None)
    assert _autorizacao(banco, vesper_id) == (False, None)


def test_autorizar_de_novo_depois_de_revogar_grava_a_nova_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    revogar_whatsapp(banco, vesper_id, "cus_1")
    assert autorizar_whatsapp(banco, vesper_id, "cus_1", DEPOIS) == ResultadoAutorizacao("cus_1", True, DEPOIS)
    assert _autorizacao(banco, vesper_id) == (True, DEPOIS)


@pytest.mark.parametrize("acao", ["autorizar", "revogar"])
def test_cliente_inexistente(banco, vesper_id, acao):
    _cliente(banco, vesper_id, "cus_1")
    with pytest.raises(ClienteNaoEncontrado) as erro:
        if acao == "autorizar":
            autorizar_whatsapp(banco, vesper_id, "cus_nao_existe", AGORA)
        else:
            revogar_whatsapp(banco, vesper_id, "cus_nao_existe")
    assert erro.value.asaas_id == "cus_nao_existe"
    assert _autorizacao(banco, vesper_id, "cus_1") == (False, None)


def test_isolamento_por_empresa(banco, vesper_id, outra_empresa_id):
    _cliente(banco, vesper_id)
    _cliente(banco, outra_empresa_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    assert _autorizacao(banco, outra_empresa_id) == (False, None)
    autorizar_whatsapp(banco, outra_empresa_id, "cus_1", DEPOIS)
    revogar_whatsapp(banco, vesper_id, "cus_1")
    assert _autorizacao(banco, outra_empresa_id) == (True, DEPOIS)
    assert _autorizacao(banco, vesper_id) == (False, None)


def test_cliente_so_de_outra_empresa_nao_e_encontrado(banco, vesper_id, outra_empresa_id):
    _cliente(banco, outra_empresa_id)
    with pytest.raises(ClienteNaoEncontrado):
        autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
    assert _autorizacao(banco, outra_empresa_id) == (False, None)


def test_log_sem_contato(banco, vesper_id, caplog):
    _cliente(banco, vesper_id)
    with caplog.at_level(logging.INFO, logger="vesper_cobranca"):
        autorizar_whatsapp(banco, vesper_id, "cus_1", AGORA)
        autorizar_whatsapp(banco, vesper_id, "cus_1", DEPOIS)
        revogar_whatsapp(banco, vesper_id, "cus_1")
    mensagens = [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.autorizacao"]
    assert mensagens == [
        "autorizacao_whatsapp acao=autorizar cliente=cus_1 mudou=True",
        "autorizacao_whatsapp acao=autorizar cliente=cus_1 mudou=False",
        "autorizacao_whatsapp acao=revogar cliente=cus_1 mudou=True",
    ]
    tudo = caplog.text
    assert "987654321" not in tudo
    assert "ana@exemplo.com" not in tudo
