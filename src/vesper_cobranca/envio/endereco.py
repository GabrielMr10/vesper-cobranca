r"""Endereço de e-mail: a única regra do projeto, para o e-mail do cliente, o digitado e o remetente.

Só ASCII, com o domínio em minúsculas; ver o item 1 de
`docs/superpowers/specs/2026-12-09-email-falso.md`. Os cuidados, cada um com teste e com mutante
na P1:
- `fullmatch`, nunca `match` com `$`: o `$` casa antes de um `\n` no fim, e o `\n` iria parar
  num cabeçalho;
- classes ASCII explícitas, nunca `\w` nem `\d`: eles casam letra e dígito fora do ASCII;
- nenhuma flag: com `IGNORECASE`, `[A-Za-z]` casa o sinal de Kelvin (`\u212a`) e o s longo
  (`\u017f`);
- as minúsculas vêm depois do `fullmatch`: antes dele, `"\u212a".lower()` viraria `k` e passaria;
- nenhum rótulo `xn--` (punycode): o domínio que o operador vê precisa ser o que recebe.

A parte local é comparada exatamente; só o domínio vai para minúsculas.
"""

import re

LIMITE_DA_PARTE_LOCAL = 64
LIMITE_DO_ENDERECO = 254

_ENDERECO = re.compile(
    r"([A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*)"
    r"@"
    r"((?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63})"
)


def endereco_email(valor: object) -> str | None:
    """O endereço normalizado, ou `None` se o valor não é um endereço aceito (sem exceção)."""
    if not isinstance(valor, str):
        return None
    casou = _ENDERECO.fullmatch(valor)
    if casou is None:
        return None
    if len(casou.group(1)) > LIMITE_DA_PARTE_LOCAL or len(valor) > LIMITE_DO_ENDERECO:
        return None
    dominio = casou.group(2).lower()
    if any(rotulo.startswith("xn--") for rotulo in dominio.split(".")):
        return None
    return casou.group(1) + "@" + dominio


def dominio_do_endereco(endereco: str) -> str:
    """O texto depois do `@`, para um endereço já normalizado por `endereco_email`."""
    return endereco.rpartition("@")[2]
