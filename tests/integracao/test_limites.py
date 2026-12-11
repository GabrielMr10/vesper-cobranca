"""Limites do banco (spec da parte 2a, seção 2): o `migrar` real num banco próprio de teste.

O dono roda o `migrar` pelo `main`, como em produção, e o `ALTER DATABASE` vale para esse banco,
que é apagado no fim: o banco dos outros testes não muda. A falha de cada caso vira
`AssertionError` com o nome do tipo do erro, nunca com a senha.
"""

import io
import threading
import time
from collections.abc import Callable

import psycopg
import pytest

from tests.integracao.conftest import url_de_teste
from tests.integracao.psql import BancoComPapeis, banco_com_papeis
from vesper_cobranca.cli import CODIGO_OK, main

ESPERADOS = {
    "idle_in_transaction_session_timeout": "60000",
    "lock_timeout": "5000",
    "statement_timeout": "30000",
}


def _migrar(papeis: BancoComPapeis) -> int:
    return main(
        ["migrar"],
        ambiente={"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": papeis.url_dono},
        saida=io.StringIO(),
        papel_do_sistema=papeis.sistema,
    )


@pytest.fixture(scope="module")
def papeis():
    with banco_com_papeis(url_de_teste(), "limites") as preparado:
        codigo = _migrar(preparado)
        assert codigo == CODIGO_OK
        yield preparado


def _tipo_do_erro(acao: Callable[[], object]) -> str:
    try:
        acao()
    except psycopg.Error as erro:
        return type(erro).__name__
    return "nenhum erro"


def test_o_sistema_abre_a_sessao_com_os_tres_limites(papeis):
    with papeis.conectar("sistema") as conexao:
        lidos = dict(
            conexao.execute(
                "SELECT name, setting FROM pg_settings WHERE name = ANY(%s)", (list(ESPERADOS),)
            ).fetchall()
        )
    assert lidos == ESPERADOS


def test_consulta_do_sistema_presa_num_lock_e_cortada(papeis):
    def contar() -> None:
        with papeis.conectar("sistema") as conexao:
            conexao.execute("SELECT count(*) FROM clientes")

    quem_trava = papeis.conectar("super")
    quem_trava.autocommit = False
    rede = threading.Timer(20, quem_trava.rollback)  # sem o lock_timeout, a trava cai aos 20 s
    try:
        quem_trava.execute("LOCK TABLE clientes IN ACCESS EXCLUSIVE MODE")
        rede.start()
        comeco = time.monotonic()
        tipo = _tipo_do_erro(contar)
        demorou = time.monotonic() - comeco
    finally:
        rede.cancel()
        quem_trava.rollback()
        quem_trava.close()
    assert tipo == "LockNotAvailable"
    assert 4 < demorou < 15


def test_migrar_de_novo_nao_duplica_os_limites(papeis):
    codigo = _migrar(papeis)
    assert codigo == CODIGO_OK
    with papeis.conectar("super") as conexao:
        gravados = conexao.execute(
            "SELECT s.setconfig FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase "
            "WHERE d.datname = current_database() AND s.setrole = 0"
        ).fetchall()
    assert [sorted(linha[0]) for linha in gravados] == [
        ["idle_in_transaction_session_timeout=60s", "lock_timeout=5s", "statement_timeout=30s"]
    ]
