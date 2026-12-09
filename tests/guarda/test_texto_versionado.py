r"""Guarda do repositório: nenhum caractere invisível literal em arquivo versionado.

É o padrão "Trojan Source": um caractere de controle, de formatação (inversão de direção, largura
zero, BOM, tag), surrogate, de uso privado ou não atribuído faz o que se lê diferir do que existe.
O mesmo vale para os separadores de linha e de parágrafo (U+2028, U+2029): editores e
visualizadores os desenham como quebra de linha, e o Python não.
Cada arquivo de ``git ls-files`` é lido da árvore de trabalho e conferido caractere a caractere,
junto com o próprio nome. As categorias Cc (exceto tab e quebra de linha), Cf, Cs, Co, Cn, Zl e
Zp são proibidas, sem lista de exceções. Quem precisa de um desses caracteres escreve o escape
(``\u202e``, ``\x1b``).

As linhas vêm de ``split("\n")``. O ``splitlines`` quebraria também em ``\x0b``, ``\x0c``,
``\x1c``–``\x1e`` e ``\x85``, e eles sumiriam da conferência. Todo arquivo versionado tem de ser
UTF-8: hoje não há binário, e um arquivo fora do UTF-8 é um achado.

Fica fora de ``tests/unit`` porque o mutmut roda numa cópia sem git.
"""

from __future__ import annotations

import subprocess
import unicodedata
from pathlib import Path

import pytest

CATEGORIAS = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
PERMITIDOS = frozenset("\t\n")
RAIZ = Path(__file__).resolve().parents[2]


def _proibido(caractere: str) -> bool:
    return caractere not in PERMITIDOS and unicodedata.category(caractere) in CATEGORIAS


def versionados(raiz: Path) -> list[str]:
    """Os caminhos do ``git ls-files``; um erro do git derruba o teste (falha fechada)."""
    saida = subprocess.run(
        ["git", "ls-files", "-z"], cwd=raiz, check=True, capture_output=True
    ).stdout
    return [caminho for caminho in saida.decode("utf-8").split("\0") if caminho]


def achados(raiz: Path) -> list[str]:
    """Cada caractere proibido como ``arquivo:linha:coluna: U+XXXX``; o nome sai com ``?``."""
    resultado: list[str] = []
    for caminho in versionados(raiz):
        nome = "".join("?" if _proibido(c) else c for c in caminho)
        resultado += [f"{nome}: nome com U+{ord(c):04X}" for c in caminho if _proibido(c)]
        try:
            texto = (raiz / caminho).read_bytes().decode("utf-8")
        except UnicodeDecodeError as erro:
            resultado.append(f"{nome}: não é UTF-8 (byte {erro.start})")
            continue
        for numero, linha in enumerate(texto.split("\n"), start=1):
            for coluna, caractere in enumerate(linha, start=1):
                if _proibido(caractere):
                    resultado.append(f"{nome}:{numero}:{coluna}: U+{ord(caractere):04X}")
    return resultado


def _git(raiz: Path, *argumentos: str) -> None:
    subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *argumentos],
        cwd=raiz,
        check=True,
        capture_output=True,
    )


def _repositorio(raiz: Path, nome: str, conteudo: bytes) -> None:
    """Repositório de teste em ``tmp_path``: nada daqui é versionado neste repositório."""
    if not (raiz / ".git").exists():
        _git(raiz, "-c", "init.defaultBranch=main", "init", "-q")
    (raiz / nome).write_bytes(conteudo)
    _git(raiz, "add", "--", nome)


def test_guarda_aponta_arquivo_linha_e_codigo(tmp_path: Path) -> None:
    _repositorio(tmp_path, "a.md", "linha 1\nAna \u202eLTDA\n".encode())
    assert achados(tmp_path) == ["a.md:2:5: U+202E"]

    _repositorio(tmp_path, "a.md", "linha 1\nAna LTDA\n".encode())
    assert achados(tmp_path) == []


@pytest.mark.parametrize(
    ("conteudo", "achado"),
    [
        ("x\r\n", "a.md:1:2: U+000D"),
        ("\ufeffx\n", "a.md:1:1: U+FEFF"),
        ("x\x00\n", "a.md:1:2: U+0000"),
        ("x\x0by\n", "a.md:1:2: U+000B"),
        ("x\ue000\n", "a.md:1:2: U+E000"),
        ("x\U000e0067\n", "a.md:1:2: U+E0067"),
        ("x\U0001fae9\n", "a.md:1:2: U+1FAE9"),
        ("x\u2028y\n", "a.md:1:2: U+2028"),
        ("x\u2029y\n", "a.md:1:2: U+2029"),
    ],
    ids=[
        "cr", "bom", "nulo", "tab_vertical", "uso_privado", "tag", "nao_atribuido",
        "separador_de_linha", "separador_de_paragrafo",
    ],
)
def test_guarda_nao_tem_excecao(tmp_path: Path, conteudo: str, achado: str) -> None:
    _repositorio(tmp_path, "a.md", conteudo.encode())
    assert achados(tmp_path) == [achado]


def test_guarda_aceita_tab_quebra_e_texto_legitimo(tmp_path: Path) -> None:
    _repositorio(tmp_path, "a.md", "\tJoão D'Ávila 🙂 Café ☕\ufe0f\n".encode())
    assert achados(tmp_path) == []


def test_guarda_acusa_arquivo_fora_do_utf8(tmp_path: Path) -> None:
    _repositorio(tmp_path, "a.md", b"Jo\xe3o\n")
    assert achados(tmp_path) == ["a.md: não é UTF-8 (byte 2)"]


def test_guarda_acusa_nome_de_arquivo(tmp_path: Path) -> None:
    _repositorio(tmp_path, "a\u202e.md", b"x\n")
    assert achados(tmp_path) == ["a?.md: nome com U+202E"]


def test_repositorio_sem_caractere_invisivel_literal() -> None:
    assert len(versionados(RAIZ)) > 100, "a guarda não pode passar no vazio"
    assert achados(RAIZ) == []
