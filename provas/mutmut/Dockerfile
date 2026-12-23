# P2: mutmut roda só em Linux (precisa de fork); este container usa o mesmo Python 3.13 do projeto.
# Uso: provas/mutmut/rodar.ps1 (Windows) ou provas/mutmut/rodar.sh (Linux/macOS).
FROM python:3.13.18-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534

COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3.13 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:$PATH \
    PYTHONIOENCODING=utf-8

WORKDIR /app
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --group mutacao --no-install-project

COPY . .
RUN uv sync --frozen --group mutacao \
    && test ! -e .env

CMD ["sh", "provas/mutmut/dentro_do_container.sh"]
