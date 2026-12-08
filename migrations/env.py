"""Ambiente do Alembic. Sem fileConfig: não reconfigura o logging de quem chamou."""

import os

from alembic import context

from vesper_cobranca.db.modelos import Base
from vesper_cobranca.db.sessao import criar_engine

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    url = config.get_main_option("sqlalchemy.url") or os.environ.get("VESPER_DATABASE_URL", "")
    if not url:
        raise RuntimeError("defina VESPER_DATABASE_URL para rodar as migrações")
    return url


def rodar_online() -> None:
    motor = criar_engine(_url())
    try:
        with motor.connect() as conexao:
            context.configure(connection=conexao, target_metadata=target_metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        motor.dispose()


if context.is_offline_mode():
    raise RuntimeError("modo offline não é suportado")
rodar_online()
