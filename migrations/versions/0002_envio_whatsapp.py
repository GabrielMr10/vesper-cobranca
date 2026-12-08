"""Envio por WhatsApp: autorização em clientes e a tabela envios ("no máximo uma vez").

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "clientes",
        sa.Column("autorizado_whatsapp", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "clientes", sa.Column("autorizado_whatsapp_em", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        "ck_clientes_autorizacao_whatsapp",
        "clientes",
        "(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL) "
        "OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL)",
    )
    # Alvo da FK composta de envios: um envio só aponta para lembrete da mesma empresa.
    op.create_unique_constraint(
        "uq_lembretes_empresa_id", "lembretes_planejados", ["empresa_id", "id"]
    )
    op.create_table(
        "envios",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.BigInteger,
            sa.ForeignKey("empresas.id", name="fk_envios_empresa"),
            nullable=False,
        ),
        sa.Column("lembrete_id", sa.BigInteger, nullable=False),
        sa.Column("canal", sa.Text, nullable=False),
        sa.Column("modelo", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("motivo", sa.Text, nullable=True),
        sa.Column("id_provedor", sa.Text, nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("lembrete_id", name="uq_envios_lembrete"),
        sa.ForeignKeyConstraint(
            ["empresa_id", "lembrete_id"],
            ["lembretes_planejados.empresa_id", "lembretes_planejados.id"],
            name="fk_envios_lembrete_mesma_empresa",
        ),
        sa.CheckConstraint("canal IN ('whatsapp', 'email')", name="ck_envios_canal"),
        sa.CheckConstraint("status IN ('pendente', 'enviado', 'falhou')", name="ck_envios_status"),
        sa.CheckConstraint(
            "status <> 'enviado' OR id_provedor IS NOT NULL", name="ck_envios_enviado_tem_id"
        ),
        sa.CheckConstraint("status <> 'falhou' OR motivo IS NOT NULL", name="ck_envios_falhou_tem_motivo"),
    )


def downgrade() -> None:
    op.drop_table("envios")
    op.drop_constraint("uq_lembretes_empresa_id", "lembretes_planejados", type_="unique")
    op.drop_constraint("ck_clientes_autorizacao_whatsapp", "clientes", type_="check")
    op.drop_column("clientes", "autorizado_whatsapp_em")
    op.drop_column("clientes", "autorizado_whatsapp")
