"""O diário do agendador no banco: a linha de cada dia em `execucoes_agendadas`.

`reservar` é um `INSERT ... ON CONFLICT DO NOTHING RETURNING id` numa transação própria: com a
linha única, dois agendadores ao mesmo tempo não reservam o mesmo dia. Se outro está no meio da
reserva, o Postgres faz este esperar; quando o outro confirma, este não reserva, e quando o outro
desfaz, este reserva. Uma consulta antes do INSERT não vê a linha ainda não confirmada e
terminaria em erro de linha única.

`retomar` é a nova tentativa (VÃO 15), na mesma linha: um UPDATE condicional, numa transação
própria, que só toma a linha terminada com falha geral (código 1), abaixo da tentativa 4 e com o
fim há 30 minutos ou mais. A mesma garantia vale: se outro está no meio de um `retomar`, este
espera; quando o outro confirma, o Postgres reavalia o WHERE na linha nova (código nulo) e este
não toma; quando o outro desfaz, este toma. Não há consulta antes do UPDATE.

`encerrar_sessoes` derruba as sessões de um filho morto pelo tempo máximo, pelo nome da rodada
(`application_name`), só do próprio papel e fora a sessão que pergunta. Um papel encerra as
próprias sessões sem permissão extra.
"""

from datetime import date, datetime, timezone

import sqlalchemy as sa
from sqlalchemy import Engine

from vesper_cobranca.agendador import (
    CODIGO_QUE_REPETE,
    ESPACO_ENTRE_TENTATIVAS,
    MAXIMO_DE_TENTATIVAS,
    Situacao,
)

TAREFA_PLANEJAR = "planejar"


class DiarioNoBanco:
    def __init__(self, engine: Engine, empresa_id: int, tarefa: str = TAREFA_PLANEJAR) -> None:
        self._engine = engine
        self._empresa_id = empresa_id
        self._tarefa = tarefa

    def _chave(self, dia: date) -> dict[str, object]:
        return {"empresa_id": self._empresa_id, "tarefa": self._tarefa, "dia": dia}

    def reservar(self, dia: date, agora: datetime) -> bool:
        with self._engine.begin() as conexao:
            reservada = conexao.execute(
                sa.text(
                    "INSERT INTO execucoes_agendadas (empresa_id, tarefa, dia, iniciada_em) "
                    "VALUES (:empresa_id, :tarefa, :dia, :agora) "
                    "ON CONFLICT (empresa_id, tarefa, dia) DO NOTHING RETURNING id"
                ),
                {**self._chave(dia), "agora": agora},
            ).scalar_one_or_none()
        return reservada is not None

    def terminar(self, dia: date, agora: datetime, codigo: int) -> None:
        with self._engine.begin() as conexao:
            gravada = conexao.execute(
                sa.text(
                    "UPDATE execucoes_agendadas SET terminada_em = :agora, codigo = :codigo "
                    "WHERE empresa_id = :empresa_id AND tarefa = :tarefa AND dia = :dia "
                    "AND terminada_em IS NULL RETURNING id"
                ),
                {**self._chave(dia), "agora": agora, "codigo": codigo},
            ).scalar_one_or_none()
        if gravada is None:
            raise RuntimeError("a linha do dia sumiu ou já tinha término: o fim não foi gravado")

    def situacao(self, dia: date) -> Situacao:
        """A linha do dia como está. Levanta se ela não existe: só se lê o dia já reservado."""
        with self._engine.connect() as conexao:
            linha = conexao.execute(
                sa.text(
                    "SELECT tentativa, terminada_em, codigo FROM execucoes_agendadas "
                    "WHERE empresa_id = :empresa_id AND tarefa = :tarefa AND dia = :dia"
                ),
                self._chave(dia),
            ).one()
        return Situacao(tentativa=linha.tentativa, terminada_em=linha.terminada_em, codigo=linha.codigo)

    def retomar(self, dia: date, agora: datetime) -> int | None:
        """Toma a nova tentativa do dia: devolve o número dela, ou None se a linha não cabe na regra
        ou se outro agendador a tomou antes."""
        if agora.tzinfo is None:
            raise ValueError("instante sem fuso: o espaço entre tentativas é contado em UTC")
        with self._engine.begin() as conexao:
            return conexao.execute(
                sa.text(
                    "UPDATE execucoes_agendadas SET tentativa = tentativa + 1, iniciada_em = :agora, "
                    "terminada_em = NULL, codigo = NULL "
                    "WHERE empresa_id = :empresa_id AND tarefa = :tarefa AND dia = :dia "
                    "AND codigo = :codigo_que_repete AND tentativa < :maximo AND terminada_em <= :fim_ate "
                    "RETURNING tentativa"
                ),
                {
                    **self._chave(dia),
                    "agora": agora,
                    "codigo_que_repete": CODIGO_QUE_REPETE,
                    "maximo": MAXIMO_DE_TENTATIVAS,
                    "fim_ate": agora.astimezone(timezone.utc) - ESPACO_ENTRE_TENTATIVAS,
                },
            ).scalar_one_or_none()

    def terminou(self, dia: date) -> bool:
        with self._engine.connect() as conexao:
            return bool(
                conexao.execute(
                    sa.text(
                        "SELECT terminada_em IS NOT NULL FROM execucoes_agendadas "
                        "WHERE empresa_id = :empresa_id AND tarefa = :tarefa AND dia = :dia"
                    ),
                    self._chave(dia),
                ).scalar_one()
            )


def encerrar_sessoes(engine: Engine, nome: str) -> int:
    """Encerra as sessões com o `application_name` da rodada e devolve quantas caíram. Espera até
    5 s por sessão."""
    with engine.begin() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT count(*) FILTER (WHERE encerrada) FROM ("
                "SELECT pg_terminate_backend(pid, 5000) AS encerrada FROM pg_stat_activity "
                "WHERE application_name = :nome AND usename = current_user AND pid <> pg_backend_pid()"
                ") AS s"
            ),
            {"nome": nome},
        ).scalar_one()
