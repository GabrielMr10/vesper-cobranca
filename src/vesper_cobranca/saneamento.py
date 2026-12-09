r"""Saneamento do texto que vem de fora (Asaas ou banco) antes do terminal e do log.

Barrados: os caracteres das categorias Unicode Cc (controle), Cf (formatação: inversão de
direção, largura zero, BOM, tags), Cs (surrogate), Co (uso privado), Cn (não atribuído), Zl
(separador de linha, U+2028) e Zp (separador de parágrafo, U+2029), pela tabela do Python em uso
(3.13: Unicode 15.1). Os dois separadores entram porque um visualizador de log no navegador os
trata como quebra de linha: um valor com eles forjaria um registro. Nada é removido em silêncio:

- no terminal, cada barrado vira ``?``;
- no log, cada barrado vira o escape do Python (``\u202e``; ``\U000e0067`` acima de U+FFFF), e
  toda barra invertida é dobrada, como no ``repr``. O texto literal ``\u202e`` sai ``\\u202e`` e
  nunca se confunde com o escape de um U+202E verdadeiro.

Duas camadas:

- **valor:** ``juntar_espacos`` junta num espaço comum os espaços que não são barrados (espaço,
  espaço não separável, espaço ideográfico). Tab, quebra de linha, os outros espaços da
  categoria Cc, U+2028 e U+2029 ficam, para a marcação mostrá-los. No terminal,
  ``para_terminal`` também marca;
- **linha:** toda linha do terminal passa de novo por ``marcar_para_terminal``. Toda linha de log
  passa por ``escapar_para_log`` uma vez só, na linha inteira (argumento, mensagem e texto de
  exceção): dobrar a barra não é idempotente.

O banco guarda o texto cru: o saneamento é na saída, e o WhatsApp recusa em vez de alterar.
"""

from __future__ import annotations

import copy
import logging
import unicodedata
from collections.abc import Mapping

CATEGORIAS_BARRADAS = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
MARCADOR = "?"


def barrado(caractere: str) -> bool:
    return unicodedata.category(caractere) in CATEGORIAS_BARRADAS


def escape(caractere: str) -> str:
    """``\\uXXXX`` até U+FFFF e ``\\UXXXXXXXX`` acima, em hexadecimal minúsculo."""
    digitos = f"{ord(caractere):04x}"
    if len(digitos) == 4:
        return f"\\u{digitos}"
    return f"\\U{ord(caractere):08x}"


def primeiro_barrado(texto: str) -> str | None:
    return next((caractere for caractere in texto if barrado(caractere)), None)


def juntar_espacos(valor: str) -> str:
    separado = "".join(" " if c.isspace() and not barrado(c) else c for c in valor)
    return " ".join(parte for parte in separado.split(" ") if parte)


def marcar_para_terminal(linha: str) -> str:
    return "".join(MARCADOR if barrado(caractere) else caractere for caractere in linha)


def _escapar(caractere: str) -> str:
    if caractere == "\\":
        return "\\\\"
    return escape(caractere) if barrado(caractere) else caractere


def escapar_para_log(linha: str) -> str:
    """Aplicar uma vez só: a barra invertida dobrada não é idempotente."""
    return "".join(_escapar(caractere) for caractere in linha)


def para_terminal(valor: str) -> str:
    return marcar_para_terminal(juntar_espacos(valor))


def _juntar_se_texto(valor: object) -> object:
    return juntar_espacos(valor) if isinstance(valor, str) else valor


class FormatoDeLogSaneado(logging.Formatter):
    """Formata uma cópia do registro: junta os espaços dos argumentos texto e escapa a linha
    inteira uma vez só. O registro original não muda, e o caplog dos testes vê o texto cru."""

    def format(self, record: logging.LogRecord) -> str:
        copia = copy.copy(record)
        if isinstance(copia.args, Mapping):
            copia.args = {chave: _juntar_se_texto(valor) for chave, valor in copia.args.items()}
        elif isinstance(copia.args, tuple):
            copia.args = tuple(_juntar_se_texto(valor) for valor in copia.args)
        return escapar_para_log(super().format(copia))
