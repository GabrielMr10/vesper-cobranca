"""A linha de cada dia do agendador: `execucoes_agendadas`.

"Uma vez por dia" é garantia do banco: o agendador reserva a linha (única por empresa, tarefa e
dia de São Paulo) antes de chamar o `planejar`, e grava o fim na mesma linha, com a hora e o
código de saída. O CHECK exige os dois juntos. O downgrade remove a tabela.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "execucoes_agendadas",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column(
            "empresa_id",
            sa.BigInteger,
            sa.ForeignKey("empresas.id", name="fk_execucoes_agendadas_empresa"),
            nullable=False,
        ),
        sa.Column("tarefa", sa.Text, nullable=False),
        sa.Column("dia", sa.Date, nullable=False),
        sa.Column("iniciada_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("terminada_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("codigo", sa.Integer, nullable=True),
        sa.UniqueConstraint("empresa_id", "tarefa", "dia", name="uq_execucoes_agendadas_dia"),
        sa.CheckConstraint("tarefa IN ('planejar')", name="ck_execucoes_agendadas_tarefa"),
        sa.CheckConstraint(
            "(terminada_em IS NULL) = (codigo IS NULL)", name="ck_execucoes_agendadas_termino"
        ),
    )


def downgrade() -> None:
    op.drop_table("execucoes_agendadas")
