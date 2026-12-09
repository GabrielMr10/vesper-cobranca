"""Acha, num código Python, uso do módulo ``yaml`` que não seja o carregamento seguro.

A conferência é pela árvore sintática, e não por busca de texto: um comentário ou um texto que
cite o carregamento inseguro não dispara, e um apelido (``import yaml as y``) não escapa.
"""

from __future__ import annotations

import ast

PERMITIDOS = frozenset({"safe_load", "YAMLError"})


def _e_o_yaml(modulo: str | None) -> bool:
    return modulo is not None and (modulo == "yaml" or modulo.startswith("yaml."))


def usos_inseguros(codigo: str) -> list[str]:
    """Cada uso fora de ``PERMITIDOS`` como ``linha {n}: yaml.{nome}``, por linha e nome."""
    arvore = ast.parse(codigo)
    apelidos: set[str] = set()
    achados: set[tuple[int, str]] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for nome in no.names:
                if _e_o_yaml(nome.name):
                    apelidos.add((nome.asname or nome.name).split(".")[0])
        elif isinstance(no, ast.ImportFrom) and _e_o_yaml(no.module):
            achados |= {(no.lineno, nome.name) for nome in no.names if nome.name not in PERMITIDOS}
    for no in ast.walk(arvore):
        if (
            isinstance(no, ast.Attribute)
            and isinstance(no.value, ast.Name)
            and no.value.id in apelidos
            and no.attr not in PERMITIDOS
        ):
            achados.add((no.lineno, no.attr))
    return [f"linha {linha}: yaml.{nome}" for linha, nome in sorted(achados)]
