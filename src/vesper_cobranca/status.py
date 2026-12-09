"""Mapeamento dos status de cobrança do Asaas para o status interno.

Os 14 status documentados (docs.asaas.com/reference/retrieve-a-single-payment, conferido em
2026-12-08) têm destino explícito. Qualquer outro valor, inclusive ausente, vira `bloqueada`
com log de alerta: desconhecido nunca é tratado como em aberto.
"""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

log = logging.getLogger(__name__)


class StatusInterno(StrEnum):
    EM_ABERTO = "em_aberto"
    VENCIDA = "vencida"
    PAGA = "paga"
    CANCELADA = "cancelada"
    BLOQUEADA = "bloqueada"


COBRAVEIS: frozenset[StatusInterno] = frozenset({StatusInterno.EM_ABERTO, StatusInterno.VENCIDA})

MAPA_STATUS_ASAAS: Mapping[str, StatusInterno] = MappingProxyType(
    {
        "PENDING": StatusInterno.EM_ABERTO,
        "OVERDUE": StatusInterno.VENCIDA,
        "RECEIVED": StatusInterno.PAGA,
        "CONFIRMED": StatusInterno.PAGA,
        "RECEIVED_IN_CASH": StatusInterno.PAGA,
        "DUNNING_RECEIVED": StatusInterno.PAGA,
        "REFUNDED": StatusInterno.CANCELADA,
        # Conhecidos, mas não cobráveis automaticamente (estorno, chargeback, negativação,
        # análise de risco): bloqueados com aviso, sem o alerta de "desconhecido".
        "REFUND_REQUESTED": StatusInterno.BLOQUEADA,
        "REFUND_IN_PROGRESS": StatusInterno.BLOQUEADA,
        "CHARGEBACK_REQUESTED": StatusInterno.BLOQUEADA,
        "CHARGEBACK_DISPUTE": StatusInterno.BLOQUEADA,
        "AWAITING_CHARGEBACK_REVERSAL": StatusInterno.BLOQUEADA,
        "DUNNING_REQUESTED": StatusInterno.BLOQUEADA,
        "AWAITING_RISK_ANALYSIS": StatusInterno.BLOQUEADA,
    }
)


@dataclass(frozen=True)
class StatusMapeado:
    interno: StatusInterno
    desconhecido: bool


def mapear_status(status_asaas: str | None, *, apagada: bool, cobranca_id: str) -> StatusMapeado:
    if apagada:
        return StatusMapeado(StatusInterno.CANCELADA, desconhecido=False)
    interno = MAPA_STATUS_ASAAS.get(status_asaas) if status_asaas is not None else None
    if interno is None:
        # Entre aspas, para um espaço nas pontas aparecer. Sem repr: quem escapa é o formatador do
        # log, uma vez só (um repr antes faria um caractere invisível sair com a barra dobrada,
        # igual ao texto literal).
        exibicao = "<ausente>" if status_asaas is None else f"'{status_asaas}'"
        log.error("status_desconhecido cobranca=%s status=%s", cobranca_id, exibicao)
        return StatusMapeado(StatusInterno.BLOQUEADA, desconhecido=True)
    if interno is StatusInterno.BLOQUEADA:
        log.warning("status_conhecido_nao_cobravel cobranca=%s status=%s", cobranca_id, status_asaas)
    return StatusMapeado(interno, desconhecido=False)
