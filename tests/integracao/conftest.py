"""Fixtures de banco (Postgres real: Docker local ou service container no CI).

Quem prepara e confere os dados é o superusuário de teste (`engine`, `banco`). Quem roda o código
pelo `main` (`url_banco`) é o papel `vesper_sistema_teste`, com exatamente as permissões de
`aplicar_permissoes`: a suíte inteira mede que a lista de produção basta.
"""

import os
import secrets
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from vesper_cobranca.db.empresa import obter_empresa_id
from vesper_cobranca.db.permissoes import aplicar_permissoes
from vesper_cobranca.db.sessao import criar_engine

RAIZ = Path(__file__).resolve().parents[2]
URL_PADRAO = "postgresql+psycopg://vesper:vesper@127.0.0.1:5434/vesper_teste"
PAPEL_DO_SISTEMA_DE_TESTE = "vesper_sistema_teste"


def url_de_teste() -> str:
    return os.environ.get("VESPER_TEST_DATABASE_URL", URL_PADRAO)


def config_alembic(url: str) -> Config:
    cfg = Config(str(RAIZ / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = url_de_teste()
    nome_do_banco = sa.engine.make_url(url).database or ""
    if not nome_do_banco.endswith("_teste"):
        pytest.exit(
            f"recusando apagar o banco '{nome_do_banco}': os testes só usam bancos terminados em _teste",
            returncode=2,
        )
    motor = criar_engine(url)
    with motor.begin() as conexao:
        conexao.execute(sa.text("DROP SCHEMA public CASCADE"))
        conexao.execute(sa.text("CREATE SCHEMA public"))
    command.upgrade(config_alembic(url), "head")
    yield motor
    motor.dispose()


@pytest.fixture(scope="session")
def url_do_sistema(engine: Engine) -> str:
    """O papel do sistema de teste com senha nova a cada sessão, CONNECT no banco de teste e USAGE
    no `public` recriado. As permissões das tabelas vêm no `url_banco`, a cada teste."""
    senha = f"{secrets.randbits(256):064x}"  # só hexadecimal: entra no SQL sem escape
    papel = PAPEL_DO_SISTEMA_DE_TESTE
    url = sa.engine.make_url(url_de_teste())
    with engine.begin() as conexao:
        existe = conexao.execute(sa.text("SELECT count(*) FROM pg_roles WHERE rolname = :p"), {"p": papel}).scalar_one()
        acao = "ALTER" if existe else "CREATE"
        conexao.exec_driver_sql(
            f'{acao} ROLE "{papel}" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD \'{senha}\''
        )
        conexao.exec_driver_sql(f'GRANT CONNECT ON DATABASE "{url.database}" TO "{papel}"')
        conexao.exec_driver_sql(f'GRANT USAGE ON SCHEMA public TO "{papel}"')
    return url.set(username=papel, password=senha).render_as_string(hide_password=False)


@pytest.fixture
def banco(engine: Engine) -> Engine:
    with engine.begin() as conexao:
        conexao.execute(
            sa.text(
                "TRUNCATE execucoes_agendadas, envios, lembretes_planejados, cobrancas, clientes "
                "RESTART IDENTITY CASCADE"
            )
        )
        conexao.execute(sa.text("DELETE FROM empresas WHERE slug <> 'vesper'"))
    return engine


@pytest.fixture
def vesper_id(banco: Engine) -> int:
    with banco.connect() as conexao:
        return obter_empresa_id(conexao)


@pytest.fixture
def outra_empresa_id(banco: Engine) -> int:
    with banco.begin() as conexao:
        return conexao.execute(
            sa.text("INSERT INTO empresas (slug, nome) VALUES ('outra-teste', 'Outra (teste)') RETURNING id")
        ).scalar_one()


@pytest.fixture
def url_banco(banco: Engine, url_do_sistema: str) -> str:
    """URL do banco de teste já limpo, para quem abre o próprio engine (o comando): o papel do
    sistema de teste, com só as permissões medidas.

    As permissões são reaplicadas a cada teste: os testes de migração fazem downgrade e upgrade,
    e uma tabela recriada nasce sem as concessões."""
    with banco.begin() as conexao:
        aplicar_permissoes(conexao, PAPEL_DO_SISTEMA_DE_TESTE)
    return url_do_sistema


@pytest.fixture
def sem_empresa_vesper(banco: Engine) -> Iterator[None]:
    """Apaga o seed da Vesper durante o teste e o recoloca ao final, mesmo se o teste falhar."""
    with banco.begin() as conexao:
        conexao.execute(sa.text("DELETE FROM empresas WHERE slug = 'vesper'"))
    try:
        yield
    finally:
        with banco.begin() as conexao:
            conexao.execute(sa.text("INSERT INTO empresas (slug, nome) VALUES ('vesper', 'Vesper')"))
