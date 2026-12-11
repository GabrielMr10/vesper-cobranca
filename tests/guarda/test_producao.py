"""Guardas dos arquivos de produção: o init do Postgres, a imagem do sistema e o compose.

A imagem: cada regra de `ci.producao` sobre `docker/producao/Dockerfile` devolve nada, e o
ignore libera exatamente o que a imagem copia.

O teste de integração roda o mesmo `papeis.psql` por um executor que troca `:'x'` por literal e
`:"x"` por identificador, comando a comando. Para ele ser fiel ao psql, o arquivo só pode usar
essas duas formas de variável, nenhum comando de barra e nenhum comentário no fim de uma linha
de SQL.
"""

import ast
import re
import subprocess
from pathlib import Path

import pytest

from ci.producao import BUILD, REGRAS_DO_COMPOSE, REGRAS_DO_DOCKERFILE, problemas_do_ignore, regras_do_ignore
from vesper_cobranca.db.permissoes import PAPEL_DO_SISTEMA, PAPEL_DONO

RAIZ = Path(__file__).resolve().parents[2]
INIT = RAIZ / "docker" / "producao" / "postgres-init"
DOCKERFILE = RAIZ / "docker" / "producao" / "Dockerfile"
IGNORE = RAIZ / "docker" / "producao" / "Dockerfile.dockerignore"
COMPOSE = RAIZ / "compose.producao.yml"
COMPOSE_DE_DESENVOLVIMENTO = RAIZ / "docker-compose.yml"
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


def test_02_rede_e_executavel():
    # O mesmo motivo do 01-papeis.sh: executado, o código de saída é o do script.
    saida = subprocess.run(
        ["git", "ls-files", "-s", "docker/producao/postgres-init/02-rede.sh"],
        cwd=RAIZ,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert saida.split(" ", 1)[0] == "100755"


# O 02-rede.sh, sem comentários nem linhas em branco: confere a regra da imagem uma vez, põe o
# reject do superusuário logo antes dela (o `i` do sed insere antes) e confere a linha nova uma
# vez. Cada passo só roda se o anterior deu certo, e o último dá o código do script.
LINHAS_DO_02_REDE = [
    "regra='host all all all scram-sha-256'",
    'recusa="host all $POSTGRES_USER all reject"',
    'hba="$PGDATA/pg_hba.conf"',
    '[ "$(grep -cxF "$regra" "$hba")" = 1 ] &&',
    '    sed -i "/^$regra\\$/i $recusa" "$hba" &&',
    '    [ "$(grep -cxF "$recusa" "$hba")" = 1 ]',
]


def test_02_rede_poe_o_reject_do_superusuario_antes_da_regra_da_imagem():
    texto = (INIT / "02-rede.sh").read_text(encoding="utf-8")
    linhas = [linha for linha in texto.split("\n") if linha.strip() and not linha.lstrip().startswith("#")]
    assert linhas == LINHAS_DO_02_REDE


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


@pytest.mark.parametrize("regra", sorted(REGRAS_DO_COMPOSE))
def test_compose_de_producao(regra):
    problemas = REGRAS_DO_COMPOSE[regra](
        COMPOSE.read_text(encoding="utf-8"), COMPOSE_DE_DESENVOLVIMENTO.read_text(encoding="utf-8")
    )
    assert problemas == []


def test_o_compose_aponta_para_arquivos_que_existem():
    texto = COMPOSE.read_text(encoding="utf-8")
    assert (RAIZ / BUILD["dockerfile"]) == DOCKERFILE
    assert "./docker/producao/postgres-init:" in texto and INIT.is_dir()


PROVA_DO_ZERO = RAIZ / "provas" / "producao" / "prova_do_zero.py"


def test_a_prova_do_zero_nunca_le_o_ambiente_nem_sobe_o_sistema():
    # Nenhum texto do script pede ao docker o que mostraria o ambiente, e o sistema nunca sobe
    # com o agendador: o "up" só leva as migrações (que trazem o postgres).
    arvore = ast.parse(PROVA_DO_ZERO.read_text(encoding="utf-8"))
    textos = [no.value for no in ast.walk(arvore) if isinstance(no, ast.Constant) and isinstance(no.value, str)]
    proibidos = sorted({"inspect", "history", "config", "printenv", "env"} & set(textos))
    assert proibidos == []
    chamadas_de_up = [
        [a.value for a in no.args if isinstance(a, ast.Constant)]
        for no in ast.walk(arvore)
        if isinstance(no, ast.Call) and no.args and isinstance(no.args[0], ast.Constant) and no.args[0].value == "up"
    ]
    assert chamadas_de_up == [["up", "-d", "--wait", "postgres"], ["up", "-d", "migracoes"]]
    assert '"--env-file", str(self.vazio)' in PROVA_DO_ZERO.read_text(encoding="utf-8")
