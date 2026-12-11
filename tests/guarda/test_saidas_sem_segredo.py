"""Guarda das provas: nenhuma saída em `provas/saidas` leva chave, senha ou URL com senha.

As saídas são o texto que o pytest imprimiu, e o pytest explica um assert mostrando os valores
da expressão: uma chamada com a URL do banco dentro do assert põe a senha na saída. O gitleaks só
conhece a forma da chave do Asaas; a senha do papel de teste (64 dígitos hexadecimais, sorteada a
cada sessão) e a de dev não têm regra. Esta guarda confere cada arquivo da pasta, versionado ou
ainda não, porque roda antes de cada commit, depois do `git add`.

Os hashes `sha256:` de imagens e pacotes são permitidos; uma sequência de um caractere só
(`'a' * 64`, dos testes de limite) não é senha. A evidência da cadeia de suprimentos lista os
checksums dos binários conferidos (`nome hash`, guardada por `test_cadeia_conferida`): nela, só a
regra dos 64 dígitos não vale; a da chave e a da URL valem.
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
SAIDAS = RAIZ / "provas" / "saidas"

PREFIXO_DA_CHAVE = "aact" + "_"
URL_COM_SENHA = re.compile(r"://[^\s:/@'\"]+:[^\s/@'\"]+@")
HEXADECIMAL_64 = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
CHECKSUMS_CONFERIDOS = frozenset({"cadeia-de-suprimentos.txt"})


def achados(texto: str, *, com_checksums: bool = False) -> list[str]:
    """O que parece segredo no texto, descrito sem repetir o valor."""
    encontrados: list[str] = []
    if PREFIXO_DA_CHAVE in texto:
        encontrados.append("prefixo da chave do Asaas")
    if URL_COM_SENHA.search(texto):
        encontrados.append("URL com senha")
    for achado in () if com_checksums else HEXADECIMAL_64.finditer(texto):
        if texto[max(0, achado.start() - 7) : achado.start()] == "sha256:":
            continue
        if len(set(achado.group(0))) == 1:
            continue
        encontrados.append("64 dígitos hexadecimais fora de um sha256")
        break
    return encontrados


def _saidas() -> list[Path]:
    return sorted(caminho for caminho in SAIDAS.iterdir() if caminho.is_file())


def test_detector_acha_cada_forma():
    senha = "0123456789abcdef" * 4
    casos = {
        "chave": f"ASAAS_API_KEY={PREFIXO_DA_CHAVE}xyz",
        "url": "postgresql+psycopg://vesper_sistema_teste:" + senha + "@127.0.0.1:5434/vesper_teste",
        "url de dev": "postgresql+psycopg://vesper:" + "vesper" + "@127.0.0.1:5434/vesper_teste",
        "senha solta": "VESPER_SUPER_SENHA=" + senha,
    }
    vistos = {nome: achados(texto) for nome, texto in casos.items()}
    assert vistos == {
        "chave": ["prefixo da chave do Asaas"],
        "url": ["URL com senha", "64 dígitos hexadecimais fora de um sha256"],
        "url de dev": ["URL com senha"],
        "senha solta": ["64 dígitos hexadecimais fora de um sha256"],
    }


def test_checksums_so_valem_na_evidencia_da_cadeia():
    linha = "gitleaks 8.30.1 linux_x64 " + "551f6fc8" * 8
    url = "postgresql+psycopg://vesper:" + "vesper" + "@127.0.0.1:5434/vesper_teste"
    assert achados(linha) == ["64 dígitos hexadecimais fora de um sha256"]
    assert achados(linha, com_checksums=True) == []
    assert achados(url, com_checksums=True) == ["URL com senha"]


def test_detector_deixa_hash_url_sem_senha_e_repeticao():
    textos = [
        "imagem postgres:17.12@sha256:" + "97fb5337" * 8,
        "flask==0.5 --hash=sha256:" + "20e176b1" * 8,
        "postgresql+psycopg://x@127.0.0.1:9/x e https://sandbox.asaas.com/i/exemplo",
        "id_de_cobranca_valido('pay_' + '" + "a" * 64 + "')",
        "momento 2026-03-10T11:05:00.000+00:00 em git@github.com",
    ]
    assert [achados(texto) for texto in textos] == [[], [], [], [], []]


@pytest.mark.parametrize("saida", _saidas(), ids=lambda caminho: caminho.name)
def test_saida_sem_segredo(saida):
    texto = saida.read_text(encoding="utf-8", errors="replace")
    encontrados = achados(texto, com_checksums=saida.name in CHECKSUMS_CONFERIDOS)
    assert encontrados == [], "segredo numa saída das provas: corrija o teste que o mostrou e refaça a prova"
