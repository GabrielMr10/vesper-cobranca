"""A empresa em uso. Só a Vesper existe (seed da migração); não há cadastro de empresas."""

import sqlalchemy as sa
from sqlalchemy.engine import Connection

EMPRESA_PADRAO = "vesper"


class EmpresaNaoEncontrada(Exception):
    pass


def obter_empresa_id(conexao: Connection, slug: str = EMPRESA_PADRAO) -> int:
    empresa_id = conexao.execute(
        sa.text("SELECT id FROM empresas WHERE slug = :slug"), {"slug": slug}
    ).scalar_one_or_none()
    if empresa_id is None:
        raise EmpresaNaoEncontrada(f"empresa '{slug}' não existe (a migração foi aplicada?)")
    return empresa_id
