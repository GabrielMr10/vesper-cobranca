"""Guardas dos arquivos de produção: o init do Postgres e a imagem do sistema (cresce com o compose).

A imagem: cada regra de `ci.producao` sobre `docker/producao/Dockerfile` devolve nada, e o
ignore libera exatamente o que a imagem copia.

O teste de integração roda o mesmo `papeis.psql` por um executor que troca `:'x'` por literal e
`:"x"` por identificador, comando a comando. Para ele ser fiel ao psql, o arquivo só pode usar
essas duas formas de variável, nenhum comando de barra e nenhum comentário no fim de uma linha
de SQL.
"""

import re
import subprocess
from pathlib import Path

import pytest

from ci.producao import REGRAS_DO_DOCKERFILE, problemas_do_ignore, regras_do_ignore
from vesper_cobranca.db.permissoes import PAPEL_DO_SISTEMA, PAPEL_DONO

RAIZ = Path(__file__).resolve().parents[2]
INIT = RAIZ / "docker" / "producao" / "postgres-init"
DOCKERFILE = RAIZ / "docker" / "producao" / "Dockerfile"
IGNORE = RAIZ / "docker" / "producao" / "Dockerfile.dockerignore"
LIBERADOS = ["pyproject.toml", "uv.lock", ".python-version", "README.md", "src/", "alembic.ini", "migrations/"]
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


@pytest.mark.parametrize("regra", sorted(REGRAS_DO_DOCKERFILE))
def test_dockerfile_de_producao(regra):
    problemas = REGRAS_DO_DOCKERFILE[regra](DOCKERFILE.read_text(encoding="utf-8"))
    assert problemas == []


def test_ignore_de_producao():
    assert problemas_do_ignore(IGNORE.read_text(encoding="utf-8")) == []


def test_ignore_libera_so_o_que_a_imagem_usa():
    regras = regras_do_ignore(IGNORE.read_text(encoding="utf-8"))
    assert regras == ["*", *[f"!{caminho}" for caminho in LIBERADOS], "**/__pycache__"]


def test_cada_copy_do_contexto_esta_liberado():
    # COPY sem --from lê do contexto: cada origem tem de estar na lista do ignore, e vice-versa.
    origens: set[str] = set()
    for linha in DOCKERFILE.read_text(encoding="utf-8").split("\n"):
        palavras = linha.split()
        if palavras[:1] == ["COPY"] and not any(p.startswith("--from=") for p in palavras):
            origens.update(palavras[1:-1])
    assert sorted(origens) == sorted(LIBERADOS)
