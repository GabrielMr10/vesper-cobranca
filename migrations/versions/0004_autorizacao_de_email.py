r"""Autorização de e-mail presa ao endereço: três colunas em clientes e dois CHECKs.

As colunas são novas: o upgrade não tem autorização antiga a revogar, e todo cliente começa não
autorizado. O CHECK de formato aceita só a forma normalizada de `endereco_email` (domínio em
minúsculas, nenhum rótulo `xn--`). O downgrade remove as colunas e informa só a quantidade de
autorizações removidas, nunca o endereço.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09
"""

import logging

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

log = logging.getLogger("vesper_cobranca.migracao")

_CK_COERENCIA = "ck_clientes_autorizacao_email"
_CK_FORMATO = "ck_clientes_autorizado_email_endereco_formato"
_COERENCIA = (
    "(autorizado_email AND autorizado_email_em IS NOT NULL "
    "AND autorizado_email_endereco IS NOT NULL) "
    "OR (NOT autorizado_email AND autorizado_email_em IS NULL "
    "AND autorizado_email_endereco IS NULL)"
)
_FORMATO = (
    "autorizado_email_endereco IS NULL OR ("
    "char_length(autorizado_email_endereco) <= 254 "
    "AND char_length(split_part(autorizado_email_endereco, '@', 1)) <= 64 "
    r"AND autorizado_email_endereco ~ '^[A-Za-z0-9_+-]+(\.[A-Za-z0-9_+-]+)*"
    r"@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$' "
    r"AND split_part(autorizado_email_endereco, '@', 2) !~ '(^|\.)xn--')"
)


def upgrade() -> None:
    op.add_column(
        "clientes",
        sa.Column("autorizado_email", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column("clientes", sa.Column("autorizado_email_em", sa.DateTime(timezone=True), nullable=True))
    op.add_column("clientes", sa.Column("autorizado_email_endereco", sa.Text, nullable=True))
    op.create_check_constraint(_CK_COERENCIA, "clientes", _COERENCIA)
    op.create_check_constraint(_CK_FORMATO, "clientes", _FORMATO)


def downgrade() -> None:
    removidas = op.get_bind().execute(
        sa.text("SELECT count(*) FROM clientes WHERE autorizado_email")
    ).scalar_one()
    log.warning("migracao_0004_downgrade autorizacoes_email_removidas=%d", removidas)
    op.drop_constraint(_CK_FORMATO, "clientes", type_="check")
    op.drop_constraint(_CK_COERENCIA, "clientes", type_="check")
    op.drop_column("clientes", "autorizado_email_endereco")
    op.drop_column("clientes", "autorizado_email_em")
    op.drop_column("clientes", "autorizado_email")
