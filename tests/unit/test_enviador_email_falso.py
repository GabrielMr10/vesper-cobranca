"""Enviador de e-mail falso: guarda toda chamada, simula falha, é seguro entre threads e não mostra
endereço nem bytes no repr."""

import inspect
import threading

import pytest

from tests.enderecos_externos import EMAIL, REMETENTE
from vesper_cobranca.envio.enviador import FalhaEnviador
from vesper_cobranca.envio.enviador_email import EnviadorEmail, EnviadorEmailFalso, MensagemEmail


def _mensagem(dados: bytes = b"corpo") -> MensagemEmail:
    return MensagemEmail(REMETENTE, EMAIL, dados)


def test_guarda_toda_chamada_e_numera_os_ids():
    enviador = EnviadorEmailFalso()
    primeira, segunda = _mensagem(b"1"), _mensagem(b"2")
    assert enviador.enviar(primeira) == "falso-email-1"
    assert enviador.enviar(segunda) == "falso-email-2"
    assert enviador.chamadas == [primeira, segunda]


def test_falha_simulada_tambem_e_guardada():
    enviador = EnviadorEmailFalso(falhar_quando=lambda m: m.dados == b"2")
    assert enviador.enviar(_mensagem(b"1")) == "falso-email-1"
    with pytest.raises(FalhaEnviador) as erro:
        enviador.enviar(_mensagem(b"2"))
    assert erro.value.motivo == "falha_simulada"
    assert enviador.enviar(_mensagem(b"3")) == "falso-email-2"  # ids só para envios aceitos
    assert [m.dados for m in enviador.chamadas] == [b"1", b"2", b"3"]


def test_repr_nao_mostra_enderecos_nem_bytes():
    texto = repr(_mensagem(b"dados-secretos"))
    assert "example" not in texto
    assert "dados-secretos" not in texto
    assert texto == "MensagemEmail()"


def test_falso_e_um_enviador_email():
    enviador: EnviadorEmail = EnviadorEmailFalso()  # o pyright confere a compatibilidade
    assert inspect.signature(EnviadorEmailFalso.enviar) == inspect.signature(EnviadorEmail.enviar)
    assert enviador.enviar(_mensagem()) == "falso-email-1"


def test_chamadas_simultaneas_nao_perdem_registro():
    enviador = EnviadorEmailFalso()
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
    assert set(ids) == {f"falso-email-{n}" for n in range(1, 1001)}
