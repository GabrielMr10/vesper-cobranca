"""Telefone para WhatsApp: só celular brasileiro, normalizado para E.164 (+55DD9XXXXXXXX).

Fixo, número estrangeiro, DDD inexistente ou qualquer caractere fora de dígitos ASCII e da
pontuação comum => None (o envio é barrado com `telefone_invalido`).
"""

import re

# Os 67 DDDs brasileiros (Anatel).
DDDS_VALIDOS = frozenset(
    {
        "11", "12", "13", "14", "15", "16", "17", "18", "19",
        "21", "22", "24", "27", "28",
        "31", "32", "33", "34", "35", "37", "38",
        "41", "42", "43", "44", "45", "46", "47", "48", "49",
        "51", "53", "54", "55",
        "61", "62", "63", "64", "65", "66", "67", "68", "69",
        "71", "73", "74", "75", "77", "79",
        "81", "82", "83", "84", "85", "86", "87", "88", "89",
        "91", "92", "93", "94", "95", "96", "97", "98", "99",
    }
)  # fmt: skip

# [0-9] e não \d: \d aceita dígitos Unicode (ex.: largura total).
_CARACTERES_ACEITOS = re.compile(r"\+?[0-9 ().\-]*")
_CELULAR_NACIONAL = re.compile(r"[0-9]{11}")


def celular_e164(telefone: str | None) -> str | None:
    if telefone is None:
        return None
    texto = telefone.strip()
    if not _CARACTERES_ACEITOS.fullmatch(texto):
        return None
    digitos = re.sub(r"[^0-9]", "", texto)
    com_codigo_do_pais = len(digitos) == 13 and digitos.startswith("55")
    if texto.startswith("+") and not com_codigo_do_pais:
        return None  # "+" só com o código do Brasil
    if com_codigo_do_pais:
        digitos = digitos[2:]
    if not _CELULAR_NACIONAL.fullmatch(digitos):
        return None
    if digitos[:2] not in DDDS_VALIDOS or digitos[2] != "9":
        return None
    return "+55" + digitos
