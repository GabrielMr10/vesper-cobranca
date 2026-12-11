"""Limites do banco, aplicados pelo `migrar` a cada deploy: `ALTER DATABASE <banco> SET`.

Valem para as sessões novas de todos os papéis no banco, inclusive o dono e o superusuário:
- `statement_timeout` (30 s): o comando mais longo do `planejar` medido leva milissegundos;
- `lock_timeout` (5 s): as transações do sistema são curtas (a reserva do dia, o plano);
- `idle_in_transaction_session_timeout` (60 s): nenhum código do sistema deixa transação aberta
  durante rede ou terminal.

Um comando cortado vira `OperationalError` (`QueryCanceled` ou `LockNotAvailable`) e cai na
barreira que já existe: `banco_indisponivel` e código 1, que no `planejar` agendado tem nova
tentativa. **Não é barreira de segurança, só robustez:** qualquer sessão muda esses valores para
si com `SET`. O `ALTER DATABASE` é do dono do banco, que é o papel do `migrar`; o dono não tem
`CREATEROLE` e não muda os padrões de outro papel. Se uma migração futura precisar de mais tempo,
o `migrar` sobe o limite na própria sessão.
"""

from collections.abc import Mapping
from types import MappingProxyType

import sqlalchemy as sa
from sqlalchemy.engine import Connection

LIMITES: Mapping[str, str] = MappingProxyType(
    {
        "statement_timeout": "30s",
        "lock_timeout": "5s",
        "idle_in_transaction_session_timeout": "60s",
    }
)


def aplicar_limites(conexao: Connection) -> None:
    """Grava os limites no banco atual. Idempotente: o `SET` de novo troca o valor, não duplica."""
    banco = conexao.execute(sa.text("SELECT current_database()")).scalar_one()
    nome = conexao.dialect.identifier_preparer.quote_identifier(banco)
    for parametro, valor in LIMITES.items():
        # Parâmetro e valor vêm só de LIMITES, constantes deste módulo; o nome do banco vai citado.
        conexao.exec_driver_sql(f"ALTER DATABASE {nome} SET {parametro} = '{valor}'")
