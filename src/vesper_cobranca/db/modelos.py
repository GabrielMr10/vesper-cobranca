"""Tabelas. Espelham a migração 0001 (verificado por teste com compare_metadata).

Toda tabela de negócio tem `empresa_id`; chaves estrangeiras compostas garantem que cobrança,
cliente e lembrete pertençam sempre à mesma empresa.
"""

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Empresa(Base):
    __tablename__ = "empresas"
    __table_args__ = (sa.UniqueConstraint("slug", name="uq_empresas_slug"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    slug: Mapped[str] = mapped_column(sa.Text, nullable=False)
    nome: Mapped[str] = mapped_column(sa.Text, nullable=False)


class Cliente(Base):
    __tablename__ = "clientes"
    __table_args__ = (
        sa.UniqueConstraint("empresa_id", "asaas_id", name="uq_clientes_empresa_asaas"),
        sa.UniqueConstraint("empresa_id", "id", name="uq_clientes_empresa_id"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        sa.BigInteger, sa.ForeignKey("empresas.id", name="fk_clientes_empresa"), nullable=False
    )
    asaas_id: Mapped[str] = mapped_column(sa.Text, nullable=False)
    nome: Mapped[str] = mapped_column(sa.Text, nullable=False)
    telefone: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    email: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    optout_whatsapp: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    optout_email: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    atualizado_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class Cobranca(Base):
    __tablename__ = "cobrancas"
    __table_args__ = (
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

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        sa.BigInteger, sa.ForeignKey("empresas.id", name="fk_cobrancas_empresa"), nullable=False
    )
    asaas_id: Mapped[str] = mapped_column(sa.Text, nullable=False)
    cliente_id: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    valor_centavos: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    vencimento: Mapped[date] = mapped_column(sa.Date, nullable=False)
    status_asaas: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    status_interno: Mapped[str] = mapped_column(sa.Text, nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class LembretePlanejado(Base):
    __tablename__ = "lembretes_planejados"
    __table_args__ = (
        sa.UniqueConstraint("cobranca_id", "etapa", "canal", name="uq_lembrete_cobranca_etapa_canal"),
        sa.ForeignKeyConstraint(
            ["empresa_id", "cobranca_id"],
            ["cobrancas.empresa_id", "cobrancas.id"],
            name="fk_lembretes_cobranca_mesma_empresa",
        ),
        sa.CheckConstraint("etapa IN ('D-3', 'D0', 'D+3')", name="ck_lembretes_etapa"),
        sa.CheckConstraint("canal IN ('whatsapp', 'email')", name="ck_lembretes_canal"),
        sa.CheckConstraint("status IN ('planejado', 'cancelado')", name="ck_lembretes_status"),
        sa.Index("ix_lembretes_empresa_data", "empresa_id", "data_planejada"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        sa.BigInteger, sa.ForeignKey("empresas.id", name="fk_lembretes_empresa"), nullable=False
    )
    cobranca_id: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    etapa: Mapped[str] = mapped_column(sa.Text, nullable=False)
    canal: Mapped[str] = mapped_column(sa.Text, nullable=False)
    data_planejada: Mapped[date] = mapped_column(sa.Date, nullable=False)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False)
    criado_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
