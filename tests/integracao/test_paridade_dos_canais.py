"""Paridade entre os canais (CA12): os mesmos cenários, com o mesmo banco, rodados no WhatsApp e
no e-mail, dão o mesmo resultado, o mesmo motivo (depois da tabela de tradução), o mesmo detalhe,
a mesma falha por lembrete e o mesmo `houve_falha`.

É um teste de caracterização das duas orquestrações: o caminho do WhatsApp não muda, e o do e-mail
foi escrito no desenho dele. Cada cenário é aplicado aos dois contatos ao mesmo tempo.
"""

import logging
from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa

from tests.enderecos_externos import EMAIL, OUTRO_EMAIL, REMETENTE
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioDeFuncao, RelogioFixo
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.autorizacao import autorizar_whatsapp, revogar_whatsapp
from vesper_cobranca.autorizacao_email import autorizar_email, revogar_email
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.envio.enviador import EnviadorFalso
from vesper_cobranca.envio.enviador_email import EnviadorEmailFalso
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.orquestracao import ForaDaJanela, enviar_lembretes
from vesper_cobranca.envio.orquestracao_email import enviar_lembretes_email
from vesper_cobranca.planejamento import planejar

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
QUASE = datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc)  # 19:59 em São Paulo
FECHOU = datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc)  # 20:00 em São Paulo
HOSTS = HOSTS_DE_FATURA[URL_SANDBOX]
TELEFONE = "11999990000"
OUTRO_TELEFONE = "11988887777"

# Os dois motivos do WhatsApp que têm o canal no nome. Nenhum outro par é aceito.
TRADUCAO = {
    "telefone_mudou_desde_autorizacao": "email_mudou_desde_autorizacao",
    "optout_whatsapp": "optout_email",
}

CENARIOS = (
    "feliz",
    "fora_da_janela_no_comeco",
    "fora_da_janela_no_meio",
    "sem_autorizacao",
    "optout",
    "contato_diferente",
    "reconsulta_falhando",
    "cobranca_paga",
    "envio_anterior",
    "reserva_de_outra_execucao",
)


def test_tabela_de_traducao_tem_exatamente_dois_pares():
    assert TRADUCAO == {
        "telefone_mudou_desde_autorizacao": "email_mudou_desde_autorizacao",
        "optout_whatsapp": "optout_email",
    }


def _api(fake: FakeAsaas) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())


def _executar(banco, sql: str, **parametros) -> None:
    with banco.begin() as conexao:
        conexao.execute(sa.text(sql), parametros)


def _lembrete(banco, asaas_id: str, canal: str) -> int:
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT l.id FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE c.asaas_id = :a AND l.canal = :c"
            ),
            {"a": asaas_id, "c": canal},
        ).scalar_one()


def _gravar_envio(
    banco, empresa_id: int, lembrete: int, canal: str, status: str, motivo: str | None, id_provedor: str | None
) -> None:
    modelo = "vesper_vencimento_hoje" if canal == "whatsapp" else "email_vencimento_hoje"
    _executar(
        banco,
        "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, motivo, id_provedor, criado_em, "
        "atualizado_em) VALUES (:e, :l, :c, :m, :s, :mo, :i, :t, :t)",
        e=empresa_id,
        l=lembrete,
        c=canal,
        m=modelo,
        s=status,
        mo=motivo,
        i=id_provedor,
        t=AGORA,
    )


def _resultado(relatorio, registros: list[logging.LogRecord], evento: str) -> tuple:
    """Por cobrança, em ordem: (enviado?, motivo traduzido, detalhe, falha), e o `houve_falha`.

    A falha de cada lembrete não enviado sai do nível do log dele (WARNING = falha), que é como a
    orquestração a registra; o relatório só guarda o `houve_falha` do todo.
    """
    nivel = {}
    for registro in registros:
        mensagem = registro.getMessage()
        if mensagem.startswith(evento + " "):
            nivel[int(mensagem.split("lembrete=", 1)[1].split(" ", 1)[0])] = registro.levelno
    linhas = [(e.cobranca_asaas_id, True, None, None, False) for e in relatorio.enviados]
    linhas += [
        (
            n.cobranca_asaas_id,
            False,
            TRADUCAO.get(n.motivo, n.motivo),
            n.detalhe,
            nivel[n.lembrete_id] == logging.WARNING,
        )
        for n in relatorio.nao_enviados
    ]
    return tuple(sorted(linhas)), relatorio.houve_falha


@pytest.mark.parametrize("cenario", CENARIOS)
def test_mesmo_resultado_nos_dois_canais(banco, vesper_id, cenario, caplog):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Cliente Teste", telefone=TELEFONE, email=EMAIL)
    for asaas_id in ("pay_1", "pay_2"):
        fake.adicionar_cobranca(asaas_id, "cus_1", HOJE)
    planejar(banco, _api(fake), RelogioFixo(AGORA), vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    enviador, enviador_email = EnviadorFalso(), EnviadorEmailFalso()
    relogio_whatsapp, relogio_email = RelogioFixo(AGORA), RelogioFixo(AGORA)
    canal_rodando = {"canal": ""}

    if cenario == "fora_da_janela_no_comeco":
        relogio_whatsapp = relogio_email = RelogioFixo(datetime(2026, 3, 10, 10, 59, tzinfo=timezone.utc))
    elif cenario == "fora_da_janela_no_meio":
        relogio_whatsapp = RelogioDeFuncao(lambda: QUASE if not enviador.chamadas else FECHOU)
        relogio_email = RelogioDeFuncao(lambda: QUASE if not enviador_email.chamadas else FECHOU)
    elif cenario == "sem_autorizacao":
        revogar_whatsapp(banco, vesper_id, "cus_1")
        revogar_email(banco, vesper_id, "cus_1")
    elif cenario == "optout":
        _executar(banco, "UPDATE clientes SET optout_whatsapp = true, optout_email = true")
    elif cenario == "contato_diferente":
        _executar(banco, "UPDATE clientes SET telefone = :t, email = :e", t=OUTRO_TELEFONE, e=OUTRO_EMAIL)
    elif cenario == "reconsulta_falhando":
        # A 1ª consulta de pay_1 foi a do planejar; a 2ª é a do WhatsApp e a 3ª, a do e-mail.
        fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_1")
        fake.falhar("cobranca", "timeout", na_chamada=3, cobranca_id="pay_1")
    elif cenario == "cobranca_paga":
        fake.alterar_cobranca("pay_1", status="RECEIVED")
    elif cenario == "envio_anterior":
        for canal in ("whatsapp", "email"):
            _gravar_envio(banco, vesper_id, _lembrete(banco, "pay_1", canal), canal, "falhou", "falha_simulada", None)
    elif cenario == "reserva_de_outra_execucao":

        def outra_execucao_reserva(alvo: str) -> None:
            if alvo == "pay_1":
                canal = canal_rodando["canal"]
                _gravar_envio(banco, vesper_id, _lembrete(banco, "pay_1", canal), canal, "enviado", None, "outra-1")

        fake.ao_consultar_cobranca = outra_execucao_reserva

    if cenario == "fora_da_janela_no_comeco":
        with pytest.raises(ForaDaJanela) as no_whatsapp:
            enviar_lembretes(banco, _api(fake), enviador, relogio_whatsapp, vesper_id, HOSTS)
        with pytest.raises(ForaDaJanela) as no_email:
            enviar_lembretes_email(banco, _api(fake), enviador_email, relogio_email, vesper_id, HOSTS, REMETENTE)
        assert no_email.value.agora_sp == no_whatsapp.value.agora_sp
        assert enviador.chamadas == [] and enviador_email.chamadas == []
        return

    with caplog.at_level(logging.DEBUG):
        canal_rodando["canal"] = "whatsapp"
        whatsapp = enviar_lembretes(banco, _api(fake), enviador, relogio_whatsapp, vesper_id, HOSTS)
        canal_rodando["canal"] = "email"
        email = enviar_lembretes_email(
            banco, _api(fake), enviador_email, relogio_email, vesper_id, HOSTS, REMETENTE
        )

    registros = list(caplog.records)
    resultado_whatsapp = _resultado(whatsapp, registros, "envio_nao_realizado")
    resultado_email = _resultado(email, registros, "envio_email_nao_realizado")
    assert resultado_email == resultado_whatsapp
    # O cenário chegou aonde devia: nem todo cenário termina com tudo enviado.
    enviados = sum(1 for linha in resultado_whatsapp[0] if linha[1])
    assert enviados == (2 if cenario == "feliz" else 0 if cenario in ("sem_autorizacao", "optout", "contato_diferente") else 1)
