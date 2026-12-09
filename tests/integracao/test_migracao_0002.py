"""Migração 0002: autorização de WhatsApp em clientes e a tabela envios (com downgrade)."""

from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import IntegrityError

from tests.integracao.conftest import config_alembic, url_de_teste
from tests.integracao.test_migracao import _cliente, _cobranca, _lembrete
from vesper_cobranca.db.modelos import Base

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)


def _envio(conexao, empresa_id, lembrete_id, status="pendente", motivo=None, id_provedor=None) -> int:
    return conexao.execute(
        sa.text(
            "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, motivo, id_provedor, "
            "criado_em, atualizado_em) "
            "VALUES (:e, :l, 'whatsapp', 'vesper_vencimento_hoje', :s, :m, :i, :t, :t) RETURNING id"
        ),
        {"e": empresa_id, "l": lembrete_id, "s": status, "m": motivo, "i": id_provedor, "t": AGORA},
    ).scalar_one()


def _lembrete_da_vesper(conexao, vesper_id) -> int:
    cliente = _cliente(conexao, vesper_id)
    cobranca = _cobranca(conexao, vesper_id, cliente)
    return _lembrete(conexao, vesper_id, cobranca, canal="whatsapp")


def test_autorizacao_nasce_falsa_e_sem_data(banco, vesper_id):
    with banco.begin() as conexao:
        _cliente(conexao, vesper_id)
        linha = conexao.execute(
            sa.text("SELECT autorizado_whatsapp, autorizado_whatsapp_em FROM clientes")
        ).one()
    assert tuple(linha) == (False, None)


@pytest.mark.parametrize("autorizado, em", [(True, None), (False, AGORA)])
def test_autorizacao_incoerente_e_recusada(banco, vesper_id, autorizado, em):
    with pytest.raises(IntegrityError), banco.begin() as conexao:
        cliente = _cliente(conexao, vesper_id)
        conexao.execute(
            sa.text(
                "UPDATE clientes SET autorizado_whatsapp = :a, autorizado_whatsapp_em = :em WHERE id = :c"
            ),
            {"a": autorizado, "em": em, "c": cliente},
        )


def test_um_envio_por_lembrete(banco, vesper_id):
    with banco.begin() as conexao:
        lembrete = _lembrete_da_vesper(conexao, vesper_id)
        _envio(conexao, vesper_id, lembrete)
    with pytest.raises(IntegrityError), banco.begin() as conexao:
        _envio(conexao, vesper_id, lembrete)


def test_envio_nao_aponta_para_lembrete_de_outra_empresa(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        lembrete_da_vesper = _lembrete_da_vesper(conexao, vesper_id)
    with pytest.raises(IntegrityError), banco.begin() as conexao:
        _envio(conexao, outra_empresa_id, lembrete_da_vesper)


@pytest.mark.parametrize(
    "status, motivo, id_provedor",
    [("xyz", None, None), ("enviado", None, None), ("falhou", None, None)],
)
def test_status_e_coerencia_do_envio(banco, vesper_id, status, motivo, id_provedor):
    with banco.begin() as conexao:
        lembrete = _lembrete_da_vesper(conexao, vesper_id)
    with pytest.raises(IntegrityError), banco.begin() as conexao:
        _envio(conexao, vesper_id, lembrete, status=status, motivo=motivo, id_provedor=id_provedor)


def test_envio_coerente_e_aceito(banco, vesper_id):
    with banco.begin() as conexao:
        lembrete = _lembrete_da_vesper(conexao, vesper_id)
        _envio(conexao, vesper_id, lembrete, status="enviado", id_provedor="falso-1")
    with banco.connect() as conexao:
        assert conexao.execute(sa.text("SELECT status, id_provedor FROM envios")).one() == (
            "enviado",
            "falso-1",
        )


def test_downgrade_para_0001_e_upgrade_de_volta(banco):
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "0001")
    try:
        inspetor = sa.inspect(banco)
        assert "envios" not in inspetor.get_table_names()
        colunas = {c["name"] for c in inspetor.get_columns("clientes")}
        assert {"autorizado_whatsapp", "autorizado_whatsapp_em"}.isdisjoint(colunas)
        unicas = {u["name"] for u in inspetor.get_unique_constraints("lembretes_planejados")}
        assert "uq_lembretes_empresa_id" not in unicas
        checks = {c["name"] for c in inspetor.get_check_constraints("clientes")}
        assert "ck_clientes_autorizacao_whatsapp" not in checks
    finally:
        command.upgrade(cfg, "head")
    with banco.connect() as conexao:
        assert compare_metadata(MigrationContext.configure(conexao), Base.metadata) == []
        assert "envios" in sa.inspect(conexao).get_table_names()
