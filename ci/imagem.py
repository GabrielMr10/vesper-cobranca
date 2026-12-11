"""Conferência da imagem de produção já construída: ``python -m ci.imagem conferir <tag>``.

Roda três contêineres descartáveis, sem rede, com argumentos fixos, e nunca chama ``inspect``
nem ``history`` (que mostrariam o ambiente da imagem):
- ``id -u`` não pode dar 0;
- ``/app/.env`` não pode existir;
- ``vesper-cobranca enviar`` com ``VESPER_AMBIENTE=producao`` sai com 2 e só imprime JSON.

A chave falsa de produção é montada agora e vai só no ambiente do subprocesso do ``docker``
(``-e ASAAS_API_KEY`` sem valor, que o ``docker`` copia do próprio ambiente): nunca num
argumento, nunca na saída deste módulo.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence

from ci.gitleaks import chaves_falsas

Docker = Callable[[list[str], Mapping[str, str] | None], tuple[int, str]]

URL_FALSA = "postgresql+psycopg://x:y@127.0.0.1:1/x"
CODIGO_DA_RECUSA = 2


def conferir(tag: str, docker: Docker) -> list[str]:
    problemas: list[str] = []

    _, saida = docker(["run", "--rm", "--network", "none", "--entrypoint", "id", tag, "-u"], None)
    uid = saida.strip()
    if not uid.isdigit():
        problemas.append(f"id -u não deu um número: {uid!r}")
    elif int(uid) == 0:
        problemas.append("a imagem roda como root (id -u deu 0)")

    codigo, _ = docker(["run", "--rm", "--network", "none", "--entrypoint", "sh", tag, "-c", "test ! -e /app/.env"], None)
    if codigo != 0:
        problemas.append("/app/.env existe na imagem")

    chave = chaves_falsas()["producao"]
    codigo, saida = docker(
        [
            "run", "--rm", "--network", "none",
            "-e", "VESPER_AMBIENTE=producao",
            "-e", f"VESPER_DATABASE_URL={URL_FALSA}",
            "-e", "ASAAS_API_KEY",
            tag, "vesper-cobranca", "enviar",
        ],
        {"ASAAS_API_KEY": chave},
    )
    if codigo != CODIGO_DA_RECUSA:
        problemas.append(f"enviar em produção saiu com {codigo}, não com {CODIGO_DA_RECUSA}")
    linhas = saida.splitlines()
    if not linhas:
        problemas.append("enviar em produção não imprimiu nada")
    for numero, linha in enumerate(linhas, start=1):
        if not _e_objeto_json(linha):
            problemas.append(f"enviar em produção imprimiu linha que não é JSON (linha {numero})")
            break
    if chave in saida:
        problemas.append("a chave falsa apareceu na saída do enviar")
    return problemas


def _e_objeto_json(linha: str) -> bool:
    try:
        return isinstance(json.loads(linha), dict)
    except ValueError:
        return False


def _docker_de_verdade(argumentos: list[str], ambiente: Mapping[str, str] | None) -> tuple[int, str]:
    resultado = subprocess.run(
        ["docker", *argumentos],
        env=None if ambiente is None else {**os.environ, **ambiente},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=300,
    )
    return resultado.returncode, resultado.stdout + resultado.stderr


def main(argv: Sequence[str], docker: Docker | None = None) -> int:
    if len(argv) != 2 or argv[0] != "conferir":
        print("uso: python -m ci.imagem conferir <tag>", file=sys.stderr)
        return 2
    tag = argv[1]
    problemas = conferir(tag, _docker_de_verdade if docker is None else docker)
    for problema in problemas:
        print(problema)
    if problemas:
        return 1
    print(f"imagem conferida: {tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
