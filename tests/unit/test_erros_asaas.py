"""Falhas do Asaas: a mensagem da exceção é o motivo curto, e nada além dele."""

import pytest

from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas, IdForaDoFormato


# A exceção é criada dentro do teste, e não na lista de casos: o mutmut só liga um teste às
# funções chamadas durante a execução dele.
@pytest.mark.parametrize(
    "classe, argumentos, motivo",
    [
        (FalhaAsaas, ("timeout",), "timeout"),
        (CobrancaNaoEncontrada, (), "http_404"),
        (IdForaDoFormato, (), "id_fora_do_formato"),
    ],
    ids=["falha", "nao_encontrada", "id_fora_do_formato"],
)
def test_a_mensagem_da_falha_e_o_motivo(classe, argumentos, motivo):
    falha = classe(*argumentos)
    assert (falha.motivo, str(falha), falha.args) == (motivo, motivo, (motivo,))
