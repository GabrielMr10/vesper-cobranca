"""Autorização de WhatsApp por cliente (comandos autorizar-whatsapp e revogar-whatsapp).

Re-autorizar mantém a data original. Revogar apaga a flag e a data (não há histórico de
consentimento: declarado como vão). O log traz só o id do Asaas, nunca telefone ou e-mail.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from vesper_cobranca.db.modelos import Cliente

log = logging.getLogger(__name__)


class ClienteNaoEncontrado(Exception):
    def __init__(self, asaas_id: str) -> None:
        super().__init__(asaas_id)
        self.asaas_id = asaas_id


@dataclass(frozen=True)
class ResultadoAutorizacao:
    asaas_id: str
    mudou: bool
    autorizado_em: datetime | None


def _do_cliente(empresa_id: int, asaas_id: str) -> sa.ColumnElement[bool]:
    return sa.and_(Cliente.empresa_id == empresa_id, Cliente.asaas_id == asaas_id)


def _atual(conexao: Connection, empresa_id: int, asaas_id: str) -> datetime | None:
    linha = conexao.execute(
        sa.select(Cliente.autorizado_whatsapp_em).where(_do_cliente(empresa_id, asaas_id))
    ).one_or_none()
    if linha is None:
        raise ClienteNaoEncontrado(asaas_id)
    return linha.autorizado_whatsapp_em


def _registrar(acao: str, resultado: ResultadoAutorizacao) -> ResultadoAutorizacao:
    log.info(
        "autorizacao_whatsapp acao=%s cliente=%s mudou=%s", acao, resultado.asaas_id, resultado.mudou
    )
    return resultado


def autorizar_whatsapp(
    engine: Engine, empresa_id: int, asaas_id: str, agora: datetime
) -> ResultadoAutorizacao:
    with engine.begin() as conexao:
        atualizado = conexao.execute(
            sa.update(Cliente)
            .where(_do_cliente(empresa_id, asaas_id), sa.not_(Cliente.autorizado_whatsapp))
            .values(autorizado_whatsapp=True, autorizado_whatsapp_em=agora)
            .returning(Cliente.autorizado_whatsapp_em)
        ).one_or_none()
        if atualizado is not None:
            resultado = ResultadoAutorizacao(asaas_id, True, atualizado.autorizado_whatsapp_em)
        else:
            resultado = ResultadoAutorizacao(asaas_id, False, _atual(conexao, empresa_id, asaas_id))
    return _registrar("autorizar", resultado)


def revogar_whatsapp(engine: Engine, empresa_id: int, asaas_id: str) -> ResultadoAutorizacao:
    with engine.begin() as conexao:
        atualizado = conexao.execute(
            sa.update(Cliente)
            .where(_do_cliente(empresa_id, asaas_id), Cliente.autorizado_whatsapp)
            .values(autorizado_whatsapp=False, autorizado_whatsapp_em=None)
            .returning(Cliente.id)
        ).one_or_none()
        if atualizado is None:
            _atual(conexao, empresa_id, asaas_id)  # levanta se o cliente não existe
        resultado = ResultadoAutorizacao(asaas_id, atualizado is not None, None)
    return _registrar("revogar", resultado)
