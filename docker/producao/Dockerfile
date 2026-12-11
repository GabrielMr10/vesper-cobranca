# Imagem do sistema em produção: a mesma para os serviços sistema e migrar do compose.
# Construção à mão, da raiz do repositório:
#   docker build --file docker/producao/Dockerfile --tag vesper-cobranca:local .
# O contexto passa por docker/producao/Dockerfile.dockerignore: tudo fora, menos o que a imagem
# usa. O Easypanel grava um .env com os segredos na pasta do build; ele nunca entra.
# Guardas: tests/guarda/test_producao.py (regras deste arquivo) e, com a imagem construída,
#   uv run --frozen python -m ci.imagem conferir vesper-cobranca:local

FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS construcao

COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.13 \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /app
# Primeiro só as dependências, travadas pelo uv.lock: a camada muda só quando o lock muda.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --no-install-project
# Depois o projeto, instalado no venv como pacote (sem editável): o src não vai para a final.
COPY src/ src/
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13.18-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS final

RUN groupadd --system --gid 10001 vesper \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin vesper

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONIOENCODING=utf-8 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=construcao /opt/venv /opt/venv
WORKDIR /app
COPY alembic.ini ./
COPY migrations/ migrations/

# Sem EXPOSE e sem ENTRYPOINT: o comando de cada serviço vem do compose.
USER 10001:10001
