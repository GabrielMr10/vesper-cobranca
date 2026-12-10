"""Guardas dos arquivos de produção: o init do Postgres (cresce com a imagem e o compose).

O teste de integração roda o mesmo `papeis.psql` por um executor que troca `:'x'` por literal e
`:"x"` por identificador, comando a comando. Para ele ser fiel ao psql, o arquivo só pode usar
essas duas formas de variável, nenhum comando de barra e nenhum comentário no fim de uma linha
de SQL.
"""

import re
import subprocess
from pathlib import Path

from vesper_cobranca.db.permissoes import PAPEL_DO_SISTEMA, PAPEL_DONO

RAIZ = Path(__file__).resolve().parents[2]
INIT = RAIZ / "docker" / "producao" / "postgres-init"
_CITADA = re.compile(r""":'([a-z_]+)'|:"([a-z_]+)\"""")
VARIAVEIS = {"banco", "dono", "sistema", "verificador_dono", "verificador_sistema"}


def _linhas_de_sql() -> list[str]:
    texto = (INIT / "papeis.psql").read_text(encoding="utf-8")
    return [linha for linha in texto.split("\n") if not linha.lstrip().startswith("--")]


def _variaveis_do_sh() -> dict[str, str]:
    texto = (INIT / "01-papeis.sh").read_text(encoding="utf-8")
    return dict(re.findall(r"-v ([A-Za-z_]+)=(\S+)", texto))


def test_papeis_psql_so_usa_variaveis_citadas():
    linhas = _linhas_de_sql()
    assert [linha for linha in linhas if linha.lstrip().startswith("\\")] == []
    assert [linha for linha in linhas if "--" in linha] == []
    sobra = _CITADA.sub("", "\n".join(linhas))
    assert ":" not in sobra
    usadas = {literal or identificador for literal, identificador in _CITADA.findall("\n".join(linhas))}
    assert usadas == VARIAVEIS


def test_o_sh_passa_cada_variavel_do_psql():
    variaveis = _variaveis_do_sh()
    assert set(variaveis) == VARIAVEIS | {"ON_ERROR_STOP"}
    assert variaveis["ON_ERROR_STOP"] == "1"


def test_nomes_dos_papeis_batem():
    variaveis = _variaveis_do_sh()
    assert (variaveis["dono"], variaveis["sistema"]) == (PAPEL_DONO, PAPEL_DO_SISTEMA)


def test_o_sh_tem_o_bit_de_execucao():
    # A imagem executa o .sh com o bit; sem ele, carrega com `source` (também funciona, mas o
    # código de saída vira o do entrypoint). O git guarda o modo: 100755.
    saida = subprocess.run(
        ["git", "ls-files", "-s", "docker/producao/postgres-init/01-papeis.sh"],
        cwd=RAIZ,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert saida.split(" ", 1)[0] == "100755"
