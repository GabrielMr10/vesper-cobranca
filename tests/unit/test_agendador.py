"""Agendador do planejar: às 08:05 de São Paulo, uma vez por dia, com a reserva antes.

O mundo falso tem um relógio que só anda quando o agendador dorme, um diário em memória (a
`Situacao` de cada dia, com o `retomar` imitando o UPDATE condicional do banco) e o registro, em
ordem, de cada chamada.
"""

import inspect
import logging
import math
from datetime import date, datetime, timedelta, timezone

import pytest

from vesper_cobranca.agendador import (
    HORARIO,
    TEMPO_MAXIMO_DO_PLANEJAR_S,
    Situacao,
    nova_tentativa_em,
    proxima_execucao,
    rodar,
)
from vesper_cobranca.asaas.api import LIMITE_DE_PAGINA_DO_ASAAS, ApiAsaas
from vesper_cobranca.db.sessao import criar_engine
from vesper_cobranca.relogio import FUSO_SP, hoje_em_sao_paulo

UTC = timezone.utc
DIA = date(2026, 3, 10)


def _sp(ano: int, mes: int, dia: int, hora: int, minuto: int = 0, segundo: int = 0) -> datetime:
    return datetime(ano, mes, dia, hora, minuto, segundo, tzinfo=FUSO_SP)


SEM_TERMINO = Situacao(tentativa=1, terminada_em=None, codigo=None)  # reservada, sem término
# O teste mais longo dá umas 4.400 voltas (três dias, com sono de até 60 s). Um laço que não dorme
# ou não para estoura o limite e falha na hora, em vez de travar a rodada.
LIMITE_DE_VOLTAS = 10_000


class Mundo:
    def __init__(
        self, inicio: datetime, ate: datetime, *, codigo: int = 0, codigos=None, linhas=None
    ) -> None:
        self.instante = inicio.astimezone(UTC)  # o relógio anda em UTC: tempo real, sem horário de verão
        self.ate = ate.astimezone(UTC)
        self.codigo = codigo
        self.codigos: list[int] | None = None if codigos is None else list(codigos)  # um por chamada
        self.linhas: dict[date, Situacao] = dict(linhas or {})
        self.chamadas: list[tuple] = []
        self.dormidas: list[int] = []
        self.reservas_em: list[datetime] = []  # o `agora` de cada reserva, que vira iniciada_em
        self.terminos_em: list[datetime] = []  # o `agora` de cada término, que vira terminada_em
        self.voltas = 0
        self.parar_ja = False
        self.depois_de_executar = None  # um gancho: muda o relógio ou pede para parar
        self.antes_de_retomar = None  # um gancho: outro agendador mexe na linha antes

    # Relogio
    def agora(self) -> datetime:
        return self.instante

    # dormir e deve_parar
    def dormir(self, segundos: int) -> None:
        if segundos < 1:
            raise AssertionError(f"o agendador dormiu {segundos} s: sem sono, o laço gira sem parar")
        self.dormidas.append(segundos)
        self.instante += timedelta(seconds=segundos)

    def deve_parar(self) -> bool:
        self.voltas += 1
        if self.voltas > LIMITE_DE_VOLTAS:
            raise AssertionError(f"o agendador não parou em {LIMITE_DE_VOLTAS} voltas")
        return self.parar_ja or self.instante >= self.ate

    # Diario
    def reservar(self, dia: date, agora: datetime) -> bool:
        self.chamadas.append(("reservar", dia))
        self.reservas_em.append(agora)
        if dia in self.linhas:
            return False
        self.linhas[dia] = SEM_TERMINO
        return True

    def retomar(self, dia: date, agora: datetime) -> int | None:
        """Imita o UPDATE do banco: código 1, abaixo da tentativa 4, fim há 30 min ou mais."""
        self.chamadas.append(("retomar", dia))
        if self.antes_de_retomar is not None:
            self.antes_de_retomar(self)
        linha = self.linhas.get(dia)
        if (
            linha is None
            or linha.codigo != 1
            or linha.tentativa >= 4
            or linha.terminada_em is None
            or linha.terminada_em.astimezone(UTC) > agora.astimezone(UTC) - timedelta(minutes=30)
        ):
            return None
        self.linhas[dia] = Situacao(linha.tentativa + 1, None, None)
        return linha.tentativa + 1

    def terminar(self, dia: date, agora: datetime, codigo: int) -> None:
        self.chamadas.append(("terminar", dia, codigo))
        self.terminos_em.append(agora)
        self.linhas[dia] = Situacao(self.linhas[dia].tentativa, agora, codigo)

    def situacao(self, dia: date) -> Situacao:
        self.chamadas.append(("situacao", dia))
        return self.linhas[dia]

    # o planejar
    def executar(self) -> int:
        self.chamadas.append(("executar", self.instante.astimezone(FUSO_SP)))
        if self.depois_de_executar is not None:
            self.depois_de_executar(self)
        if self.codigos is None:
            return self.codigo
        if not self.codigos:
            raise AssertionError("o planejar foi chamado mais vezes do que o teste previa")
        return self.codigos.pop(0)

    def rodar(self) -> None:
        rodar(self, self.dormir, self.deve_parar, self, self.executar)

    def execucoes(self) -> list[datetime]:
        return [chamada[1] for chamada in self.chamadas if chamada[0] == "executar"]


def _mensagens(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.agendador"]


# ---- proxima_execucao --------------------------------------------------------------------------


def test_horario_e_0805():
    assert (HORARIO.hour, HORARIO.minute, HORARIO.second) == (8, 5, 0)


def test_proxima_execucao_antes_das_0805():
    assert proxima_execucao(_sp(2026, 3, 10, 7, 0)) == _sp(2026, 3, 10, 8, 5)


def test_proxima_execucao_depois_das_0805():
    assert proxima_execucao(_sp(2026, 3, 10, 9, 0)) == _sp(2026, 3, 11, 8, 5)


def test_proxima_execucao_exatamente_das_0805():
    # Estritamente depois: às 08:05 em ponto, a próxima é a de amanhã (a de hoje é agora).
    assert proxima_execucao(_sp(2026, 3, 10, 8, 5)) == _sp(2026, 3, 11, 8, 5)
    assert proxima_execucao(_sp(2026, 3, 10, 8, 4, 59)) == _sp(2026, 3, 10, 8, 5)


def test_proxima_execucao_no_dia_da_mudanca_de_horario():
    # 2018-11-04: à meia-noite, São Paulo pulou para 01:00 (horário de verão, -02:00).
    agora = _sp(2018, 11, 3, 23, 30)  # -03:00
    proxima = proxima_execucao(agora)
    assert proxima.astimezone(UTC) == datetime(2018, 11, 4, 10, 5, tzinfo=UTC)
    assert proxima.astimezone(UTC) - agora.astimezone(UTC) == timedelta(hours=7, minutes=35)


def test_proxima_execucao_em_utc_da_o_mesmo_instante():
    assert proxima_execucao(datetime(2026, 3, 10, 10, 0, tzinfo=UTC)) == _sp(2026, 3, 10, 8, 5)  # 07:00 em SP


def test_proxima_execucao_recusa_instante_sem_fuso():
    with pytest.raises(ValueError, match="sem fuso"):
        proxima_execucao(datetime(2026, 3, 10, 7, 0))


# ---- rodar -------------------------------------------------------------------------------------


def test_sobe_antes_das_0805_espera():
    mundo = Mundo(_sp(2026, 3, 10, 7, 0), _sp(2026, 3, 10, 8, 4, 30))
    mundo.rodar()
    assert mundo.chamadas == []
    assert sum(mundo.dormidas) == 65 * 60  # acorda às 08:05, quando o pedido de parar já vale


def test_sobe_depois_das_0805_reserva_e_roda_uma_vez(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 10, 0), _sp(2026, 3, 10, 12, 0))
    mundo.rodar()
    assert mundo.chamadas == [("reservar", DIA), ("executar", _sp(2026, 3, 10, 10, 0)), ("terminar", DIA, 0)]
    assert _mensagens(caplog) == [
        "agendador_iniciado horario=08:05 fuso=America/Sao_Paulo",
        "planejar_agendado_iniciado dia=2026-03-10 tentativa=1",
        "planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo=0",
        "agendador_parado",
    ]


def test_roda_uma_vez_por_dia_em_tres_dias():
    mundo = Mundo(_sp(2026, 3, 10, 7, 0), _sp(2026, 3, 13, 7, 0))
    mundo.rodar()
    execucoes = mundo.execucoes()
    assert [e.date() for e in execucoes] == [date(2026, 3, 10), date(2026, 3, 11), date(2026, 3, 12)]
    for execucao in execucoes:
        assert _sp(execucao.year, execucao.month, execucao.day, 8, 5) <= execucao < _sp(
            execucao.year, execucao.month, execucao.day, 8, 6
        )
    assert [c for c in mundo.chamadas if c[0] == "reservar"] == [("reservar", e.date()) for e in execucoes]


def test_dia_ja_terminado_nao_chama_e_emite_ja_rodou(caplog):
    caplog.set_level(logging.INFO)
    terminada = Situacao(tentativa=1, terminada_em=_sp(2026, 3, 10, 8, 10), codigo=0)
    mundo = Mundo(_sp(2026, 3, 10, 9, 0), _sp(2026, 3, 10, 10, 0), linhas={DIA: terminada})
    mundo.rodar()
    assert mundo.chamadas == [("reservar", DIA), ("situacao", DIA)]
    assert "planejar_agendado_ja_rodou dia=2026-03-10 tentativa=1 codigo=0" in _mensagens(caplog)


def test_dia_reservado_sem_termino_nao_chama_e_emite_o_aviso(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 9, 0), _sp(2026, 3, 10, 10, 0), linhas={DIA: SEM_TERMINO})
    mundo.rodar()
    assert mundo.chamadas == [("reservar", DIA), ("situacao", DIA)]
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert avisos == ["planejar_agendado_sem_termino dia=2026-03-10 tentativa=1"]


def test_reserva_grava_o_instante_de_agora_e_o_termino_o_de_depois_do_planejar():
    mundo = Mundo(_sp(2026, 3, 10, 10, 0), _sp(2026, 3, 10, 12, 0))

    def planejar_leva_sete_minutos(m: Mundo) -> None:
        m.instante += timedelta(minutes=7)
        m.depois_de_executar = None

    mundo.depois_de_executar = planejar_leva_sete_minutos
    mundo.rodar()
    assert mundo.reservas_em == [_sp(2026, 3, 10, 10, 0)]
    assert mundo.terminos_em == [_sp(2026, 3, 10, 10, 7)]


def test_reserva_vem_antes_do_planejar_e_o_termino_depois():
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 9, 0))
    mundo.rodar()
    nomes = [chamada[0] for chamada in mundo.chamadas]
    assert nomes == ["reservar", "executar", "terminar"]


@pytest.mark.parametrize("codigo", [0, 1, 2, 3])
def test_grava_o_codigo_de_saida(caplog, codigo):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 9, 0), _sp(2026, 3, 10, 9, 20), codigo=codigo)
    mundo.rodar()
    assert mundo.chamadas[-1] == ("terminar", DIA, codigo)
    assert mundo.linhas == {DIA: Situacao(1, _sp(2026, 3, 10, 9, 0), codigo)}
    assert f"planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo={codigo}" in _mensagens(caplog)


def test_relogio_que_volta_nao_repete_o_dia():
    mundo = Mundo(_sp(2026, 3, 10, 8, 10), _sp(2026, 3, 10, 9, 0))

    def voltar(m: Mundo) -> None:
        m.instante = _sp(2026, 3, 10, 7, 50).astimezone(UTC)
        m.depois_de_executar = None

    mundo.depois_de_executar = voltar
    mundo.rodar()
    assert len(mundo.execucoes()) == 1
    # A memória do dia evita ir ao banco de novo; a garantia continua sendo a linha.
    assert [c for c in mundo.chamadas if c[0] == "reservar"] == [("reservar", DIA)]


def test_nunca_dorme_mais_de_60_segundos():
    mundo = Mundo(_sp(2026, 3, 10, 7, 0), _sp(2026, 3, 12, 7, 0))
    mundo.rodar()
    assert max(mundo.dormidas) == 60
    assert min(mundo.dormidas) > 0


def test_acorda_exatamente_as_0805():
    # Antes das 08:05 o sono encurta para acordar na hora, sem passar dela.
    mundo = Mundo(_sp(2026, 3, 10, 8, 4, 30), _sp(2026, 3, 10, 8, 10))
    mundo.rodar()
    assert mundo.dormidas[0] == 30
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5)]


def test_sono_arredonda_para_cima_e_nunca_acorda_antes():
    inicio = _sp(2026, 3, 10, 8, 4, 29) + timedelta(microseconds=500_000)
    mundo = Mundo(inicio, _sp(2026, 3, 10, 8, 10))
    mundo.rodar()
    assert mundo.dormidas[0] == 31
    assert all(isinstance(segundos, int) for segundos in mundo.dormidas)
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5) + timedelta(microseconds=500_000)]


def test_sono_longo_conta_os_dias_inteiros():
    # Sem o limite de 60 s, a conta até a próxima seria de quase um dia: os dias entram nos segundos.
    from vesper_cobranca.agendador import _segundos_ate

    assert _segundos_ate(_sp(2026, 3, 12, 8, 5), _sp(2026, 3, 10, 8, 5)) == 2 * 86_400
    assert _segundos_ate(_sp(2026, 3, 10, 8, 5), _sp(2026, 3, 10, 8, 4, 59)) == 1


def test_para_quando_pedem_sem_cortar_o_planejar(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 9, 0), _sp(2026, 3, 11, 9, 0))

    def pedir_para_parar(m: Mundo) -> None:
        m.parar_ja = True

    mundo.depois_de_executar = pedir_para_parar
    mundo.rodar()
    assert mundo.chamadas[-1] == ("terminar", DIA, 0)
    assert mundo.dormidas == []
    assert _mensagens(caplog)[-1] == "agendador_parado"


def test_ja_parado_nao_faz_nada(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 9, 0), _sp(2026, 3, 10, 9, 0))
    mundo.rodar()
    assert mundo.chamadas == [] and mundo.dormidas == []
    assert _mensagens(caplog) == ["agendador_iniciado horario=08:05 fuso=America/Sao_Paulo", "agendador_parado"]


def test_tempo_maximo_e_3_vezes_o_pior_caso_de_50_clientes_e_50_cobrancas():
    """A conta da spec da parte 2a, seção 1, refeita com as constantes do código."""
    timeout = inspect.signature(ApiAsaas.__init__).parameters["timeout_s"].default
    conexao = inspect.signature(criar_engine).parameters["timeout_conexao_s"].default
    paginas = math.ceil(50 / LIMITE_DE_PAGINA_DO_ASAAS)
    requisicoes = paginas + paginas + 50  # clientes, cobranças da janela, uma reconsulta cada
    medido = 1 + 2  # banco e processamento (0,47 s), subida do processo (2 s): 2026-12-11
    pior = requisicoes * 3 * timeout + conexao + medido  # conectar, enviar, ler: 10 s cada
    assert (requisicoes, pior) == (52, 1573)
    assert TEMPO_MAXIMO_DO_PLANEJAR_S == max(300, math.ceil(3 * pior / 60) * 60) == 4740


# ---- nova tentativa (VÃO 15) e níveis do término (M4) ------------------------------------------

FIM = _sp(2026, 3, 10, 8, 10)
MEIA_HORA = timedelta(minutes=30)


def _registros(caplog) -> list[tuple[int, str]]:
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == "vesper_cobranca.agendador"]


@pytest.mark.parametrize(
    "codigo, esperado", [(1, FIM + MEIA_HORA), (0, None), (2, None), (3, None), (124, None), (-9, None)],
    ids=["1", "0", "2", "3", "124", "-9"],
)
def test_nova_tentativa_em_so_para_codigo_1(codigo, esperado):
    assert nova_tentativa_em(DIA, Situacao(1, FIM, codigo)) == esperado


def test_nova_tentativa_em_sem_termino_nao_tem():
    assert nova_tentativa_em(DIA, SEM_TERMINO) is None


def test_nova_tentativa_em_para_na_tentativa_4():
    assert nova_tentativa_em(DIA, Situacao(3, FIM, 1)) == FIM + MEIA_HORA
    assert nova_tentativa_em(DIA, Situacao(4, FIM, 1)) is None


def test_nova_tentativa_em_nao_passa_do_dia():
    assert nova_tentativa_em(DIA, Situacao(1, _sp(2026, 3, 10, 23, 29, 59), 1)) == _sp(2026, 3, 10, 23, 59, 59)
    assert nova_tentativa_em(DIA, Situacao(1, _sp(2026, 3, 10, 23, 30), 1)) is None
    assert nova_tentativa_em(DIA, Situacao(1, _sp(2026, 3, 10, 23, 40), 1)) is None


def test_falha_1_tenta_de_novo_30_minutos_depois_do_fim(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 12, 0), codigos=[1, 0])
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5), _sp(2026, 3, 10, 8, 35)]
    assert mundo.linhas == {DIA: Situacao(2, _sp(2026, 3, 10, 8, 35), 0)}
    assert (
        logging.INFO,
        "planejar_agendado_nova_tentativa dia=2026-03-10 tentativa=2 em=2026-03-10T11:35:00+00:00",
    ) in _registros(caplog)
    assert "planejar_agendado_terminado dia=2026-03-10 tentativa=2 codigo=0" in _mensagens(caplog)


def test_acorda_exatamente_na_hora_da_nova_tentativa():
    # O planejar leva 20 s: a nova tentativa é 30 min depois do fim, não do começo, e em ponto.
    mundo = Mundo(_sp(2026, 3, 10, 8, 5), _sp(2026, 3, 10, 9, 0), codigos=[1, 0])

    def leva_vinte_segundos(m: Mundo) -> None:
        m.instante += timedelta(seconds=20)
        m.depois_de_executar = None

    mundo.depois_de_executar = leva_vinte_segundos
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5), _sp(2026, 3, 10, 8, 35, 20)]
    assert sum(mundo.dormidas[:30]) == 1800


def test_quatro_falhas_param_na_quarta(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 12, 0), codigos=[1, 1, 1, 1])
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, h, m) for h, m in [(8, 5), (8, 35), (9, 5), (9, 35)]]
    assert (
        logging.WARNING,
        "planejar_agendado_sem_nova_tentativa dia=2026-03-10 tentativa=4 motivo=limite",
    ) in _registros(caplog)
    assert mundo.linhas[DIA].tentativa == 4


@pytest.mark.parametrize("codigo", [3, 124, 2, -9, 0])
def test_codigo_diferente_de_1_nao_repete(codigo):
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 12, 0), codigo=codigo)
    mundo.rodar()
    assert len(mundo.execucoes()) == 1
    assert ("retomar", DIA) not in mundo.chamadas


def test_tempo_esgotado_emite_aviso(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 9, 0), codigo=124)
    mundo.rodar()
    assert (
        logging.WARNING,
        "planejar_agendado_tempo_esgotado dia=2026-03-10 tentativa=1 limite_s=4740",
    ) in _registros(caplog)


@pytest.mark.parametrize("codigo", [1, 2, 3, 124, -9])
def test_termino_diferente_de_0_sai_em_warning(caplog, codigo):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 8, 30), codigo=codigo)
    mundo.rodar()
    assert (
        logging.WARNING,
        f"planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo={codigo}",
    ) in _registros(caplog)


def test_termino_0_sai_em_info(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 8, 30))
    mundo.rodar()
    assert (logging.INFO, "planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo=0") in _registros(caplog)
    assert [nivel for nivel, _ in _registros(caplog) if nivel >= logging.WARNING] == []


def test_falha_as_2340_nao_tenta_no_dia_seguinte(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 23, 40), _sp(2026, 3, 11, 9, 0), codigos=[1, 0])
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 23, 40), _sp(2026, 3, 11, 8, 5)]
    assert (
        logging.WARNING,
        "planejar_agendado_sem_nova_tentativa dia=2026-03-10 tentativa=1 motivo=fim_do_dia",
    ) in _registros(caplog)


def test_fim_do_horario_de_verao_conta_30_minutos_reais():
    # 2019-02-17 00:00 (-02:00) voltou para 2019-02-16 23:00 (-03:00): a hora 23 se repete.
    primeira = datetime(2019, 2, 17, 1, 40, tzinfo=UTC)  # 23:40 de 16/02, a primeira vez (-02:00)
    assert primeira.astimezone(FUSO_SP).utcoffset() == timedelta(hours=-2)
    mundo = Mundo(primeira, primeira + timedelta(hours=1), codigos=[1, 0])
    mundo.rodar()
    execucoes = [e.astimezone(UTC) for e in mundo.execucoes()]
    assert execucoes == [primeira, primeira + MEIA_HORA]
    assert hoje_em_sao_paulo(execucoes[1]) == date(2019, 2, 16)  # 23:10 da segunda vez (-03:00)


def test_reinicio_com_falha_1_retoma_na_hora_da_regra(caplog):
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 20), _sp(2026, 3, 10, 10, 0), codigos=[0], linhas={DIA: Situacao(1, FIM, 1)})
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 40)]
    assert mundo.linhas == {DIA: Situacao(2, _sp(2026, 3, 10, 8, 40), 0)}
    assert _mensagens(caplog)[1:3] == [
        "planejar_agendado_ja_rodou dia=2026-03-10 tentativa=1 codigo=1",
        "planejar_agendado_nova_tentativa dia=2026-03-10 tentativa=2 em=2026-03-10T11:40:00+00:00",
    ]


def test_reinicio_depois_da_quarta_falha_nao_roda(caplog):
    caplog.set_level(logging.INFO)
    quarta = Situacao(4, _sp(2026, 3, 10, 9, 35), 1)
    mundo = Mundo(_sp(2026, 3, 10, 10, 0), _sp(2026, 3, 10, 12, 0), linhas={DIA: quarta})
    mundo.rodar()
    assert mundo.execucoes() == []
    assert ("retomar", DIA) not in mundo.chamadas
    assert "planejar_agendado_ja_rodou dia=2026-03-10 tentativa=4 codigo=1" in _mensagens(caplog)


def test_nova_tentativa_tomada_por_outro_larga_o_dia(caplog):
    # Outro agendador tomou a nova tentativa e está rodando: este deixa o dia com ele e dorme.
    caplog.set_level(logging.INFO)
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 12, 0), codigos=[1])

    def outro_tomou(m: Mundo) -> None:
        m.linhas[DIA] = Situacao(2, None, None)
        m.antes_de_retomar = None

    mundo.antes_de_retomar = outro_tomou
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5)]
    assert mundo.chamadas.count(("retomar", DIA)) == 1
    assert (logging.WARNING, "planejar_agendado_sem_termino dia=2026-03-10 tentativa=2") in _registros(caplog)


def test_nova_tentativa_de_outro_que_falhou_segue_a_regra():
    # Outro tomou às 08:35 e terminou às 08:36 com 1: este perde e espera a tentativa 3, às 09:06.
    mundo = Mundo(_sp(2026, 3, 10, 8, 0), _sp(2026, 3, 10, 12, 0), codigos=[1, 0])

    def outro_tomou_e_falhou(m: Mundo) -> None:
        m.linhas[DIA] = Situacao(2, _sp(2026, 3, 10, 8, 36), 1)
        m.antes_de_retomar = None

    mundo.antes_de_retomar = outro_tomou_e_falhou
    mundo.rodar()
    assert mundo.execucoes() == [_sp(2026, 3, 10, 8, 5), _sp(2026, 3, 10, 9, 6)]
    assert mundo.linhas == {DIA: Situacao(3, _sp(2026, 3, 10, 9, 6), 0)}
