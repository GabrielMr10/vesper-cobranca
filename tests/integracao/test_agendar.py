"""`vesper-cobranca agendar` pelo `main`, com o banco de teste no papel do sistema.

O relógio só anda quando o agendar dorme, e o `planejar` é um falso que conta as chamadas sob
trava. "Uma vez por dia" é a linha única de `execucoes_agendadas`, reservada antes de chamar.
"""

import io
import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.ambiente import ambiente_de_teste
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.integracao.travas import esperar_alguem_bloqueado
from vesper_cobranca.agendador import TEMPO_MAXIMO_DO_PLANEJAR_S
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_FALHA_PARCIAL, CODIGO_OK, CODIGO_USO, main
from vesper_cobranca.relogio import FUSO_SP

DIA = date(2026, 3, 10)
BANCO_INEXISTENTE = "postgresql+psycopg://x:y@127.0.0.1:9/x"


def _sp(dia: date, hora: int, minuto: int = 0) -> datetime:
    return datetime(dia.year, dia.month, dia.day, hora, minuto, tzinfo=FUSO_SP)


class Tempo:
    """Relógio que só anda quando o agendar dorme; pede para parar depois de `voltas` sonos."""

    def __init__(self, inicio: datetime, *, voltas: int = 3, antes_da_primeira_leitura=None) -> None:
        self.instante = inicio.astimezone(timezone.utc)
        self.voltas = voltas
        self.dormidas = 0
        self._antes = antes_da_primeira_leitura

    def agora(self) -> datetime:
        if self._antes is not None:
            antes, self._antes = self._antes, None
            antes()
        return self.instante

    def dormir(self, segundos: int) -> None:
        self.dormidas += 1
        self.instante += timedelta(seconds=segundos)

    def deve_parar(self) -> bool:
        return self.dormidas >= self.voltas


class Planejar:
    """O planejar falso: conta as chamadas sob trava e demora o que for pedido. Com `codigos`, cada
    chamada devolve o próximo; com `tempo`, anota o instante de cada chamada."""

    def __init__(self, *, codigo: int = 0, demora: float = 0.0, codigos=None, tempo=None) -> None:
        self.codigo = codigo
        self.demora = demora
        self.codigos: list[int] | None = None if codigos is None else list(codigos)
        self.tempo = tempo
        self.instantes: list[datetime] = []
        self.chamadas = 0
        self._trava = threading.Lock()

    def __call__(self) -> int:
        with self._trava:
            self.chamadas += 1
            if self.tempo is not None:
                self.instantes.append(self.tempo.instante)
            codigo = self.codigo if self.codigos is None else self.codigos.pop(0)
        time.sleep(self.demora)
        return codigo


def _agendar(url_banco: str, tempo: Tempo, planejar: Planejar, **extras: str) -> int:
    # A URL leva a senha do papel de teste: guarde o código numa variável antes do assert, para o
    # pytest não mostrar a chamada (e a senha) na explicação da falha.
    return main(
        ["agendar"],
        ambiente=ambiente_de_teste(url_banco, **extras),
        relogio=tempo,
        transporte=FakeAsaas().transporte(),
        saida=io.StringIO(),
        dormir=tempo.dormir,
        deve_parar=tempo.deve_parar,
        executar_planejar=planejar,
    )


def _linhas(banco) -> list[tuple]:
    with banco.connect() as conexao:
        return [
            tuple(linha)
            for linha in conexao.execute(
                sa.text(
                    "SELECT dia, iniciada_em, terminada_em IS NOT NULL, codigo FROM execucoes_agendadas ORDER BY dia"
                )
            )
        ]


def _mensagens(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.agendador"]


def _inserir_sem_termino(conexao, empresa_id: int) -> None:
    conexao.execute(
        sa.text("INSERT INTO execucoes_agendadas (empresa_id, tarefa, dia, iniciada_em) VALUES (:e, 'planejar', :d, :i)"),
        {"e": empresa_id, "d": DIA, "i": _sp(DIA, 8, 5)},
    )


def test_dois_agendar_no_mesmo_dia_o_segundo_nao_chama_o_planejar(banco, url_banco, caplog):
    caplog.set_level(logging.INFO)
    planejar = Planejar()
    codigo = _agendar(url_banco, Tempo(_sp(DIA, 9)), planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 1
    codigo = _agendar(url_banco, Tempo(_sp(DIA, 15)), planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 1
    assert _linhas(banco) == [(DIA, _sp(DIA, 9), True, 0)]
    assert "planejar_agendado_ja_rodou dia=2026-03-10 tentativa=1 codigo=0" in _mensagens(caplog)


def test_no_dia_seguinte_chama(banco, url_banco):
    planejar = Planejar()
    codigo = _agendar(url_banco, Tempo(_sp(DIA, 9)), planejar)
    assert codigo == CODIGO_OK
    amanha = DIA + timedelta(days=1)
    codigo = _agendar(url_banco, Tempo(_sp(amanha, 8, 30)), planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 2
    assert [linha[0] for linha in _linhas(banco)] == [DIA, amanha]


def test_grava_o_codigo_do_planejar(banco, url_banco):
    codigo = _agendar(url_banco, Tempo(_sp(DIA, 9)), Planejar(codigo=1))
    assert codigo == CODIGO_OK
    assert _linhas(banco) == [(DIA, _sp(DIA, 9), True, 1)]


def test_dois_agendar_ao_mesmo_tempo_so_um_chama(banco, url_banco):
    planejar = Planejar(demora=0.5)
    barreira = threading.Barrier(2, timeout=30)
    codigos: list[int] = []

    def agendar() -> None:
        codigos.append(_agendar(url_banco, Tempo(_sp(DIA, 9), antes_da_primeira_leitura=barreira.wait), planejar))

    linhas = [threading.Thread(target=agendar) for _ in range(2)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(timeout=60)
    assert codigos == [CODIGO_OK, CODIGO_OK]
    assert planejar.chamadas == 1
    assert [(dia, terminou, codigo) for dia, _, terminou, codigo in _linhas(banco)] == [(DIA, True, 0)]


@pytest.mark.parametrize("desfecho, chamadas", [("commit", 0), ("rollback", 1)], ids=["commit", "rollback"])
def test_reserva_presa_por_outro_agendar_espera_e_nao_chama(banco, url_banco, vesper_id, caplog, desfecho, chamadas):
    caplog.set_level(logging.INFO)
    planejar = Planejar()
    resultado: dict[str, int] = {}
    with banco.connect() as presa:
        transacao = presa.begin()
        _inserir_sem_termino(presa, vesper_id)
        linha = threading.Thread(
            target=lambda: resultado.setdefault("codigo", _agendar(url_banco, Tempo(_sp(DIA, 9)), planejar))
        )
        linha.start()
        esperar_alguem_bloqueado(banco)
        if desfecho == "commit":
            transacao.commit()
        else:
            transacao.rollback()
    linha.join(timeout=60)
    erros = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert erros == []
    assert resultado == {"codigo": CODIGO_OK}
    assert planejar.chamadas == chamadas


def test_reinicio_depois_de_rodada_sem_termino_nao_chama(banco, url_banco, vesper_id, caplog):
    caplog.set_level(logging.INFO)
    with banco.begin() as conexao:
        _inserir_sem_termino(conexao, vesper_id)
    planejar = Planejar()
    codigo = _agendar(url_banco, Tempo(_sp(DIA, 9)), planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 0
    assert "planejar_agendado_sem_termino dia=2026-03-10 tentativa=1" in _mensagens(caplog)
    assert _linhas(banco) == [(DIA, _sp(DIA, 8, 5), False, None)]


def test_planejar_a_mao_nao_toca_a_tabela(banco, url_banco):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", DIA)
    codigo = main(
        ["planejar"],
        ambiente=ambiente_de_teste(url_banco),
        relogio=RelogioFixo(_sp(DIA, 9)),
        transporte=fake.transporte(),
        saida=io.StringIO(),
    )
    assert codigo == CODIGO_OK
    assert _linhas(banco) == []


@pytest.mark.parametrize(
    "extras",
    [{"ASAAS_BASE_URL": "https://api-sandbox.asaas.com/v3"}, {"VESPER_AMBIENTE": "Sandbox"}],
    ids=["url-do-asaas", "ambiente-torto"],
)
def test_agendar_confere_a_configuracao_ao_subir(banco, url_banco, extras):
    tempo = Tempo(_sp(DIA, 9))
    planejar = Planejar()
    codigo = _agendar(url_banco, tempo, planejar, **extras)
    assert codigo == CODIGO_USO
    assert (tempo.dormidas, planejar.chamadas) == (0, 0)
    assert _linhas(banco) == []


def test_agendar_sem_banco_falha_com_1_sem_chamar():
    tempo = Tempo(_sp(DIA, 9))
    planejar = Planejar()
    codigo = _agendar(BANCO_INEXISTENTE, tempo, planejar)
    assert codigo == CODIGO_FALHA
    assert (tempo.dormidas, planejar.chamadas) == (0, 0)


def test_agendar_sem_planejar_injetado_usa_o_filho_com_o_tempo_maximo(banco, url_banco, monkeypatch):
    chamadas: list[tuple] = []

    def registrar(comando, limite_s, encerrar, *, ambiente) -> int:
        # O ambiente leva a URL com a senha: só o booleano entra no registro.
        chamadas.append((list(comando), limite_s, encerrar("vesper-planejar-ninguem"), ambiente is dado))
        return 0

    monkeypatch.setattr("vesper_cobranca.cli.rodar_com_limite", registrar)
    tempo = Tempo(_sp(DIA, 9))
    dado = ambiente_de_teste(url_banco)
    codigo = main(
        ["agendar"],
        ambiente=dado,
        relogio=tempo,
        transporte=FakeAsaas().transporte(),
        saida=io.StringIO(),
        dormir=tempo.dormir,
        deve_parar=tempo.deve_parar,
    )
    assert codigo == CODIGO_OK
    assert chamadas == [(["vesper-cobranca", "planejar"], TEMPO_MAXIMO_DO_PLANEJAR_S, 0, True)]
    assert _linhas(banco) == [(DIA, _sp(DIA, 9), True, 0)]


# ---- nova tentativa no mesmo dia (VÃO 15) ------------------------------------------------------


def _tentativa_e_codigo(banco) -> list[tuple]:
    with banco.connect() as conexao:
        return [tuple(l) for l in conexao.execute(sa.text("SELECT tentativa, codigo FROM execucoes_agendadas"))]


def _inserir_falha_1(conexao, empresa_id: int) -> None:
    conexao.execute(
        sa.text(
            "INSERT INTO execucoes_agendadas (empresa_id, tarefa, dia, iniciada_em, terminada_em, codigo) "
            "VALUES (:e, 'planejar', :d, :i, :f, 1)"
        ),
        {"e": empresa_id, "d": DIA, "i": _sp(DIA, 8, 5), "f": _sp(DIA, 8, 10)},
    )


def test_falha_1_tenta_de_novo_e_grava_a_tentativa(banco, url_banco):
    tempo = Tempo(_sp(DIA, 8), voltas=40)
    planejar = Planejar(codigos=[1, 0], tempo=tempo)
    codigo = _agendar(url_banco, tempo, planejar)
    assert codigo == CODIGO_OK
    assert planejar.instantes == [_sp(DIA, 8, 5), _sp(DIA, 8, 35)]
    assert _tentativa_e_codigo(banco) == [(2, 0)]


def test_tempo_esgotado_nao_repete(banco, url_banco):
    tempo = Tempo(_sp(DIA, 8), voltas=40)
    planejar = Planejar(codigos=[124], tempo=tempo)
    codigo = _agendar(url_banco, tempo, planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 1
    assert _tentativa_e_codigo(banco) == [(1, 124)]


def test_falha_parcial_nao_repete(banco, url_banco, caplog):
    caplog.set_level(logging.INFO)
    tempo = Tempo(_sp(DIA, 8), voltas=40)
    planejar = Planejar(codigos=[CODIGO_FALHA_PARCIAL], tempo=tempo)
    codigo = _agendar(url_banco, tempo, planejar)
    assert codigo == CODIGO_OK
    assert planejar.chamadas == 1
    assert _tentativa_e_codigo(banco) == [(1, 3)]
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert avisos == ["planejar_agendado_terminado dia=2026-03-10 tentativa=1 codigo=3"]


def test_reinicio_entre_tentativas_roda_uma_vez_na_hora(banco, url_banco, vesper_id):
    with banco.begin() as conexao:
        _inserir_falha_1(conexao, vesper_id)
    tempo = Tempo(_sp(DIA, 8, 20), voltas=25)
    planejar = Planejar(codigos=[0], tempo=tempo)
    codigo = _agendar(url_banco, tempo, planejar)
    assert codigo == CODIGO_OK
    assert planejar.instantes == [_sp(DIA, 8, 40)]
    assert _tentativa_e_codigo(banco) == [(2, 0)]


def test_dois_agendar_na_hora_da_nova_tentativa_so_um_chama(banco, url_banco, vesper_id):
    with banco.begin() as conexao:
        _inserir_falha_1(conexao, vesper_id)
    planejar = Planejar(demora=0.5)
    barreira = threading.Barrier(2, timeout=30)
    codigos: list[int] = []

    def agendar() -> None:
        codigos.append(_agendar(url_banco, Tempo(_sp(DIA, 9), antes_da_primeira_leitura=barreira.wait), planejar))

    linhas = [threading.Thread(target=agendar) for _ in range(2)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(timeout=60)
    assert codigos == [CODIGO_OK, CODIGO_OK]
    assert planejar.chamadas == 1
    assert _tentativa_e_codigo(banco) == [(2, 0)]


@pytest.mark.parametrize("desfecho, chamadas", [("commit", 0), ("rollback", 1)], ids=["commit", "rollback"])
def test_nova_tentativa_presa_por_outro_agendar_espera(banco, url_banco, vesper_id, caplog, desfecho, chamadas):
    caplog.set_level(logging.INFO)
    with banco.begin() as conexao:
        _inserir_falha_1(conexao, vesper_id)
    planejar = Planejar()
    resultado: dict[str, int] = {}
    with banco.connect() as presa:
        transacao = presa.begin()
        presa.execute(
            sa.text(
                "UPDATE execucoes_agendadas SET tentativa = tentativa + 1, iniciada_em = now(), "
                "terminada_em = NULL, codigo = NULL WHERE empresa_id = :e AND dia = :d"
            ),
            {"e": vesper_id, "d": DIA},
        )
        linha = threading.Thread(
            target=lambda: resultado.setdefault("codigo", _agendar(url_banco, Tempo(_sp(DIA, 9)), planejar))
        )
        linha.start()
        esperar_alguem_bloqueado(banco)
        if desfecho == "commit":
            transacao.commit()
        else:
            transacao.rollback()
    linha.join(timeout=60)
    erros = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert erros == []
    assert resultado == {"codigo": CODIGO_OK}
    assert planejar.chamadas == chamadas
