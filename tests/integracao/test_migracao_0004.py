"""Migração 0004: a autorização de e-mail presa ao endereço.

CHECK de coerência estrito e CHECK de formato do endereço normalizado (a mesma regra de
`endereco_email`, com o domínio em minúsculas). O upgrade não tem autorização antiga a revogar; o
downgrade remove as colunas e informa só a quantidade, nunca o endereço.
"""

import logging
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError

from tests.enderecos_externos import ACEITOS, EMAIL, MARCADOR, RECUSADOS
from tests.integracao.conftest import config_alembic, url_de_teste
from vesper_cobranca.db.modelos import Base

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=UTC)
LOGGER = "vesper_cobranca.migracao"
AUTORIZACAO = ("autorizado_email", "autorizado_email_endereco", "autorizado_email_em")
CK_COERENCIA = "ck_clientes_autorizacao_email"
CK_FORMATO = "ck_clientes_autorizado_email_endereco_formato"

FORA_DO_FORMATO = {
    "dominio_maiusculo": "Ana@Example.COM",
    "ponto_duplo": "a..b@example.com",
    **{
        caso: RECUSADOS[caso]
        for caso in (
            "punycode",
            "punycode_no_meio",
            "local_65",
            "total_255",
            "lf",
            "local_com_acento",
            "cirilico_no_dominio",
            "kelvin",
        )
    },
}


def _cliente(conexao, empresa_id, asaas_id: str = "cus_1") -> None:
    """Cliente sem autorização nenhuma, no esquema da 0003 e no atual."""
    conexao.execute(
        sa.text(
            "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
            "VALUES (:e, :a, 'Ana', '11999990000', :email, :t)"
        ),
        {"e": empresa_id, "a": asaas_id, "email": EMAIL, "t": AGORA},
    )


def _autorizar(conexao, autorizado, endereco, em) -> None:
    conexao.execute(
        sa.text(
            "UPDATE clientes SET autorizado_email = :aut, autorizado_email_endereco = :end, "
            "autorizado_email_em = :em WHERE asaas_id = 'cus_1'"
        ),
        {"aut": autorizado, "end": endereco, "em": em},
    )


def _autorizacao(conexao, asaas_id: str = "cus_1") -> tuple:
    linha = (
        conexao.execute(sa.text("SELECT * FROM clientes WHERE asaas_id = :a"), {"a": asaas_id})
        .mappings()
        .one()
    )
    return tuple(linha[campo] for campo in AUTORIZACAO)


def _avisos(caplog) -> list[str]:
    return [registro.getMessage() for registro in caplog.records if registro.name == LOGGER]


def test_clientes_existentes_ficam_sem_autorizacao_de_email(banco, vesper_id, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "0003")
    try:
        with banco.begin() as conexao:
            _cliente(conexao, vesper_id)
        caplog.clear()  # só os avisos do upgrade, que vem a seguir
    finally:
        command.upgrade(cfg, "head")

    with banco.connect() as conexao:
        assert _autorizacao(conexao) == (False, None, None)
    # Nada a revogar: o upgrade da 0004 não registra aviso.
    assert [aviso for aviso in _avisos(caplog) if aviso.startswith("migracao_0004")] == []


@pytest.mark.parametrize("caso", FORA_DO_FORMATO)
def test_endereco_fora_do_formato_e_recusado(banco, vesper_id, caso):
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _autorizar(conexao, True, FORA_DO_FORMATO[caso], AGORA)
    recusado_pelo_formato = CK_FORMATO in str(erro.value)
    assert recusado_pelo_formato is True


@pytest.mark.parametrize("caso", ACEITOS)
def test_toda_saida_de_endereco_email_passa_no_check(banco, vesper_id, caso):
    _, normalizado = ACEITOS[caso]
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
        _autorizar(conexao, True, normalizado, AGORA)
        assert _autorizacao(conexao) == (True, normalizado, AGORA)


@pytest.mark.parametrize(
    "autorizado, endereco, em",
    [
        (True, None, AGORA),
        (True, EMAIL, None),
        (True, None, None),
        (False, EMAIL, None),
        (False, None, AGORA),
        (False, EMAIL, AGORA),
    ],
    ids=[
        "flag_sem_endereco",
        "flag_sem_data",
        "flag_sem_nada",
        "sem_flag_com_endereco",
        "sem_flag_com_data",
        "sem_flag_com_os_dois",
    ],
)
def test_estado_incoerente_e_recusado(banco, vesper_id, autorizado, endereco, em):
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _autorizar(conexao, autorizado, endereco, em)
    assert CK_COERENCIA in str(erro.value)


@pytest.mark.parametrize(
    "autorizado, endereco, em", [(False, None, None), (True, EMAIL, AGORA)], ids=["sem", "com"]
)
def test_estados_coerentes_sao_aceitos(banco, vesper_id, autorizado, endereco, em):
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
        _autorizar(conexao, autorizado, endereco, em)
        assert _autorizacao(conexao) == (autorizado, endereco, em)


def test_downgrade_para_0003_remove_e_o_upgrade_volta_sem_autorizacao(banco, vesper_id, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    endereco = MARCADOR + "@example.com"
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
        _autorizar(conexao, True, endereco, AGORA)
    cfg = config_alembic(url_de_teste())

    command.downgrade(cfg, "0003")
    try:
        inspetor = sa.inspect(banco)
        colunas = {c["name"] for c in inspetor.get_columns("clientes")}
        assert set(AUTORIZACAO).isdisjoint(colunas)
        checks = {c["name"] for c in inspetor.get_check_constraints("clientes")}
        assert {CK_COERENCIA, CK_FORMATO}.isdisjoint(checks)
        assert _avisos(caplog) == ["migracao_0004_downgrade autorizacoes_email_removidas=1"]
    finally:
        command.upgrade(cfg, "head")

    with banco.connect() as conexao:
        assert compare_metadata(MigrationContext.configure(conexao), Base.metadata) == []
        assert _autorizacao(conexao) == (False, None, None)
    assert MARCADOR not in caplog.text
