"""Espera, nos testes de concorrência, até uma sessão do banco de teste ficar parada numa trava."""

import time

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine


def esperar_alguem_bloqueado(banco: Engine, limite: float = 15.0) -> None:
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        with banco.connect() as conexao:
            bloqueados = conexao.execute(
                sa.text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar_one()
        if bloqueados:
            return
        time.sleep(0.05)
    pytest.fail("ninguém chegou a esperar a trava da linha do dia")
