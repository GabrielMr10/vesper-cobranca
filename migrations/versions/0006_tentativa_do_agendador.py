"""A tentativa na linha do dia do agendador: `execucoes_agendadas.tentativa`.

Continua uma linha por dia, e a restrição única é a garantia de "só um roda". A falha geral do
`planejar` (código 1) ganha nova tentativa no mesmo dia: ela é tomada por um UPDATE condicional
que soma 1 e limpa o término (VÃO 15; spec da parte 2a, seção 3). O CHECK limita a 4 tentativas,
a primeira e mais 3. As linhas antigas ficam com 1. O downgrade tira a coluna.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "execucoes_agendadas",
        sa.Column("tentativa", sa.SmallInteger, nullable=False, server_default=sa.text("1")),
    )
    op.create_check_constraint(
        "ck_execucoes_agendadas_tentativa", "execucoes_agendadas", "tentativa BETWEEN 1 AND 4"
    )


def downgrade() -> None:
    op.drop_column("execucoes_agendadas", "tentativa")
