"""Checagem no Asaas antes de planejar (falha fechada).

Para cada cobrança que a regra lembraria hoje, consulta DE NOVO o Asaas. A consulta é a fonte
da verdade para status E vencimento: a regra roda de novo com os dados frescos. Qualquer
dúvida (falha, não encontrada, resposta divergente, status desconhecido) => não planeja.
"""

import logging
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from vesper_cobranca.asaas.api import LeitorAsaas
from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas, IdForaDoFormato
from vesper_cobranca.asaas.modelos import CobrancaAsaas
from vesper_cobranca.regra import ClienteParaRegra, CobrancaParaRegra, LembreteDoDia, etapas_de_hoje
from vesper_cobranca.status import StatusInterno, StatusMapeado, mapear_status

log = logging.getLogger(__name__)


class Motivo(StrEnum):
    PAGA = "paga_na_checagem"
    CANCELADA = "cancelada_na_checagem"
    BLOQUEADA = "bloqueada_na_checagem"
    APAGADA = "apagada_no_asaas"
    NAO_ENCONTRADA = "nao_encontrada_no_asaas"
    FALHA_CONSULTA = "falha_na_consulta"
    ID_FORA_DO_FORMATO = "id_fora_do_formato"
    SEM_ETAPA_APOS_CHECAGEM = "sem_etapa_apos_checagem"


@dataclass(frozen=True)
class Decisao:
    asaas_id: str | None  # None só quando o id está fora do formato: ele não é repetido
    lembretes: tuple[LembreteDoDia, ...]
    motivo: Motivo | None
    detalhe: str | None
    falha: bool
    atual: CobrancaAsaas | None
    status_atual: StatusMapeado | None


def _nao_planejar(
    asaas_id: str | None,
    motivo: Motivo,
    detalhe: str | None,
    *,
    falha: bool,
    atual: CobrancaAsaas | None = None,
    status_atual: StatusMapeado | None = None,
) -> Decisao:
    log.warning("cobranca_nao_planejada cobranca=%s motivo=%s detalhe=%s", asaas_id, motivo, detalhe)
    return Decisao(asaas_id, (), motivo, detalhe, falha, atual, status_atual)


def decidir_com_checagem(
    leitor: LeitorAsaas, asaas_id: str, cliente: ClienteParaRegra, hoje: date
) -> Decisao:
    try:
        atual = leitor.obter_cobranca(asaas_id)
    except IdForaDoFormato:
        # Nenhuma requisição saiu. O valor recusado não vai para a decisão nem para o log: quem
        # chama identifica a cobrança por outro dado (o lembrete, o número interno).
        return _nao_planejar(None, Motivo.ID_FORA_DO_FORMATO, None, falha=True)
    except CobrancaNaoEncontrada as falha:
        return _nao_planejar(asaas_id, Motivo.NAO_ENCONTRADA, falha.motivo, falha=True)
    except FalhaAsaas as falha:
        return _nao_planejar(asaas_id, Motivo.FALHA_CONSULTA, falha.motivo, falha=True)

    if atual.asaas_id != asaas_id:
        return _nao_planejar(asaas_id, Motivo.FALHA_CONSULTA, "id_divergente", falha=True)

    status = mapear_status(atual.status_asaas, apagada=atual.apagada, cobranca_id=asaas_id)
    if atual.apagada:
        return _nao_planejar(
            asaas_id, Motivo.APAGADA, None, falha=False, atual=atual, status_atual=status
        )
    if status.interno is StatusInterno.PAGA:
        return _nao_planejar(
            asaas_id, Motivo.PAGA, atual.status_asaas, falha=False, atual=atual, status_atual=status
        )
    if status.interno is StatusInterno.CANCELADA:
        return _nao_planejar(
            asaas_id, Motivo.CANCELADA, atual.status_asaas, falha=False, atual=atual, status_atual=status
        )
    if status.interno is StatusInterno.BLOQUEADA:
        return _nao_planejar(
            asaas_id,
            Motivo.BLOQUEADA,
            atual.status_asaas,
            falha=status.desconhecido,
            atual=atual,
            status_atual=status,
        )

    lembretes = etapas_de_hoje(CobrancaParaRegra(atual.vencimento, status.interno), cliente, hoje)
    if not lembretes:
        return _nao_planejar(
            asaas_id,
            Motivo.SEM_ETAPA_APOS_CHECAGEM,
            f"vencimento={atual.vencimento.isoformat()}",
            falha=False,
            atual=atual,
            status_atual=status,
        )
    return Decisao(asaas_id, lembretes, None, None, False, atual, status)
