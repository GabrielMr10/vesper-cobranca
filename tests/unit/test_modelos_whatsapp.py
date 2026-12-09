"""CA5: modelo certo por etapa, parâmetros exatos e regras da Meta; documento = código."""

import re
from datetime import date
from pathlib import Path

import pytest

from vesper_cobranca.envio.modelos import (
    CATEGORIA,
    IDIOMA,
    MODELO_POR_ETAPA,
    ParametroInvalido,
    montar_parametros,
    renderizar,
    validar_parametro,
)
from vesper_cobranca.regra import Etapa

DOCUMENTO = Path(__file__).resolve().parents[2] / "docs" / "modelos-whatsapp.md"
RODAPE = (
    "Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, "
    "fale com a Vesper pelo [contato]."
)
TEXTOS = {  # copiados da spec (Escopo, item 5)
    "vesper_lembrete_vencimento": (
        "Olá, {{1}}! Passando para lembrar que a fatura da Vesper no valor de {{2}} vence em "
        "{{3}}. Você pode pagar por este link: {{4}}\n" + RODAPE
    ),
    "vesper_vencimento_hoje": (
        "Olá, {{1}}! A fatura da Vesper no valor de {{2}} vence hoje, {{3}}.\n"
        "Link para pagamento: {{4}}\n" + RODAPE
    ),
    "vesper_fatura_em_aberto": (
        "Olá, {{1}}. Ainda não identificamos o pagamento da fatura da Vesper no valor de {{2}}, "
        "que venceu em {{3}}. Para pagar, use este link: {{4}}\n" + RODAPE
    ),
}
LINK = "https://sandbox.asaas.com/i/abc"


def test_modelo_por_etapa():
    assert {etapa: modelo.nome for etapa, modelo in MODELO_POR_ETAPA.items()} == {
        Etapa.D_MENOS_3: "vesper_lembrete_vencimento",
        Etapa.D0: "vesper_vencimento_hoje",
        Etapa.D_MAIS_3: "vesper_fatura_em_aberto",
    }


def test_textos_exatos():
    assert {modelo.nome: modelo.texto for modelo in MODELO_POR_ETAPA.values()} == TEXTOS


def test_categoria_e_idioma():
    assert (CATEGORIA, IDIOMA) == ("Utilidade", "pt_BR")


def _secoes_do_documento() -> dict[str, str]:
    texto = DOCUMENTO.read_text(encoding="utf-8")
    secoes = re.split(r"^## ", texto, flags=re.MULTILINE)[1:]
    return {secao.split("\n", 1)[0].strip(): secao for secao in secoes}


def test_documento_igual_ao_codigo():
    secoes = _secoes_do_documento()
    assert set(secoes) == set(TEXTOS)
    for modelo in MODELO_POR_ETAPA.values():
        secao = secoes[modelo.nome]
        [bloco] = re.findall(r"^```text\n(.*?)\n```$", secao, flags=re.MULTILINE | re.DOTALL)
        assert bloco == modelo.texto, modelo.nome
        assert "Categoria: Utilidade" in secao
        assert "Idioma: pt_BR" in secao


@pytest.mark.parametrize("modelo", list(MODELO_POR_ETAPA.values()), ids=lambda m: m.nome)
def test_regras_da_meta_nos_modelos(modelo):
    assert re.findall(r"\{\{(\d+)\}\}", modelo.texto) == ["1", "2", "3", "4"]
    assert not modelo.texto.lstrip().startswith("{{")  # erro 2388299 da Meta
    assert not modelo.texto.rstrip().endswith("}}")
    assert len(modelo.texto) <= 1024
    assert "[contato]" in modelo.texto


def test_montar_parametros():
    assert montar_parametros("Ana Souza", 123456, date(2026, 3, 10), LINK) == (
        "Ana Souza",
        "R$ 1.234,56",
        "10/03/2026",
        LINK,
    )


def test_renderizar_d0():
    parametros = montar_parametros("Ana Souza", 12990, date(2026, 3, 10), LINK)
    assert renderizar(MODELO_POR_ETAPA[Etapa.D0], parametros) == (
        "Olá, Ana Souza! A fatura da Vesper no valor de R$ 129,90 vence hoje, 10/03/2026.\n"
        "Link para pagamento: https://sandbox.asaas.com/i/abc\n" + RODAPE
    )


def test_renderizar_nao_substitui_marcador_que_veio_no_parametro():
    # Um nome "{{4}}" não pode virar o link: a troca é de uma passada só.
    parametros = montar_parametros("{{4}} e {{2}}", 12990, date(2026, 3, 10), LINK)
    texto = renderizar(MODELO_POR_ETAPA[Etapa.D0], parametros)
    assert texto.startswith("Olá, {{4}} e {{2}}! A fatura da Vesper no valor de R$ 129,90")


@pytest.mark.parametrize(
    "valor, problema",
    [
        ("", "vazio"),
        ("   ", "vazio"),
        ("Ana\nSouza", "contém quebra de linha"),
        ("Ana\rSouza", "contém quebra de linha"),
        ("Ana\vSouza", "contém quebra de linha"),
        ("Ana\fSouza", "contém quebra de linha"),
        ("Ana\N{INFORMATION SEPARATOR FOUR}Souza", "contém quebra de linha"),
        ("Ana\N{INFORMATION SEPARATOR THREE}Souza", "contém quebra de linha"),
        ("Ana\N{INFORMATION SEPARATOR TWO}Souza", "contém quebra de linha"),
        ("Ana\N{NEXT LINE}Souza", "contém quebra de linha"),
        ("Ana\N{LINE SEPARATOR}Souza", "contém quebra de linha"),
        ("Ana\N{PARAGRAPH SEPARATOR}Souza", "contém quebra de linha"),
        ("Ana\tSouza", "contém tab"),
        ("Ana     Souza", "tem mais de 4 espaços seguidos"),
        ("Ana" + " " * 12 + "Souza", "tem mais de 4 espaços seguidos"),
    ],
)
def test_parametro_invalido(valor, problema):
    with pytest.raises(ParametroInvalido) as erro:
        validar_parametro(1, valor)
    assert str(erro.value) == "{{1}} " + problema
    assert (erro.value.posicao, erro.value.problema) == (1, problema)
    if valor.strip():
        assert "Ana" not in str(erro.value)  # nunca ecoa o valor


def test_quatro_espacos_e_aceito():
    validar_parametro(1, "Ana    Souza")


def test_espaco_nas_pontas_e_aceito():
    validar_parametro(2, " Ana ")


def test_link_invalido_aponta_o_parametro_4():
    with pytest.raises(ParametroInvalido) as erro:
        montar_parametros("Ana", 100, date(2026, 3, 10), "https://x/\n")
    assert str(erro.value) == "{{4}} contém quebra de linha"


@pytest.mark.parametrize(
    "nome, posicao",
    [("", 1), ("Ana\tSouza", 1)],
)
def test_nome_invalido_aponta_o_parametro_1(nome, posicao):
    with pytest.raises(ParametroInvalido) as erro:
        montar_parametros(nome, 100, date(2026, 3, 10), LINK)
    assert erro.value.posicao == posicao


def test_todo_separador_de_linha_do_python_e_recusado():
    # Qualquer caractere que str.splitlines() trata como quebra de linha é recusado.
    separadores = [chr(c) for c in range(0x3000) if len(("a" + chr(c) + "b").splitlines()) == 2]
    assert len(separadores) == 10
    for separador in separadores:
        with pytest.raises(ParametroInvalido) as erro:
            validar_parametro(3, "Ana" + separador + "Souza")
        assert erro.value.problema == "contém quebra de linha", hex(ord(separador))
