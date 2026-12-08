from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def criar_engine(url: str, *, timeout_conexao_s: int = 10) -> Engine:
    """Engine do Postgres (driver psycopg 3: URL `postgresql+psycopg://...`).

    O timeout de conexão evita que uma execução agendada fique pendurada para sempre se o
    banco não responder (ex.: `localhost` resolvido para IPv6 numa porta só IPv4).
    """
    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,  # erros do banco sem nomes/e-mails/telefones nos parâmetros
        connect_args={"connect_timeout": timeout_conexao_s},
    )
