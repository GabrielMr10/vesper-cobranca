"""Auditoria das dependências travadas no ``uv.lock``.

``python -m ci.auditar`` exporta o lock inteiro (todos os grupos), tira os marcadores de
plataforma, roda o pip-audit sobre esse arquivo e decide com as exceções do repositório.

Tudo o que não for um relatório completo reprova (falha fechada): pip-audit que não rodou,
relatório ilegível, pacote pulado, relatório vazio ou sem algum dos pacotes pedidos. Também
reprovam a exceção vencida, a exceção com validade longa demais e a exceção que não corresponde
a nenhuma vulnerabilidade de hoje.

A saída traz nome de pacote, versão e identificador de vulnerabilidade. Nada disso é segredo.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from vesper_cobranca.relogio import Relogio, RelogioDoSistema
from vesper_cobranca.relogio import hoje_em_sao_paulo as _dia_de_sao_paulo

from ci.excecoes import ExcecaoInvalida, ler_excecoes, problemas_de_validade

RAIZ = Path(__file__).resolve().parents[1]
EXCECOES = Path(__file__).resolve().parent / "excecoes-da-auditoria.toml"
_SEPARADORES = re.compile(r"[-_.]+")
_REQUISITO = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==")


@dataclass(frozen=True)
class _Vulnerabilidade:
    id: str
    apelidos: frozenset[str]
    correcoes: tuple[str, ...]


class _Ilegivel(Exception):
    """O relatório do pip-audit não tem o formato esperado."""


class _Pulado(Exception):
    """O pip-audit deixou um pacote sem auditar; ``str(erro)`` é o nome dele."""


def sem_marcadores(requisitos: str) -> str:
    """Tira o `` ; <marcador>`` de cada linha de requisito.

    Com o marcador, o pip-audit pularia no Linux o pacote que só o Windows instala, e vice-versa.
    Sem ele, todo pacote travado é auditado em qualquer plataforma.
    """
    linhas: list[str] = []
    for linha in requisitos.split("\n"):
        if ";" in linha and not linha.startswith((" ", "\t", "#", "-")):
            continua = linha.rstrip().endswith("\\")
            linha = linha.split(";", 1)[0].rstrip() + (" \\" if continua else "")
        linhas.append(linha)
    return "\n".join(linhas)


def hoje_em_sao_paulo(relogio: Relogio) -> date:
    """O dia de hoje em São Paulo: é nele que a validade de uma exceção é medida."""
    return _dia_de_sao_paulo(relogio.agora())


def _normal(pacote: str) -> str:
    return _SEPARADORES.sub("-", pacote).lower()


def _pedidos(requisitos: str) -> set[str]:
    """Os pacotes que os requisitos pedem (linhas ``nome==versão``), na forma normalizada."""
    return {_normal(achado.group(1)) for linha in requisitos.split("\n") if (achado := _REQUISITO.match(linha))}


def _ler_relatorio(texto: str) -> list[tuple[str, str, list[_Vulnerabilidade]]]:
    try:
        dados = json.loads(texto)
    except ValueError:
        raise _Ilegivel from None
    dependencias = dados.get("dependencies") if isinstance(dados, dict) else None
    if not isinstance(dependencias, list):
        raise _Ilegivel
    lidas: list[tuple[str, str, list[_Vulnerabilidade]]] = []
    for dependencia in dependencias:
        if not isinstance(dependencia, dict) or not isinstance(dependencia.get("name"), str):
            raise _Ilegivel
        if "skip_reason" in dependencia:
            raise _Pulado(dependencia["name"])
        versao, brutas = dependencia.get("version"), dependencia.get("vulns")
        if not isinstance(versao, str) or not isinstance(brutas, list):
            raise _Ilegivel
        vulnerabilidades: list[_Vulnerabilidade] = []
        for bruta in brutas:
            if not isinstance(bruta, dict) or not isinstance(bruta.get("id"), str):
                raise _Ilegivel
            apelidos, correcoes = bruta.get("aliases", []), bruta.get("fix_versions", [])
            if not isinstance(apelidos, list) or not isinstance(correcoes, list):
                raise _Ilegivel
            vulnerabilidades.append(
                _Vulnerabilidade(bruta["id"], frozenset(map(str, apelidos)), tuple(map(str, correcoes)))
            )
        lidas.append((dependencia["name"], versao, vulnerabilidades))
    return lidas


def executar(
    requisitos: str, excecoes: str, hoje: date, auditar: Callable[[str], str]
) -> tuple[int, list[str]]:
    """Audita ``requisitos`` e devolve o código de saída e as linhas a imprimir.

    ``auditar`` recebe os requisitos já sem marcadores e devolve o relatório JSON do pip-audit.
    """
    try:
        lidas = ler_excecoes(excecoes)
    except ExcecaoInvalida as erro:
        return 1, [f"auditoria reprovada: {erro}"]
    pedidos = _pedidos(sem_marcadores(requisitos))
    if not pedidos:
        return 1, ["auditoria reprovada: nenhum pacote para auditar"]
    try:
        relatorio = auditar(sem_marcadores(requisitos))
    except Exception:  # noqa: BLE001 - falha fechada: qualquer erro ao auditar reprova
        return 1, ["auditoria reprovada: o pip-audit não rodou"]
    try:
        dependencias = _ler_relatorio(relatorio)
    except _Pulado as erro:
        return 1, [f"auditoria reprovada: pacote pulado pelo pip-audit: {erro}"]
    except _Ilegivel:
        return 1, ["auditoria reprovada: relatório ilegível"]

    # Relatório vazio ou parcial não é relatório completo: o pacote que não veio não foi auditado.
    faltando = sorted(pedidos - {_normal(pacote) for pacote, _, _ in dependencias})
    if faltando:
        return 1, [f"auditoria reprovada: o relatório não traz: {', '.join(faltando)}"]

    linhas = problemas_de_validade(lidas, hoje)
    # A vencida não cobre nada, e também não entra em "sem uso": já saiu como vencida.
    validas = [excecao for excecao in lidas if hoje <= excecao.validade]
    em_uso: set[str] = set()
    sem_excecao: dict[tuple[str, str], str] = {}
    for pacote, versao, vulnerabilidades in dependencias:
        for vulnerabilidade in vulnerabilidades:
            cobrem = [
                excecao.id
                for excecao in validas
                if _normal(excecao.pacote) == _normal(pacote)
                and (excecao.id == vulnerabilidade.id or excecao.id in vulnerabilidade.apelidos)
            ]
            if cobrem:
                em_uso.update(cobrem)
                continue
            correcao = ", ".join(vulnerabilidade.correcoes) or "sem correção"
            sem_excecao.setdefault(
                (pacote, vulnerabilidade.id),
                f"vulnerabilidade sem exceção: {pacote} {versao} {vulnerabilidade.id} (corrigida em: {correcao})",
            )
    linhas += [sem_excecao[chave] for chave in sorted(sem_excecao)]
    linhas += [f"exceção sem uso: {excecao.id} ({excecao.pacote})" for excecao in validas if excecao.id not in em_uso]
    if linhas:
        return 1, [*linhas, "auditoria reprovada"]
    return 0, [f"auditoria aprovada: {len(dependencias)} pacotes, {len(em_uso)} exceções em uso"]


def _exportar_o_lock() -> str:
    resultado = subprocess.run(
        [
            "uv", "export", "--frozen", "--all-groups", "--no-emit-project",
            "--no-header", "--no-annotate", "--format", "requirements-txt",
        ],
        cwd=RAIZ, capture_output=True, encoding="utf-8", timeout=300, check=True,
    )
    return resultado.stdout


def _pip_audit(requisitos: str) -> str:
    """Roda o pip-audit sobre os requisitos e devolve o relatório JSON.

    O pip-audit sai com 1 quando acha vulnerabilidade. Com o relatório gravado, isso não é erro:
    quem decide é a leitura do relatório. Sem relatório, ou com outro código, é erro.
    """
    with tempfile.TemporaryDirectory() as pasta:
        entrada, saida = Path(pasta) / "requisitos.txt", Path(pasta) / "relatorio.json"
        entrada.write_bytes(requisitos.encode("utf-8"))
        resultado = subprocess.run(
            [
                sys.executable, "-m", "pip_audit", "--require-hashes", "--disable-pip",
                "--progress-spinner", "off", "-f", "json", "-o", str(saida), "-r", str(entrada),
            ],
            capture_output=True, encoding="utf-8", errors="replace", timeout=900, check=False,
        )
        if resultado.returncode not in (0, 1) or not saida.exists():
            # O que o pip-audit diz aqui é nome de pacote e erro de rede: ajuda a achar a causa.
            print(resultado.stderr[-2000:], file=sys.stderr)
            raise RuntimeError(f"pip-audit saiu com {resultado.returncode}")
        return saida.read_bytes().decode("utf-8")


def main(argumentos: Sequence[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(
        prog="python -m ci.auditar",
        description="Audita as dependências do uv.lock com o pip-audit e as exceções do repositório.",
    )
    analisador.add_argument("--requisitos", type=Path, help="arquivo de requisitos no lugar do uv.lock")
    analisador.add_argument("--excecoes", type=Path, default=EXCECOES, help="arquivo de exceções")
    opcoes = analisador.parse_args(argumentos)
    try:
        requisitos = (
            opcoes.requisitos.read_bytes().decode("utf-8") if opcoes.requisitos else _exportar_o_lock()
        )
        excecoes = opcoes.excecoes.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        print("auditoria reprovada: não foi possível ler os requisitos ou as exceções")
        return 1
    codigo, linhas = executar(requisitos, excecoes, hoje_em_sao_paulo(RelogioDoSistema()), _pip_audit)
    for linha in linhas:
        print(linha)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
