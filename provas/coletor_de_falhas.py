"""Plugin do pytest usado SÓ pelo executor das provas (`-p provas.coletor_de_falhas`).

Grava uma linha JSON por falha no arquivo indicado em $PROVA_FALHAS: o teste, a fase (coleta,
setup, call ou teardown), o tipo da exceção, se é uma falha de asserção e a mensagem da exceção.
Assim o executor sabe se o vermelho de um mutante veio da asserção que mostra o bug, e não de um
erro qualquer (banco fora do ar, fixture quebrada, import errado), nem de um erro qualquer que o
teste embrulhou numa asserção (`assert erros == {}`, código de saída 1 da CLI). Sem
$PROVA_FALHAS, não faz nada.
"""

import json
import os
from typing import Any

import pytest


def _gravar(registro: dict[str, Any]) -> None:
    destino = os.environ.get("PROVA_FALHAS")
    if not destino:
        return
    with open(destino, "a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(registro, ensure_ascii=False) + "\n")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):
    relatorio = yield
    if relatorio.failed and call.excinfo is not None:
        _gravar(
            {
                "nodeid": item.nodeid,
                "fase": call.when,
                "tipo": call.excinfo.typename,
                "assercao": bool(call.excinfo.errisinstance((AssertionError, pytest.fail.Exception))),
                "mensagem": call.excinfo.exconly(),
            }
        )
    return relatorio


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.failed:
        _gravar(
            {
                "nodeid": report.nodeid,
                "fase": "coleta",
                "tipo": "erro_de_coleta",
                "assercao": False,
                "mensagem": "",
            }
        )
