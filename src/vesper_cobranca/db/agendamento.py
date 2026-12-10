"""O diário do agendador no banco: a linha de cada dia em `execucoes_agendadas`.

`reservar` é um `INSERT ... ON CONFLICT DO NOTHING RETURNING id` numa transação própria: com a
linha única, dois agendadores ao mesmo tempo não reservam o mesmo dia. Se outro está no meio da
reserva, o Postgres faz este esperar; quando o outro confirma, este não reserva, e quando o outro
desfaz, este reserva. Uma consulta antes do INSERT não vê a linha ainda não confirmada e
terminaria em erro de linha única.
"""

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy import Engine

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
