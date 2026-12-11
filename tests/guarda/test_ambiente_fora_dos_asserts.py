"""Nenhum `assert` dos testes leva o ambiente do processo na expressão.

Numa falha, o pytest mostra cada subexpressão do `assert`, e o ambiente do CI traz a URL do banco
de teste com a senha. O valor vai numa variável antes do `assert`, como em `test_log_saneado.py`.
A falha desta guarda diz só o arquivo e a linha.
"""

import ast
from pathlib import Path

TESTES = Path(__file__).resolve().parents[1]


def _leva_o_ambiente(assercao: ast.Assert) -> bool:
    return any(
        isinstance(no, ast.Attribute) and no.attr == "environ" and isinstance(no.value, ast.Name) and no.value.id == "os"
        for no in ast.walk(assercao)
    )


def test_nenhum_assert_leva_o_ambiente_do_processo():
    achados = [
        f"{arquivo.relative_to(TESTES.parent).as_posix()}:{no.lineno}"
        for arquivo in sorted(TESTES.rglob("*.py"))
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8")))
        if isinstance(no, ast.Assert) and _leva_o_ambiente(no)
    ]
    assert achados == []
