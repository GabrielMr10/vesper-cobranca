"""Conexão com o banco nunca fica pendurada: há timeout de conexão (falha fechada e rápida)."""

import socket
import time

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from vesper_cobranca.db.sessao import criar_engine


def test_conexao_com_servidor_mudo_falha_por_timeout():
    # Um socket que aceita o TCP (backlog do sistema) mas nunca responde ao protocolo do Postgres.
    servidor_mudo = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    servidor_mudo.bind(("127.0.0.1", 0))
    servidor_mudo.listen(1)
    porta = servidor_mudo.getsockname()[1]
    try:
        motor = criar_engine(f"postgresql+psycopg://u:p@127.0.0.1:{porta}/x_teste", timeout_conexao_s=1)
        inicio = time.monotonic()
        with pytest.raises(OperationalError):
            with motor.connect() as conexao:
                conexao.execute(sa.text("SELECT 1"))
        assert time.monotonic() - inicio < 10
    finally:
        servidor_mudo.close()


def test_engine_esconde_parametros_sql_nas_mensagens_de_erro():
    # Revisão final I2: parâmetros (nomes, e-mails, telefones) não podem ir para tracebacks/logs.
    assert criar_engine("postgresql+psycopg://u:p@127.0.0.1:1/x_teste").hide_parameters is True
