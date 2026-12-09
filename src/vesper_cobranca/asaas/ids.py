r"""Formato dos ids do Asaas: a única definição, usada na sincronização e na reconsulta.

Lista de caracteres permitidos, não formato exato (decisão do dono, 2026-12-09): `pay_` ou
`cus_` seguido de 1 a 64 letras ASCII, dígitos ASCII ou `_`. A documentação do Asaas não define
o formato; ver `docs/superpowers/specs/2026-12-09-seguranca-ids-asaas.md`.

Três cuidados, cada um com teste e com mutante na P1:
- `fullmatch`, nunca `match` com `$`: o `$` casa antes de um `\n` no fim;
- classe ASCII explícita, nunca `\w` nem `\d`: eles casam letra e dígito fora do ASCII;
- nenhuma flag: com `IGNORECASE`, `[a-z]` casa o sinal de Kelvin e o s longo.
"""

import re

_COBRANCA = re.compile(r"pay_[A-Za-z0-9_]{1,64}")
_CLIENTE = re.compile(r"cus_[A-Za-z0-9_]{1,64}")


def id_de_cobranca_valido(valor: object) -> bool:
    """Um valor que não é texto é inválido, sem exceção."""
    return isinstance(valor, str) and _COBRANCA.fullmatch(valor) is not None


def id_de_cliente_valido(valor: object) -> bool:
    """Um valor que não é texto é inválido, sem exceção."""
    return isinstance(valor, str) and _CLIENTE.fullmatch(valor) is not None
