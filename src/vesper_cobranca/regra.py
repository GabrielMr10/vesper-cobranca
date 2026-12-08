"""Regra pura dos lembretes: dada a cobrança, o cliente e o dia de hoje, quais etapas valem HOJE.

Sem banco e sem rede. A etapa vem só da data (dias corridos):
D-3 = vencimento - 3, D0 = vencimento, D+3 = vencimento + 3.
Só a etapa de hoje: uma etapa perdida (sistema desligado) não é planejada atrasada.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from vesper_cobranca.status import COBRAVEIS, StatusInterno


class Etapa(StrEnum):
    D_MENOS_3 = "D-3"
    D0 = "D0"
    D_MAIS_3 = "D+3"


class Canal(StrEnum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"


@dataclass(frozen=True)
class CobrancaParaRegra:
    vencimento: date
    status: StatusInterno


@dataclass(frozen=True)
class ClienteParaRegra:
    telefone: str | None
    email: str | None
    optout_whatsapp: bool
    optout_email: bool


@dataclass(frozen=True, order=True)
class LembreteDoDia:
    etapa: Etapa
    canal: Canal


_ETAPA_POR_DIAS_ATE_HOJE = {-3: Etapa.D_MENOS_3, 0: Etapa.D0, 3: Etapa.D_MAIS_3}


def _tem_contato(valor: str | None) -> bool:
    return valor is not None and valor.strip() != ""


def etapas_de_hoje(
    cobranca: CobrancaParaRegra, cliente: ClienteParaRegra, hoje: date
) -> tuple[LembreteDoDia, ...]:
    if cobranca.status not in COBRAVEIS:
        return ()
    etapa = _ETAPA_POR_DIAS_ATE_HOJE.get((hoje - cobranca.vencimento).days)
    if etapa is None:
        return ()
    canais = []
    if not cliente.optout_whatsapp and _tem_contato(cliente.telefone):
        canais.append(Canal.WHATSAPP)
    if not cliente.optout_email and _tem_contato(cliente.email):
        canais.append(Canal.EMAIL)
    return tuple(sorted(LembreteDoDia(etapa, canal) for canal in canais))
