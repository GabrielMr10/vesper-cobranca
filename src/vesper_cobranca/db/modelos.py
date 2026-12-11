"""Tabelas. Espelham as migrações (verificado por teste com compare_metadata).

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
        # Autorizado <=> número e data preenchidos (migração 0003).
        sa.CheckConstraint(
            "(autorizado_whatsapp AND autorizado_whatsapp_em IS NOT NULL "
            "AND autorizado_whatsapp_telefone IS NOT NULL) "
            "OR (NOT autorizado_whatsapp AND autorizado_whatsapp_em IS NULL "
            "AND autorizado_whatsapp_telefone IS NULL)",
            name="ck_clientes_autorizacao_whatsapp",
        ),
        # O número autorizado é sempre um celular em E.164, como celular_e164 o devolve.
        sa.CheckConstraint(
            "autorizado_whatsapp_telefone IS NULL "
            r"OR autorizado_whatsapp_telefone ~ '^\+55[1-9]{2}9[0-9]{8}$'",
            name="ck_clientes_autorizado_whatsapp_telefone_formato",
        ),
        # Autorizado <=> endereço e data preenchidos (migração 0004).
        sa.CheckConstraint(
            "(autorizado_email AND autorizado_email_em IS NOT NULL "
            "AND autorizado_email_endereco IS NOT NULL) "
            "OR (NOT autorizado_email AND autorizado_email_em IS NULL "
            "AND autorizado_email_endereco IS NULL)",
            name="ck_clientes_autorizacao_email",
        ),
        # O endereço autorizado é sempre a forma normalizada de endereco_email (domínio em
        # minúsculas, nenhum rótulo xn--): o mesmo texto da migração 0004.
        sa.CheckConstraint(
            "autorizado_email_endereco IS NULL OR ("
            "char_length(autorizado_email_endereco) <= 254 "
            "AND char_length(split_part(autorizado_email_endereco, '@', 1)) <= 64 "
            r"AND autorizado_email_endereco ~ '^[A-Za-z0-9_+-]+(\.[A-Za-z0-9_+-]+)*"
            r"@([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$' "
            r"AND split_part(autorizado_email_endereco, '@', 2) !~ '(^|\.)xn--')",
            name="ck_clientes_autorizado_email_endereco_formato",
        ),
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
    # Só os comandos autorizar-whatsapp/revogar-whatsapp mudam estes três (nunca a sincronização).
    autorizado_whatsapp: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.false()
    )
    autorizado_whatsapp_em: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    # O número que autorizou, em E.164: o envio só vai para ele.
    autorizado_whatsapp_telefone: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    # Só os comandos autorizar-email/revogar-email mudam estes três (nunca a sincronização).
    autorizado_email: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.false())
    autorizado_email_em: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    # O endereço que autorizou, normalizado: o envio só vai para ele.
    autorizado_email_endereco: Mapped[str | None] = mapped_column(sa.Text, nullable=True)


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
        sa.UniqueConstraint("empresa_id", "id", name="uq_lembretes_empresa_id"),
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


class Envio(Base):
    """Um envio por lembrete (UNIQUE): a reserva `pendente` vem antes de chamar o enviador.

    "No máximo uma vez": `pendente` ou `falhou` nunca são reenviados automaticamente
    (docs/adr/0002-envio-no-maximo-uma-vez.md).
    """

    __tablename__ = "envios"
    __table_args__ = (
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

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        sa.BigInteger, sa.ForeignKey("empresas.id", name="fk_envios_empresa"), nullable=False
    )
    lembrete_id: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    canal: Mapped[str] = mapped_column(sa.Text, nullable=False)
    modelo: Mapped[str] = mapped_column(sa.Text, nullable=False)
    status: Mapped[str] = mapped_column(sa.Text, nullable=False)
    motivo: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    id_provedor: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    criado_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    atualizado_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class ExecucaoAgendada(Base):
    """A linha de cada dia do agendador (migrações 0005 e 0006): reservada no começo, terminada
    no fim. A nova tentativa reescreve a mesma linha e soma 1 em `tentativa`."""

    __tablename__ = "execucoes_agendadas"
    __table_args__ = (
        sa.UniqueConstraint("empresa_id", "tarefa", "dia", name="uq_execucoes_agendadas_dia"),
        sa.CheckConstraint("tarefa IN ('planejar')", name="ck_execucoes_agendadas_tarefa"),
        sa.CheckConstraint(
            "(terminada_em IS NULL) = (codigo IS NULL)", name="ck_execucoes_agendadas_termino"
        ),
        sa.CheckConstraint("tentativa BETWEEN 1 AND 4", name="ck_execucoes_agendadas_tentativa"),
    )

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(), primary_key=True)
    empresa_id: Mapped[int] = mapped_column(
        sa.BigInteger, sa.ForeignKey("empresas.id", name="fk_execucoes_agendadas_empresa"), nullable=False
    )
    tarefa: Mapped[str] = mapped_column(sa.Text, nullable=False)
    dia: Mapped[date] = mapped_column(sa.Date, nullable=False)
    iniciada_em: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    terminada_em: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True)
    codigo: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    tentativa: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False, server_default=sa.text("1"))
