from pathlib import Path

from ci.imagens import imagens_do_compose, imagens_do_dockerfile, sem_digest
from ci.workflows import imagens, versao_do_uv

RAIZ = Path(__file__).resolve().parents[2]
UV = "ghcr.io/astral-sh/uv:"


def _texto(caminho: str) -> str:
    return (RAIZ / caminho).read_text(encoding="utf-8")


def test_ha_imagens_para_conferir():
    assert len(imagens_do_compose(_texto("docker-compose.yml"))) == 1
    assert len(imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile"))) == 2


def test_compose_so_tem_imagem_por_digest():
    ruins = sem_digest(imagens_do_compose(_texto("docker-compose.yml")))
    assert not ruins, "docker-compose.yml: imagem sem tag e digest: " + ", ".join(ruins)


def test_dockerfile_so_tem_imagem_por_digest():
    ruins = sem_digest(imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile")))
    assert not ruins, "provas/mutmut/Dockerfile: imagem sem tag e digest: " + ", ".join(ruins)


def test_postgres_do_ci_e_do_compose_sao_a_mesma_imagem():
    do_ci = imagens(_texto(".github/workflows/ci.yml"))
    do_compose = imagens_do_compose(_texto("docker-compose.yml"))
    assert do_ci == do_compose, f"CI: {do_ci}; compose: {do_compose}"


def test_uv_do_ci_e_do_dockerfile_sao_a_mesma_versao():
    do_ci = sorted({versao for versao, _ in versao_do_uv(_texto(".github/workflows/ci.yml"))})
    do_dockerfile = [
        r[len(UV):].split("@")[0] for r in imagens_do_dockerfile(_texto("provas/mutmut/Dockerfile")) if r.startswith(UV)
    ]
    assert do_ci == do_dockerfile, f"CI: {do_ci}; Dockerfile: {do_dockerfile}"
