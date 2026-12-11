"""O `planejar` agendado num processo filho, com tempo máximo (M5).

Cada rodada ganha um nome próprio, `vesper-planejar-<uuid4 em hexa>`, passado ao filho em
`PGAPPNAME`: a libpq o usa como `application_name` quando a URL não traz um, e nenhuma URL do
projeto traz. Dentro do limite, devolve o código do filho. Passado o limite, mata o filho (no
Linux, SIGKILL) e encerra as sessões do banco com o nome da rodada: morto o processo, o backend
dele pode seguir preso num comando, segurando uma trava, porque o Postgres só percebe que o
cliente saiu quando tenta falar com ele. Depois devolve 124, o código do `timeout` do GNU; o
`planejar` só sai com 0, 1, 2 ou 3.
"""

import logging
import subprocess
import uuid
from collections.abc import Callable, Mapping, Sequence

CODIGO_TEMPO_ESGOTADO = 124
PREFIXO_DO_NOME = "vesper-planejar-"

log = logging.getLogger(__name__)


def rodar_com_limite(
    comando: Sequence[str],
    limite_s: int,
    encerrar_sessoes: Callable[[str], int],
    *,
    ambiente: Mapping[str, str],
) -> int:
    """Roda o filho com o `ambiente` dado (o `cli`, único que lê o ambiente, passa o que leu) e o
    stdout herdado: o log JSON do filho segue no mesmo fluxo."""
    nome = PREFIXO_DO_NOME + uuid.uuid4().hex
    filho = subprocess.Popen(list(comando), env={**ambiente, "PGAPPNAME": nome})
    try:
        return filho.wait(timeout=limite_s)
    except subprocess.TimeoutExpired:
        filho.kill()
        filho.wait()
    sessoes = encerrar_sessoes(nome)
    log.warning("planejar_filho_encerrado sessoes=%d", sessoes)
    return CODIGO_TEMPO_ESGOTADO
