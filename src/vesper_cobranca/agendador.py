"""Agendador do `planejar`: às 08:05 de São Paulo, uma vez por dia.

"Uma vez por dia" é garantia do banco, não da memória: antes de chamar o `planejar`, o agendador
reserva a linha do dia (única por empresa, tarefa e dia). Só quem reservou chama; o fim é gravado
na mesma linha, com a hora e o código de saída. Um reinício no mesmo dia não roda de novo, tenha
a rodada terminado ou não. Se começou e não terminou, emite `planejar_agendado_sem_termino` e não
repete (VÃO 15: a nova tentativa limitada fica para antes da parte 3).

A memória guarda só o último dia tratado, para não ir ao banco a cada minuto. O sono nunca passa
de 60 segundos e encurta para acordar às 08:05 em ponto. Um pedido de parar é atendido entre as
voltas, nunca no meio do `planejar`.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Protocol

from vesper_cobranca.relogio import FUSO_SP, Relogio, hoje_em_sao_paulo

HORARIO = time(8, 5)
MAXIMO_DE_SONO = 60  # segundos, inteiros: nenhum float no src
CODIGO_QUE_REPETE = 1  # falha geral do `planejar`: nada ou nem tudo foi gravado
MAXIMO_DE_TENTATIVAS = 4  # a primeira e mais 3; o CHECK da migração 0006 é o mesmo limite
ESPACO_ENTRE_TENTATIVAS = timedelta(minutes=30)  # do fim da anterior, em tempo real
# 3 vezes o pior caso pelo código com 50 clientes e 50 cobranças (1573 s), arredondado para cima
# ao minuto. A conta está na spec da parte 2a, seção 1, e um teste a refaz com as constantes.
TEMPO_MAXIMO_DO_PLANEJAR_S = 4_740

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Situacao:
    """A linha do dia como está: a tentativa atual e, se terminou, quando e com que código."""

    tentativa: int
    terminada_em: datetime | None
    codigo: int | None


class Diario(Protocol):
    """A linha de cada dia: reservada no começo e terminada no fim."""

    def reservar(self, dia: date, agora: datetime) -> bool:
        """Cria a linha do dia; False se ela já existia (de outra rodada ou de outro agendador)."""
        ...

    def terminar(self, dia: date, agora: datetime, codigo: int) -> None: ...

    def terminou(self, dia: date) -> bool: ...


def proxima_execucao(agora: datetime) -> datetime:
    """O primeiro 08:05 de São Paulo estritamente depois de `agora`. Recusa instante sem fuso."""
    hoje = hoje_em_sao_paulo(agora)
    alvo = datetime.combine(hoje, HORARIO, tzinfo=FUSO_SP)
    if alvo <= agora.astimezone(FUSO_SP):
        alvo = datetime.combine(hoje + timedelta(days=1), HORARIO, tzinfo=FUSO_SP)
    return alvo


def _segundos_ate(alvo: datetime, agora: datetime) -> int:
    """Os segundos inteiros até `alvo`, arredondados para cima: o sono nunca acorda antes da hora.

    Em UTC: entre dois instantes do mesmo fuso, o Python subtrai o relógio de parede e erra no
    dia da mudança de horário."""
    falta = alvo.astimezone(timezone.utc) - agora.astimezone(timezone.utc)
    return falta.days * 86_400 + falta.seconds + (1 if falta.microseconds else 0)


def rodar(
    relogio: Relogio,
    dormir: Callable[[int], None],
    deve_parar: Callable[[], bool],
    diario: Diario,
    executar: Callable[[], int],
) -> None:
    log.info("agendador_iniciado horario=%s fuso=%s", HORARIO.strftime("%H:%M"), FUSO_SP.key)
    tratado: date | None = None
    while not deve_parar():
        agora = relogio.agora()
        dia = hoje_em_sao_paulo(agora)
        if dia != tratado and agora.astimezone(FUSO_SP) >= datetime.combine(dia, HORARIO, tzinfo=FUSO_SP):
            _tratar(dia, agora, relogio, diario, executar)
            tratado = dia
            continue
        dormir(min(MAXIMO_DE_SONO, _segundos_ate(proxima_execucao(agora), agora)))
    log.info("agendador_parado")


def _tratar(dia: date, agora: datetime, relogio: Relogio, diario: Diario, executar: Callable[[], int]) -> None:
    if not diario.reservar(dia, agora):
        if diario.terminou(dia):
            log.info("planejar_agendado_ja_rodou dia=%s", dia.isoformat())
        else:
            log.warning("planejar_agendado_sem_termino dia=%s", dia.isoformat())
        return
    log.info("planejar_agendado_iniciado dia=%s", dia.isoformat())
    codigo = executar()
    diario.terminar(dia, relogio.agora(), codigo)
    log.info("planejar_agendado_terminado dia=%s codigo=%d", dia.isoformat(), codigo)
