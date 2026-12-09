"""Fixtures de banco (Postgres real: Docker local ou service container no CI)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from vesper_cobranca.db.empresa import obter_empresa_id
from vesper_cobranca.db.sessao import criar_engine

RAIZ = Path(__file__).resolve().parents[2]
URL_PADRAO = "postgresql+psycopg://vesper:vesper@127.0.0.1:5434/vesper_teste"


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


@pytest.fixture
def banco(engine: Engine) -> Engine:
    with engine.begin() as conexao:
        conexao.execute(
            sa.text("TRUNCATE envios, lembretes_planejados, cobrancas, clientes RESTART IDENTITY CASCADE")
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
def url_banco(banco: Engine) -> str:
    """URL do banco de teste já limpo, para quem abre o próprio engine (o comando)."""
    return url_de_teste()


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
