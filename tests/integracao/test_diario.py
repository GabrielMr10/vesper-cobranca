"""O diário do agendador no banco: `situacao` e `retomar`, com o papel do sistema de teste.

O `retomar` é a nova tentativa (VÃO 15): um UPDATE condicional que só toma a linha com falha
geral (código 1), abaixo da tentativa 4 e com o fim há 30 minutos ou mais. Dois agendadores na
mesma hora: só um toma. A linha é posta pelo superusuário de teste (`banco`).
"""

import threading
from datetime import date, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import NoResultFound

from tests.integracao.travas import esperar_alguem_bloqueado
from vesper_cobranca.agendador import Situacao
from vesper_cobranca.db.agendamento import DiarioNoBanco
from vesper_cobranca.db.sessao import criar_engine
from vesper_cobranca.relogio import FUSO_SP

DIA = date(2026, 3, 10)
INICIO = datetime(2026, 3, 10, 8, 5, tzinfo=FUSO_SP)
FIM = datetime(2026, 3, 10, 8, 10, tzinfo=FUSO_SP)
MEIA_HORA = timedelta(minutes=30)

RETOMAR_DO_OUTRO = (
    "UPDATE execucoes_agendadas SET tentativa = tentativa + 1, iniciada_em = now(), "
    "terminada_em = NULL, codigo = NULL WHERE empresa_id = :e AND tarefa = 'planejar' AND dia = :d"
)


@pytest.fixture
def diario(url_banco, vesper_id):
    motor = criar_engine(url_banco)
    yield DiarioNoBanco(motor, vesper_id)
    motor.dispose()


def _por_linha(
    conexao, empresa_id: int, *, tentativa: int = 1, terminada_em: datetime | None = FIM, codigo: int | None = 1
) -> None:
    conexao.execute(
        sa.text(
            "INSERT INTO execucoes_agendadas (empresa_id, tarefa, dia, iniciada_em, terminada_em, codigo, tentativa) "
            "VALUES (:e, 'planejar', :d, :i, :f, :c, :t)"
        ),
        {"e": empresa_id, "d": DIA, "i": INICIO, "f": terminada_em, "c": codigo, "t": tentativa},
    )


def _linha(banco) -> tuple:
    with banco.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text("SELECT tentativa, iniciada_em, terminada_em, codigo FROM execucoes_agendadas")
            ).one()
        )


def test_situacao_le_a_linha(banco, vesper_id, diario):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id, tentativa=2)
    assert diario.situacao(DIA) == Situacao(tentativa=2, terminada_em=FIM, codigo=1)


def test_situacao_sem_termino(banco, vesper_id, diario):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id, terminada_em=None, codigo=None)
    assert diario.situacao(DIA) == Situacao(tentativa=1, terminada_em=None, codigo=None)


def test_situacao_sem_linha_levanta(banco, diario):
    with pytest.raises(NoResultFound):
        diario.situacao(DIA)


def test_retomar_toma_a_falha_1_trinta_minutos_depois_do_fim(banco, vesper_id, diario):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id)
    agora = FIM + MEIA_HORA
    assert diario.retomar(DIA, agora) == 2
    assert _linha(banco) == (2, agora, None, None)


@pytest.mark.parametrize(
    "linha, depois",
    [
        ({"terminada_em": None, "codigo": None}, MEIA_HORA),
        ({"codigo": 0}, MEIA_HORA),
        ({"codigo": 2}, MEIA_HORA),
        ({"codigo": 3}, MEIA_HORA),
        ({"codigo": 124}, MEIA_HORA),
        ({"tentativa": 4}, MEIA_HORA),
        ({}, MEIA_HORA - timedelta(seconds=1)),
    ],
    ids=["sem-termino", "codigo-0", "codigo-2", "codigo-3", "codigo-124", "tentativa-4", "fim-ha-29min59s"],
)
def test_retomar_recusa(banco, vesper_id, diario, linha, depois):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id, **linha)
    antes = _linha(banco)
    assert diario.retomar(DIA, FIM + depois) is None
    assert _linha(banco) == antes


def test_retomar_recusa_instante_sem_fuso(banco, vesper_id, diario):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id)
    with pytest.raises(ValueError, match="fuso"):
        diario.retomar(DIA, datetime(2026, 3, 10, 12, 0))
    assert _linha(banco)[0] == 1


def test_dois_retomar_ao_mesmo_tempo_so_um_toma(banco, vesper_id, diario):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id)
    barreira = threading.Barrier(2, timeout=30)
    resultados: list[int | None] = []

    def retomar() -> None:
        barreira.wait()
        resultados.append(diario.retomar(DIA, FIM + MEIA_HORA))

    linhas = [threading.Thread(target=retomar) for _ in range(2)]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join(timeout=60)
    assert sorted(resultados, key=str) == [2, None]
    assert _linha(banco)[0] == 2


@pytest.mark.parametrize("desfecho, esperado", [("commit", None), ("rollback", 2)], ids=["commit", "rollback"])
def test_retomar_preso_por_outro_espera(banco, vesper_id, diario, desfecho, esperado):
    with banco.begin() as conexao:
        _por_linha(conexao, vesper_id)
    resultado: dict[str, int | None] = {}
    with banco.connect() as outro:
        transacao = outro.begin()
        outro.execute(sa.text(RETOMAR_DO_OUTRO), {"e": vesper_id, "d": DIA})
        linha = threading.Thread(
            target=lambda: resultado.setdefault("tentativa", diario.retomar(DIA, FIM + MEIA_HORA))
        )
        linha.start()
        esperar_alguem_bloqueado(banco)
        if desfecho == "commit":
            transacao.commit()
        else:
            transacao.rollback()
    linha.join(timeout=60)
    assert resultado == {"tentativa": esperado}
    assert _linha(banco)[0] == 2
