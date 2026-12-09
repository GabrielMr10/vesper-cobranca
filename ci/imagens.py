"""Lê as imagens de contêiner escritas no ``docker-compose.yml`` e num Dockerfile.

Uma imagem está fixada quando traz a tag (para quem lê) e o digest (para quem executa):
``nome:tag@sha256:<64 hexadecimais>``. Só a tag muda de conteúdo sem aviso; só o digest não diz a
ninguém que versão é.
"""

from __future__ import annotations

import re

import yaml

_POR_DIGEST = re.compile(r"[a-z0-9][a-z0-9._/-]*:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}")
_NUMERO = re.compile(r"[0-9]+")


def por_digest(referencia: str) -> bool:
    """``nome:tag@sha256:<64 hexadecimais>``, por inteiro."""
    return _POR_DIGEST.fullmatch(referencia) is not None


def sem_digest(referencias: list[str]) -> list[str]:
    """As referências que não estão fixadas por tag e digest, na ordem recebida."""
    return [referencia for referencia in referencias if not por_digest(referencia)]


def imagens_do_compose(texto: str) -> list[str]:
    """O ``image`` de cada serviço; serviço sem ``image`` entra como ``<serviço>: sem image``."""
    dados = yaml.safe_load(texto)
    servicos = dados.get("services") if isinstance(dados, dict) else None
    if not isinstance(servicos, dict):
        raise ValueError("compose sem services")
    resultado: list[str] = []
    for nome, servico in servicos.items():
        imagem = servico.get("image") if isinstance(servico, dict) else None
        resultado.append(str(imagem) if imagem is not None else f"{nome}: sem image")
    return resultado


def _instrucoes(texto: str) -> list[list[str]]:
    """As instruções do Dockerfile em palavras, com as linhas continuadas por ``\\`` já juntas."""
    instrucoes: list[list[str]] = []
    atual = ""
    for linha in texto.split("\n"):
        limpa = linha.strip()
        if limpa.startswith("#"):
            continue
        if limpa.endswith("\\"):
            atual += limpa[:-1] + " "
            continue
        atual += limpa
        if atual.split():
            instrucoes.append(atual.split())
        atual = ""
    if atual.split():
        instrucoes.append(atual.split())
    return instrucoes


def imagens_do_dockerfile(texto: str) -> list[str]:
    """As imagens de ``FROM``, de ``COPY --from=`` e de ``RUN --mount=...,from=``, na ordem.

    Fica de fora o que aponta para um estágio já declarado (``AS nome``) ou para o índice de um
    estágio. Imagem vinda de variável (``${X}``) é devolvida como está: não é um estágio, e quem
    confere o digest a recusa.
    """
    estagios: set[str] = set()
    resultado: list[str] = []

    def de_fora(referencia: str) -> bool:
        return referencia.lower() not in estagios and _NUMERO.fullmatch(referencia) is None

    for palavras in _instrucoes(texto):
        comando, argumentos = palavras[0].upper(), palavras[1:]
        if comando == "FROM":
            posicionais = [palavra for palavra in argumentos if not palavra.startswith("--")]
            if posicionais and de_fora(posicionais[0]):
                resultado.append(posicionais[0])
            if len(posicionais) >= 3 and posicionais[1].upper() == "AS":
                estagios.add(posicionais[2].lower())
        elif comando == "COPY":
            origens = [palavra[len("--from=") :] for palavra in argumentos if palavra.startswith("--from=")]
            resultado += [origem for origem in origens if de_fora(origem)]
        elif comando == "RUN":
            for palavra in argumentos:
                if palavra.startswith("--mount="):
                    opcoes = palavra[len("--mount=") :].split(",")
                    origens = [opcao[len("from=") :] for opcao in opcoes if opcao.startswith("from=")]
                    resultado += [origem for origem in origens if de_fora(origem)]
    return resultado
