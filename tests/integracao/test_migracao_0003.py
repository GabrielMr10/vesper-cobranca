"""Migração 0003: a autorização de WhatsApp presa ao número.

CHECK de coerência estrito, CHECK de formato do número e revogação das autorizações sem número,
no upgrade (as antigas não têm número) e no downgrade (sem o número, flag e data voltariam a valer
para o cliente). Os avisos trazem só a quantidade, nunca telefone.
"""

import logging
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError

from tests.integracao.conftest import config_alembic, url_de_teste
from vesper_cobranca.db.modelos import Base

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=UTC)
TELEFONE = "11999990000"
E164 = "+5511999990000"
FORMAS_DO_NUMERO = (TELEFONE, E164, "99999-0000")
LOGGER = "vesper_cobranca.migracao"
AUTORIZACAO = ("autorizado_whatsapp", "autorizado_whatsapp_telefone", "autorizado_whatsapp_em")
CK_COERENCIA = "ck_clientes_autorizacao_whatsapp"
CK_FORMATO = "ck_clientes_autorizado_whatsapp_telefone_formato"


def _cliente_sem_numero(conexao, empresa_id, asaas_id, *, autorizado, optout=False) -> None:
    """Cliente no esquema da 0002 (sem a coluna do número)."""
    conexao.execute(
        sa.text(
            "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, optout_whatsapp, "
            "autorizado_whatsapp, autorizado_whatsapp_em, atualizado_em) "
            "VALUES (:e, :a, 'Ana', :tel, 'ana@exemplo.com', :o, :aut, :em, :t)"
        ),
        {
            "e": empresa_id,
            "a": asaas_id,
            "tel": TELEFONE,
            "o": optout,
            "aut": autorizado,
            "em": AGORA if autorizado else None,
            "t": AGORA,
        },
    )


def _cliente_com(conexao, empresa_id, autorizado, numero, em) -> None:
    """Cliente no esquema atual, com a autorização dada (coerente ou não)."""
    conexao.execute(
        sa.text(
            "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, atualizado_em, "
            "autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em) "
            "VALUES (:e, 'cus_1', 'Ana', :tel, :t, :aut, :num, :em)"
        ),
        {"e": empresa_id, "tel": TELEFONE, "t": AGORA, "aut": autorizado, "num": numero, "em": em},
    )


def _linha(conexao, asaas_id: str) -> dict:
    return dict(
        conexao.execute(sa.text("SELECT * FROM clientes WHERE asaas_id = :a"), {"a": asaas_id})
        .mappings()
        .one()
    )


def _avisos(caplog) -> list[str]:
    return [registro.getMessage() for registro in caplog.records if registro.name == LOGGER]


def _sem_numero(texto: str) -> bool:
    return not any(forma in texto for forma in FORMAS_DO_NUMERO)


def test_autorizacao_antiga_sem_numero_e_revogada(banco, vesper_id, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "0002")
    try:
        with banco.begin() as conexao:
            _cliente_sem_numero(conexao, vesper_id, "cus_a", autorizado=True, optout=True)
            _cliente_sem_numero(conexao, vesper_id, "cus_b", autorizado=False)
        with banco.connect() as conexao:
            antes = _linha(conexao, "cus_a")
        caplog.clear()  # só os avisos do upgrade, que vem a seguir
    finally:
        command.upgrade(cfg, "head")

    with banco.connect() as conexao:
        depois_a, depois_b = _linha(conexao, "cus_a"), _linha(conexao, "cus_b")
    assert tuple(depois_a[campo] for campo in AUTORIZACAO) == (False, None, None)
    assert tuple(depois_b[campo] for campo in AUTORIZACAO) == (False, None, None)
    intactos = ("nome", "telefone", "email", "optout_whatsapp", "atualizado_em")
    assert {campo: depois_a[campo] for campo in intactos} == {campo: antes[campo] for campo in intactos}
    assert depois_a["optout_whatsapp"] is True
    assert _avisos(caplog) == ["migracao_0003 autorizacoes_whatsapp_revogadas=1"]
    assert _sem_numero(caplog.text)


@pytest.mark.parametrize(
    "autorizado, numero, em",
    [
        (True, None, AGORA),
        (True, E164, None),
        (True, None, None),
        (False, E164, None),
        (False, None, AGORA),
        (False, E164, AGORA),
    ],
)
def test_estado_incoerente_e_recusado(banco, vesper_id, autorizado, numero, em):
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _cliente_com(conexao, vesper_id, autorizado, numero, em)
    assert CK_COERENCIA in str(erro.value)


@pytest.mark.parametrize("autorizado, numero, em", [(False, None, None), (True, E164, AGORA)])
def test_estados_coerentes_sao_aceitos(banco, vesper_id, autorizado, numero, em):
    with banco.begin() as conexao:
        _cliente_com(conexao, vesper_id, autorizado, numero, em)
        assert tuple(_linha(conexao, "cus_1")[campo] for campo in AUTORIZACAO) == (autorizado, numero, em)


@pytest.mark.parametrize(
    "numero",
    [
        "11999990000",  # sem +55
        "5511999990000",  # sem o +
        "+551199999000",  # curto
        "+55119999900000",  # longo
        "+5511899990000",  # não começa com 9
        "+5501999990000",  # DDD 01
        "+5510999990000",  # DDD 10
        "+5520999990000",  # DDD 20
        " +5511999990000",  # espaço antes
        "+5511999990000\n",  # quebra de linha depois
        "+55 11 99999 0000",  # com espaços
        "+55１１999990000",  # dígitos de largura total
        "",
    ],
)
def test_numero_fora_do_formato_e_recusado(banco, vesper_id, numero):
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _cliente_com(conexao, vesper_id, True, numero, AGORA)
    assert CK_FORMATO in str(erro.value)


def test_downgrade_para_0002_revoga_e_o_upgrade_volta_ao_esquema(banco, vesper_id, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    with banco.begin() as conexao:
        _cliente_com(conexao, vesper_id, True, E164, AGORA)
    cfg = config_alembic(url_de_teste())

    command.downgrade(cfg, "0002")
    try:
        inspetor = sa.inspect(banco)
        assert "autorizado_whatsapp_telefone" not in {c["name"] for c in inspetor.get_columns("clientes")}
        checks = {c["name"]: c["sqltext"] for c in inspetor.get_check_constraints("clientes")}
        assert CK_FORMATO not in checks
        assert "autorizado_whatsapp_telefone" not in checks[CK_COERENCIA]  # o CHECK da 0002 voltou
        with banco.connect() as conexao:
            # Nenhuma autorização sobrevive: sem o número, flag e data valeriam para o cliente.
            linhas = conexao.execute(
                sa.text("SELECT autorizado_whatsapp, autorizado_whatsapp_em FROM clientes")
            ).all()
        assert [tuple(linha) for linha in linhas] == [(False, None)]
        # O caminho até a 0002 passa pelo downgrade da 0004 (e-mail falso), que informa a quantidade.
        assert _avisos(caplog) == [
            "migracao_0004_downgrade autorizacoes_email_removidas=0",
            "migracao_0003_downgrade autorizacoes_whatsapp_revogadas=1",
        ]
    finally:
        command.upgrade(cfg, "head")

    with banco.connect() as conexao:
        assert compare_metadata(MigrationContext.configure(conexao), Base.metadata) == []
        assert tuple(_linha(conexao, "cus_1")[campo] for campo in AUTORIZACAO) == (False, None, None)
    assert _avisos(caplog)[-1] == "migracao_0003 autorizacoes_whatsapp_revogadas=0"
    assert _sem_numero(caplog.text)
