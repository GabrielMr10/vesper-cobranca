r"""Montagem do e-mail: exatamente oito cabeçalhos, texto puro, nenhuma consulta de nome de máquina.

Cada teste lê os bytes de volta, como o provedor leria. Os valores com o marcador nunca aparecem
na exceção da montagem.
"""

import email
import email.message
import email.policy
import re
import secrets
import socket
from datetime import UTC, date, datetime, tzinfo

import pytest

from tests.enderecos_externos import EMAIL, INJECAO, MARCADOR, RECUSADOS, REMETENTE
from vesper_cobranca.envio.enviador_email import MensagemEmail
from vesper_cobranca.envio.mensagem_email import MensagemRecusada, montar_mensagem
from vesper_cobranca.envio.modelos_email import MODELO_EMAIL_POR_ETAPA, montar_assunto
from vesper_cobranca.regra import Etapa

AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=UTC)  # 12:00 em São Paulo
ASSUNTO = "Sua fatura da Vesper de R$ 1.234,56 vence hoje, 10/03/2026"
CORPO = "Olá, Ana!\n\nA fatura vence hoje.\n\nLink para pagamento:\nhttps://sandbox.asaas.com/i/x\n\nVesper\n"
OITO = sorted(
    ["From", "To", "Subject", "Date", "Message-ID", "MIME-Version", "Content-Type", "Content-Transfer-Encoding"]
)


def _montar(remetente=REMETENTE, destino=EMAIL, assunto=ASSUNTO, corpo=CORPO, agora=AGORA) -> MensagemEmail:
    return montar_mensagem(remetente, destino, assunto, corpo, agora)


def _ler(mensagem: MensagemEmail) -> email.message.EmailMessage:
    return email.message_from_bytes(mensagem.dados, policy=email.policy.default)


def _linhas_de_cabecalho(mensagem: MensagemEmail) -> list[bytes]:
    """As linhas cruas do cabeçalho, com as dobras (CRLF seguido de espaço) desfeitas."""
    bloco = mensagem.dados.split(b"\r\n\r\n", 1)[0]
    return re.sub(rb"\r\n[ \t]", b" ", bloco).split(b"\r\n")


def test_cabecalhos_exatos():
    assert sorted(_ler(_montar()).keys()) == OITO


def test_cabecalhos_nos_bytes_crus():
    linhas = _linhas_de_cabecalho(_montar())
    assert len(linhas) == 8
    assert [linha for linha in linhas if linha.lower().startswith((b"bcc", b"cc", b"reply-to"))] == []


def test_content_type_nos_bytes_crus():
    # O tipo e o charset não diferenciam maiúsculas pela norma, mas os bytes enviados mudam:
    # o teste fixa a forma escrita.
    linhas = _linhas_de_cabecalho(_montar())
    assert b'Content-Type: text/plain; charset="utf-8"' in linhas
    assert b"Content-Transfer-Encoding: quoted-printable" in linhas


def test_from_e_to_sao_os_enderecos_puros():
    linhas = _linhas_de_cabecalho(_montar())
    assert b"From: cobranca@vesper.example" in linhas
    assert b"To: cliente@example.com" in linhas


def test_to_e_o_endereco_sem_nome():
    [destinatario] = _ler(_montar())["To"].addresses
    assert (destinatario.display_name, destinatario.addr_spec) == ("", EMAIL)


@pytest.mark.parametrize(
    "agora, esperado",
    [
        (AGORA, "Tue, 10 Mar 2026 12:00:00 -0300"),
        (datetime(2026, 7, 1, 23, 30, tzinfo=UTC), "Wed, 01 Jul 2026 20:30:00 -0300"),
    ],
    ids=["marco", "julho"],
)
def test_date_vem_do_relogio(agora, esperado):
    assert _ler(_montar(agora=agora))["Date"] == esperado


SEM_FUSO = "instante sem fuso horário: impossível escrever o Date"


def test_instante_sem_fuso_e_recusado():
    with pytest.raises(ValueError) as erro:
        _montar(agora=datetime(2026, 3, 10, 12, 0))
    assert not isinstance(erro.value, MensagemRecusada)  # bug nosso, não dado ruim: sobe
    assert str(erro.value) == SEM_FUSO


class _FusoSemDeslocamento(tzinfo):
    """Um fuso que existe mas não diz o deslocamento: o `datetime` com ele é ingênuo."""

    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return None


def test_fuso_sem_deslocamento_e_recusado():
    # Com o `tzinfo` preenchido e `utcoffset()` None, o astimezone usaria o fuso da máquina.
    with pytest.raises(ValueError) as erro:
        _montar(agora=datetime(2026, 3, 10, 12, 0, tzinfo=_FusoSemDeslocamento()))
    assert str(erro.value) == SEM_FUSO


@pytest.mark.parametrize("campo", ["remetente", "destino", "assunto"])
def test_a_mensagem_da_recusa_diz_o_campo(campo):
    assert str(MensagemRecusada(campo)) == f"{campo} fora da forma aceita"


def test_message_id_no_formato():
    assert re.fullmatch(r"<[0-9a-f]{32}@vesper\.example>", _ler(_montar())["Message-ID"])
    com_maiuscula = _montar(remetente="Cobranca@vesper.example")
    assert re.fullmatch(r"<[0-9a-f]{32}@vesper\.example>", _ler(com_maiuscula)["Message-ID"])


def test_message_id_tem_128_bits(monkeypatch):
    # O maior número de cada tamanho: 128 bits são 32 dígitos hexadecimais, todos f.
    monkeypatch.setattr(secrets, "randbits", lambda bits: (1 << bits) - 1)
    assert _ler(_montar())["Message-ID"] == "<" + "f" * 32 + "@vesper.example>"


def test_dois_envios_tem_message_id_diferentes():
    assert _ler(_montar())["Message-ID"] != _ler(_montar())["Message-ID"]


_RESOLUCAO = ("getfqdn", "gethostname", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getaddrinfo", "getnameinfo")


def test_montagem_nao_consulta_nome_de_maquina(monkeypatch):
    chamadas: list[str] = []

    def proibida(nome):
        def chamada(*_args, **_kwargs):
            chamadas.append(nome)
            raise AssertionError(f"a montagem chamou socket.{nome}")

        return chamada

    for nome in _RESOLUCAO:
        monkeypatch.setattr(socket, nome, proibida(nome))

    mensagem = _montar()

    assert chamadas == []
    assert _ler(mensagem)["Message-ID"].endswith("@vesper.example>")


def test_corpo_e_texto_puro():
    mensagem = _montar()
    lida = _ler(mensagem)
    assert lida.get_content_type() == "text/plain"
    assert lida.get_content_charset() == "utf-8"
    assert lida["Content-Transfer-Encoding"] == "quoted-printable"
    assert not lida.is_multipart()
    # Na política SMTP toda linha termina em CRLF, também no corpo: decodificado, o texto é o
    # mesmo, com CRLF no lugar de cada LF. E não sobra CR nem LF solto nos bytes.
    assert lida.get_content().replace("\r\n", "\n") == CORPO
    assert "\r" not in lida.get_content().replace("\r\n", "")
    assert re.search(rb"\r(?!\n)|(?<!\r)\n", mensagem.dados) is None
    assert b"text/html" not in mensagem.dados
    assert mensagem.remetente == REMETENTE and mensagem.destinatario == EMAIL


def test_valor_grande_dobra_o_assunto_sem_cabecalho_novo():
    assunto = montar_assunto(MODELO_EMAIL_POR_ETAPA[Etapa.D_MENOS_3], 10**40, date(2026, 3, 13))
    assert len(assunto) > 78
    mensagem = _montar(assunto=assunto)
    bloco = mensagem.dados.split(b"\r\n\r\n", 1)[0]
    assert b"\r\n " in bloco  # a linha do Subject dobrou
    assert _ler(mensagem)["Subject"] == assunto
    assert len(_linhas_de_cabecalho(mensagem)) == 8


_ENDERECOS_RUINS = {
    **{caso: RECUSADOS[caso] for caso in (*INJECAO, "lista_virgula", "nome_de_exibicao")},
    "dominio_maiusculo": MARCADOR + "@Example.COM",
}


@pytest.mark.parametrize("caso", _ENDERECOS_RUINS)
@pytest.mark.parametrize("campo", ["remetente", "destino"])
def test_montagem_recusa_endereco_nao_normalizado(campo, caso):
    with pytest.raises(MensagemRecusada) as erro:
        _montar(**{campo: _ENDERECOS_RUINS[caso]})
    assert erro.value.campo == campo
    textos = (str(erro.value), repr(erro.value.args))
    assert [texto for texto in textos if MARCADOR in texto] == []


@pytest.mark.parametrize(
    "assunto",
    [
        "Lembrete " + MARCADOR + "\r\nBcc: x@example.com",
        "Lembrete " + MARCADOR + "\n",
        "Fatura " + MARCADOR + " vencida é",
    ],
    ids=["crlf_bcc", "lf", "acento"],
)
def test_montagem_recusa_assunto_fora_do_ascii(assunto):
    with pytest.raises(MensagemRecusada) as erro:
        _montar(assunto=assunto)
    assert erro.value.campo == "assunto"
    assert MARCADOR not in str(erro.value)
    assert MARCADOR not in repr(erro.value.args)
