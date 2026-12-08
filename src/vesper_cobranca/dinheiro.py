"""Dinheiro sem float: JSON lido como Decimal e valores guardados em centavos (int)."""

import json
from decimal import Decimal
from typing import Any


class ValorInvalido(ValueError):
    """Valor monetário que não pode ser convertido exatamente para centavos positivos."""


def _recusar_constante(nome: str) -> Any:
    raise ValueError(f"constante JSON não numérica: {nome}")


def json_sem_float(texto: str | bytes) -> Any:
    """Lê JSON transformando todo número com casas decimais em Decimal (nunca float)."""
    return json.loads(texto, parse_float=Decimal, parse_constant=_recusar_constante)


def para_centavos(valor: object) -> int:
    """Converte reais (int ou Decimal) para centavos, exigindo exatidão e valor positivo."""
    if isinstance(valor, bool) or not isinstance(valor, (int, Decimal)):
        raise ValorInvalido(f"tipo de valor não aceito: {type(valor).__name__}")
    if isinstance(valor, Decimal) and not valor.is_finite():
        raise ValorInvalido("valor não finito")
    centavos = Decimal(valor) * 100
    if centavos != centavos.to_integral_value():
        raise ValorInvalido("valor com mais de 2 casas decimais")
    if centavos <= 0:
        raise ValorInvalido("valor deve ser positivo")
    return int(centavos)


def formatar_reais(centavos: int) -> str:
    """12990 -> 'R$ 129,90'; 123456 -> 'R$ 1.234,56'."""
    reais, resto = divmod(centavos, 100)
    milhar = f"{reais:,}".replace(",", ".")
    return f"R$ {milhar},{resto:02d}"
