"""Autorização de e-mail presa ao ENDEREÇO (comandos autorizar-email e revogar-email).

No desenho de `autorizacao.py`, que não muda. Autorizar recebe o e-mail que o operador digitou,
normaliza com a mesma regra do envio (`endereco_email`) e compara com o e-mail do cliente no
banco, também normalizado: a parte local é comparada exatamente, e só o domínio vai para
minúsculas. Qualquer recusa não muda nada. A leitura e a gravação ficam numa transação, com a
linha do cliente travada (`FOR UPDATE`): uma sincronização simultânea ou termina antes (e o
endereço é comparado com o e-mail novo) ou espera.

Reautorizar com o mesmo endereço mantém a data; com outro endereço é um consentimento novo
(endereço e data novos). Revogar apaga flag, endereço e data. Logs, resultados e exceções trazem
só o id do Asaas, nunca o endereço.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from vesper_cobranca.autorizacao import ClienteNaoEncontrado, ResultadoRevogacao
from vesper_cobranca.db.modelos import Cliente
from vesper_cobranca.envio.endereco import endereco_email

log = logging.getLogger(__name__)


class MotivoRecusaEmail(Enum):
    CLIENTE_SEM_EMAIL = "cliente_sem_email_valido"
    DIGITADO_INVALIDO = "email_digitado_invalido"
    EMAIL_DIFERENTE = "email_diferente_do_asaas"


class EmailRecusado(Exception):
    """O e-mail não serve para autorizar; nada mudou. A mensagem nunca traz o endereço."""

    def __init__(self, asaas_id: str, motivo: MotivoRecusaEmail) -> None:
        super().__init__(f"cliente={asaas_id} motivo={motivo.value}")
        self.asaas_id = asaas_id
        self.motivo = motivo


class SituacaoEmail(Enum):
    NOVA = "nova"
    MESMO_ENDERECO = "mesmo_endereco"
    OUTRO_ENDERECO = "outro_endereco"


@dataclass(frozen=True)
class ResultadoAutorizacaoEmail:
    asaas_id: str
    situacao: SituacaoEmail
    autorizado_em: datetime


def _do_cliente(empresa_id: int, asaas_id: str) -> sa.ColumnElement[bool]:
    return sa.and_(Cliente.empresa_id == empresa_id, Cliente.asaas_id == asaas_id)


def _recusar(asaas_id: str, motivo: MotivoRecusaEmail) -> EmailRecusado:
    log.warning("autorizacao_email_recusada cliente=%s motivo=%s", asaas_id, motivo.value)
    return EmailRecusado(asaas_id, motivo)


def _email_do_cliente(
    conexao: Connection, empresa_id: int, asaas_id: str, *, travar: bool
) -> tuple[sa.Row, str]:
    """A linha do cliente e o e-mail dele já normalizado. Levanta se não existe ou não tem e-mail."""
    consulta = sa.select(
        Cliente.email,
        Cliente.autorizado_email,
        Cliente.autorizado_email_endereco,
        Cliente.autorizado_email_em,
    ).where(_do_cliente(empresa_id, asaas_id))
    if travar:
        consulta = consulta.with_for_update()
    linha = conexao.execute(consulta).one_or_none()
    if linha is None:
        raise ClienteNaoEncontrado(asaas_id)
    do_banco = endereco_email(linha.email)
    if do_banco is None:
        raise _recusar(asaas_id, MotivoRecusaEmail.CLIENTE_SEM_EMAIL)
    return linha, do_banco


def conferir_cliente_para_autorizar_email(engine: Engine, empresa_id: int, asaas_id: str) -> None:
    """Antes de perguntar o e-mail: o cliente existe e tem e-mail aceito no banco?"""
    with engine.connect() as conexao:
        _email_do_cliente(conexao, empresa_id, asaas_id, travar=False)


def autorizar_email(
    engine: Engine, empresa_id: int, asaas_id: str, email_digitado: str, agora: datetime
) -> ResultadoAutorizacaoEmail:
    with engine.begin() as conexao:
        linha, do_banco = _email_do_cliente(conexao, empresa_id, asaas_id, travar=True)
        digitado = endereco_email(email_digitado)
        if digitado is None:
            raise _recusar(asaas_id, MotivoRecusaEmail.DIGITADO_INVALIDO)
        if digitado != do_banco:
            raise _recusar(asaas_id, MotivoRecusaEmail.EMAIL_DIFERENTE)

        if linha.autorizado_email and linha.autorizado_email_endereco == digitado:
            resultado = ResultadoAutorizacaoEmail(asaas_id, SituacaoEmail.MESMO_ENDERECO, linha.autorizado_email_em)
        else:
            conexao.execute(
                sa.update(Cliente)
                .where(_do_cliente(empresa_id, asaas_id))
                .values(autorizado_email=True, autorizado_email_endereco=digitado, autorizado_email_em=agora)
            )
            situacao = SituacaoEmail.OUTRO_ENDERECO if linha.autorizado_email else SituacaoEmail.NOVA
            resultado = ResultadoAutorizacaoEmail(asaas_id, situacao, agora)
    log.info("autorizacao_email acao=autorizar cliente=%s situacao=%s", asaas_id, resultado.situacao.value)
    return resultado


def revogar_email(engine: Engine, empresa_id: int, asaas_id: str) -> ResultadoRevogacao:
    with engine.begin() as conexao:
        atualizado = conexao.execute(
            sa.update(Cliente)
            .where(_do_cliente(empresa_id, asaas_id), Cliente.autorizado_email)
            .values(autorizado_email=False, autorizado_email_endereco=None, autorizado_email_em=None)
            .returning(Cliente.id)
        ).one_or_none()
        if atualizado is None:
            existe = conexao.execute(sa.select(Cliente.id).where(_do_cliente(empresa_id, asaas_id))).first()
            if existe is None:
                raise ClienteNaoEncontrado(asaas_id)
    resultado = ResultadoRevogacao(asaas_id, atualizado is not None)
    log.info("autorizacao_email acao=revogar cliente=%s mudou=%s", asaas_id, resultado.mudou)
    return resultado
