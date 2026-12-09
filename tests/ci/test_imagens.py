import pytest

from ci.imagens import imagens_do_compose, imagens_do_dockerfile, por_digest, sem_digest

D = "b" * 64
REFERENCIAS = [
    ("postgres", f"postgres:17.12@sha256:{D}", True),
    ("uv", f"ghcr.io/astral-sh/uv:0.13.13@sha256:{D}", True),
    ("python", f"python:3.13.18-slim@sha256:{D}", True),
    ("so_tag", "postgres:17.12", False),
    ("so_digest", f"postgres@sha256:{D}", False),
    ("digest_de_63", f"postgres:17.12@sha256:{D[:63]}", False),
    ("digest_de_65", f"postgres:17.12@sha256:{D}0", False),
    ("digest_maiusculo", f"postgres:17.12@sha256:{D.upper()}", False),
    ("sha512", f"postgres:17.12@sha512:{D}", False),
    ("quebra_no_fim", f"postgres:17.12@sha256:{D}\n", False),
    ("variavel", "${IMAGEM}", False),
    ("vazio", "", False),
]
DOCKERFILE = (
    "# comentário: FROM python:3\n"
    f"FROM --platform=linux/amd64 python:3.13.18-slim@sha256:{D} AS base\n"
    "from base as outro\n"
    f"COPY --from=ghcr.io/astral-sh/uv:0.13.13@sha256:{D} /uv /usr/local/bin/uv\n"
    "COPY --from=base /a /b\n"
    "COPY --from=0 /a /b\n"
    "COPY pyproject.toml ./\n"
    "RUN echo um \\\n"
    "FROM dois\n"
    "FROM ${IMAGEM}\n"
)


@pytest.mark.parametrize(("referencia", "esperado"), [(r, e) for _, r, e in REFERENCIAS], ids=[i for i, _, _ in REFERENCIAS])
def test_por_digest(referencia, esperado):
    assert por_digest(referencia) is esperado


def test_imagens_do_dockerfile():
    assert imagens_do_dockerfile(DOCKERFILE) == [
        f"python:3.13.18-slim@sha256:{D}",
        f"ghcr.io/astral-sh/uv:0.13.13@sha256:{D}",
        "${IMAGEM}",
    ]


# O `RUN --mount=...,from=<imagem>` também traz uma imagem de fora.
def test_imagem_de_mount_tambem_e_lida():
    texto = (
        f"FROM python:3.13.18-slim@sha256:{D} AS base\n"
        "RUN --mount=type=bind,from=base,target=/a true\n"
        "RUN --mount=type=cache,target=/c --mount=type=bind,from=alpine:3.20,target=/b true\n"
    )
    assert imagens_do_dockerfile(texto) == [f"python:3.13.18-slim@sha256:{D}", "alpine:3.20"]


def test_imagens_do_compose():
    texto = "services:\n  postgres:\n    image: postgres:17.12\n  outro:\n    build: .\n"
    assert imagens_do_compose(texto) == ["postgres:17.12", "outro: sem image"]


def test_sem_digest():
    assert sem_digest([f"postgres:17.12@sha256:{D}", "postgres:17.12", "outro: sem image"]) == ["postgres:17.12", "outro: sem image"]
