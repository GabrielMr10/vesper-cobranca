"""Janela de envio: 08:00 (inclusive) a 20:00 (exclusive), no horário de São Paulo."""

from datetime import datetime, time

from vesper_cobranca.relogio import FUSO_SP

INICIO = time(8, 0)
FIM = time(20, 0)


def dentro_da_janela(agora: datetime) -> bool:
    """O instante (com fuso) cai na janela de envio de São Paulo? Recusa instante sem fuso."""
    if agora.tzinfo is None or agora.utcoffset() is None:
        raise ValueError("instante sem fuso horário: impossível saber a hora em São Paulo")
    local = agora.astimezone(FUSO_SP)
    # time(...) explícito em vez de .time(): o guarda AST do relógio solto proíbe chamadas .time().
    hora = time(local.hour, local.minute, local.second, local.microsecond)
    return INICIO <= hora < FIM
