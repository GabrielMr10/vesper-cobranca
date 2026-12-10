"""Envio de e-mail de ponta a ponta (banco real + Asaas falso + enviador falso de e-mail).

O plano do dia é montado com `planejar` às 12:00 de São Paulo de 2026-03-10, como em
`test_envio.py`. Os testes leem a mensagem pelos bytes que o enviador falso recebeu.
"""

import email
import email.message
import email.policy
import logging
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from tests.enderecos_externos import EMAIL, INJECAO, MARCADOR, OUTRO_EMAIL, RECUSADOS, REMETENTE
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioDeFuncao, RelogioFixo
from tests.ids_externos import fora_do_formato
from tests.integracao.id_no_banco import consultas_de_cobranca, trocar_id_da_cobranca
from tests.textos_externos import MALICIOSOS
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.autorizacao import autorizar_whatsapp
from vesper_cobranca.autorizacao_email import autorizar_email, revogar_email
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.envio import orquestracao_email
from vesper_cobranca.envio.enviador import EnviadorFalso
from vesper_cobranca.envio.enviador_email import EnviadorEmailFalso, MensagemEmail
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.mensagem_email import MensagemRecusada
from vesper_cobranca.envio.orquestracao import ForaDaJanela, NaoEnviado, enviar_lembretes
from vesper_cobranca.envio.orquestracao_email import EnviadoEmail, enviar_lembretes_email
from vesper_cobranca.planejamento import planejar
from vesper_cobranca.regra import Etapa
from vesper_cobranca.relogio import FUSO_SP

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
HOSTS = HOSTS_DE_FATURA[URL_SANDBOX]

ASSUNTO_D0 = "Sua fatura da Vesper de R$ 100,00 vence hoje, 10/03/2026"
CORPO_D0 = (
    "Olá, Cliente Teste!\n"
    "\n"
    "A fatura da Vesper no valor de R$ 100,00 vence hoje, 10/03/2026.\n"
    "\n"
    "Link para pagamento:\n"
    "https://sandbox.asaas.com/i/exemplo\n"
    "\n"
    "Se já pagou, desconsidere esta mensagem.\n"
    "Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.\n"
    "Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem.\n"
    "\n"
    "Vesper\n"
)


def _api(fake: FakeAsaas) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())


def _preparar(banco, empresa_id, *cobrancas, autorizar=True, nome="Cliente Teste", email=EMAIL):
    """Asaas falso com o cliente cus_1 e as cobranças; roda o planejar; autoriza o e-mail."""
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome=nome, email=email)
    for asaas_id, vencimento in cobrancas or (("pay_1", HOJE),):
        status = "OVERDUE" if vencimento < HOJE else "PENDING"
        fake.adicionar_cobranca(asaas_id, "cus_1", vencimento, status=status)
    planejar(banco, _api(fake), RelogioFixo(AGORA), empresa_id)
    if autorizar:
        autorizar_email(banco, empresa_id, "cus_1", email, AGORA)
    return fake


def _enviar(banco, fake, enviador, empresa_id, relogio=None, remetente=REMETENTE):
    return enviar_lembretes_email(
        banco, _api(fake), enviador, relogio or RelogioFixo(AGORA), empresa_id, HOSTS, remetente
    )


def _lembrete_id(banco, asaas_id: str, canal: str = "email") -> int:
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT l.id FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE c.asaas_id = :a AND l.canal = :c"
            ),
            {"a": asaas_id, "c": canal},
        ).scalar_one()


def _envios(banco) -> list[tuple]:
    with banco.connect() as conexao:
        return [
            tuple(linha)
            for linha in conexao.execute(
                sa.text(
                    "SELECT c.asaas_id, e.empresa_id, e.canal, e.modelo, e.status, e.motivo, e.id_provedor "
                    "FROM envios e JOIN lembretes_planejados l ON l.id = e.lembrete_id "
                    "JOIN cobrancas c ON c.id = l.cobranca_id ORDER BY e.id"
                )
            )
        ]


def _consultas_desde(fake: FakeAsaas, inicio: int) -> list[str]:
    return [
        r.url.path.rsplit("/", 1)[1]
        for r in fake.requisicoes[inicio:]
        if r.url.path.startswith("/v3/payments/")
    ]


def _motivos(relatorio) -> list[tuple]:
    return [(n.cobranca_asaas_id, n.motivo, n.detalhe) for n in relatorio.nao_enviados]


def _ler(mensagem: MensagemEmail) -> email.message.EmailMessage:
    lida = email.message_from_bytes(mensagem.dados, policy=email.policy.default)
    assert isinstance(lida, email.message.EmailMessage)
    return lida


def _mensagens(enviador: EnviadorEmailFalso) -> list[email.message.EmailMessage]:
    return [_ler(mensagem) for mensagem in enviador.chamadas]


def _corpo(lida: email.message.EmailMessage) -> str:
    return lida.get_content().replace("\r\n", "\n")


def _trocar_email(banco, valor: str) -> None:
    """O que a sincronização faz quando o e-mail muda no Asaas (ou uma linha antiga no banco)."""
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET email = :e"), {"e": valor})


def _mensagens_do_log(caplog) -> list[str]:
    return [registro.getMessage() for registro in caplog.records]


# ---- Autorização e opt-out -------------------------------------------------------------------


def test_nao_autorizado_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id, autorizar=False)
    enviador = EnviadorEmailFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert relatorio.nao_enviados == (
        NaoEnviado(_lembrete_id(banco, "pay_1"), "pay_1", Etapa.D0, "nao_autorizado", None),
    )
    assert relatorio.enviados == ()
    assert relatorio.houve_falha is False
    assert _consultas_desde(fake, antes) == []  # barrado antes de consultar
    assert _envios(banco) == []  # portão não grava em envios


def test_optout_email_nao_recebe_mesmo_autorizado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET optout_email = true"))
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "optout_email", None)]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


# ---- A mensagem ------------------------------------------------------------------------------


def test_autorizado_recebe_a_mensagem_exata(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert relatorio.nao_enviados == ()  # antes de desempacotar: o vermelho mostra o motivo
    assert len(enviador.chamadas) == 1
    [mensagem] = enviador.chamadas
    assert (mensagem.remetente, mensagem.destinatario) == (REMETENTE, EMAIL)
    lida = _ler(mensagem)
    assert lida["Subject"] == ASSUNTO_D0
    assert lida["From"] == REMETENTE
    assert lida["To"] == EMAIL
    assert lida["Date"] == "Tue, 10 Mar 2026 12:00:00 -0300"
    assert _corpo(lida) == CORPO_D0
    assert relatorio.enviados == (
        EnviadoEmail(_lembrete_id(banco, "pay_1"), "pay_1", Etapa.D0, "email_vencimento_hoje", "falso-email-1"),
    )
    assert relatorio.nao_enviados == ()
    assert relatorio.houve_falha is False
    assert relatorio.hoje == HOJE
    assert _envios(banco) == [
        ("pay_1", vesper_id, "email", "email_vencimento_hoje", "enviado", None, "falso-email-1")
    ]


@pytest.mark.parametrize(
    "vencimento, etapa, modelo, assunto",
    [
        (
            HOJE + timedelta(days=3),
            Etapa.D_MENOS_3,
            "email_lembrete_vencimento",
            "Lembrete: fatura da Vesper de R$ 100,00 vence em 13/03/2026",
        ),
        (HOJE, Etapa.D0, "email_vencimento_hoje", ASSUNTO_D0),
        (
            HOJE - timedelta(days=3),
            Etapa.D_MAIS_3,
            "email_fatura_em_aberto",
            "Fatura da Vesper de R$ 100,00 vencida em 07/03/2026",
        ),
    ],
    ids=["D-3", "D0", "D+3"],
)
def test_modelo_e_assunto_por_etapa(banco, vesper_id, vencimento, etapa, modelo, assunto):
    fake = _preparar(banco, vesper_id, ("pay_1", vencimento))
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert [lida["Subject"] for lida in _mensagens(enviador)] == [assunto]
    assert [(e.etapa, e.modelo) for e in relatorio.enviados] == [(etapa, modelo)]
    assert [linha[3] for linha in _envios(banco)] == [modelo]


# ---- O endereço do cliente -------------------------------------------------------------------

_EMAILS_RUINS = (*INJECAO, "lista_virgula", "nome_de_exibicao", "apostrofo")


@pytest.mark.parametrize("caso", _EMAILS_RUINS)
def test_email_invalido_no_banco_nao_envia(banco, vesper_id, caso, caplog):
    fake = _preparar(banco, vesper_id)
    _trocar_email(banco, RECUSADOS[caso])
    enviador = EnviadorEmailFalso()
    antes = len(fake.requisicoes)

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "email_invalido", None)]
    assert relatorio.houve_falha is True
    assert _consultas_desde(fake, antes) == []
    assert _envios(banco) == []
    assert MARCADOR not in caplog.text
    assert MARCADOR not in repr(relatorio)


@pytest.mark.parametrize(
    "caso, motivo, detalhe",
    [
        ("crlf_bcc", "email_invalido", None),
        # A leitura do Asaas apara as pontas: o CR do fim some, e sobra um endereço válido que não
        # é o autorizado.
        ("cr", "email_mudou_desde_autorizacao", "cliente=cus_1"),
    ],
    ids=["crlf_bcc", "cr_no_fim"],
)
def test_email_ruim_vindo_do_asaas_nao_envia(banco, vesper_id, caso, motivo, detalhe, caplog):
    fake = _preparar(banco, vesper_id)
    fake.adicionar_cliente("cus_1", email=RECUSADOS[caso])
    planejar(banco, _api(fake), RelogioFixo(AGORA), vesper_id)
    enviador = EnviadorEmailFalso()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", motivo, detalhe)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []
    assert MARCADOR not in caplog.text
    assert MARCADOR not in repr(relatorio)


def test_email_mudou_depois_da_autorizacao_nao_envia(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id)
    _trocar_email(banco, OUTRO_EMAIL)
    enviador = EnviadorEmailFalso()
    antes = len(fake.requisicoes)

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "email_mudou_desde_autorizacao", "cliente=cus_1")]
    assert relatorio.houve_falha is True  # alguém precisa reautorizar ou revogar
    assert _consultas_desde(fake, antes) == []
    assert _envios(banco) == []
    for endereco in (EMAIL, OUTRO_EMAIL):
        assert endereco not in caplog.text
        assert endereco not in repr(relatorio)


def test_reautorizado_com_o_endereco_novo_volta_a_receber(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    _trocar_email(banco, OUTRO_EMAIL)
    barrado = _enviar(banco, fake, EnviadorEmailFalso(), vesper_id)
    assert _motivos(barrado) == [("pay_1", "email_mudou_desde_autorizacao", "cliente=cus_1")]
    autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, AGORA)
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert [m.destinatario for m in enviador.chamadas] == [OUTRO_EMAIL]
    assert [lida["To"] for lida in _mensagens(enviador)] == [OUTRO_EMAIL]
    assert relatorio.nao_enviados == ()
    assert relatorio.houve_falha is False


def test_dominio_so_mudou_maiusculas_continua_autorizado(banco, vesper_id):
    """A comparação é feita depois de normalizar: o domínio não distingue maiúsculas."""
    fake = _preparar(banco, vesper_id)
    _trocar_email(banco, "cliente@EXAMPLE.com")
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert [lida["To"] for lida in _mensagens(enviador)] == [EMAIL]
    assert relatorio.nao_enviados == ()
    assert relatorio.houve_falha is False


# ---- O remetente ----------------------------------------------------------------------------


def test_sem_remetente_nada_reserva_e_depois_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorEmailFalso()
    antes = len(fake.recebidas)

    relatorio = _enviar(banco, fake, enviador, vesper_id, remetente=None)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "remetente_nao_configurado", None)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []
    assert consultas_de_cobranca(fake, antes) == []

    depois = _enviar(banco, fake, enviador, vesper_id)  # no mesmo dia, já com o remetente

    assert [e.cobranca_asaas_id for e in depois.enviados] == ["pay_1"]
    assert depois.nao_enviados == ()
    assert [linha[4] for linha in _envios(banco)] == ["enviado"]


@pytest.mark.parametrize("remetente", [None, ""], ids=["none", "vazio"])
def test_sem_remetente_nao_autorizado_continua_nao_autorizado(banco, vesper_id, remetente):
    fake = _preparar(banco, vesper_id, autorizar=False)

    relatorio = _enviar(banco, fake, EnviadorEmailFalso(), vesper_id, remetente=remetente)

    assert _motivos(relatorio) == [("pay_1", "nao_autorizado", None)]
    assert relatorio.houve_falha is False


_REMETENTES_RUINS = {
    **{caso: RECUSADOS[caso] for caso in (*INJECAO, "lista_virgula", "nome_de_exibicao", "sem_ponto_no_dominio")},
    "lf_depois_do_valido": REMETENTE + "\n",
}


@pytest.mark.parametrize("caso", _REMETENTES_RUINS)
def test_remetente_invalido_nao_envia(banco, vesper_id, caso, caplog):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorEmailFalso()
    antes = len(fake.recebidas)

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id, remetente=_REMETENTES_RUINS[caso])

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "remetente_invalido", None)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []
    assert consultas_de_cobranca(fake, antes) == []
    assert MARCADOR not in caplog.text
    assert REMETENTE not in caplog.text


def test_remetente_com_dominio_maiusculo_sai_normalizado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorEmailFalso()

    _enviar(banco, fake, enviador, vesper_id, remetente="cobranca@Vesper.Example")

    [mensagem] = enviador.chamadas
    lida = _ler(mensagem)
    assert mensagem.remetente == lida["From"] == REMETENTE
    assert lida["Message-ID"].endswith("@vesper.example>")


# ---- Reconsulta no Asaas, cliente e link ----------------------------------------------------


def test_pagou_depois_do_planejar_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", status="RECEIVED")
    enviador = EnviadorEmailFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "paga_na_checagem", "RECEIVED")]
    assert relatorio.houve_falha is False
    assert _consultas_desde(fake, antes) == ["pay_1"]
    assert [r.method for r in fake.requisicoes[antes:]] == ["GET"]
    assert _envios(banco) == []


def test_falha_na_consulta_nao_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_1")  # a 1ª foi do planejar
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert [n.motivo for n in relatorio.nao_enviados] == ["falha_na_consulta"]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


def test_vencimento_remarcado_da_etapa_mudou(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", dueDate="2026-03-11")

    relatorio = _enviar(banco, fake, EnviadorEmailFalso(), vesper_id)

    assert _motivos(relatorio) == [("pay_1", "etapa_mudou", "vencimento=2026-03-11")]
    assert relatorio.houve_falha is False


def test_id_fora_do_formato_na_reconsulta_nao_e_repetido(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id)
    lembrete = _lembrete_id(banco, "pay_1")
    trocar_id_da_cobranca(banco, "pay_1", fora_do_formato("pay_")["barra"])
    enviador = EnviadorEmailFalso()
    antes = len(fake.recebidas)

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert relatorio.nao_enviados == (NaoEnviado(lembrete, None, Etapa.D0, "id_fora_do_formato", None),)
    assert relatorio.houve_falha is True
    assert consultas_de_cobranca(fake, antes) == []
    assert enviador.chamadas == []
    assert _envios(banco) == []
    assert (
        f"envio_email_nao_realizado lembrete={lembrete} cobranca=None motivo=id_fora_do_formato detalhe=None"
    ) in _mensagens_do_log(caplog)
    assert MARCADOR not in caplog.text
    assert MARCADOR not in repr(relatorio)


def test_cobranca_de_outro_cliente_no_asaas_nao_envia(banco, vesper_id):
    """Se a cobrança consultada é de outro cliente, o link dela não vai para o e-mail deste."""
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", customer="cus_2")
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "cliente_divergente", None)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


@pytest.mark.parametrize(
    "invoice_url, detalhe",
    [(None, "ausente"), ("https://sandbox.asaas.com.evil.com/i/x", "fora_do_permitido")],
    ids=["ausente", "outro_host"],
)
def test_link_ausente_ou_fora_do_dominio_nao_envia(banco, vesper_id, invoice_url, detalhe):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", invoiceUrl=invoice_url)
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "link_invalido", detalhe)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


# ---- O nome ----------------------------------------------------------------------------------

_PROIBIDOS = [
    ("rlo", "{{1}} contém caractere proibido U+202E"),
    ("achado", "{{1}} contém caractere proibido U+001B"),
    ("largura_zero", "{{1}} contém caractere proibido U+200B"),
    ("tab_quebra", "{{1}} contém quebra de linha"),
]


@pytest.mark.parametrize(("caso", "detalhe"), _PROIBIDOS, ids=[caso for caso, _ in _PROIBIDOS])
def test_nome_com_caractere_proibido_nao_envia_nem_reserva(banco, vesper_id, caso, detalhe, caplog):
    fake = _preparar(banco, vesper_id, nome=MALICIOSOS[caso][0])
    enviador = EnviadorEmailFalso()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "parametro_invalido", detalhe)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []
    assert MALICIOSOS[caso][0] not in caplog.text


@pytest.mark.parametrize(
    "nome",
    ["visite-golpe.com", "https://golpe.example/pagar", "Ana@golpe.example", "www.golpe.net"],
    ids=["dominio", "https", "arroba", "www"],
)
def test_nome_com_cara_de_link_recebe_saudacao_generica(banco, vesper_id, nome, caplog):
    fake = _preparar(banco, vesper_id, nome=nome)
    enviador = EnviadorEmailFalso()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    [lida] = _mensagens(enviador)
    assert _corpo(lida) == CORPO_D0.replace("Olá, Cliente Teste!", "Olá!")
    assert nome not in _corpo(lida)
    assert relatorio.nao_enviados == ()
    lembrete = _lembrete_id(banco, "pay_1")
    assert f"envio_email_nome_generico lembrete={lembrete} motivo=parece_link" in _mensagens_do_log(caplog)
    assert nome not in caplog.text


@pytest.mark.parametrize(
    "tamanho, saudacao, generico",
    [(100, "Olá, " + "A" * 100 + "!", False), (101, "Olá!", True)],
    ids=["no_limite", "acima"],
)
def test_nome_acima_do_limite_vira_saudacao_generica(banco, vesper_id, tamanho, saudacao, generico, caplog):
    fake = _preparar(banco, vesper_id, nome="A" * tamanho)
    enviador = EnviadorEmailFalso()

    with caplog.at_level(logging.DEBUG):
        _enviar(banco, fake, enviador, vesper_id)

    [lida] = _mensagens(enviador)
    assert _corpo(lida).split("\n", 1)[0] == saudacao
    linha = f"envio_email_nome_generico lembrete={_lembrete_id(banco, 'pay_1')} motivo=longo"
    assert (linha in _mensagens_do_log(caplog)) is generico


# ---- Falha do enviador, montagem recusada, reexecução --------------------------------------


def test_falha_do_enviador_marca_falhou_e_os_outros_seguem(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    fake.alterar_cobranca("pay_1", invoiceUrl="https://sandbox.asaas.com/i/pay_1")
    enviador = EnviadorEmailFalso(falhar_quando=lambda m: "/i/pay_1\n" in _corpo(_ler(m)))

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert len(enviador.chamadas) == 2
    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_2"]
    assert _motivos(relatorio) == [("pay_1", "falha_no_envio", "falha_simulada")]
    assert relatorio.houve_falha is True
    assert _envios(banco) == [
        ("pay_1", vesper_id, "email", "email_vencimento_hoje", "falhou", "falha_simulada", None),
        ("pay_2", vesper_id, "email", "email_vencimento_hoje", "enviado", None, "falso-email-1"),
    ]

    antes = len(fake.requisicoes)
    reexecucao = _enviar(banco, fake, enviador, vesper_id)

    assert len(enviador.chamadas) == 2  # nada é reenviado, nem o que falhou
    assert reexecucao.enviados == ()
    assert _motivos(reexecucao) == [
        ("pay_1", "falhou_antes", "falha_simulada"),
        ("pay_2", "ja_enviado", None),
    ]
    assert reexecucao.houve_falha is False
    assert _consultas_desde(fake, antes) == []


class _EnviadorQueExplode(EnviadorEmailFalso):
    """Na 1ª chamada, levanta uma exceção qualquer com o endereço na mensagem."""

    def enviar(self, mensagem: MensagemEmail) -> str:
        if not self.chamadas:
            self.chamadas.append(mensagem)
            raise RuntimeError(f"recusado para {mensagem.destinatario}")
        return super().enviar(mensagem)


def test_erro_inesperado_do_enviador_marca_falhou_sem_vazar_email(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    enviador = _EnviadorQueExplode()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _motivos(relatorio) == [("pay_1", "falha_no_envio", "erro_inesperado:RuntimeError")]
    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_2"]
    assert relatorio.houve_falha is True
    assert [linha[4:6] for linha in _envios(banco)] == [
        ("falhou", "erro_inesperado:RuntimeError"),
        ("enviado", None),
    ]
    assert EMAIL not in caplog.text
    assert EMAIL not in repr(relatorio)


def _montagem_que_falha_na_primeira(monkeypatch, erro: Exception) -> list[int]:
    original = orquestracao_email.montar_mensagem
    chamadas: list[int] = []

    def montar(*args, **kwargs):
        chamadas.append(1)
        if len(chamadas) == 1:
            raise erro
        return original(*args, **kwargs)

    monkeypatch.setattr(orquestracao_email, "montar_mensagem", montar)
    return chamadas


def test_mensagem_recusada_na_montagem_nao_reserva_e_os_outros_seguem(banco, vesper_id, monkeypatch):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    chamadas = _montagem_que_falha_na_primeira(monkeypatch, MensagemRecusada("destino"))
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert len(chamadas) == 2
    assert _motivos(relatorio) == [("pay_1", "mensagem_invalida", "destino")]
    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_2"]
    assert relatorio.houve_falha is True
    assert len(enviador.chamadas) == 1
    assert [(linha[0], linha[4]) for linha in _envios(banco)] == [("pay_2", "enviado")]


def test_erro_inesperado_na_montagem_sobe_sem_reservar(banco, vesper_id, monkeypatch):
    """Só a `MensagemRecusada` vira barrado; outro erro da montagem é bug e sobe para a proteção
    do canal, sem nada reservado."""
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    _montagem_que_falha_na_primeira(monkeypatch, RuntimeError("bug"))
    enviador = EnviadorEmailFalso()

    with pytest.raises(RuntimeError, match="^bug$"):
        _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _envios(banco) == []


def test_reexecucao_nao_reenvia(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    enviador = EnviadorEmailFalso()

    primeira = _enviar(banco, fake, enviador, vesper_id)
    segunda = _enviar(banco, fake, enviador, vesper_id)

    assert len(enviador.chamadas) == 2
    assert len(primeira.enviados) == 2
    assert segunda.enviados == ()
    assert _motivos(segunda) == [("pay_1", "ja_enviado", None), ("pay_2", "ja_enviado", None)]
    assert segunda.houve_falha is False
    assert len(_envios(banco)) == 2


def test_pendente_deixado_por_queda_nao_e_reenviado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, criado_em, atualizado_em) "
                "VALUES (:e, :l, 'email', 'email_vencimento_hoje', 'pendente', :t, :t)"
            ),
            {"e": vesper_id, "l": _lembrete_id(banco, "pay_1"), "t": AGORA},
        )
    enviador = EnviadorEmailFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "pendente_sem_confirmacao", None)]
    assert relatorio.houve_falha is True
    assert _consultas_desde(fake, antes) == []
    assert [linha[4] for linha in _envios(banco)] == ["pendente"]


# ---- Corridas: o que muda entre a leitura do início e a reserva ------------------------------


def test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    lembrete = _lembrete_id(banco, "pay_1")

    def planejar_concorrente_cancela(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(
                sa.text("UPDATE lembretes_planejados SET status = 'cancelado' WHERE id = :l"), {"l": lembrete}
            )

    fake.ao_consultar_cobranca = planejar_concorrente_cancela
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "lembrete_mudou_antes_da_reserva", None)]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_revogado_durante_a_execucao_nao_recebe(banco, vesper_id):
    """A revogação gravada depois da leitura do início, mas antes da reserva, vale."""
    fake = _preparar(banco, vesper_id)
    fake.ao_consultar_cobranca = lambda _alvo: revogar_email(banco, vesper_id, "cus_1")
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "nao_autorizado")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_optout_durante_a_execucao_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id)

    def cliente_pede_para_sair(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(sa.text("UPDATE clientes SET optout_email = true"))

    fake.ao_consultar_cobranca = cliente_pede_para_sair
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "optout_email")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_reautorizado_com_outro_endereco_durante_a_execucao_nao_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id)

    def reautoriza_com_o_endereco_novo(_alvo: str) -> None:
        _trocar_email(banco, OUTRO_EMAIL)
        autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, AGORA)

    fake.ao_consultar_cobranca = reautoriza_com_o_endereco_novo
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [
        ("pay_1", "autorizacao_mudou_antes_da_reserva", "endereco_autorizado_mudou")
    ]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_endereco_autorizado_muda_e_o_email_volta_durante_a_execucao_nao_envia(banco, vesper_id):
    """O e-mail muda, o cliente é reautorizado com o novo e o e-mail volta ao texto antigo. O
    e-mail é o mesmo do início, mas o endereço autorizado não é mais o destino: só a conferência
    do endereço na reserva pega este caso."""
    fake = _preparar(banco, vesper_id)

    def reautoriza_e_o_email_volta(_alvo: str) -> None:
        _trocar_email(banco, OUTRO_EMAIL)
        autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, AGORA)
        _trocar_email(banco, EMAIL)

    fake.ao_consultar_cobranca = reautoriza_e_o_email_volta
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [
        ("pay_1", "autorizacao_mudou_antes_da_reserva", "endereco_autorizado_mudou")
    ]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_email_muda_durante_a_execucao_nao_envia(banco, vesper_id):
    """Uma sincronização muda o e-mail durante a execução; a autorização continua a do endereço
    antigo, que talvez já não seja do cliente."""
    fake = _preparar(banco, vesper_id)
    fake.ao_consultar_cobranca = lambda _alvo: _trocar_email(banco, OUTRO_EMAIL)
    enviador = EnviadorEmailFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "email_mudou")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []

    fake.ao_consultar_cobranca = None
    seguinte = _enviar(banco, fake, enviador, vesper_id)  # a execução seguinte vê o e-mail novo

    assert enviador.chamadas == []
    assert _motivos(seguinte) == [("pay_1", "email_mudou_desde_autorizacao", "cliente=cus_1")]
    assert seguinte.houve_falha is True


def test_reservado_por_outra_execucao_entre_selecao_e_reserva(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    lembrete = _lembrete_id(banco, "pay_1")

    def outra_execucao_reserva(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(
                sa.text(
                    "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, id_provedor, "
                    "criado_em, atualizado_em) "
                    "VALUES (:e, :l, 'email', 'email_vencimento_hoje', 'enviado', 'outra-1', :t, :t)"
                ),
                {"e": vesper_id, "l": lembrete, "t": AGORA},
            )

    fake.ao_consultar_cobranca = outra_execucao_reserva
    enviador = EnviadorEmailFalso()

    try:
        relatorio = _enviar(banco, fake, enviador, vesper_id)
    except Exception as erro:  # a corrida não pode virar erro: perde quem chegou depois, e só
        pytest.fail(f"a corrida virou erro: {type(erro).__name__}")

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "reservado_por_outra_execucao", None)]
    assert relatorio.houve_falha is False
    assert [linha[6] for linha in _envios(banco)] == ["outra-1"]


# ---- Janela ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "instante, hora_sp",
    [
        (datetime(2026, 3, 10, 10, 59, tzinfo=timezone.utc), "07:59"),
        (datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc), "20:00"),
    ],
    ids=["07:59", "20:00"],
)
def test_fora_da_janela_no_inicio_nao_consulta_nem_envia(banco, vesper_id, instante, hora_sp):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorEmailFalso()
    antes = len(fake.recebidas)

    with pytest.raises(ForaDaJanela) as erro:
        _enviar(banco, fake, enviador, vesper_id, RelogioFixo(instante))

    assert erro.value.agora_sp == instante
    assert erro.value.agora_sp.tzinfo == FUSO_SP
    assert f"{erro.value.agora_sp:%H:%M}" == hora_sp
    assert fake.recebidas[antes:] == []
    assert enviador.chamadas == []
    assert _envios(banco) == []


def test_janela_que_fecha_no_meio(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    enviador = EnviadorEmailFalso()
    quase = datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc)  # 19:59 em SP
    fechou = datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc)  # 20:00 em SP
    relogio = RelogioDeFuncao(lambda: quase if not enviador.chamadas else fechou)

    relatorio = _enviar(banco, fake, enviador, vesper_id, relogio)

    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_1"]
    assert _motivos(relatorio) == [("pay_2", "fora_da_janela", None)]
    assert relatorio.houve_falha is True
    assert len(enviador.chamadas) == 1
    assert [linha[0] for linha in _envios(banco)] == ["pay_1"]


# ---- Lembretes de dias anteriores (spec, item 10) -------------------------------------------


def test_lembrete_de_dia_anterior_nao_e_enviado(banco, vesper_id):
    """Lembretes de e-mail de ontem e de anteontem, de cliente autorizado, ficam como estão: nada
    sai com atraso, nada muda de status, nada entra no relatório."""
    ontem, anteontem = HOJE - timedelta(days=1), HOJE - timedelta(days=2)
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_ontem", ontem), ("pay_anteontem", anteontem))
    with banco.begin() as conexao:
        for asaas_id, dia in (("pay_ontem", ontem), ("pay_anteontem", anteontem)):
            conexao.execute(
                sa.text(
                    "INSERT INTO lembretes_planejados (empresa_id, cobranca_id, etapa, canal, data_planejada, "
                    "status, criado_em) SELECT :e, id, 'D0', 'email', :d, 'planejado', :t "
                    "FROM cobrancas WHERE asaas_id = :a"
                ),
                {"e": vesper_id, "d": dia, "t": AGORA, "a": asaas_id},
            )
    enviador = EnviadorEmailFalso()
    antes = len(fake.recebidas)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_1"]
    assert relatorio.nao_enviados == ()
    assert consultas_de_cobranca(fake, antes) == [b"/v3/payments/pay_1"]
    assert len(enviador.chamadas) == 1
    assert [linha[0] for linha in _envios(banco)] == ["pay_1"]
    with banco.connect() as conexao:
        antigos = conexao.execute(
            sa.text(
                "SELECT c.asaas_id, l.status FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE l.canal = 'email' AND l.data_planejada < :h ORDER BY c.asaas_id"
            ),
            {"h": HOJE},
        ).all()
    assert [tuple(linha) for linha in antigos] == [("pay_anteontem", "planejado"), ("pay_ontem", "planejado")]


# ---- Log, relatório e o outro canal ----------------------------------------------------------


def test_relatorio_e_log_sem_email(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    fake.alterar_cobranca("pay_2", status="RECEIVED")
    enviador = EnviadorEmailFalso()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    pay_1, pay_2 = _lembrete_id(banco, "pay_1"), _lembrete_id(banco, "pay_2")
    linhas = [linha for linha in _mensagens_do_log(caplog) if linha.startswith("envio_email_")]
    assert linhas == [
        f"envio_email_registrado lembrete={pay_1} modelo=email_vencimento_hoje id_provedor=falso-email-1",
        f"envio_email_nao_realizado lembrete={pay_2} cobranca=pay_2 motivo=paga_na_checagem detalhe=RECEIVED",
        "envio_email_concluido hoje=2026-03-10 enviados=1 nao_enviados=1 falha=False",
    ]
    argumentos = " ".join(str(argumento) for registro in caplog.records for argumento in (registro.args or ()))
    for valor in (EMAIL, REMETENTE, "example.com", "vesper.example", "sandbox.asaas.com/i/"):
        assert valor not in caplog.text
        assert valor not in argumentos
        assert valor not in repr(relatorio)


def test_whatsapp_nao_e_tocado(banco, vesper_id):
    """O envio de e-mail não lê, não reserva e não muda nada do lembrete de WhatsApp."""
    fake = _preparar(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", "11999990000", AGORA)
    lembrete_whatsapp = _lembrete_id(banco, "pay_1", "whatsapp")

    relatorio = _enviar(banco, fake, EnviadorEmailFalso(), vesper_id)

    assert [e.lembrete_id for e in relatorio.enviados] == [_lembrete_id(banco, "pay_1")]
    assert lembrete_whatsapp not in [n.lembrete_id for n in relatorio.nao_enviados]
    assert [linha[2] for linha in _envios(banco)] == ["email"]
    enviador_whatsapp = EnviadorFalso()

    whatsapp = enviar_lembretes(banco, _api(fake), enviador_whatsapp, RelogioFixo(AGORA), vesper_id, HOSTS)

    assert [e.lembrete_id for e in whatsapp.enviados] == [lembrete_whatsapp]
    assert len(enviador_whatsapp.chamadas) == 1
    assert [linha[2] for linha in _envios(banco)] == ["email", "whatsapp"]
