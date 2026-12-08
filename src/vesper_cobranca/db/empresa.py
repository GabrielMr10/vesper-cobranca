"""A empresa em uso. Só a Vesper existe (seed da migração); não há cadastro de empresas."""

import sqlalchemy as sa
from psycopg import errors as erros_pg
from sqlalchemy.engine import Connection
from sqlalchemy.exc import ProgrammingError

EMPRESA_PADRAO = "vesper"


class EmpresaNaoEncontrada(Exception):
    pass


def obter_empresa_id(conexao: Connection, slug: str = EMPRESA_PADRAO) -> int:
    try:
        empresa_id = conexao.execute(
            sa.text("SELECT id FROM empresas WHERE slug = :slug"), {"slug": slug}
        ).scalar_one_or_none()
    except ProgrammingError as erro:
        if isinstance(erro.orig, erros_pg.UndefinedTable):
            raise EmpresaNaoEncontrada(
                "a tabela 'empresas' não existe: aplique as migrações (alembic upgrade head)"
            ) from None
        raise
    if empresa_id is None:
        raise EmpresaNaoEncontrada(f"empresa '{slug}' não existe (a migração foi aplicada?)")
    return empresa_id
