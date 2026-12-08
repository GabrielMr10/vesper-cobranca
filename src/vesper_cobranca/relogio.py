"""Relógio injetável e a data de "hoje" no fuso de São Paulo.

A lógica nunca lê o relógio do sistema: recebe um `Relogio`. Só `RelogioDoSistema.agora`
lê a hora real (verificado por teste AST).
"""

from datetime import date, datetime, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

FUSO_SP = ZoneInfo("America/Sao_Paulo")


class Relogio(Protocol):
    def agora(self) -> datetime:
        """Instante atual, sempre com fuso (aware)."""
        ...


class RelogioDoSistema:
    def agora(self) -> datetime:
        return datetime.now(timezone.utc)


def hoje_em_sao_paulo(agora: datetime) -> date:
    """Data civil em São Paulo para o instante dado. Recusa datetime sem fuso."""
    if agora.tzinfo is None or agora.utcoffset() is None:
        raise ValueError("instante sem fuso horário: impossível saber o dia em São Paulo")
    return agora.astimezone(FUSO_SP).date()
