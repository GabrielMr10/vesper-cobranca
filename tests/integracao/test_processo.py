"""O `planejar` agendado num processo filho, com tempo máximo (M5).

O filho preso é um Python curto que abre uma sessão no banco de teste, como o sistema, e fica
num `pg_sleep`. Passado o limite, o filho morre, a sessão dele cai e a de outro fica. O conninfo
vai ao filho por uma variável do ambiente dado, nunca pela linha de comando.
"""

import logging
import os
import re
import sys
import time

import psycopg
import sqlalchemy as sa

from vesper_cobranca.db.agendamento import encerrar_sessoes
from vesper_cobranca.db.sessao import criar_engine
from vesper_cobranca.processo import CODIGO_TEMPO_ESGOTADO, PREFIXO_DO_NOME, rodar_com_limite

VARIAVEL = "VESPER_TESTE_CONNINFO"
FILHO_PRESO = (
    "import os, psycopg\n"
    f"with psycopg.connect(os.environ['{VARIAVEL}']) as conexao:\n"
    "    conexao.execute('SELECT pg_sleep(30)')\n"
)
FILHO_QUE_SAI_COM_3 = "import sys; sys.exit(3)"
FILHO_QUE_MOSTRA_O_NOME = "import os; print(os.environ['PGAPPNAME'], flush=True)"
FILHO_QUE_MOSTRA_A_MARCA = "import os; print(os.environ.get('VESPER_TESTE_MARCA', '-'), flush=True)"


def _conninfo(url_banco: str) -> str:
    return sa.engine.make_url(url_banco).set(drivername="postgresql").render_as_string(hide_password=False)


def _responde(conexao: psycopg.Connection) -> bool:
    """Se a sessão ainda está viva. Derrubada pelo servidor, vira False: a falha é de asserção."""
    try:
        return conexao.execute("SELECT 1").fetchone() == (1,)
    except psycopg.OperationalError:
        return False


def _sessoes_de_rodadas(banco) -> set[int]:
    """Os pids das sessões de qualquer rodada do `planejar` no banco. O teste compara o antes e o
    depois: uma rodada anterior cujo filho não teve a sessão encerrada (a P1 roda o mutante logo
    antes) pode seguir no `pg_sleep` por até 30 s."""
    with banco.connect() as conexao:
        return set(
            conexao.execute(
                sa.text("SELECT pid FROM pg_stat_activity WHERE starts_with(application_name, :p)"),
                {"p": PREFIXO_DO_NOME},
            ).scalars()
        )


def test_filho_preso_e_morto_no_limite_com_124_e_a_sessao_dele_cai(banco, url_banco, caplog):
    caplog.set_level(logging.WARNING)
    conninfo = _conninfo(url_banco)
    antes = _sessoes_de_rodadas(banco)
    motor = criar_engine(url_banco)
    nomes: list[str] = []
    encerradas: list[int] = []

    def encerrar(nome: str) -> int:
        nomes.append(nome)
        encerradas.append(encerrar_sessoes(motor, nome))
        return encerradas[-1]

    try:
        with psycopg.connect(conninfo, application_name="testemunha", autocommit=True) as testemunha:
            comeco = time.monotonic()
            codigo = rodar_com_limite(
                [sys.executable, "-c", FILHO_PRESO], 6, encerrar, ambiente={**os.environ, VARIAVEL: conninfo}
            )
            demorou = time.monotonic() - comeco
            testemunha_responde = _responde(testemunha)
    finally:
        motor.dispose()
    restantes = len(_sessoes_de_rodadas(banco) - antes)  # fora do assert: a explicação mostraria o engine
    assert codigo == CODIGO_TEMPO_ESGOTADO
    assert demorou < 20
    assert restantes == 0  # a sessão do filho morto caiu
    assert testemunha_responde is True  # a de outro, do mesmo papel, ficou
    assert len(nomes) == 1
    assert nomes[0].startswith(PREFIXO_DO_NOME)
    assert encerradas == [1]
    avisos = [
        (r.levelno, r.getMessage()) for r in caplog.records if r.name == "vesper_cobranca.processo"
    ]
    assert avisos == [(logging.WARNING, "planejar_filho_encerrado sessoes=1")]


def test_filho_que_termina_devolve_o_codigo_dele_e_nao_encerra_nada():
    encerrados: list[str] = []

    def encerrar(nome: str) -> int:
        encerrados.append(nome)
        return 0

    codigo = rodar_com_limite([sys.executable, "-c", FILHO_QUE_SAI_COM_3], 60, encerrar, ambiente=os.environ)
    assert codigo == 3
    assert encerrados == []


def test_cada_rodada_tem_um_nome_proprio(capfd):
    def nao_encerra(nome: str) -> int:
        raise AssertionError("o filho terminou: nada a encerrar")

    for _ in range(2):
        comando = [sys.executable, "-c", FILHO_QUE_MOSTRA_O_NOME]
        codigo = rodar_com_limite(comando, 60, nao_encerra, ambiente=os.environ)
        assert codigo == 0
    nomes = capfd.readouterr().out.split()
    assert len(nomes) == 2
    assert all(re.fullmatch(r"vesper-planejar-[0-9a-f]{32}", nome) for nome in nomes)
    assert nomes[0] != nomes[1]


def test_o_filho_recebe_o_ambiente_dado(capfd, monkeypatch):
    monkeypatch.delenv("VESPER_TESTE_MARCA", raising=False)

    def nao_encerra(nome: str) -> int:
        raise AssertionError("o filho terminou: nada a encerrar")

    comando = [sys.executable, "-c", FILHO_QUE_MOSTRA_A_MARCA]
    com_a_marca = rodar_com_limite(comando, 60, nao_encerra, ambiente={**os.environ, "VESPER_TESTE_MARCA": "dada"})
    sem_a_marca = rodar_com_limite(comando, 60, nao_encerra, ambiente=os.environ)
    assert (com_a_marca, sem_a_marca) == (0, 0)
    assert capfd.readouterr().out.split() == ["dada", "-"]
