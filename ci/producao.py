"""Regras do Dockerfile de produção (``docker/producao/Dockerfile``) e do ignore dele.

Cada regra lê o texto do Dockerfile e devolve um problema por item, todos começando com
``Dockerfile:``; o ignore tem a sua, com ``Dockerfile.dockerignore:``. O texto do problema nunca
repete um valor que possa ser segredo: só o nome da variável ou a forma do achado.

As instruções vêm de ``ci.imagens.instrucoes`` (linhas continuadas já juntas, comentários fora).
"""

from __future__ import annotations

import fnmatch
import re
import tomllib
from collections.abc import Callable

from ci.gitleaks import CONFIGURACAO, REGRA_DO_ASAAS
from ci.imagens import imagens_do_dockerfile, instrucoes, sem_digest

NOMES_DE_SEGREDO = ("KEY", "SECRET", "SENHA", "PASSWORD", "PASSWD", "TOKEN", "CREDENCIAL", "DATABASE_URL", "ASAAS")
ESQUEMAS_DE_URL = ("http://", "https://", "git@", "ssh://")
USUARIOS_ROOT = frozenset({"root", "0"})
# O que o ignore não pode liberar: o .env que o Easypanel grava na pasta do build, e as variações.
ENV_DE_PROVA = (".env", ".env.producao", ".env.local", "docker/producao/.env", "a/b/.env")


def _digest(texto: str) -> list[str]:
    return [f"Dockerfile: imagem sem tag e digest: {referencia}" for referencia in sem_digest(imagens_do_dockerfile(texto))]


def _usuario(texto: str) -> list[str]:
    etapas: list[list[list[str]]] = []
    for palavras in instrucoes(texto):
        if palavras[0].upper() == "FROM":
            etapas.append([])
        elif etapas:
            etapas[-1].append(palavras)
    usuarios = [palavras[1] for palavras in etapas[-1] if palavras[0].upper() == "USER" and len(palavras) > 1] if etapas else []
    if not usuarios:
        return ["Dockerfile: a última etapa não tem USER"]
    usuario = usuarios[-1].split(":", 1)[0]
    if usuario.lower() in USUARIOS_ROOT:
        return [f"Dockerfile: a última etapa roda como root (USER {usuarios[-1]})"]
    return []


def _add_de_url(texto: str) -> list[str]:
    problemas: list[str] = []
    for palavras in instrucoes(texto):
        if palavras[0].upper() != "ADD":
            continue
        for argumento in palavras[1:]:
            esquema = next((e for e in ESQUEMAS_DE_URL if argumento.lower().startswith(e)), None)
            if esquema is not None:
                problemas.append(f"Dockerfile: ADD de URL ({esquema})")
    return problemas


def _nomes_declarados(palavras: list[str]) -> list[str]:
    """Os nomes de um ``ARG`` ou ``ENV``: ``NOME=valor`` em cada par, ou o ``ENV NOME valor`` antigo."""
    argumentos = palavras[1:]
    if not argumentos:
        return []
    if palavras[0].upper() == "ENV" and "=" not in argumentos[0]:
        return [argumentos[0]]
    return [argumento.split("=", 1)[0] for argumento in argumentos if palavras[0].upper() == "ARG" or "=" in argumento]


def _regex_do_asaas() -> re.Pattern[str]:
    regras = [r for r in tomllib.loads(CONFIGURACAO.read_text(encoding="utf-8")).get("rules", []) if r.get("id") == REGRA_DO_ASAAS]
    if len(regras) != 1:
        raise ValueError(f"a regra {REGRA_DO_ASAAS} não está uma vez só no .gitleaks.toml")
    return re.compile(regras[0]["regex"])


def _segredo(texto: str) -> list[str]:
    problemas: list[str] = []
    for palavras in instrucoes(texto):
        comando = palavras[0].upper()
        if comando not in {"ARG", "ENV"}:
            continue
        for nome in _nomes_declarados(palavras):
            if any(marca in nome.upper() for marca in NOMES_DE_SEGREDO):
                problemas.append(f"Dockerfile: {comando} com nome de segredo: {nome}")
    if _regex_do_asaas().search(texto):
        problemas.append("Dockerfile: texto que a regra do Asaas do gitleaks pega")
    return problemas


def _expose(texto: str) -> list[str]:
    return [
        f"Dockerfile: EXPOSE não é permitido ({' '.join(palavras[1:])})"
        for palavras in instrucoes(texto)
        if palavras[0].upper() == "EXPOSE"
    ]


REGRAS_DO_DOCKERFILE: dict[str, Callable[[str], list[str]]] = {
    "digest": _digest,
    "usuario": _usuario,
    "add_de_url": _add_de_url,
    "segredo": _segredo,
    "expose": _expose,
}


def regras_do_ignore(texto: str) -> list[str]:
    """As regras do ignore, na ordem, sem comentários nem linhas em branco."""
    return [limpa for linha in texto.split("\n") if (limpa := linha.strip()) and not limpa.startswith("#")]


def problemas_do_ignore(texto: str) -> list[str]:
    regras = regras_do_ignore(texto)
    problemas: list[str] = []
    if not regras or regras[0] != "*":
        problemas.append("Dockerfile.dockerignore: a primeira regra não é *")
    for regra in regras:
        if not regra.startswith("!"):
            continue
        padrao = regra[1:].strip().strip("/")
        if any(fnmatch.fnmatchcase(caminho, padrao) for caminho in ENV_DE_PROVA):
            problemas.append(f"Dockerfile.dockerignore: libera um .env ({regra})")
    return problemas
