"""Confere, nas fontes oficiais, cada SHA, digest e SHA-256 fixado no repositório.

``python -m ci.conferir_cadeia --saida provas/saidas/cadeia-de-suprimentos.txt`` lê o que está
fixado (actions dos workflows, imagens do workflow, do compose e do Dockerfile, binários do
gitleaks e do uv) e confere cada item, só com leitura:

- action: a tag do comentário, no repositório escrito no ``uses:``. A tag anotada é seguida até
  o commit, que tem de ser o SHA fixado, e o repositório não pode ser um fork. É o que afasta o
  commit impostor: um SHA que só existe num fork não é o commit de nenhuma tag do oficial;
- imagem: o digest existe no repositório oficial do registro. A tag ter andado é informação,
  não falha;
- binário: o SHA-256 é o que o release oficial publica.

Tudo o que não for a resposta esperada conta como falha, nunca como certo. O acesso à rede
entra por parâmetro: os testes usam respostas montadas.

A evidência é autodeclarada: a guarda do repositório vê a linha ``OK`` do arquivo, e não prova
que foi esta ferramenta que a escreveu. Por isso o diff do arquivo de evidência é revisado em
todo PR.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from vesper_cobranca.relogio import RelogioDoSistema, hoje_em_sao_paulo

from ci import gitleaks
from ci.imagens import imagens_do_compose, imagens_do_dockerfile
from ci.workflows import imagens, usos, versao_do_uv

RAIZ = Path(__file__).resolve().parents[1]
API = "https://api.github.com"
ALVO_DO_UV = "x86_64-unknown-linux-gnu"
_AGENTE = "conferir-cadeia/1"
_REPOSITORIO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9._-]*")
_TAG = re.compile(r"v[0-9]+(?:\.[0-9]+){0,2}")
_VERSAO = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_IMAGEM = re.compile(r"((?:[a-z0-9][a-z0-9.-]*/)*[a-z0-9][a-z0-9._-]*):([A-Za-z0-9._-]+)")
_MANIFESTOS = ", ".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])
_MAXIMO_DE_TAGS_ANOTADAS = 5


@dataclass(frozen=True)
class Item:
    tipo: str  # "action" | "imagem" | "binario"
    nome: str  # "actions/checkout" | "postgres:17.12" | "gitleaks" | "uv"
    versao: str  # a tag da action; "" na imagem; "8.30.1 linux_x64" no binário
    valor: str  # o SHA de 40, "sha256:<64>" da imagem, ou o SHA-256 do binário


@dataclass(frozen=True)
class Resposta:
    status: int
    cabecalhos: Mapping[str, str]  # nomes em minúsculas
    corpo: bytes


Obter = Callable[[str, str, Mapping[str, str]], Resposta]  # (método, endereço, cabeçalhos)


class _Falha(Exception):
    """A conferência do item falhou; ``str(erro)`` é o detalhe."""


def linha(item: Item) -> str:
    """O item como aparece no arquivo de evidência, sem o resultado."""
    if item.tipo == "imagem":
        return f"imagem {item.nome}@{item.valor}"
    return f"{item.tipo} {item.nome} {item.versao} {item.valor}"


def _ler(caminho: Path) -> str:
    return caminho.read_bytes().decode("utf-8")


def _item_de_imagem(referencia: str) -> Item:
    """``nome:tag@sha256:...`` em nome e digest; sem ``@``, o item fica sem valor e nunca confere."""
    nome, _, digest = referencia.partition("@")
    return Item("imagem", nome, "", digest)


def itens_fixados(raiz: Path) -> tuple[Item, ...]:
    """Tudo o que o repositório fixa, sem repetição, na ordem: actions, imagens, binários."""
    workflows = [
        _ler(caminho)
        for caminho in sorted((raiz / ".github" / "workflows").iterdir())
        if caminho.suffix in (".yml", ".yaml")
    ]
    actions = [Item("action", uso.repositorio, uso.tag, uso.sha) for texto in workflows for uso in usos(texto)]
    referencias = [imagem for texto in workflows for imagem in imagens(texto)]
    referencias += imagens_do_compose(_ler(raiz / "docker-compose.yml"))
    referencias += imagens_do_dockerfile(_ler(raiz / "provas" / "mutmut" / "Dockerfile"))
    fixadas = [_item_de_imagem(referencia) for referencia in referencias]
    binarios = [
        Item("binario", "gitleaks", f"{gitleaks.VERSAO} {plataforma}", sha256)
        for plataforma, (_, sha256, _) in gitleaks.BINARIOS.items()
    ]
    binarios += [
        Item("binario", "uv", f"{versao} {ALVO_DO_UV}", checksum)
        for texto in workflows
        for versao, checksum in versao_do_uv(texto)
    ]
    return tuple(dict.fromkeys([*actions, *fixadas, *binarios]))


def _pedir(obter: Obter, metodo: str, endereco: str, cabecalhos: Mapping[str, str] | None = None) -> Resposta:
    return obter(metodo, endereco, {"User-Agent": _AGENTE, **(cabecalhos or {})})


def _exigir_200(resposta: Resposta) -> Resposta:
    if resposta.status != 200:
        raise _Falha(f"resposta inesperada ({resposta.status})")
    return resposta


def _json(resposta: Resposta) -> dict:
    """O corpo de uma resposta 200 como objeto JSON; qualquer outra coisa é falha."""
    _exigir_200(resposta)
    try:
        dados = json.loads(resposta.corpo)
    except ValueError:
        dados = None
    if not isinstance(dados, dict):
        raise _Falha("resposta inesperada (200)")
    return dados


def _objeto(dados: dict) -> tuple[str, str]:
    objeto = dados.get("object")
    if not isinstance(objeto, dict) or not isinstance(objeto.get("type"), str) or not isinstance(objeto.get("sha"), str):
        raise _Falha("resposta inesperada (200)")
    return objeto["type"], objeto["sha"]


def _conferir_action(item: Item, obter: Obter) -> str:
    if _REPOSITORIO.fullmatch(item.nome) is None:
        raise _Falha("repositório fora do formato")
    if _TAG.fullmatch(item.versao) is None:
        raise _Falha("tag fora do formato")
    aceitar = {"Accept": "application/vnd.github+json"}
    repositorio = f"{API}/repos/{item.nome}"
    resposta = _pedir(obter, "GET", f"{repositorio}/git/ref/tags/{item.versao}", aceitar)
    if resposta.status == 404:
        raise _Falha("tag não encontrada")
    tipo, sha = _objeto(_json(resposta))
    anotada = False
    for _ in range(_MAXIMO_DE_TAGS_ANOTADAS):
        if tipo != "tag":
            break
        anotada = True
        tipo, sha = _objeto(_json(_pedir(obter, "GET", f"{repositorio}/git/tags/{sha}", aceitar)))
    if tipo != "commit":
        raise _Falha("resposta inesperada (200)")
    if sha != item.valor:
        raise _Falha(f"a tag {item.versao} aponta para {sha}")
    dados = _json(_pedir(obter, "GET", repositorio, aceitar))
    if dados.get("fork") is not False:
        raise _Falha("o repositório é um fork")
    nome = dados.get("full_name")
    if not isinstance(nome, str) or nome.lower() != item.nome.lower():
        raise _Falha(f"o repositório responde por outro nome: {nome}")
    return ("tag anotada" if anotada else "tag leve") + "; não é fork"


def _registro(nome: str) -> tuple[str, str, str, str]:
    """(registro, repositório, endereço do token, base dos manifestos) da imagem ``nome``."""
    if nome.startswith("ghcr.io/"):
        repositorio = nome[len("ghcr.io/") :]
        token = f"https://ghcr.io/token?service=ghcr.io&scope=repository:{repositorio}:pull"
        return "ghcr.io", repositorio, token, f"https://ghcr.io/v2/{repositorio}/manifests/"
    primeiro = nome.split("/")[0]
    if "/" in nome and ("." in primeiro or ":" in primeiro):
        raise _Falha("registro desconhecido")
    repositorio = nome if "/" in nome else f"library/{nome}"
    token = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repositorio}:pull"
    return "docker.io", repositorio, token, f"https://registry-1.docker.io/v2/{repositorio}/manifests/"


def _conferir_imagem(item: Item, obter: Obter) -> str:
    partes = _IMAGEM.fullmatch(item.nome)
    if partes is None or not item.valor.startswith("sha256:") or _HEX64.fullmatch(item.valor[len("sha256:") :]) is None:
        raise _Falha("imagem fora do formato")
    registro, repositorio, endereco_do_token, manifestos = _registro(partes.group(1))
    token = _json(_pedir(obter, "GET", endereco_do_token)).get("token")
    if not isinstance(token, str) or not token:
        raise _Falha("resposta inesperada (200)")
    cabecalhos = {"Authorization": f"Bearer {token}", "Accept": _MANIFESTOS}
    do_digest = _pedir(obter, "HEAD", manifestos + item.valor, cabecalhos)
    if do_digest.status == 404:
        raise _Falha(f"o digest não existe em {registro}/{repositorio}")
    _exigir_200(do_digest)
    # A tag é informação, não falha: tag que andou só diz que há imagem mais nova.
    da_tag = _pedir(obter, "HEAD", manifestos + partes.group(2), cabecalhos)
    if da_tag.status != 200:
        situacao = f"a tag não foi lida ({da_tag.status})"
    elif da_tag.cabecalhos.get("docker-content-digest") == item.valor:
        situacao = "a tag aponta para ele"
    else:
        situacao = "a tag andou: há imagem mais nova"
    return f"existe em {registro}/{repositorio}; {situacao}"


def _conferir_gitleaks(item: Item, obter: Obter) -> str:
    versao, _, plataforma = item.versao.partition(" ")
    if _VERSAO.fullmatch(versao) is None or plataforma not in gitleaks.BINARIOS:
        raise _Falha("item desconhecido")
    arquivo = gitleaks.BINARIOS[plataforma][0]
    endereco = f"https://github.com/gitleaks/gitleaks/releases/download/v{versao}/gitleaks_{versao}_checksums.txt"
    corpo = _exigir_200(_pedir(obter, "GET", endereco)).corpo.decode("utf-8", errors="replace")
    oficiais = {partes[1]: partes[0] for partes in (linha_.split() for linha_ in corpo.split("\n")) if len(partes) == 2}
    if arquivo not in oficiais:
        raise _Falha("resposta inesperada (200)")
    if oficiais[arquivo] != item.valor:
        raise _Falha("o SHA-256 oficial é outro")
    return "checksums do release oficial"


def _conferir_uv(item: Item, obter: Obter) -> str:
    versao, _, alvo = item.versao.partition(" ")
    if _VERSAO.fullmatch(versao) is None or alvo != ALVO_DO_UV:
        raise _Falha("item desconhecido")
    dados = _json(_pedir(obter, "GET", f"{API}/repos/astral-sh/uv/releases/tags/{versao}", {"Accept": "application/vnd.github+json"}))
    arquivos = dados.get("assets")
    if not isinstance(arquivos, list):
        raise _Falha("resposta inesperada (200)")
    digests = [a.get("digest") for a in arquivos if isinstance(a, dict) and a.get("name") == f"uv-{alvo}.tar.gz"]
    if len(digests) != 1 or not isinstance(digests[0], str):
        raise _Falha("resposta inesperada (200)")
    if digests[0] != f"sha256:{item.valor}":
        raise _Falha("o SHA-256 oficial é outro")
    return "digest do release oficial"


def conferir(item: Item, obter: Obter) -> tuple[bool, str]:
    """Confere um item na fonte oficial: ``(certo, detalhe)``."""
    conferencias: dict[tuple[str, str], Callable[[Item, Obter], str]] = {
        ("action", ""): _conferir_action,
        ("imagem", ""): _conferir_imagem,
        ("binario", "gitleaks"): _conferir_gitleaks,
        ("binario", "uv"): _conferir_uv,
    }
    conferencia = conferencias.get((item.tipo, item.nome if item.tipo == "binario" else ""))
    if conferencia is None:
        return False, "item desconhecido"
    try:
        return True, conferencia(item, obter)
    except _Falha as falha:
        return False, str(falha)
    except OSError:
        return False, "sem resposta"


def relatorio(itens: Sequence[Item], obter: Obter, hoje: date) -> tuple[int, list[str]]:
    """As linhas do arquivo de evidência; código 1 se algum item falhar."""
    linhas = [f"Conferência da cadeia de suprimentos do CI em {hoje.isoformat()} (America/Sao_Paulo)"]
    codigo = 0
    for item in itens:
        certo, detalhe = conferir(item, obter)
        linhas.append(f"{linha(item)} {'OK' if certo else 'FALHOU'} ({detalhe})")
        codigo = codigo if certo else 1
    return codigo, linhas


def _obter(metodo: str, endereco: str, cabecalhos: Mapping[str, str]) -> Resposta:
    if not endereco.startswith("https://"):
        raise ValueError("só https")
    pedido = urllib.request.Request(endereco, method=metodo, headers=dict(cabecalhos))  # noqa: S310
    try:
        with urllib.request.urlopen(pedido, timeout=60) as resposta:  # noqa: S310 - https conferido acima
            corpo = b"" if metodo == "HEAD" else resposta.read()
            return Resposta(resposta.status, {nome.lower(): valor for nome, valor in resposta.headers.items()}, corpo)
    except urllib.error.HTTPError as erro:
        return Resposta(erro.code, {nome.lower(): valor for nome, valor in erro.headers.items()}, b"")


def main(argumentos: Sequence[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(
        prog="python -m ci.conferir_cadeia",
        description="Confere nas fontes oficiais o que o repositório fixa por SHA, digest e SHA-256.",
    )
    analisador.add_argument("--saida", type=Path, help="grava a evidência neste arquivo (UTF-8, LF)")
    opcoes = analisador.parse_args(argumentos)
    hoje = hoje_em_sao_paulo(RelogioDoSistema().agora())
    codigo, linhas = relatorio(itens_fixados(RAIZ), _obter, hoje)
    for texto in linhas:
        print(texto)
    if opcoes.saida is not None:
        opcoes.saida.write_bytes(("\n".join(linhas) + "\n").encode("utf-8"))
    return codigo


if __name__ == "__main__":
    sys.exit(main())
