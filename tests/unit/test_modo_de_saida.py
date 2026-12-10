"""Modo de saída: texto só com VESPER_AMBIENTE exatamente `sandbox`; qualquer outro caso é JSON.

Falha fechada também no formato: um ambiente torto ou ausente nunca imprime o relatório de texto,
que tem nome e valor.
"""

import pytest

from vesper_cobranca.config import Modo, modo_de_saida


def test_texto_com_sandbox_exato():
    assert modo_de_saida({"VESPER_AMBIENTE": "sandbox"}) is Modo.TEXTO


@pytest.mark.parametrize(
    "ambiente",
    [
        {"VESPER_AMBIENTE": "producao"},
        {},
        {"VESPER_AMBIENTE": " sandbox"},
        {"VESPER_AMBIENTE": "sandbox "},
        {"VESPER_AMBIENTE": "SANDBOX"},
        {"VESPER_AMBIENTE": ""},
        {"VESPER_AMBIENTE": "prod"},
    ],
    ids=["producao", "ausente", "espaco-antes", "espaco-depois", "maiusculas", "vazio", "outro"],
)
def test_json_em_qualquer_outro_caso(ambiente):
    assert modo_de_saida(ambiente) is Modo.JSON
