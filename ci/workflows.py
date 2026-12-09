"""Regras da guarda dos workflows do GitHub Actions.

Cada regra é uma função ``regra(nome_do_arquivo, texto) -> list[str]``: devolve um problema por
item, sempre começando pelo nome do arquivo. O YAML é lido só com ``yaml.safe_load``. O que não
for um YAML válido, de um documento só, com um objeto no topo e com a forma de um workflow
(``jobs`` como objeto de objetos; ``steps`` como lista de objetos) é problema em toda regra:
falha fechada.

As regex usam só ``fullmatch`` e classes ASCII explícitas: ``$`` aceitaria uma quebra de linha no
fim, e ``\\w`` e ``\\d`` aceitariam letras e dígitos de outros alfabetos.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

import yaml

from ci.imagens import por_digest

ACTIONS_PERMITIDAS = frozenset({"actions/checkout", "astral-sh/setup-uv"})
GATILHOS_PERMITIDOS = frozenset({"push", "pull_request", "schedule"})

_NOME = r"[A-Za-z0-9._-]+"
_REFERENCIA = rf"{_NOME}/{_NOME}(?:/{_NOME})*"
_SHA = r"[0-9a-f]{40}"
_USO = re.compile(rf"{_REFERENCIA}@{_SHA}")
_LINHA_DE_USO = re.compile(rf"{_REFERENCIA}@{_SHA}[ \t]+#[ \t]+v[0-9]+(?:\.[0-9]+){{0,2}}")
_VERSAO = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_HEX64 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Uso:
    """Um ``uses:`` como está escrito na linha: repositório, o que vem depois do ``@`` e a tag."""

    repositorio: str
    sha: str
    tag: str


class _Invalido(Exception):
    """O texto não é um workflow que as regras consigam ler."""


def _carregar(texto: str) -> dict:
    try:
        dados = yaml.safe_load(texto)
    except yaml.YAMLError:
        raise _Invalido from None
    if not isinstance(dados, dict):
        raise _Invalido
    jobs = dados.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        raise _Invalido
    for job in jobs.values():
        if not isinstance(job, dict):
            raise _Invalido
        passos = job.get("steps", [])
        if not isinstance(passos, list) or not all(isinstance(passo, dict) for passo in passos):
            raise _Invalido
    return dados


def _jobs(dados: dict) -> list[tuple[str, dict]]:
    return [(str(nome), job) for nome, job in dados["jobs"].items()]


def _passos(job: dict) -> list[tuple[int, dict]]:
    return list(enumerate(job.get("steps", []), start=1))


def _repositorio(referencia: object) -> str:
    """Os dois primeiros segmentos do que vem antes do ``@``: ``dono/repo``."""
    if not isinstance(referencia, str):
        return ""
    return "/".join(referencia.split("@")[0].strip().split("/")[:2])


def _com(passo: dict) -> dict:
    """O ``with`` do passo; o que não for objeto conta como vazio."""
    com = passo.get("with")
    return com if isinstance(com, dict) else {}


def _usa(passo: dict, action: str) -> bool:
    return _repositorio(passo.get("uses")).lower() == action


def _linhas_de_uso(texto: str) -> list[str]:
    """O que vem depois de ``uses:`` em cada linha que começa com ele, com ou sem o ``- `` da lista."""
    resultado: list[str] = []
    for linha in texto.split("\n"):
        limpa = linha.strip()
        if limpa.startswith("- "):
            limpa = limpa[2:].lstrip()
        if limpa.startswith("uses:"):
            resultado.append(limpa[len("uses:") :].strip())
    return resultado


def _valores_de_uso(dados: dict) -> list[object]:
    valores: list[object] = []
    for _, job in _jobs(dados):
        if "uses" in job:
            valores.append(job["uses"])
        valores += [passo["uses"] for _, passo in _passos(job) if "uses" in passo]
    return valores


def _imagens(dados: dict) -> list[str]:
    resultado: list[str] = []
    for _, job in _jobs(dados):
        servicos = job.get("services")
        if isinstance(servicos, dict):
            for nome, servico in servicos.items():
                imagem = servico.get("image") if isinstance(servico, dict) else None
                resultado.append(str(imagem) if imagem is not None else f"{nome}: sem image")
        container = job.get("container")
        if isinstance(container, dict):
            imagem = container.get("image")
            resultado.append(str(imagem) if imagem is not None else "container: sem image")
        elif container is not None:
            resultado.append(str(container))
    return resultado


def _lido(texto: str) -> dict:
    try:
        return _carregar(texto)
    except _Invalido:
        raise ValueError("YAML inválido") from None


def usos(texto: str) -> list[Uso]:
    """Os ``uses:`` das linhas do texto, na ordem em que aparecem."""
    resultado: list[Uso] = []
    for valor in _linhas_de_uso(texto):
        referencia, _, resto = valor.partition("@")
        sha, _, comentario = resto.partition("#")
        resultado.append(Uso(_repositorio(referencia), sha.strip(), comentario.strip()))
    return resultado


def imagens(texto: str) -> list[str]:
    """As imagens de ``services`` e de ``container`` de todos os jobs."""
    return _imagens(_lido(texto))


def comandos(texto: str) -> dict[str, list[str]]:
    """O ``run`` de cada passo, sem os espaços das pontas, por job e na ordem dos passos."""
    return {
        job_nome: [str(passo["run"]).strip() for _, passo in _passos(job) if "run" in passo]
        for job_nome, job in _jobs(_lido(texto))
    }


def versao_do_uv(texto: str) -> list[tuple[str, str]]:
    """``(version, checksum)`` de cada passo que usa ``astral-sh/setup-uv``."""
    resultado: list[tuple[str, str]] = []
    for _, job in _jobs(_lido(texto)):
        for _, passo in _passos(job):
            if _usa(passo, "astral-sh/setup-uv"):
                com = _com(passo)
                resultado.append((str(com.get("version", "")), str(com.get("checksum", ""))))
    return resultado


def _uses_por_sha(nome: str, texto: str, dados: dict) -> list[str]:
    fora = f"{nome}: uses fora do padrão (SHA de 40 caracteres e a tag no comentário): "
    valores = _valores_de_uso(dados)
    linhas = _linhas_de_uso(texto)
    achados = [f"{fora}{valor}" for valor in valores if not isinstance(valor, str) or _USO.fullmatch(valor) is None]
    achados += [f"{fora}{linha}" for linha in linhas if _LINHA_DE_USO.fullmatch(linha) is None]
    # Cada `uses` que o YAML lê tem de ser o que está escrito numa linha `uses:`, um por um. Só
    # contar não basta: um `uses` escrito de outro jeito (chave entre aspas, estilo de fluxo) e
    # uma linha-isca noutro lugar dariam a mesma contagem, com outro SHA rodando.
    escritos = sorted(linha.partition("#")[0].strip() for linha in linhas)
    if escritos != sorted(map(str, valores)):
        achados.append(f"{nome}: uses fora de linha própria")
    return list(dict.fromkeys(achados))


def _actions_permitidas(nome: str, texto: str, dados: dict) -> list[str]:
    repositorios = dict.fromkeys(_repositorio(valor) or str(valor) for valor in _valores_de_uso(dados))
    return [
        f"{nome}: action fora da lista permitida: {repositorio}"
        for repositorio in repositorios
        if repositorio not in ACTIONS_PERMITIDAS
    ]


def _permissions(nome: str, texto: str, dados: dict) -> list[str]:
    achados: list[str] = []
    if "permissions" not in dados:
        achados.append(f"{nome}: permissions ausente no topo")
    elif dados["permissions"] != {"contents": "read"}:
        achados.append(f"{nome}: permissions do topo diferente de contents: read")
    for job_nome, job in _jobs(dados):
        if "permissions" not in job:
            continue
        valor = job["permissions"]
        if not isinstance(valor, dict):
            achados.append(f"{nome}: job {job_nome} com permissions em texto ({valor})")
            continue
        achados += [
            f"{nome}: job {job_nome} com permissão de escrita ({chave}: {nivel})"
            for chave, nivel in valor.items()
            if nivel not in ("read", "none")
        ]
    return achados


def _gatilhos(nome: str, texto: str, dados: dict) -> list[str]:
    # O YAML 1.1 lê a chave `on` sem aspas como o booleano True.
    gatilhos: list[object] = []
    for chave in ("on", True):
        bruto = dados.get(chave)
        if isinstance(bruto, str):
            gatilhos.append(bruto)
        elif isinstance(bruto, (list, dict)):
            gatilhos += list(bruto)
    achados = [f"{nome}: sem gatilho"] if not gatilhos else []
    achados += [
        f"{nome}: gatilho não permitido: {gatilho}"
        for gatilho in gatilhos
        if not isinstance(gatilho, str) or gatilho not in GATILHOS_PERMITIDOS
    ]
    if "pull_request_target" in texto:
        achados.append(f"{nome}: o texto pull_request_target aparece no arquivo")
    return achados


def _run_sem_expressao(nome: str, texto: str, dados: dict) -> list[str]:
    return [
        nome + ": expressão ${{ }} dentro de run (job " + job_nome + ", passo " + str(numero) + ")"
        for job_nome, job in _jobs(dados)
        for numero, passo in _passos(job)
        if "${{" in str(passo.get("run", ""))
    ]


def _checkout_sem_credencial(nome: str, texto: str, dados: dict) -> list[str]:
    achados: list[str] = []
    for job_nome, job in _jobs(dados):
        for numero, passo in _passos(job):
            if not _usa(passo, "actions/checkout"):
                continue
            if _com(passo).get("persist-credentials") is not False:
                achados.append(
                    f"{nome}: checkout sem persist-credentials: false (job {job_nome}, passo {numero})"
                )
    return achados


def _uv_fixado(nome: str, texto: str, dados: dict) -> list[str]:
    achados: list[str] = []
    for job_nome, job in _jobs(dados):
        for numero, passo in _passos(job):
            if not _usa(passo, "astral-sh/setup-uv"):
                continue
            onde = f"(job {job_nome}, passo {numero})"
            com = _com(passo)
            versao, checksum = com.get("version"), com.get("checksum")
            if not isinstance(versao, str) or _VERSAO.fullmatch(versao) is None:
                achados.append(f"{nome}: setup-uv sem versão exata do uv {onde}")
            if not isinstance(checksum, str) or _HEX64.fullmatch(checksum) is None:
                achados.append(f"{nome}: setup-uv sem checksum de 64 hexadecimais {onde}")
            if com.get("enable-cache") is not False:
                achados.append(f"{nome}: setup-uv com cache {onde}")
    return achados


def _sem_desligamento(nome: str, texto: str, dados: dict) -> list[str]:
    """Nenhum job e nenhum passo que possa ser pulado (``if``) ou falhar sem reprovar
    (``continue-on-error``): com eles, a auditoria ou a varredura ficariam verdes sem rodar."""
    achados: list[str] = []
    for job_nome, job in _jobs(dados):
        achados += [f"{nome}: job {job_nome} com {chave}" for chave in ("continue-on-error", "if") if chave in job]
        for numero, passo in _passos(job):
            achados += [
                f"{nome}: passo com {chave} (job {job_nome}, passo {numero})"
                for chave in ("continue-on-error", "if")
                if chave in passo
            ]
    return achados


def _imagens_por_digest(nome: str, texto: str, dados: dict) -> list[str]:
    return [
        f"{nome}: imagem sem tag e digest: {imagem}"
        for imagem in _imagens(dados)
        if not por_digest(imagem)
    ]


def _regra(funcao: Callable[[str, str, dict], list[str]]) -> Callable[[str, str], list[str]]:
    def regra(nome: str, texto: str) -> list[str]:
        try:
            dados = _carregar(texto)
        except _Invalido:
            return [f"{nome}: YAML inválido"]
        return funcao(nome, texto, dados)

    return regra


REGRAS: dict[str, Callable[[str, str], list[str]]] = {
    "uses_por_sha": _regra(_uses_por_sha),
    "actions_permitidas": _regra(_actions_permitidas),
    "permissions": _regra(_permissions),
    "gatilhos": _regra(_gatilhos),
    "run_sem_expressao": _regra(_run_sem_expressao),
    "checkout_sem_credencial": _regra(_checkout_sem_credencial),
    "uv_fixado": _regra(_uv_fixado),
    "imagens_por_digest": _regra(_imagens_por_digest),
    "sem_desligamento": _regra(_sem_desligamento),
}


def problemas(regra: str, nome: str, texto: str) -> list[str]:
    """Os problemas que a regra de nome ``regra`` aponta no workflow ``nome``."""
    return REGRAS[regra](nome, texto)
