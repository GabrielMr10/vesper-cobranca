"""Migração 0006: a coluna `tentativa` na linha do dia do agendador.

Continua uma linha por dia (a garantia de "só um roda"); a nova tentativa reescreve a linha e
soma 1. O CHECK limita a 4 (a primeira e mais 3). As linhas antigas ficam com 1. O downgrade
tira a coluna.
"""

from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.exc import IntegrityError

from tests.integracao.conftest import config_alembic, url_de_teste

AGORA = datetime(2026, 3, 10, 11, 5, tzinfo=timezone.utc)
DIA = date(2026, 3, 10)
CK_TENTATIVA = "ck_execucoes_agendadas_tentativa"


def _inserir(conexao, empresa_id: int, **extra) -> None:
    colunas = {"empresa_id": empresa_id, "tarefa": "planejar", "dia": DIA, "iniciada_em": AGORA, **extra}
    nomes = ", ".join(colunas)
    valores = ", ".join(f":{nome}" for nome in colunas)
    conexao.execute(sa.text(f"INSERT INTO execucoes_agendadas ({nomes}) VALUES ({valores})"), colunas)


def _tentativas(banco) -> list[int]:
    with banco.connect() as conexao:
        return list(conexao.execute(sa.text("SELECT tentativa FROM execucoes_agendadas ORDER BY id")).scalars())


def test_linha_nova_nasce_na_tentativa_1(banco, vesper_id):
    with banco.begin() as conexao:
        _inserir(conexao, vesper_id)
    assert _tentativas(banco) == [1]


@pytest.mark.parametrize("tentativa", [0, 5])
def test_tentativa_fora_de_1_a_4_e_recusada(banco, vesper_id, tentativa):
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _inserir(conexao, vesper_id, tentativa=tentativa)
    assert CK_TENTATIVA in str(erro.value)


@pytest.mark.parametrize("tentativa", [1, 4])
def test_tentativa_de_1_a_4_e_aceita(banco, vesper_id, tentativa):
    with banco.begin() as conexao:
        _inserir(conexao, vesper_id, tentativa=tentativa)
    assert _tentativas(banco) == [tentativa]


def test_downgrade_tira_a_coluna_e_o_upgrade_poe_1_nas_linhas_antigas(banco, vesper_id):
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "0005")
    try:
        with banco.begin() as conexao:
            colunas = set(
                conexao.execute(
                    sa.text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name = 'execucoes_agendadas'"
                    )
                ).scalars()
            )
            _inserir(conexao, vesper_id)
    finally:
        command.upgrade(cfg, "head")
    assert "tentativa" not in colunas
    assert _tentativas(banco) == [1]
