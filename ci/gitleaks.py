"""Varredura de segredos com o gitleaks: instalação conferida, comando e prova da regra do Asaas.

- ``instalar`` baixa o binário do release oficial e só o extrai depois de o SHA-256 bater com o
  valor versionado aqui.
- ``varrer`` lê o histórico do git (modo ``git``), nunca a pasta de trabalho, e sempre com
  ``--redact``: o segredo achado não vai para a saída.
- ``provar-regra`` mostra, com o binário de verdade, que a regra do Asaas pega chaves falsas
  montadas na hora, num repositório temporário fora deste.

Nenhuma chave, nem falsa, é escrita neste repositório: as de teste são montadas em tempo de
execução, e nenhuma mensagem daqui traz o trecho que casou. Só a biblioteca padrão é usada.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import platform
import re
import string
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from vesper_cobranca.saneamento import escapar_para_log

VERSAO = "8.30.1"
# plataforma -> (arquivo do release, SHA-256 do arquivo, nome do binário dentro dele)
# O nome do arquivo sai de VERSAO: trocar a versão é trocar VERSAO e os dois SHA-256.
BINARIOS: dict[str, tuple[str, str, str]] = {
    "linux_x64": (
        f"gitleaks_{VERSAO}_linux_x64.tar.gz",
        "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
        "gitleaks",
    ),
    "windows_x64": (
        f"gitleaks_{VERSAO}_windows_x64.zip",
        "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e",
        "gitleaks.exe",
    ),
}
REGRA_DO_ASAAS = "asaas-api-key"
# Na prova da regra, a chave falsa que entra no repositório só por um commit de merge.
SO_NO_MERGE = "sandbox_sem_cifrao"
CONFIGURACAO = Path(__file__).resolve().parents[1] / ".gitleaks.toml"
_RELEASES = "https://github.com/gitleaks/gitleaks/releases/download"
_PLATAFORMAS = {
    ("linux", "x86_64"): "linux_x64",
    ("linux", "amd64"): "linux_x64",
    ("windows", "amd64"): "windows_x64",
    ("windows", "x86_64"): "windows_x64",
}
# forma da chave do Asaas -> o que vem entre o prefixo e o corpo
_FORMAS = {"producao": "prod_", "sandbox": "hmlg_", "formato_antigo": ""}
# A classe de caracteres do corpo na regra do .gitleaks.toml, e um de cada tipo dela.
# A saída do gitleaks sai colorida mesmo num pipe. Uma linha de erro é "<hora> ERR ..." (ou FTL).
_CORES = re.compile(r"\x1b\[[0-9;]*m")
_LINHA_DE_ERRO = re.compile(r"^\S+ (?:ERR|FTL) ", re.MULTILINE)
_COMMITS_VARRIDOS = re.compile(r"\b(\d+) commits scanned\b")
_CLASSE_DO_CORPO = string.ascii_letters + string.digits + "_+/=-"
_UM_DE_CADA = "Qq7_+/=-"


class HashDiferente(Exception):
    """O arquivo baixado não é o que foi conferido e versionado."""


class SemBinario(Exception):
    """Não há binário para a plataforma, ou o arquivo baixado não o traz na raiz."""


def plataforma(sistema: str, maquina: str) -> str:
    """A chave de ``BINARIOS`` para o sistema e a máquina de ``platform``."""
    try:
        return _PLATAFORMAS[(sistema.lower(), maquina.lower())]
    except KeyError:
        raise SemBinario(f"sem binário para {sistema} {maquina}") from None


def endereco(plataforma: str) -> str:
    """O endereço do arquivo no release oficial."""
    return f"{_RELEASES}/v{VERSAO}/{BINARIOS[plataforma][0]}"


def conferir_sha256(conteudo: bytes, esperado: str) -> None:
    if hashlib.sha256(conteudo).hexdigest() != esperado:
        raise HashDiferente("SHA-256 diferente do versionado")


def _binario_da_raiz(conteudo: bytes, arquivo: str, nome: str) -> bytes:
    """Só o membro da raiz com o nome do binário: nada mais sai do arquivo (nunca ``extractall``)."""
    if arquivo.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            for membro in pacote.infolist():
                if membro.filename == nome and not membro.is_dir():
                    return pacote.read(membro)
    else:
        with tarfile.open(fileobj=io.BytesIO(conteudo), mode="r:gz") as pacote:
            for membro in pacote:
                extraido = pacote.extractfile(membro) if membro.name == nome and membro.isfile() else None
                if extraido is not None:
                    return extraido.read()
    raise SemBinario(f"o arquivo não traz {nome} na raiz")


def instalar(destino: Path, plataforma: str, baixar: Callable[[str], bytes]) -> Path:
    """Baixa, confere o SHA-256 antes de abrir o arquivo e grava só o binário em ``destino``."""
    arquivo, sha256, nome = BINARIOS[plataforma]
    conteudo = baixar(endereco(plataforma))
    conferir_sha256(conteudo, sha256)
    binario = _binario_da_raiz(conteudo, arquivo, nome)
    destino.mkdir(parents=True, exist_ok=True)
    caminho = destino / nome
    caminho.write_bytes(binario)
    caminho.chmod(0o755)
    return caminho


def comando_da_varredura(binario: Path, repositorio: Path, relatorio: Path | None = None) -> list[str]:
    """O comando que varre o histórico inteiro do repositório, com a saída redigida.

    O ``--diff-merges=first-parent`` faz o ``git log`` mostrar cada merge contra o primeiro pai:
    sem ele, o que muda só dentro de um commit de merge não é varrido. Medido com o gitleaks 8.30.1
    em provas/saidas/gitleaks-merges.txt: é a opção que pega a chave num merge de dois pais, num de
    três e numa resolução de conflito, uma vez só. O custo: um achado de um commit de branch
    aparece de novo no merge que o trouxe (no pull request, no merge de teste do GitHub, cujo SHA
    muda a cada push): o falso positivo vai para o ``.gitleaksignore`` na forma sem o commit.
    """
    comando = [
        str(binario), "git", "--config", str(CONFIGURACAO), "--redact", "--no-banner",
        "--log-opts=--all --diff-merges=first-parent", "--exit-code", "1",
    ]
    if relatorio is not None:
        comando += ["--report-format", "json", "--report-path", str(relatorio)]
    return [*comando, str(repositorio)]


def chaves_falsas() -> dict[str, str]:
    """Seis chaves falsas, montadas agora: três formas, cada uma com e sem o ``$``.

    Sem o ``$`` é como o ``docker compose`` imprime a chave quando a trata como variável. O corpo
    de cada uma sai de um hash do próprio nome, sorteado na classe inteira da regra, e termina com
    um caractere de cada tipo: estreitar a classe da regra deixa de pegar a chave. É diferente das
    outras e não existe como texto em arquivo nenhum.
    """
    chaves: dict[str, str] = {}
    for forma, marca in _FORMAS.items():
        for sufixo, cifrao in (("", "$"), ("_sem_cifrao", "")):
            nome = forma + sufixo
            semente = hashlib.sha256(("chave falsa de teste: " + nome).encode()).digest()
            sorteado = "".join(_CLASSE_DO_CORPO[byte % len(_CLASSE_DO_CORPO)] for byte in semente[:16])
            corpo = sorteado + _UM_DE_CADA
            chaves[nome] = cifrao + "aact_" + marca + corpo
    return chaves


def _linha_do_achado(achado: dict) -> str:
    def campo(nome: str) -> str:
        return escapar_para_log(str(achado.get(nome, "?")))

    return (
        f"achado: regra {campo('RuleID')} em {campo('File')}:{campo('StartLine')} (commit {campo('Commit')[:12]}); "
        f"impressão digital: {campo('Fingerprint')}; sem o commit: {campo('File')}:{campo('RuleID')}:{campo('StartLine')}"
    )


def _erro_na_saida(saida: str) -> str | None:
    """Quando o ``git log`` falha (opção recusada, repositório estranho), o gitleaks 8.30.1 registra
    o erro, varre 0 commits, sai com 0 e grava ``[]`` (medido). A saída tem de mostrar commits
    varridos e nenhuma linha de erro.
    """
    limpa = _CORES.sub("", saida)
    if _LINHA_DE_ERRO.search(limpa):
        return "varredura reprovada: o gitleaks registrou erro (ERR) ao ler o histórico"
    if not any(int(quantos) > 0 for quantos in _COMMITS_VARRIDOS.findall(limpa)):
        return "varredura reprovada: nenhum commit varrido"
    return None


def avaliar_varredura(codigo: int, relatorio: str | None, saida: str) -> tuple[int, list[str]]:
    """Decide a varredura pelo código de saída, pelo relatório JSON e pela saída do gitleaks.

    Cada achado sai com a regra, o arquivo, a linha, o commit e a impressão digital, com e sem o
    commit (o que entra no ``.gitleaksignore``). Nunca com o segredo, o trecho, a linha do
    arquivo, o autor, o e-mail ou a mensagem do commit. O que não for um relatório legível
    reprova. Sem achado, a saída tem de mostrar commits varridos e nenhum erro.
    """
    if codigo not in (0, 1):
        return 1, [f"varredura reprovada: o gitleaks saiu com {codigo}"]
    if relatorio is None:
        return 1, ["varredura reprovada: o gitleaks não gravou o relatório"]
    try:
        achados = json.loads(relatorio)
    except ValueError:
        achados = None
    if not isinstance(achados, list) or not all(isinstance(achado, dict) for achado in achados):
        return 1, ["varredura reprovada: relatório ilegível"]
    if achados:
        return 1, [*map(_linha_do_achado, achados), f"varredura reprovada: {len(achados)} achado(s)"]
    erro = _erro_na_saida(saida)
    if erro is not None:
        return 1, [erro]
    if codigo == 1:
        return 1, ["varredura reprovada: o gitleaks saiu com 1 sem achado no relatório"]
    return 0, ["varredura: nenhum achado"]


def avaliar_prova(codigo: int, saida: str, relatorio: str, chaves: Mapping[str, str]) -> tuple[int, list[str]]:
    """Decide se o gitleaks pegou todas as chaves falsas sem mostrar nenhuma.

    Cada chave foi gravada no arquivo ``<nome>.txt``. A primeira conferência que falhar encerra,
    com uma linha só. Nenhuma linha traz a chave. A chave em claro é procurada pelo corpo, o que
    vem depois do ``aact_``: com ou sem o ``$``, com ou sem o prefixo.
    """
    if codigo != 1:
        return 1, [f"o gitleaks não apontou nada (código {codigo})"]
    try:
        achados = json.loads(relatorio)
    except ValueError:
        achados = None
    if not isinstance(achados, list) or not all(isinstance(achado, dict) for achado in achados):
        return 1, ["relatório ilegível"]
    # Pelo que vem depois do "aact_": pega a chave impressa sem o "$" (como no aviso do docker
    # compose) e sem o prefixo.
    corpos = [chave.partition("aact_")[2] or chave for chave in chaves.values()]
    if any(corpo in saida or corpo in relatorio for corpo in corpos):
        return 1, ["a saída ou o relatório traz uma chave em claro"]
    detectadas = {
        str(achado.get("File", "")).replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".txt")
        for achado in achados
        if achado.get("RuleID") == REGRA_DO_ASAAS
    }
    faltando = sorted(set(chaves) - detectadas)
    if faltando:
        return 1, [f"regra {REGRA_DO_ASAAS}: não detectou: {', '.join(faltando)}"]
    total = len(chaves)
    return 0, [f"regra {REGRA_DO_ASAAS}: {total} de {total} chaves falsas detectadas; saída redigida"]


def sem_justificativa(texto_do_gitleaksignore: str) -> list[str]:
    """As impressões digitais sem a linha ``# justificativa:`` logo acima."""
    faltando: list[str] = []
    anterior = ""
    for linha in texto_do_gitleaksignore.split("\n"):
        limpa = linha.strip()
        if limpa and not limpa.startswith("#") and not anterior.startswith("# justificativa:"):
            faltando.append(limpa)
        anterior = limpa
    return faltando


def _baixar(endereco_do_arquivo: str) -> bytes:
    if not endereco_do_arquivo.startswith(_RELEASES + "/"):
        raise ValueError("endereço fora do release oficial do gitleaks")
    with urllib.request.urlopen(endereco_do_arquivo, timeout=120) as resposta:  # noqa: S310 - https fixo
        return resposta.read()


def _git(pasta: Path, *argumentos: str) -> None:
    # Repositório descartável da prova: identidade própria, sem assinatura e sem conversão de linha.
    subprocess.run(
        [
            "git", "-c", "user.name=prova", "-c", "user.email=prova@example.invalid",
            "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *argumentos,
        ],
        cwd=pasta, check=True, capture_output=True,
    )


def _texto_com_a_chave(chave: str) -> str:
    """Com o ``$``, como num arquivo de configuração; sem ele, como no aviso do docker compose."""
    if chave.startswith("$"):
        return f"ASAAS_API_KEY={chave}\n"
    return f'The "{chave}" variable is not set. Defaulting to a blank string.\n'


def montar_repositorio_da_prova(repositorio: Path, chaves: Mapping[str, str]) -> None:
    """Grava cada chave falsa no arquivo ``<nome>.txt`` de um repositório novo em ``repositorio``.

    A chave ``SO_NO_MERGE`` entra só no commit de merge, depois de um branch com um commit
    inocente: a varredura só a pega se enxergar o que muda dentro do merge. As outras entram num
    commit comum.
    """
    _git(repositorio, "init", "-q", "-b", "principal")
    for nome, chave in chaves.items():
        if nome != SO_NO_MERGE:
            (repositorio / f"{nome}.txt").write_bytes(_texto_com_a_chave(chave).encode())
    _git(repositorio, "add", "--all")
    _git(repositorio, "commit", "-q", "-m", "chaves falsas da prova")
    _git(repositorio, "checkout", "-q", "-b", "lado")
    (repositorio / "lado.txt").write_bytes(b"commit sem chave\n")
    _git(repositorio, "add", "--all")
    _git(repositorio, "commit", "-q", "-m", "branch sem chave")
    _git(repositorio, "checkout", "-q", "principal")
    _git(repositorio, "merge", "-q", "--no-ff", "--no-commit", "lado")
    (repositorio / f"{SO_NO_MERGE}.txt").write_bytes(_texto_com_a_chave(chaves[SO_NO_MERGE]).encode())
    _git(repositorio, "add", "--all")
    _git(repositorio, "commit", "-q", "-m", "merge que traz uma chave só nele")


def _provar_regra(binario: Path) -> tuple[int, list[str]]:
    chaves = chaves_falsas()
    with tempfile.TemporaryDirectory() as pasta:
        repositorio, relatorio = Path(pasta) / "repositorio", Path(pasta) / "relatorio.json"
        repositorio.mkdir()
        montar_repositorio_da_prova(repositorio, chaves)
        resultado = subprocess.run(
            comando_da_varredura(binario, repositorio, relatorio),
            capture_output=True, encoding="utf-8", errors="replace", timeout=300, check=False,
        )
        lido = relatorio.read_bytes().decode("utf-8", errors="replace") if relatorio.exists() else ""
        return avaliar_prova(resultado.returncode, resultado.stdout + resultado.stderr, lido, chaves)


def main(argumentos: Sequence[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(
        prog="python -m ci.gitleaks", description="Varredura de segredos com o gitleaks de versão fixada."
    )
    comandos = analisador.add_subparsers(dest="comando", required=True)
    comandos.add_parser("instalar", help="baixa o binário e confere o SHA-256").add_argument("destino", type=Path)
    varrer = comandos.add_parser("varrer", help="varre o histórico inteiro de um repositório")
    varrer.add_argument("binario", type=Path)
    varrer.add_argument("repositorio", type=Path)
    comandos.add_parser("provar-regra", help="prova a regra do Asaas com chaves falsas").add_argument(
        "binario", type=Path
    )
    opcoes = analisador.parse_args(argumentos)

    if opcoes.comando == "instalar":
        try:
            binario = instalar(opcoes.destino, plataforma(platform.system(), platform.machine()), _baixar)
        except (HashDiferente, SemBinario) as erro:
            print(f"gitleaks não instalado: {erro}")
            return 1
        except OSError:
            print("gitleaks não instalado: não foi possível baixar ou gravar o arquivo")
            return 1
        print(f"gitleaks {VERSAO} instalado em {binario} (SHA-256 conferido)")
        return 0
    if opcoes.comando == "varrer":
        with tempfile.TemporaryDirectory() as pasta:
            relatorio = Path(pasta) / "relatorio.json"
            comando = comando_da_varredura(opcoes.binario, opcoes.repositorio, relatorio)
            resultado = subprocess.run(comando, capture_output=True, encoding="utf-8", errors="replace", check=False)
            lido = relatorio.read_bytes().decode("utf-8", errors="replace") if relatorio.exists() else None
        saida = resultado.stdout + resultado.stderr
        print(saida, end="")  # a saída do próprio gitleaks, já redigida
        codigo, linhas = avaliar_varredura(resultado.returncode, lido, saida)
        for linha in linhas:
            print(linha)
        return codigo
    codigo, linhas = _provar_regra(opcoes.binario)
    for linha in linhas:
        print(linha)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
