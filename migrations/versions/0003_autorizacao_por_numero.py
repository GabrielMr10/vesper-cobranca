"""Autorização de WhatsApp presa ao número: clientes.autorizado_whatsapp_telefone e os CHECKs.

As autorizações anteriores não têm número: o upgrade as REVOGA (não deduz o número do telefone
atual) e informa a quantidade. O downgrade também revoga: sem o número, flag e data voltariam a
valer para o cliente, qualquer que fosse o celular. Os avisos trazem só a quantidade.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08
"""

import logging

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

log = logging.getLogger("vesper_cobranca.migracao")

_CK_COERENCIA = "ck_clientes_autorizacao_whatsapp"
_CK_FORMATO = "ck_clientes_autorizado_whatsapp_telefone_formato"
_COERENCIA_0002 = (
    "(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL) "
    "OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL)"
)
_COERENCIA_0003 = (
    "(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL "
    "AND autorizado_whatsapp_telefone IS NOT NULL) "
    "OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL "
    "AND autorizado_whatsapp_telefone IS NULL)"
)
_FORMATO = (
    "autorizado_whatsapp_telefone IS NULL "
    r"OR autorizado_whatsapp_telefone ~ '^\+55[1-9]{2}9[0-9]{8}$'"
)


def _revogar_todas() -> int:
    """Revoga toda autorização (flag e data; o número, se a coluna existir, sai junto depois)."""
    revogadas = op.get_bind().execute(
        sa.text(
            "UPDATE clientes SET autorizado_whatsapp = false, autorizado_whatsapp_em = NULL "
            "WHERE autorizado_whatsapp RETURNING id"
        )
    )
    return len(revogadas.all())


def upgrade() -> None:
    op.add_column("clientes", sa.Column("autorizado_whatsapp_telefone", sa.Text, nullable=True))
    revogadas = _revogar_todas()
    log.warning("migracao_0003 autorizacoes_whatsapp_revogadas=%d", revogadas)
    op.drop_constraint(_CK_COERENCIA, "clientes", type_="check")
    op.create_check_constraint(_CK_COERENCIA, "clientes", _COERENCIA_0003)
    op.create_check_constraint(_CK_FORMATO, "clientes", _FORMATO)


def downgrade() -> None:
    op.drop_constraint(_CK_FORMATO, "clientes", type_="check")
    op.drop_constraint(_CK_COERENCIA, "clientes", type_="check")
    revogadas = _revogar_todas()
    log.warning("migracao_0003_downgrade autorizacoes_whatsapp_revogadas=%d", revogadas)
    op.drop_column("clientes", "autorizado_whatsapp_telefone")
    op.create_check_constraint(_CK_COERENCIA, "clientes", _COERENCIA_0002)
