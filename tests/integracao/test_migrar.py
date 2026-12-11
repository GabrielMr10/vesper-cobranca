"""`vesper-cobranca migrar`: o passo à parte das migrações em produção (seção 4 da spec).

Roda como o dono: recusa o superusuário e o papel do sistema, falha se o papel do sistema não
existe, aplica as migrações, concede a lista medida, grava os limites do banco (parte 2a) e emite
`migracao_concluida`, `permissoes_aplicadas` e `limites_aplicados` no log JSON. Cada teste tem o
próprio banco, criado pelo `papeis.psql`.
"""

import io
import json
import logging

import pytest

from tests.integracao.conftest import url_de_teste
from tests.integracao.psql import banco_com_papeis
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_OK, CODIGO_USO, configurar_log, main
from vesper_cobranca.config import Modo


@pytest.fixture
def preparado():
    with banco_com_papeis(url_de_teste(), "migrar") as banco:
        yield banco


@pytest.fixture
def log_json():
    """O log em JSON num StringIO; no fim, sai e devolve os níveis."""
    raiz = logging.getLogger()
    httpx_log = logging.getLogger("httpx")
    niveis = (raiz.level, httpx_log.level)
    fluxo = io.StringIO()
    handler = configurar_log(fluxo, Modo.JSON)
    yield fluxo
    raiz.removeHandler(handler)
    raiz.setLevel(niveis[0])
    httpx_log.setLevel(niveis[1])


def _migrar(url: str, papel: str) -> tuple[int, list[str]]:
    saida = io.StringIO()
    codigo = main(
        ["migrar"],
        ambiente={"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": url},
        saida=saida,
        papel_do_sistema=papel,
    )
    return codigo, [json.loads(linha)["mensagem"] for linha in saida.getvalue().splitlines()]


def _eventos(fluxo: io.StringIO) -> list[str]:
    return [json.loads(linha)["evento"] for linha in fluxo.getvalue().splitlines()]


def _migrado(preparado) -> str | None:
    with preparado.conectar("super") as conexao:
        if conexao.execute("SELECT to_regclass('public.alembic_version')").fetchone()[0] is None:
            return None
        return conexao.execute("SELECT version_num FROM alembic_version").fetchone()[0]


def _pode(preparado, tabela: str, privilegio: str) -> bool:
    with preparado.conectar("super") as conexao:
        return conexao.execute(
            "SELECT has_table_privilege(%s, %s, %s)", (preparado.sistema, f"public.{tabela}", privilegio)
        ).fetchone()[0]


def test_migrar_aplica_e_concede(preparado, log_json):
    codigo, mensagens = _migrar(preparado.url_dono, preparado.sistema)
    assert codigo == CODIGO_OK
    eventos = _eventos(log_json)
    assert "migracao_concluida" in eventos
    assert eventos.index("migracao_concluida") < eventos.index("permissoes_aplicadas")
    assert "limites_aplicados" in eventos
    assert eventos.index("permissoes_aplicadas") < eventos.index("limites_aplicados")
    revisao = _migrado(preparado)
    assert revisao is not None
    assert mensagens == [
        f"Migrações aplicadas até {revisao}; permissões do papel {preparado.sistema} concedidas; "
        "limites do banco aplicados"
    ]
    assert _pode(preparado, "empresas", "SELECT")
    assert not _pode(preparado, "empresas", "INSERT")
    assert _pode(preparado, "envios", "UPDATE")
    assert not _pode(preparado, "envios", "DELETE")


def test_migrar_recusa_superusuario(preparado):
    codigo, mensagens = _migrar(preparado.url_super, preparado.sistema)
    assert codigo == CODIGO_USO
    assert _migrado(preparado) is None
    assert mensagens == ["migrar recusado: rode como o dono (VESPER_DONO_URL), não como superusuário. Nada foi migrado"]


def test_migrar_recusa_o_papel_do_sistema(preparado):
    codigo, mensagens = _migrar(preparado.url_sistema, preparado.sistema)
    assert codigo == CODIGO_USO
    assert _migrado(preparado) is None
    assert mensagens == [
        "migrar recusado: rode como o dono (VESPER_DONO_URL), não como o papel do sistema. Nada foi migrado"
    ]


def test_migrar_falha_sem_o_papel_do_sistema(preparado):
    codigo, mensagens = _migrar(preparado.url_dono, "vesper_sistema_que_nao_existe")
    assert codigo == CODIGO_FALHA
    assert _migrado(preparado) is None
    assert mensagens == [
        "O papel do sistema vesper_sistema_que_nao_existe não existe no banco: confira o init do "
        "Postgres. Nada foi migrado"
    ]


def test_migrar_e_idempotente(preparado):
    assert _migrar(preparado.url_dono, preparado.sistema)[0] == CODIGO_OK
    revisao = _migrado(preparado)
    assert _migrar(preparado.url_dono, preparado.sistema)[0] == CODIGO_OK
    assert _migrado(preparado) == revisao
    assert _pode(preparado, "clientes", "INSERT")
    assert not _pode(preparado, "clientes", "DELETE")


def test_migrar_com_login_recusado_aponta_o_init_do_postgres():
    """Um init do Postgres que falha no primeiro deploy deixa a pasta de dados criada e o banco sem
    o papel dono, e o init não roda de novo. O psycopg não dá o SQLSTATE da recusa do login (medido),
    então a mensagem do banco indisponível aponta também o init e o passo do runbook."""
    url = url_de_teste().replace("://vesper:vesper@", "://vesper_dono_sem_init:qualquer@")
    codigo, mensagens = _migrar(url, "vesper_sistema")
    assert codigo == CODIGO_FALHA
    assert len(mensagens) == 1
    assert "login recusado" in mensagens[0]
    assert "init do Postgres" in mensagens[0]
    assert "runbook" in mensagens[0]


def test_migrar_sem_banco_falha_com_1():
    codigo, mensagens = _migrar("postgresql+psycopg://x:y@127.0.0.1:9/x", "vesper_sistema")
    assert codigo == CODIGO_FALHA
    assert mensagens == [
        "Banco de dados indisponível ou login recusado: confira VESPER_DATABASE_URL e se o Postgres está no "
        "ar. No primeiro deploy, confira o init do Postgres (runbook da produção, passo 9)"
    ]
