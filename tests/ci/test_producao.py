"""Regras do Dockerfile de produção e do ignore dele, com exemplos bons e ruins.

Cada regra devolve um problema por item, e todo problema começa com ``Dockerfile:`` (ou
``Dockerfile.dockerignore:``), para o texto do problema servir de sintoma nas provas.
"""

import pytest

from ci.gitleaks import chaves_falsas
from ci.producao import REGRAS_DO_DOCKERFILE, problemas_do_ignore

D = "c" * 64
PYTHON = f"python:3.13.18-slim@sha256:{D}"
UV = f"ghcr.io/astral-sh/uv:0.13.13@sha256:{D}"

BOM = f"""# syntax e comentários não contam
FROM {PYTHON} AS construcao
COPY --from={UV} /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \\
    UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM {PYTHON} AS final
RUN groupadd --gid 10001 vesper && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin vesper
COPY --from=construcao /opt/venv /opt/venv
WORKDIR /app
USER 10001:10001
"""


def _com(trocar: str, por: str) -> str:
    assert BOM.count(trocar) == 1, trocar
    return BOM.replace(trocar, por)


def _sem_user() -> str:
    return _com("USER 10001:10001\n", "")


def _chave_no_label() -> str:
    # A chave falsa é montada aqui: nem o arquivo nem o id do caso a contêm.
    return BOM + f'LABEL nota="{chaves_falsas()["producao"]}"\n'


RUINS = {
    "digest": {
        "from-so-tag": lambda: _com(f"FROM {PYTHON} AS construcao", "FROM python:3.13 AS construcao"),
        "copy-from-so-tag": lambda: _com(f"COPY --from={UV}", "COPY --from=ghcr.io/astral-sh/uv:0.13.13"),
    },
    "usuario": {
        "root": lambda: _com("USER 10001:10001", "USER root"),
        "zero": lambda: _com("USER 10001:10001", "USER 0"),
        "zero-zero": lambda: _com("USER 10001:10001", "USER 0:0"),
        "root-com-grupo": lambda: _com("USER 10001:10001", "USER root:vesper"),
        "sem-user": _sem_user,
        "user-so-na-primeira-etapa": lambda: _com("WORKDIR /app\nCOPY pyproject", "USER 10001\nWORKDIR /app\nCOPY pyproject").replace("USER 10001:10001\n", ""),
    },
    "add_de_url": {
        "https": lambda: BOM + "ADD https://exemplo.invalid/a.tar.gz /tmp/\n",
        "http": lambda: BOM + "ADD http://exemplo.invalid/a /tmp/a\n",
        "git": lambda: BOM + "ADD git@github.com:exemplo/repo.git /src\n",
        "ssh": lambda: BOM + "ADD --keep-git-dir ssh://git@exemplo.invalid/r.git /src\n",
    },
    "segredo": {
        "arg-asaas": lambda: BOM + "ARG ASAAS_API_KEY\n",
        "env-senha": lambda: BOM + "ENV VESPER_SENHA=x\n",
        "env-database-url": lambda: BOM + "ENV VESPER_DATABASE_URL=postgresql+psycopg://a@b/c\n",
        "arg-token-minusculo": lambda: BOM + "ARG github_token=abc\n",
        "env-antigo-com-espaco": lambda: BOM + "ENV DB_PASSWORD segredo\n",
        "env-segundo-par": lambda: BOM + "ENV A=1 MEU_SECRET=2\n",
        "chave-do-asaas-no-texto": _chave_no_label,
    },
    "expose": {
        "expose": lambda: BOM + "EXPOSE 8000\n",
        "expose-minusculo": lambda: BOM + "expose 5432/tcp\n",
    },
}
CASOS = [(regra, caso) for regra, casos in RUINS.items() for caso in casos]


def test_ha_uma_regra_por_chave():
    assert sorted(REGRAS_DO_DOCKERFILE) == sorted(["digest", "usuario", "add_de_url", "segredo", "expose"])


@pytest.mark.parametrize(("regra", "caso"), CASOS, ids=[f"{regra}-{caso}" for regra, caso in CASOS])
def test_regra_aponta(regra, caso):
    problemas = REGRAS_DO_DOCKERFILE[regra](RUINS[regra][caso]())
    apontou = len(problemas) >= 1 and all(problema.startswith("Dockerfile:") for problema in problemas)
    assert apontou, problemas


@pytest.mark.parametrize("regra", sorted(REGRAS_DO_DOCKERFILE))
def test_regra_aceita_o_bom(regra):
    assert REGRAS_DO_DOCKERFILE[regra](BOM) == []


def test_regra_do_segredo_nao_mostra_o_valor():
    problemas = REGRAS_DO_DOCKERFILE["segredo"](_chave_no_label())
    mostrou = any(chaves_falsas()["producao"] in problema for problema in problemas)
    assert mostrou is False


def test_cada_item_e_um_problema():
    texto = BOM + "EXPOSE 8000\nEXPOSE 9000\n"
    assert len(REGRAS_DO_DOCKERFILE["expose"](texto)) == 2


def test_nomes_comuns_nao_sao_segredo():
    texto = BOM + "ARG UV_VERSION=0.13.13\nENV PATH=/opt/venv/bin:$PATH PYTHONIOENCODING=utf-8\n"
    assert REGRAS_DO_DOCKERFILE["segredo"](texto) == []


IGNORE_BOM = "*\n!pyproject.toml\n!uv.lock\n!.python-version\n!README.md\n!src/\n!alembic.ini\n!migrations/\n**/__pycache__\n"
IGNORE_RUINS = {
    "sem-estrela": IGNORE_BOM.replace("*\n", "", 1),
    "estrela-depois": "!src/\n*\n",
    "libera-env": IGNORE_BOM + "!.env\n",
    "libera-env-de-producao": IGNORE_BOM + "!.env.producao\n",
    "libera-env-em-subpasta": IGNORE_BOM + "!**/.env\n",
    "libera-tudo": IGNORE_BOM + "!*\n",
    "vazio": "",
}


@pytest.mark.parametrize("caso", sorted(IGNORE_RUINS))
def test_ignore_aponta(caso):
    problemas = problemas_do_ignore(IGNORE_RUINS[caso])
    apontou = len(problemas) >= 1 and all(problema.startswith("Dockerfile.dockerignore:") for problema in problemas)
    assert apontou, problemas


def test_ignore_aceita_o_bom():
    assert problemas_do_ignore(IGNORE_BOM) == []


def test_ignore_aceita_comentario_e_linha_em_branco_antes_da_estrela():
    assert problemas_do_ignore("# só o que a imagem usa\n\n" + IGNORE_BOM) == []
