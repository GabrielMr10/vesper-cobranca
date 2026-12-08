"""Enviador falso: registra toda chamada, simula falha e é seguro entre threads."""

import inspect
import threading

import pytest

from vesper_cobranca.envio.enviador import (
    EnviadorFalso,
    EnviadorWhatsApp,
    FalhaEnviador,
    MensagemWhatsApp,
)

PARAMETROS = ("Ana", "R$ 129,90", "10/03/2026", "https://sandbox.asaas.com/i/abc")


def _mensagem(nome: str = "Ana", telefone: str = "+5511999990000") -> MensagemWhatsApp:
    return MensagemWhatsApp(telefone, "vesper_vencimento_hoje", "pt_BR", (nome, *PARAMETROS[1:]))


def test_registra_e_devolve_ids_sequenciais():
    enviador = EnviadorFalso()
    primeira, segunda = _mensagem("Ana"), _mensagem("Bia")
    assert enviador.enviar(primeira) == "falso-1"
    assert enviador.enviar(segunda) == "falso-2"
    assert enviador.chamadas == [primeira, segunda]


def test_simula_falha_e_registra_a_chamada():
    enviador = EnviadorFalso(falhar_quando=lambda m: m.parametros[0] == "Bia")
    assert enviador.enviar(_mensagem("Ana")) == "falso-1"
    with pytest.raises(FalhaEnviador) as erro:
        enviador.enviar(_mensagem("Bia"))
    assert erro.value.motivo == "falha_simulada"
    assert str(erro.value) == "falha_simulada"
    assert enviador.enviar(_mensagem("Caio")) == "falso-2"  # ids só para envios aceitos
    assert [m.parametros[0] for m in enviador.chamadas] == ["Ana", "Bia", "Caio"]


def test_repr_da_mensagem_nao_mostra_o_telefone():
    texto = repr(_mensagem(telefone="+5511987654321"))
    assert "987654321" not in texto
    assert "vesper_vencimento_hoje" in texto


def test_falso_e_um_enviador_whatsapp():
    enviador: EnviadorWhatsApp = EnviadorFalso()  # o pyright confere a compatibilidade
    assert inspect.signature(EnviadorFalso.enviar) == inspect.signature(EnviadorWhatsApp.enviar)
    assert enviador.enviar(_mensagem()) == "falso-1"


def test_registro_seguro_entre_threads():
    enviador = EnviadorFalso()
    ids: list[str] = []
    trava = threading.Lock()
    barreira = threading.Barrier(2)

    def enviar_500():
        barreira.wait()
        meus = [enviador.enviar(_mensagem()) for _ in range(500)]
        with trava:
            ids.extend(meus)

    threads = [threading.Thread(target=enviar_500) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(enviador.chamadas) == 1000
    assert len(set(ids)) == 1000
    assert set(ids) == {f"falso-{n}" for n in range(1, 1001)}
