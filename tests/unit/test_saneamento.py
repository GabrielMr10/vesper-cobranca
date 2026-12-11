r"""Saneamento do texto externo: categorias barradas, marcação no terminal e escape no log.

Todo caractere invisível aqui é escrito como escape; a guarda em ``tests/guarda`` confere.
"""

from __future__ import annotations

import json
import logging
import sys
import unicodedata

import pytest

from tests.textos_externos import LEGITIMOS, MALICIOSOS
from vesper_cobranca.saneamento import (
    CATEGORIAS_BARRADAS,
    MARCADOR,
    FormatoDeLogJson,
    FormatoDeLogSaneado,
    barrado,
    escapar_para_log,
    escape,
    juntar_espacos,
    linha_json,
    marcar_para_terminal,
    para_terminal,
    primeiro_barrado,
)

CASOS = list(MALICIOSOS.values())
IDS = list(MALICIOSOS)


def _codigo(caractere: str) -> str:
    """Id do pytest só com ASCII simples: o mutmut não consegue rodar ids com aspas e barras."""
    return f"U+{ord(caractere):04X}"


def _registro(msg: str, args=(), exc_info=None) -> logging.LogRecord:
    return logging.LogRecord("teste", logging.INFO, __file__, 1, msg, args, exc_info)


def _formatar(msg: str, args=(), exc_info=None) -> str:
    return FormatoDeLogSaneado("%(message)s").format(_registro(msg, args, exc_info))


def test_categorias_barradas() -> None:
    assert CATEGORIAS_BARRADAS == frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
    assert MARCADOR == "?"


@pytest.mark.parametrize(
    "caractere",
    [
        "\x00", "\x1b", "\x7f", "\x9b",
        "\u00ad", "\u200b", "\u200d", "\u202e", "\u2066", "\ufeff", "\U000e0067",
        "\ud800",
        "\ue000", "\U000f0000",
        "\uffff", "\U0001fae9",
        "\u2028", "\u2029",
    ],
    ids=_codigo,
)
def test_barrado(caractere: str) -> None:
    assert barrado(caractere) is True


@pytest.mark.parametrize(
    "caractere",
    ["a", "Ç", "ã", "\u0303", "\ufe0f", "🙂", "☕", "'", "-", "\\", " ", "\u00a0", "\u3000"],
    ids=_codigo,
)
def test_nao_barrado(caractere: str) -> None:
    assert barrado(caractere) is False


@pytest.mark.parametrize(
    ("caractere", "esperado"),
    [
        ("\x1b", r"\u001b"),
        ("\u202e", r"\u202e"),
        ("\uffff", r"\uffff"),
        ("\ud800", r"\ud800"),
        ("\U000e0067", r"\U000e0067"),
        ("\U000f0000", r"\U000f0000"),
        ("\u2028", r"\u2028"),
        ("\u2029", r"\u2029"),
    ],
    ids=lambda valor: _codigo(valor) if len(valor) == 1 else "escape",
)
def test_escape(caractere: str, esperado: str) -> None:
    assert escape(caractere) == esperado


def test_primeiro_barrado() -> None:
    assert primeiro_barrado("Ana") is None
    assert primeiro_barrado("A\u200bn\x1b") == "\u200b"


def test_juntar_espacos() -> None:
    assert juntar_espacos("  Ana \u00a0 Maria\u3000Souza ") == "Ana Maria Souza"
    # Os separadores de linha e de parágrafo são barrados: ficam, para a marcação mostrá-los.
    assert juntar_espacos("Ana\u2028Maria\u2029Souza") == "Ana\u2028Maria\u2029Souza"
    assert juntar_espacos("Ana \t Maria\n") == "Ana \t Maria\n"
    assert juntar_espacos("") == ""


def test_guardas_de_linha_nao_juntam_espacos() -> None:
    assert marcar_para_terminal("Ana  Maria\x1b\n") == "Ana  Maria??"
    assert escapar_para_log("Ana  Maria\x1b\n\\") == r"Ana  Maria\u001b\u000a\\"


@pytest.mark.parametrize(("cru", "terminal", "log"), CASOS, ids=IDS)
def test_para_terminal(cru: str, terminal: str, log: str) -> None:
    assert para_terminal(cru) == terminal


@pytest.mark.parametrize(("cru", "terminal", "log"), CASOS, ids=IDS)
def test_formato_de_log(cru: str, terminal: str, log: str) -> None:
    assert _formatar("%s", (cru,)) == log


def test_valor_so_com_barrados() -> None:
    assert para_terminal("\u200b") == "?"
    assert _formatar("%s", ("\u200b",)) == r"\u200b"


@pytest.mark.parametrize("texto", LEGITIMOS)
def test_texto_legitimo_passa_igual(texto: str) -> None:
    assert juntar_espacos(texto) == texto
    assert marcar_para_terminal(texto) == texto
    assert escapar_para_log(texto) == texto
    assert para_terminal(texto) == texto
    assert _formatar("%s", (texto,)) == texto


def test_emoji_composto_e_marcado() -> None:
    # VÃO A1: o ZWJ e as tags da bandeira de subdivisão são Cf.
    assert para_terminal("👩\u200d💻") == "👩?💻"
    inglaterra = "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
    assert para_terminal(inglaterra) == "🏴??????"


def test_emoji_do_unicode_16_conta_como_nao_atribuido() -> None:
    # VÃO: o Python 3.13 traz o Unicode 15.1; um emoji de 2024 em diante ainda é Cn.
    assert unicodedata.unidata_version == "15.1.0"
    assert para_terminal("\U0001fae9") == "?"


def test_formato_de_log_saneia_argumentos() -> None:
    registro = _registro("evento id=%s n=%d", ("Ana\x1b \u00a0x", 3))
    assert FormatoDeLogSaneado("%(message)s").format(registro) == r"evento id=Ana\u001b x n=3"
    assert registro.args == ("Ana\x1b \u00a0x", 3)


def test_formato_de_log_saneia_argumentos_em_dicionario() -> None:
    assert _formatar("id=%(id)s", ({"id": "Ana\u202e"},)) == r"id=Ana\u202e"


def test_formato_de_log_saneia_mensagem_sem_argumentos() -> None:
    assert _formatar("evento id=Ana\x1b[2J C:\\x") == r"evento id=Ana\u001b[2J C:\\x"


def test_separadores_de_linha_sao_marcados_no_terminal() -> None:
    assert marcar_para_terminal("Ana\u2028Maria\u2029Souza") == "Ana?Maria?Souza"
    assert para_terminal("Ana \u2028 Maria") == "Ana ? Maria"


def test_separadores_de_linha_sao_escapados_em_todo_caminho_do_log() -> None:
    # Um visualizador de log no navegador quebra a linha em U+2028 e U+2029: um valor com eles
    # forjaria um registro. A guarda da linha escapa também nos caminhos que pulam a camada do
    # valor (f-string, argumento que não é texto, texto da exceção).
    forjado = "Ana\u20282026-12-09 12:00:00,000 ERROR vesper_cobranca.cli forjada\u2029fim"
    try:
        raise ValueError(forjado)
    except ValueError:
        excecao = sys.exc_info()
    caminhos = {
        "argumento": _formatar("evento nome=%s", (forjado,)),
        "f-string": _formatar(f"evento nome={forjado}"),
        "argumento_que_nao_e_texto": _formatar("evento erro=%s", (ValueError(forjado),)),
        "excecao": _formatar("evento", exc_info=excecao),
    }
    esperado = r"evento nome=Ana\u20282026-12-09 12:00:00,000 ERROR vesper_cobranca.cli forjada\u2029fim"
    assert caminhos["argumento"] == esperado
    assert caminhos["f-string"] == esperado
    for caminho, texto in caminhos.items():
        assert texto.splitlines() == [texto], caminho
        assert r"\u2028" in texto and r"\u2029" in texto, caminho


def test_formato_de_log_distingue_escape_de_texto_literal() -> None:
    # N2: a barra invertida é dobrada; o texto literal nunca se confunde com o escape.
    verdadeiro = _formatar("%s", ("Ana\u202e",))
    literal = _formatar("%s", ("Ana\\u202e",))
    assert verdadeiro == r"Ana\u202e"
    assert literal == r"Ana\\u202e"
    assert verdadeiro != literal


def test_formato_de_log_nunca_parte_a_linha() -> None:
    try:
        raise ValueError("falhou\naqui")
    except ValueError:
        texto = _formatar("evento", exc_info=sys.exc_info())
    assert "\n" not in texto
    assert r"\u000a" in texto
    assert texto.startswith(r"evento\u000aTraceback")


# ---- Log em JSON (produção): uma linha por registro, só ASCII, sem traceback ------------------

CHAVES_DO_LOG_JSON = {"momento", "nivel", "origem", "evento", "mensagem"}


def _registro_json(msg: str, args=(), exc_info=None, nome: str = "vesper_cobranca.teste") -> logging.LogRecord:
    registro = logging.LogRecord(nome, logging.WARNING, __file__, 1, msg, args, exc_info)
    registro.created = 1773154800.25  # 2026-03-10 15:00:00.250 UTC
    return registro


def test_linha_json_e_ascii_e_compacta() -> None:
    linha = linha_json({"evento": "x", "nome": "Ana\u202e\x1b\n", "n": 3, "ok": True, "nada": None})
    assert linha == '{"evento":"x","nome":"Ana\\u202e\\u001b\\n","n":3,"ok":true,"nada":null}'
    assert linha.isascii()
    assert "\n" not in linha


def test_log_json_uma_linha_por_registro() -> None:
    forjado = "Ana\x1b[2J\u202e\n2026-03-10 ERROR forjada\u2028fim"
    linha = FormatoDeLogJson().format(_registro_json("evento_x nome=%s n=%d", (forjado, 3)))
    assert linha.splitlines() == [linha]
    assert linha.isascii()
    campos = json.loads(linha)
    assert set(campos) == CHAVES_DO_LOG_JSON
    assert campos["momento"] == "2026-03-10T15:00:00.250+00:00"
    assert campos["nivel"] == "WARNING"
    assert campos["origem"] == "vesper_cobranca.teste"
    assert campos["evento"] == "evento_x"


def test_log_json_com_mensagem_vazia_sai_mesmo_assim() -> None:
    """O evento é a primeira palavra da mensagem; sem palavra, o evento é vazio, e a linha sai."""
    campos = json.loads(FormatoDeLogJson().format(_registro_json("")))
    assert (campos["evento"], campos["mensagem"]) == ("", "")


def test_log_json_sem_traceback() -> None:
    try:
        raise ValueError("dado-sensivel ana@example.com")
    except ValueError:
        excecao = sys.exc_info()
    registro = _registro_json("erro_inesperado tipo=%s", ("ValueError",), exc_info=excecao)
    registro.stack_info = "Stack (most recent call last): pilha"
    linha = FormatoDeLogJson().format(registro)
    campos = json.loads(linha)
    assert set(campos) == CHAVES_DO_LOG_JSON
    assert "Traceback" not in linha
    assert "dado-sensivel" not in linha
    assert "pilha" not in linha
    assert campos["mensagem"] == "erro_inesperado tipo=ValueError"


@pytest.mark.parametrize(
    "msg, args",
    [
        ("evento nome=%s", ("Ana\x1b \u00a0x",)),
        ("evento id=%(id)s", ({"id": "Ana\u202e"},)),
        ("evento id=Ana\x1b[2J C:\\x", ()),
        ("%s", ("Ana\\u202e",)),
    ],
    ids=["argumento", "dicionario", "sem-argumentos", "barra-literal"],
)
def test_log_json_mesmo_saneamento(msg, args) -> None:
    campos = json.loads(FormatoDeLogJson().format(_registro_json(msg, args)))
    assert campos["mensagem"] == FormatoDeLogSaneado("%(message)s").format(_registro_json(msg, args))


def test_log_json_nao_muda_o_registro() -> None:
    registro = _registro_json("evento nome=%s", ("Ana\x1b \u00a0x",))
    FormatoDeLogJson().format(registro)
    assert registro.args == ("Ana\x1b \u00a0x",)
