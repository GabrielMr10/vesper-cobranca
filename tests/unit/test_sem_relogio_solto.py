"""Nenhum relógio solto na lógica: o "agora" é sempre injetado.

Só `RelogioDoSistema.agora` (em relogio.py) pode ler o relógio do sistema.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"
CHAMADAS_PROIBIDAS = {"now", "today", "utcnow", "time", "monotonic", "perf_counter"}
PERMITIDO = ("relogio.py", "RelogioDoSistema.agora")


def encontrar_relogios_soltos(codigo: str, arquivo: str) -> list[str]:
    achados: list[str] = []

    def visitar(no: ast.AST, escopo: tuple[str, ...]) -> None:
        for filho in ast.iter_child_nodes(no):
            if isinstance(filho, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visitar(filho, (*escopo, filho.name))
                continue
            if (
                isinstance(filho, ast.Call)
                and isinstance(filho.func, ast.Attribute)
                and filho.func.attr in CHAMADAS_PROIBIDAS
            ):
                onde = (arquivo, ".".join(escopo))
                if onde != PERMITIDO:
                    achados.append(f"{arquivo}:{filho.lineno} .{filho.func.attr}()")
            visitar(filho, escopo)

    visitar(ast.parse(codigo), ())
    return achados


def test_detector_acha_datetime_now_solto():
    codigo = "from datetime import datetime\ndef f():\n    return datetime.now()\n"
    assert encontrar_relogios_soltos(codigo, "regra.py") == ["regra.py:3 .now()"]


def test_detector_acha_date_today_e_time_time():
    codigo = "import time\nfrom datetime import date\nx = date.today()\ny = time.time()\n"
    assert encontrar_relogios_soltos(codigo, "x.py") == ["x.py:3 .today()", "x.py:4 .time()"]


def test_detector_permite_so_relogio_do_sistema():
    codigo = (
        "from datetime import datetime, timezone\n"
        "class RelogioDoSistema:\n"
        "    def agora(self):\n"
        "        return datetime.now(timezone.utc)\n"
        "class Outro:\n"
        "    def agora(self):\n"
        "        return datetime.now(timezone.utc)\n"
    )
    assert encontrar_relogios_soltos(codigo, "relogio.py") == ["relogio.py:7 .now()"]
    assert encontrar_relogios_soltos(codigo, "outro.py") == ["outro.py:4 .now()", "outro.py:7 .now()"]


def test_nenhum_relogio_solto_em_src():
    achados = []
    for caminho in sorted(SRC.rglob("*.py")):
        achados += encontrar_relogios_soltos(caminho.read_text(encoding="utf-8"), caminho.name)
    assert achados == []
