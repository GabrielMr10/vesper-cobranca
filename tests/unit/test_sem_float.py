"""CA8: nenhum float no caminho do dinheiro.

Regra mais forte que a exigida: nenhum float em todo o `src/` — nem o nome `float`, nem
literal de ponto flutuante, nem `.json()` do httpx (que leria valores como float).
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"


def encontrar_floats(codigo: str, arquivo: str) -> list[str]:
    achados: list[tuple[int, str]] = []
    for no in ast.walk(ast.parse(codigo)):
        if isinstance(no, ast.Name) and no.id == "float":
            achados.append((no.lineno, "nome float"))
        elif isinstance(no, ast.Constant) and isinstance(no.value, float):
            achados.append((no.lineno, f"literal {no.value!r}"))
        elif (
            isinstance(no, ast.Call)
            and isinstance(no.func, ast.Attribute)
            and no.func.attr == "json"
        ):
            achados.append((no.lineno, "chamada .json()"))
    return [f"{arquivo}:{linha} {descricao}" for linha, descricao in sorted(achados)]


def test_detector_acha_nome_float_literal_e_json():
    codigo = "a = float('1.5')\nb = 0.1\nc = resposta.json()\nd = 10\n"
    assert encontrar_floats(codigo, "x.py") == [
        "x.py:1 nome float",
        "x.py:2 literal 0.1",
        "x.py:3 chamada .json()",
    ]


def test_detector_ignora_decimal_e_inteiros():
    codigo = "from decimal import Decimal\na = Decimal('0.1') * 100\nb = 3\n"
    assert encontrar_floats(codigo, "x.py") == []


def test_src_nao_usa_float():
    achados = []
    for caminho in sorted(SRC.rglob("*.py")):
        achados += encontrar_floats(caminho.read_text(encoding="utf-8"), caminho.name)
    assert achados == []
