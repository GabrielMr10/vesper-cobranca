"""Exceções da auditoria de dependências: cada uma com justificativa e data de validade.

Uma exceção diz "esta vulnerabilidade, neste pacote, é um risco aceito até tal dia, por tal
motivo". Sem motivo ou sem data, ela vira um "ignorar para sempre"; por isso o arquivo é
recusado inteiro quando uma entrada está incompleta (falha fechada).
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

VALIDADE_MAXIMA_EM_DIAS = 90
JUSTIFICATIVA_MINIMA = 20
_CAMPOS = ("id", "pacote", "justificativa", "validade")
_ID = re.compile(r"(?:PYSEC|GHSA|CVE)-[A-Za-z0-9-]{1,40}")


@dataclass(frozen=True)
class Excecao:
    id: str
    pacote: str
    justificativa: str
    validade: date  # o último dia em que a exceção vale


class ExcecaoInvalida(ValueError):
    """O arquivo de exceções não pode ser aceito; ``str(erro)`` é o motivo."""


def _excecao(numero: int, entrada: object, vistos: set[str]) -> Excecao:
    onde = f"exceção {numero}"
    if not isinstance(entrada, dict):
        raise ExcecaoInvalida("arquivo de exceções inválido")
    for campo in entrada:
        if campo not in _CAMPOS:
            raise ExcecaoInvalida(f"{onde}: campo desconhecido: {campo}")
    for campo in _CAMPOS:
        if campo not in entrada:
            raise ExcecaoInvalida(f"{onde}: campo faltando: {campo}")
    identificador, pacote, justificativa, validade = (entrada[campo] for campo in _CAMPOS)
    if not isinstance(identificador, str) or _ID.fullmatch(identificador) is None:
        raise ExcecaoInvalida(f"{onde}: id fora do formato")
    if not isinstance(pacote, str) or not pacote.strip():
        raise ExcecaoInvalida(f"{onde}: pacote em branco")
    if not isinstance(justificativa, str) or len(justificativa.strip()) < JUSTIFICATIVA_MINIMA:
        raise ExcecaoInvalida(f"{onde}: justificativa com menos de {JUSTIFICATIVA_MINIMA} caracteres")
    # A data com hora do TOML chega como datetime, que é subclasse de date: vale o tipo exato.
    if type(validade) is not date:
        raise ExcecaoInvalida(f"{onde}: validade não é uma data")
    if identificador in vistos:
        raise ExcecaoInvalida(f"{onde}: id repetido")
    vistos.add(identificador)
    return Excecao(identificador, pacote.strip(), justificativa.strip(), validade)


def ler_excecoes(texto: str) -> tuple[Excecao, ...]:
    """Lê o TOML das exceções; para no primeiro motivo de recusa."""
    try:
        dados = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        raise ExcecaoInvalida("arquivo de exceções inválido") from None
    entradas = dados.get("excecao", [])
    if set(dados) - {"excecao"} or not isinstance(entradas, list):
        raise ExcecaoInvalida("arquivo de exceções inválido")
    vistos: set[str] = set()
    return tuple(_excecao(numero, entrada, vistos) for numero, entrada in enumerate(entradas, start=1))


def problemas_de_validade(excecoes: Sequence[Excecao], hoje: date) -> list[str]:
    """Exceção vencida (``hoje`` depois da validade) e exceção com validade longe demais."""
    achados: list[str] = []
    for excecao in excecoes:
        descricao = f"{excecao.id} ({excecao.pacote}), validade {excecao.validade.isoformat()}"
        if hoje > excecao.validade:
            achados.append(f"exceção vencida: {descricao}")
        elif (excecao.validade - hoje).days > VALIDADE_MAXIMA_EM_DIAS:
            achados.append(f"exceção com validade além de {VALIDADE_MAXIMA_EM_DIAS} dias: {descricao}")
    return achados
