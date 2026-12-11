"""Migração 0005: `execucoes_agendadas`, a linha de cada dia do agendador.

A linha única (empresa, tarefa, dia) é a garantia de "uma vez por dia"; o CHECK do término exige
hora e código juntos; a tarefa só pode ser `planejar`. O downgrade remove a tabela.
"""

from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.exc import IntegrityError

from tests.integracao.conftest import config_alembic, url_de_teste

AGORA = datetime(2026, 3, 10, 11, 5, tzinfo=timezone.utc)
DIA = date(2026, 3, 10)
UQ = "uq_execucoes_agendadas_dia"
CK_TERMINO = "ck_execucoes_agendadas_termino"
CK_TAREFA = "ck_execucoes_agendadas_tarefa"


def _inserir(conexao, empresa_id: int, *, tarefa="planejar", dia=DIA, terminada_em=None, codigo=None):
    conexao.execute(
        sa.text(
            "INSERT INTO execucoes_agendadas (empresa_id, tarefa, dia, iniciada_em, terminada_em, codigo) "
            "VALUES (:e, :t, :d, :i, :f, :c)"
        ),
        {"e": empresa_id, "t": tarefa, "d": dia, "i": AGORA, "f": terminada_em, "c": codigo},
    )


def _recusado_por(banco, restricao: str, **linha) -> bool:
    with banco.connect() as conexao:
        empresa_id = conexao.execute(sa.text("SELECT id FROM empresas WHERE slug = 'vesper'")).scalar_one()
    with pytest.raises(IntegrityError) as erro, banco.begin() as conexao:
        _inserir(conexao, empresa_id, **linha)
    return restricao in str(erro.value)


def test_linha_unica_recusa_o_segundo_do_mesmo_dia(banco, vesper_id):
    with banco.begin() as conexao:
        _inserir(conexao, vesper_id)
    assert _recusado_por(banco, UQ) is True


def test_outro_dia_e_outra_empresa_sao_aceitos(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        _inserir(conexao, vesper_id)
        _inserir(conexao, vesper_id, dia=date(2026, 3, 11))
        _inserir(conexao, outra_empresa_id)
        total = conexao.execute(sa.text("SELECT count(*) FROM execucoes_agendadas")).scalar_one()
    assert total == 3


def test_termino_sem_codigo_e_recusado(banco, vesper_id):
    assert _recusado_por(banco, CK_TERMINO, terminada_em=AGORA) is True


def test_codigo_sem_termino_e_recusado(banco, vesper_id):
    assert _recusado_por(banco, CK_TERMINO, codigo=0) is True


def test_termino_com_codigo_e_aceito(banco, vesper_id):
    with banco.begin() as conexao:
        _inserir(conexao, vesper_id, terminada_em=AGORA, codigo=1)


def test_tarefa_fora_da_lista_e_recusada(banco, vesper_id):
    assert _recusado_por(banco, CK_TAREFA, tarefa="enviar") is True


def test_downgrade_remove_a_tabela_e_o_upgrade_volta(banco):
    cfg = config_alembic(url_de_teste())
    command.downgrade(cfg, "0004")
    try:
        with banco.connect() as conexao:
            depois_do_downgrade = conexao.execute(sa.text("SELECT to_regclass('public.execucoes_agendadas')")).scalar()
    finally:
        command.upgrade(cfg, "head")
    with banco.connect() as conexao:
        depois_do_upgrade = conexao.execute(sa.text("SELECT to_regclass('public.execucoes_agendadas')")).scalar()
    assert depois_do_downgrade is None
    assert depois_do_upgrade == "execucoes_agendadas"
