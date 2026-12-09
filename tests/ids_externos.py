r"""Ids do Asaas para os testes do formato: os aceitos e os que ficam fora dele.

Os ids ruins levam um marcador único, para os testes conferirem que o valor não é repetido em
saída, log, exceção nem `Rejeitado`. Este arquivo não importa o código do projeto.

Todo caractere invisível, e todo caractere parecido com outro (`\uff41`, `\u212a`, `\u017f`,
`\u0661`), é escrito como escape; a guarda em ``tests/guarda`` confere os invisíveis.
"""

MARCADOR = "Mq7Zx9Kd"

COBRANCAS_ACEITAS = (
    "pay_0_rieelhiy4gi079", "pay_0_rfsv75taqwa77m", "pay_0_so5na829q2lgg8",  # medidos no sandbox
    "pay_a1B2c3D4e5F6g7H8", "pay_1_a1B2c3D4e5F6g7", "pay_080225913252", "pay_pBtDdshgBD2Rt",  # documentação
    "pay_1", "pay_0000", "pay_modelo",  # testes atuais
    "pay__", "pay_a", "pay_" + "a" * 64,  # limites
)
CLIENTES_ACEITOS = (
    "cus_000010298402",  # medido no sandbox
    "cus_000005401844", "cus_G7Dvo4iphUNk", "cus_000000004085",  # documentação
    "cus_1", "cus_modelo",  # testes atuais
    "cus_9", "cus_" + "9" * 64,  # limites
)


def fora_do_formato(prefixo: str) -> dict[str, str]:
    """Os ids ruins de um tipo (`pay_` ou `cus_`), todos com o marcador."""
    outro = "cus_" if prefixo == "pay_" else "pay_"
    base = prefixo + MARCADOR
    return {
        "esc": base + "\x1b[2J",
        "barra": base + "/x",
        "interrogacao": base + "?x=1",
        "cerquilha": base + "#x",
        "sobe_um_nivel": "../customers/" + MARCADOR,
        "dois_pontos_no_fim": base + "..",
        "percentual_2f": base + "%2Fx",
        "percentual_00": base + "%00",
        "espaco": base + " x",
        "barra_invertida": base + "\\x",
        "nulo": base + "\x00",
        "cr": base + "\r",
        "quebra_no_fim": base + "\n",
        "longo_65": base + "a" * 57,
        "prefixo_trocado": outro + MARCADOR,
        "maiusculo": prefixo.upper() + MARCADOR,
        "digito_unicode": base + "\u0661",
        "largura_total": base + "\uff41",
        "kelvin": base + "\u212a",
        "s_longo": base + "\u017f",
        "hifen": base + "-x",
        "ponto": base + ".x",
    }


CASOS = tuple(fora_do_formato("pay_"))

SEM_MARCADOR = ("", ".", "..")  # e o prefixo sozinho, que cada teste acrescenta
NAO_TEXTO = (None, 0, 12, True, ["pay_1"], {"id": "pay_1"})
NAO_TEXTO_IDS = ("none", "zero", "doze", "verdadeiro", "lista", "dicionario")
NAO_VAI_AO_BANCO = frozenset({"nulo"})  # o Postgres recusa NUL em text

# O segmento de caminho de cada id ruim de cobrança, depois de `quote(valor, safe="")`. Medido
# em 2026-12-09 com o httpx 0.29.0 (`request.url.raw_path`), sem rede.
SEGMENTOS = {
    "esc": "pay_" + MARCADOR + "%1B%5B2J",
    "barra": "pay_" + MARCADOR + "%2Fx",
    "interrogacao": "pay_" + MARCADOR + "%3Fx%3D1",
    "cerquilha": "pay_" + MARCADOR + "%23x",
    "sobe_um_nivel": "..%2Fcustomers%2F" + MARCADOR,
    "dois_pontos_no_fim": "pay_" + MARCADOR + "..",
    "percentual_2f": "pay_" + MARCADOR + "%252Fx",
    "percentual_00": "pay_" + MARCADOR + "%2500",
    "espaco": "pay_" + MARCADOR + "%20x",
    "barra_invertida": "pay_" + MARCADOR + "%5Cx",
    "nulo": "pay_" + MARCADOR + "%00",
    "cr": "pay_" + MARCADOR + "%0D",
    "quebra_no_fim": "pay_" + MARCADOR + "%0A",
    "longo_65": "pay_" + MARCADOR + "a" * 57,
    "prefixo_trocado": "cus_" + MARCADOR,
    "maiusculo": "PAY_" + MARCADOR,
    "digito_unicode": "pay_" + MARCADOR + "%D9%A1",
    "largura_total": "pay_" + MARCADOR + "%EF%BD%81",
    "kelvin": "pay_" + MARCADOR + "%E2%84%AA",
    "s_longo": "pay_" + MARCADOR + "%C5%BF",
    "hifen": "pay_" + MARCADOR + "-x",
    "ponto": "pay_" + MARCADOR + ".x",
}
