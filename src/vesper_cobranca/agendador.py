"""Agendador do `planejar`: às 08:05 de São Paulo, uma vez por dia.

"Uma vez por dia" é garantia do banco, não da memória: antes de chamar o `planejar`, o agendador
reserva a linha do dia (única por empresa, tarefa e dia). Só quem reservou chama; o fim é gravado
na mesma linha, com a hora e o código de saída.

Nova tentativa no mesmo dia (VÃO 15), só para a falha geral (código 1): até 4 tentativas, cada
uma 30 minutos reais depois do fim da anterior, e só se esse instante ainda cair no mesmo dia de
São Paulo. É tomada pelo `retomar` do diário, um UPDATE condicional na mesma linha: dois
agendadores na mesma hora, só um roda. Rodada sem término, falha parcial (3), tempo esgotado
(124) e qualquer outro código nunca se repetem sozinhos. Um reinício lê a regra do banco: roda a
próxima tentativa na hora dela, uma vez, e não roda depois da quarta.

A memória guarda o último dia tratado e a hora da próxima tentativa dele, para não ir ao banco a
cada minuto. O sono nunca passa de 60 segundos e encurta para acordar em ponto, às 08:05 ou na
hora da tentativa. Um pedido de parar é atendido entre as voltas, nunca no meio do `planejar`.
Término com código diferente de 0 sai em WARNING (M4).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Protocol

from vesper_cobranca.processo import CODIGO_TEMPO_ESGOTADO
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
    """A linha de cada dia: reservada no começo, retomada na nova tentativa e terminada no fim."""

    def reservar(self, dia: date, agora: datetime) -> bool:
        """Cria a linha do dia; False se ela já existia (de outra rodada ou de outro agendador)."""
        ...

    def retomar(self, dia: date, agora: datetime) -> int | None:
        """Toma a nova tentativa pela regra; o número dela, ou None se não cabe ou outro tomou."""
        ...

    def terminar(self, dia: date, agora: datetime, codigo: int) -> None: ...

    def situacao(self, dia: date) -> Situacao: ...


def nova_tentativa_em(dia: date, situacao: Situacao) -> datetime | None:
    """Quando a próxima tentativa do dia pode começar, ou None se a regra não dá outra: só falha
    geral terminada, abaixo da tentativa 4, e 30 minutos reais depois do fim, no mesmo dia."""
    if situacao.codigo != CODIGO_QUE_REPETE or situacao.terminada_em is None:
        return None
    if situacao.tentativa >= MAXIMO_DE_TENTATIVAS:
        return None
    em = situacao.terminada_em.astimezone(timezone.utc) + ESPACO_ENTRE_TENTATIVAS
    if hoje_em_sao_paulo(em) != dia:
        return None
    return em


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
    retomar_em: datetime | None = None  # a próxima tentativa do dia tratado, se houver
    while not deve_parar():
        agora = relogio.agora()
        dia = hoje_em_sao_paulo(agora)
        if dia != tratado:
            retomar_em = None
            if agora.astimezone(FUSO_SP) >= datetime.combine(dia, HORARIO, tzinfo=FUSO_SP):
                retomar_em = _tratar(dia, agora, relogio, diario, executar)
                tratado = dia
                continue
        elif retomar_em is not None and agora >= retomar_em:
            retomar_em = _retomar(dia, agora, retomar_em, relogio, diario, executar)
            continue
        alvo = proxima_execucao(agora) if retomar_em is None else min(proxima_execucao(agora), retomar_em)
        dormir(min(MAXIMO_DE_SONO, _segundos_ate(alvo, agora)))
    log.info("agendador_parado")


def _tratar(
    dia: date, agora: datetime, relogio: Relogio, diario: Diario, executar: Callable[[], int]
) -> datetime | None:
    """O dia chegou: roda a primeira tentativa, ou lê a linha que já existe (reinício, outro
    agendador). Devolve a hora da próxima tentativa, se houver."""
    if diario.reservar(dia, agora):
        return _rodar_tentativa(dia, 1, relogio, diario, executar)
    situacao = diario.situacao(dia)
    if situacao.terminada_em is None:
        log.warning("planejar_agendado_sem_termino dia=%s tentativa=%d", dia.isoformat(), situacao.tentativa)
        return None
    log.info(
        "planejar_agendado_ja_rodou dia=%s tentativa=%d codigo=%d",
        dia.isoformat(),
        situacao.tentativa,
        situacao.codigo,
    )
    return _anunciar(dia, situacao)


def _retomar(
    dia: date,
    agora: datetime,
    perdida: datetime,
    relogio: Relogio,
    diario: Diario,
    executar: Callable[[], int],
) -> datetime | None:
    """A hora da nova tentativa chegou: toma e roda. Se outro tomou, relê a linha e só segue o dia
    se a próxima tentativa for depois da que perdeu (assim o laço nunca gira sem dormir)."""
    tentativa = diario.retomar(dia, agora)
    if tentativa is not None:
        return _rodar_tentativa(dia, tentativa, relogio, diario, executar)
    situacao = diario.situacao(dia)
    if situacao.terminada_em is None:
        log.warning("planejar_agendado_sem_termino dia=%s tentativa=%d", dia.isoformat(), situacao.tentativa)
        return None
    em = nova_tentativa_em(dia, situacao)
    if em is not None and em > perdida:
        return _anunciar(dia, situacao)
    log.info(
        "planejar_agendado_ja_rodou dia=%s tentativa=%d codigo=%d",
        dia.isoformat(),
        situacao.tentativa,
        situacao.codigo,
    )
    return None


def _rodar_tentativa(
    dia: date, tentativa: int, relogio: Relogio, diario: Diario, executar: Callable[[], int]
) -> datetime | None:
    log.info("planejar_agendado_iniciado dia=%s tentativa=%d", dia.isoformat(), tentativa)
    codigo = executar()
    fim = relogio.agora()
    diario.terminar(dia, fim, codigo)
    log.log(
        logging.INFO if codigo == 0 else logging.WARNING,
        "planejar_agendado_terminado dia=%s tentativa=%d codigo=%d",
        dia.isoformat(),
        tentativa,
        codigo,
    )
    if codigo == CODIGO_TEMPO_ESGOTADO:
        log.warning(
            "planejar_agendado_tempo_esgotado dia=%s tentativa=%d limite_s=%d",
            dia.isoformat(),
            tentativa,
            TEMPO_MAXIMO_DO_PLANEJAR_S,
        )
    situacao = Situacao(tentativa, fim, codigo)
    if codigo == CODIGO_QUE_REPETE and nova_tentativa_em(dia, situacao) is None:
        log.warning(
            "planejar_agendado_sem_nova_tentativa dia=%s tentativa=%d motivo=%s",
            dia.isoformat(),
            tentativa,
            "limite" if tentativa >= MAXIMO_DE_TENTATIVAS else "fim_do_dia",
        )
        return None
    return _anunciar(dia, situacao)


def _anunciar(dia: date, situacao: Situacao) -> datetime | None:
    """A hora da próxima tentativa pela regra, anunciada no log quando há."""
    em = nova_tentativa_em(dia, situacao)
    if em is not None:
        log.info(
            "planejar_agendado_nova_tentativa dia=%s tentativa=%d em=%s",
            dia.isoformat(),
            situacao.tentativa + 1,
            em.isoformat(),
        )
    return em
