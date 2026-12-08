"""Esquema inicial: empresas (seed Vesper), clientes, cobrancas, lembretes_planejados.

Revision ID: 0001
Revises:
Create Date: 2026-12-08
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "empresas",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("slug", sa.Text, nullable=False),
        sa.Column("nome", sa.Text, nullable=False),
        sa.UniqueConstraint("slug", name="uq_empresas_slug"),
    )
    op.execute("INSERT INTO empresas (slug, nome) VALUES ('vesper', 'Vesper')")

    op.create_table(
        "clientes",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.BigInteger,
            sa.ForeignKey("empresas.id", name="fk_clientes_empresa"),
            nullable=False,
        ),
        sa.Column("asaas_id", sa.Text, nullable=False),
        sa.Column("nome", sa.Text, nullable=False),
        sa.Column("telefone", sa.Text, nullable=True),
        sa.Column("email", sa.Text, nullable=True),
        sa.Column("optout_whatsapp", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("optout_email", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("empresa_id", "asaas_id", name="uq_clientes_empresa_asaas"),
        sa.UniqueConstraint("empresa_id", "id", name="uq_clientes_empresa_id"),
    )

    op.create_table(
        "cobrancas",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.BigInteger,
            sa.ForeignKey("empresas.id", name="fk_cobrancas_empresa"),
            nullable=False,
        ),
        sa.Column("asaas_id", sa.Text, nullable=False),
        sa.Column("cliente_id", sa.BigInteger, nullable=False),
        sa.Column("valor_centavos", sa.BigInteger, nullable=False),
        sa.Column("vencimento", sa.Date, nullable=False),
        sa.Column("status_asaas", sa.Text, nullable=True),
        sa.Column("status_interno", sa.Text, nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("empresa_id", "asaas_id", name="uq_cobrancas_empresa_asaas"),
        sa.UniqueConstraint("empresa_id", "id", name="uq_cobrancas_empresa_id"),
        sa.ForeignKeyConstraint(
            ["empresa_id", "cliente_id"],
            ["clientes.empresa_id", "clientes.id"],
            name="fk_cobrancas_cliente_mesma_empresa",
        ),
        sa.CheckConstraint("valor_centavos > 0", name="ck_cobrancas_valor_positivo"),
        sa.CheckConstraint(
            "status_interno IN ('em_aberto', 'vencida', 'paga', 'cancelada', 'bloqueada')",
            name="ck_cobrancas_status_interno",
        ),
    )

    op.create_table(
        "lembretes_planejados",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.BigInteger,
            sa.ForeignKey("empresas.id", name="fk_lembretes_empresa"),
            nullable=False,
        ),
        sa.Column("cobranca_id", sa.BigInteger, nullable=False),
        sa.Column("etapa", sa.Text, nullable=False),
        sa.Column("canal", sa.Text, nullable=False),
        sa.Column("data_planejada", sa.Date, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "cobranca_id", "etapa", "canal", name="uq_lembrete_cobranca_etapa_canal"
        ),
        sa.ForeignKeyConstraint(
            ["empresa_id", "cobranca_id"],
            ["cobrancas.empresa_id", "cobrancas.id"],
            name="fk_lembretes_cobranca_mesma_empresa",
        ),
        sa.CheckConstraint("etapa IN ('D-3', 'D0', 'D+3')", name="ck_lembretes_etapa"),
        sa.CheckConstraint("canal IN ('whatsapp', 'email')", name="ck_lembretes_canal"),
        sa.CheckConstraint("status IN ('planejado', 'cancelado')", name="ck_lembretes_status"),
    )
    op.create_index(
        "ix_lembretes_empresa_data", "lembretes_planejados", ["empresa_id", "data_planejada"]
    )


def downgrade() -> None:
    op.drop_index("ix_lembretes_empresa_data", table_name="lembretes_planejados")
    op.drop_table("lembretes_planejados")
    op.drop_table("cobrancas")
    op.drop_table("clientes")
    op.drop_table("empresas")
