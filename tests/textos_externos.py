r"""Textos vindos de fora, para os testes: os maliciosos, com o que cada saída deve mostrar, e os
legítimos, que passam iguais.

Todo caractere invisível aqui é escrito como escape, nunca literal; a guarda em ``tests/guarda``
confere. A coluna do log é escrita à mão, como string crua, e nunca calculada pela função
testada: é o resultado de ``"%s"`` com o valor cru no formatador de log. No caso
``barra_invertida``, o cru e o terminal têm uma barra (o texto literal ``\u202e``), e o log tem
duas.
"""

from __future__ import annotations

import unicodedata

# id → (cru, terminal, log)
MALICIOSOS: dict[str, tuple[str, str, str]] = {
    "achado": (
        "Guto\x1b[2J\x1b]0;x\x07 \u202eLTDA",
        "Guto?[2J?]0;x? ?LTDA",
        r"Guto\u001b[2J\u001b]0;x\u0007 \u202eLTDA",
    ),
    "esc_csi": ("Ana\x1b[31mVermelha", "Ana?[31mVermelha", r"Ana\u001b[31mVermelha"),
    "bel": ("Ana\x07", "Ana?", r"Ana\u0007"),
    "csi_8_bits": ("Ana\x9b2J", "Ana?2J", r"Ana\u009b2J"),
    "rlo": ("Ana \u202eLTDA", "Ana ?LTDA", r"Ana \u202eLTDA"),
    "isolados": ("Ana\u2066a\u2067b\u2068c\u2069", "Ana?a?b?c?", r"Ana\u2066a\u2067b\u2068c\u2069"),
    "largura_zero": ("A\u200bn\u200ca\u200d", "A?n?a?", r"A\u200bn\u200ca\u200d"),
    "bom": ("\ufeffAna", "?Ana", r"\ufeffAna"),
    "tag": ("Ana\U000e0067", "Ana?", r"Ana\U000e0067"),
    "uso_privado": ("Ana\ue000", "Ana?", r"Ana\ue000"),
    "nao_atribuido": ("Ana\U0001fae9", "Ana?", r"Ana\U0001fae9"),
    "tab_quebra": ("Ana\tMaria\nSouza", "Ana?Maria?Souza", r"Ana\u0009Maria\u000aSouza"),
    "separadores": ("Ana\u2028Maria\u2029Souza", "Ana?Maria?Souza", r"Ana\u2028Maria\u2029Souza"),
    "barra_invertida": ("Ana\\u202eLTDA", "Ana\\u202eLTDA", r"Ana\\u202eLTDA"),
}

# Barrados que podem ir na URL da reconsulta; controle ASCII na URL é assunto do PR dos ids.
IDS_FORA_DO_ASCII = ("\u202e", "\u200b", "\u2066", "\ufeff", "\U000e0067", "\ue000", "\U0001fae9")

LEGITIMOS = (
    "João da Conceição",
    "Ana-Maria D'Ávila",
    "Zoë Ñúñez",
    "Café ☕",
    "Café ☕\ufe0f",
    "Bia 🙂",
)

_CATEGORIAS = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})


def linhas_com_barrado(texto: str) -> list[str]:
    """As linhas com caractere barrado, em ``ascii()``. ``split("\n")``, nunca ``splitlines()``."""
    return [
        ascii(linha)
        for linha in texto.split("\n")
        if any(unicodedata.category(c) in _CATEGORIAS for c in linha)
    ]
