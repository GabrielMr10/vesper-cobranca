"""Papéis de produção (seção 4 da spec): o `papeis.psql` real num banco próprio de teste.

O dono roda o `migrar` pelo `main`, como em produção. Depois, como o sistema, cada operação fora
da lista medida tem de ser recusada pelo Postgres. O teste converte a exceção no nome do tipo e o
compara com o esperado: a falha vira `AssertionError` com o nome, nunca com a senha.
"""

import io
from collections.abc import Callable

import psycopg
import pytest
from psycopg import sql

from tests.integracao.conftest import url_de_teste
from tests.integracao.psql import BancoComPapeis, banco_com_papeis
from vesper_cobranca.cli import CODIGO_OK, main
from vesper_cobranca.db.permissoes import PERMISSOES

NEGADO = "InsufficientPrivilege"
SEM_CONEXAO = "OperationalError"
PRIVILEGIOS_DE_TABELA = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


@pytest.fixture(scope="module")
def papeis() -> BancoComPapeis:
    with banco_com_papeis(url_de_teste(), "papeis") as preparado:
        codigo = main(
            ["migrar"],
            ambiente={"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": preparado.url_dono},
            saida=io.StringIO(),
            papel_do_sistema=preparado.sistema,
        )
        assert codigo == CODIGO_OK
        with preparado.conectar("dono") as conexao:
            conexao.execute("CREATE SCHEMA outro")
            conexao.execute("CREATE TABLE outro.guardada (i integer)")
        yield preparado


def _tipo_do_erro(acao: Callable[[], object]) -> str:
    try:
        acao()
    except psycopg.Error as erro:
        return type(erro).__name__
    return "nenhum erro"


def _como_sistema(papeis: BancoComPapeis, comando: sql.Composable | str) -> str:
    def rodar() -> None:
        with papeis.conectar("sistema") as conexao:
            conexao.execute(comando)

    return _tipo_do_erro(rodar)


CASOS = {
    "create-table": "CREATE TABLE intrusa (i integer)",
    "create-temp-table": "CREATE TEMP TABLE intrusa (i integer)",
    "create-schema": "CREATE SCHEMA intruso",
    "create-function": "CREATE FUNCTION intrusa() RETURNS integer LANGUAGE sql AS 'SELECT 1'",
    "alter-table": "ALTER TABLE clientes ADD COLUMN intrusa integer",
    "drop-table": "DROP TABLE envios",
    "truncate": "TRUNCATE envios",
    "delete": "DELETE FROM envios",
    "alembic-version": "SELECT * FROM alembic_version",
    "esquema-outro": "SELECT * FROM outro.guardada",
}


@pytest.mark.parametrize("caso", list(CASOS))
def test_o_sistema_nao_consegue(papeis, caso):
    assert _como_sistema(papeis, CASOS[caso]) == NEGADO


def test_o_sistema_nao_vira_o_dono(papeis):
    assert _como_sistema(papeis, sql.SQL("SET ROLE {}").format(sql.Identifier(papeis.dono))) == NEGADO


def test_o_sistema_nao_conecta_ao_banco_postgres(papeis):
    assert _tipo_do_erro(lambda: papeis.conectar("sistema", banco="postgres").close()) == SEM_CONEXAO


def test_o_sistema_tem_exatamente_a_lista(papeis):
    with papeis.conectar("super") as conexao:
        tabelas = conexao.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        ).fetchall()
        concedidos = {
            (tabela, privilegio)
            for (tabela,) in tabelas
            for privilegio in PRIVILEGIOS_DE_TABELA
            if conexao.execute(
                "SELECT has_table_privilege(%s, %s, %s)", (papeis.sistema, f"public.{tabela}", privilegio)
            ).fetchone()[0]
        }
    assert concedidos == {(tabela, privilegio) for tabela, lista in PERMISSOES.items() for privilegio in lista}


def test_o_sistema_le_cada_tabela_da_lista(papeis):
    with papeis.conectar("sistema") as conexao:
        for tabela in PERMISSOES:
            conexao.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela)))


def test_o_sistema_entra_com_a_senha_do_verificador(papeis):
    with papeis.conectar("sistema") as conexao:
        assert conexao.execute("SELECT current_user").fetchone()[0] == papeis.sistema
    with papeis.conectar("super") as conexao:
        guardado = conexao.execute(
            "SELECT rolpassword FROM pg_authid WHERE rolname = %s", (papeis.sistema,)
        ).fetchone()[0]
    # O Postgres guardou o verificador como veio (sem refazer a conta com a senha).
    assert guardado == papeis.verificador_sistema
    assert _tipo_do_erro(lambda: papeis.conectar("sistema", senha="0" * 64).close()) == SEM_CONEXAO


def test_o_dono_nao_e_superusuario(papeis):
    with papeis.conectar("super") as conexao:
        atributos = conexao.execute(
            "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname IN (%s, %s) ORDER BY rolname",
            (papeis.dono, papeis.sistema),
        ).fetchall()
        dono_do_banco = conexao.execute(
            "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s", (papeis.banco,)
        ).fetchone()[0]
    assert atributos == [
        (papeis.dono, False, False, False, False, False),
        (papeis.sistema, False, False, False, False, False),
    ]
    assert dono_do_banco == papeis.dono


def test_papeis_recusa_verificador_que_nao_e_scram():
    with pytest.raises(psycopg.errors.InvalidTextRepresentation) as erro:
        with banco_com_papeis(url_de_teste(), "papeis_recusa", verificador_dono="senha-pura"):
            pass
    assert "não é SCRAM-SHA-256" in str(erro.value)
