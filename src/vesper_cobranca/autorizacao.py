"""Autorização de WhatsApp presa ao NÚMERO (comandos autorizar-whatsapp e revogar-whatsapp).

Autorizar recebe o celular que o operador digitou, normaliza com a mesma regra do envio
(`celular_e164`) e compara com o telefone do cliente no banco, também normalizado. Qualquer
recusa não muda nada. A leitura e a gravação ficam numa transação, com a linha do cliente travada
(`FOR UPDATE`): uma sincronização simultânea ou termina antes (e o número é comparado com o
telefone novo) ou espera.

Reautorizar com o mesmo número mantém a data; com outro número é um novo consentimento (número e
data novos). Revogar apaga flag, número e data: não há histórico de consentimento (vão
declarado). Logs, resultados e exceções trazem só o id do Asaas, nunca telefone ou e-mail.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from vesper_cobranca.db.modelos import Cliente
from vesper_cobranca.envio.telefone import celular_e164

log = logging.getLogger(__name__)


class ClienteNaoEncontrado(Exception):
    def __init__(self, asaas_id: str) -> None:
        super().__init__(asaas_id)
        self.asaas_id = asaas_id


class MotivoRecusa(Enum):
    CLIENTE_SEM_CELULAR = "cliente_sem_celular_valido"
    DIGITADO_INVALIDO = "numero_digitado_invalido"
    NUMERO_DIFERENTE = "numero_diferente_do_asaas"


class CelularRecusado(Exception):
    """O celular não serve para autorizar; nada mudou. A mensagem nunca traz o número."""

    def __init__(self, asaas_id: str, motivo: MotivoRecusa) -> None:
        super().__init__(f"cliente={asaas_id} motivo={motivo.value}")
        self.asaas_id = asaas_id
        self.motivo = motivo


class Situacao(Enum):
    NOVA = "nova"
    MESMO_NUMERO = "mesmo_numero"
    OUTRO_NUMERO = "outro_numero"


@dataclass(frozen=True)
class ResultadoAutorizacao:
    asaas_id: str
    situacao: Situacao
    autorizado_em: datetime


@dataclass(frozen=True)
class ResultadoRevogacao:
    asaas_id: str
    mudou: bool


def _do_cliente(empresa_id: int, asaas_id: str) -> sa.ColumnElement[bool]:
    return sa.and_(Cliente.empresa_id == empresa_id, Cliente.asaas_id == asaas_id)


def _recusar(asaas_id: str, motivo: MotivoRecusa) -> CelularRecusado:
    log.warning("autorizacao_whatsapp_recusada cliente=%s motivo=%s", asaas_id, motivo.value)
    return CelularRecusado(asaas_id, motivo)


def _celular_do_cliente(conexao: Connection, empresa_id: int, asaas_id: str, *, travar: bool) -> sa.Row:
    """A linha do cliente com o celular já conferido. Levanta se não existe ou não tem celular."""
    consulta = sa.select(
        Cliente.telefone,
        Cliente.autorizado_whatsapp,
        Cliente.autorizado_whatsapp_telefone,
        Cliente.autorizado_whatsapp_em,
    ).where(_do_cliente(empresa_id, asaas_id))
    if travar:
        consulta = consulta.with_for_update()
    linha = conexao.execute(consulta).one_or_none()
    if linha is None:
        raise ClienteNaoEncontrado(asaas_id)
    if celular_e164(linha.telefone) is None:
        raise _recusar(asaas_id, MotivoRecusa.CLIENTE_SEM_CELULAR)
    return linha


def conferir_cliente_para_autorizar(engine: Engine, empresa_id: int, asaas_id: str) -> None:
    """Antes de perguntar o número: o cliente existe e tem celular válido no banco?"""
    with engine.connect() as conexao:
        _celular_do_cliente(conexao, empresa_id, asaas_id, travar=False)


def autorizar_whatsapp(
    engine: Engine, empresa_id: int, asaas_id: str, celular_digitado: str, agora: datetime
) -> ResultadoAutorizacao:
    with engine.begin() as conexao:
        linha = _celular_do_cliente(conexao, empresa_id, asaas_id, travar=True)
        digitado = celular_e164(celular_digitado)
        if digitado is None:
            raise _recusar(asaas_id, MotivoRecusa.DIGITADO_INVALIDO)
        if digitado != celular_e164(linha.telefone):
            raise _recusar(asaas_id, MotivoRecusa.NUMERO_DIFERENTE)

        if linha.autorizado_whatsapp and linha.autorizado_whatsapp_telefone == digitado:
            resultado = ResultadoAutorizacao(asaas_id, Situacao.MESMO_NUMERO, linha.autorizado_whatsapp_em)
        else:
            conexao.execute(
                sa.update(Cliente)
                .where(_do_cliente(empresa_id, asaas_id))
                .values(
                    autorizado_whatsapp=True,
                    autorizado_whatsapp_telefone=digitado,
                    autorizado_whatsapp_em=agora,
                )
            )
            situacao = Situacao.OUTRO_NUMERO if linha.autorizado_whatsapp else Situacao.NOVA
            resultado = ResultadoAutorizacao(asaas_id, situacao, agora)
    log.info(
        "autorizacao_whatsapp acao=autorizar cliente=%s situacao=%s", asaas_id, resultado.situacao.value
    )
    return resultado


def revogar_whatsapp(engine: Engine, empresa_id: int, asaas_id: str) -> ResultadoRevogacao:
    with engine.begin() as conexao:
        atualizado = conexao.execute(
            sa.update(Cliente)
            .where(_do_cliente(empresa_id, asaas_id), Cliente.autorizado_whatsapp)
            .values(autorizado_whatsapp=False, autorizado_whatsapp_telefone=None, autorizado_whatsapp_em=None)
            .returning(Cliente.id)
        ).one_or_none()
        if atualizado is None:
            existe = conexao.execute(sa.select(Cliente.id).where(_do_cliente(empresa_id, asaas_id))).first()
            if existe is None:
                raise ClienteNaoEncontrado(asaas_id)
    resultado = ResultadoRevogacao(asaas_id, atualizado is not None)
    log.info("autorizacao_whatsapp acao=revogar cliente=%s mudou=%s", asaas_id, resultado.mudou)
    return resultado
