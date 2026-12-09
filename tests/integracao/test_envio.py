"""Envio de ponta a ponta (banco real + Asaas falso + enviador falso): CA1, CA2, CA3, CA4 sequencial,
CA5, CA6 e CA7. O plano do dia é montado com `planejar` às 12:00 de São Paulo de 2026-03-10."""

import logging
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioDeFuncao, RelogioFixo
from tests.textos_externos import LEGITIMOS, MALICIOSOS
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.autorizacao import autorizar_whatsapp, revogar_whatsapp
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.envio.enviador import EnviadorFalso, MensagemWhatsApp
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.modelos import MODELO_POR_ETAPA, renderizar, unidades_utf16
from vesper_cobranca.envio.orquestracao import (
    Enviado,
    ForaDaJanela,
    NaoEnviado,
    enviar_lembretes,
)
from vesper_cobranca.planejamento import planejar
from vesper_cobranca.regra import Etapa
from vesper_cobranca.relogio import FUSO_SP

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
HOSTS = HOSTS_DE_FATURA[URL_SANDBOX]
LINK_DO_MODELO = "https://sandbox.asaas.com/i/exemplo"  # invoiceUrl de tests/fakes/respostas/cobranca.json
TELEFONE = "11999990000"


def _api(fake: FakeAsaas) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())


def _preparar(banco, empresa_id, *cobrancas, autorizar=True, nome="Cliente Teste", telefone=TELEFONE):
    """Asaas falso com o cliente cus_1 e as cobranças; roda o planejar; autoriza o cliente."""
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome=nome, telefone=telefone)
    for asaas_id, vencimento in cobrancas or (("pay_1", HOJE),):
        status = "OVERDUE" if vencimento < HOJE else "PENDING"
        fake.adicionar_cobranca(asaas_id, "cus_1", vencimento, status=status)
    planejar(banco, _api(fake), RelogioFixo(AGORA), empresa_id)
    if autorizar:
        autorizar_whatsapp(banco, empresa_id, "cus_1", telefone, AGORA)
    return fake


def _enviar(banco, fake, enviador, empresa_id, relogio=None):
    return enviar_lembretes(banco, _api(fake), enviador, relogio or RelogioFixo(AGORA), empresa_id, HOSTS)


def _lembrete_id(banco, asaas_id: str, canal: str = "whatsapp") -> int:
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


# ---- CA1: autorização e opt-out -----------------------------------------------------------


def test_cliente_nao_autorizado_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id, autorizar=False)
    enviador = EnviadorFalso()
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


def test_optout_whatsapp_nao_recebe_mesmo_autorizado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET optout_whatsapp = true"))
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "optout_whatsapp", None)]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


# ---- CA5: modelo e parâmetros ---------------------------------------------------------------


def test_autorizado_recebe_modelo_e_parametros_exatos(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    parametros = ("Cliente Teste", "R$ 100,00", "10/03/2026", LINK_DO_MODELO)
    assert enviador.chamadas == [
        MensagemWhatsApp("+5511999990000", "vesper_vencimento_hoje", "pt_BR", parametros)
    ]
    assert relatorio.enviados == (
        Enviado(
            _lembrete_id(banco, "pay_1"),
            "pay_1",
            Etapa.D0,
            "vesper_vencimento_hoje",
            "falso-1",
            renderizar(MODELO_POR_ETAPA[Etapa.D0], parametros),
        ),
    )
    assert relatorio.nao_enviados == ()
    assert relatorio.houve_falha is False
    assert relatorio.hoje == HOJE
    assert _envios(banco) == [
        ("pay_1", vesper_id, "whatsapp", "vesper_vencimento_hoje", "enviado", None, "falso-1")
    ]


@pytest.mark.parametrize(
    "vencimento, etapa, modelo",
    [
        (HOJE + timedelta(days=3), Etapa.D_MENOS_3, "vesper_lembrete_vencimento"),
        (HOJE - timedelta(days=3), Etapa.D_MAIS_3, "vesper_fatura_em_aberto"),
    ],
)
def test_modelo_por_etapa(banco, vesper_id, vencimento, etapa, modelo):
    fake = _preparar(banco, vesper_id, ("pay_1", vencimento))
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    [mensagem] = enviador.chamadas
    assert (mensagem.modelo, mensagem.parametros[2]) == (modelo, f"{vencimento:%d/%m/%Y}")
    assert [(e.etapa, e.modelo) for e in relatorio.enviados] == [(etapa, modelo)]


# ---- CA7: só os lembretes certos ------------------------------------------------------------


def test_nao_envia_cancelado_outro_dia_email_nem_outra_empresa(banco, vesper_id, outra_empresa_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_cancelado", HOJE), ("pay_ontem", HOJE))
    cancelado, de_ontem = _lembrete_id(banco, "pay_cancelado"), _lembrete_id(banco, "pay_ontem")
    with banco.begin() as conexao:
        conexao.execute(
            sa.text("UPDATE lembretes_planejados SET status = 'cancelado' WHERE id = :l"), {"l": cancelado}
        )
        conexao.execute(
            sa.text("UPDATE lembretes_planejados SET data_planejada = :d WHERE id = :l"),
            {"d": HOJE - timedelta(days=1), "l": de_ontem},
        )
        cliente = conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, autorizado_whatsapp, "
                "autorizado_whatsapp_telefone, autorizado_whatsapp_em, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Cliente da Outra', '11988887777', true, '+5511988887777', :t, :t) "
                "RETURNING id"
            ),
            {"e": outra_empresa_id, "t": AGORA},
        ).scalar_one()
        cobranca = conexao.execute(
            sa.text(
                "INSERT INTO cobrancas (empresa_id, asaas_id, cliente_id, valor_centavos, vencimento, "
                "status_asaas, status_interno, atualizado_em) "
                "VALUES (:e, 'pay_1', :c, 5000, :v, 'PENDING', 'em_aberto', :t) RETURNING id"
            ),
            {"e": outra_empresa_id, "c": cliente, "v": HOJE, "t": AGORA},
        ).scalar_one()
        conexao.execute(
            sa.text(
                "INSERT INTO lembretes_planejados (empresa_id, cobranca_id, etapa, canal, data_planejada, "
                "status, criado_em) VALUES (:e, :c, 'D0', 'whatsapp', :d, 'planejado', :t)"
            ),
            {"e": outra_empresa_id, "c": cobranca, "d": HOJE, "t": AGORA},
        )
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert [m.parametros[0] for m in enviador.chamadas] == ["Cliente Teste"]
    assert [(e.cobranca_asaas_id, e.etapa) for e in relatorio.enviados] == [("pay_1", Etapa.D0)]
    assert relatorio.nao_enviados == ()
    assert _consultas_desde(fake, antes) == ["pay_1"]
    assert _envios(banco) == [
        ("pay_1", vesper_id, "whatsapp", "vesper_vencimento_hoje", "enviado", None, "falso-1")
    ]


# ---- CA3: re-checagem no Asaas e portões de dado ------------------------------------------


def test_pagou_depois_do_planejar_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", status="RECEIVED")
    enviador = EnviadorFalso()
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
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert [(n.motivo) for n in relatorio.nao_enviados] == ["falha_na_consulta"]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


def test_vencimento_remarcado_da_etapa_mudou(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", dueDate="2026-03-11")
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "etapa_mudou", "vencimento=2026-03-11")]
    assert relatorio.houve_falha is False


def test_telefone_invalido_nao_envia_e_conta_falha(banco, vesper_id):
    # Autorizado com o celular; depois o Asaas passou a ter um fixo (o planejar já tinha o WhatsApp).
    # O portão do telefone vem antes do portão do número autorizado.
    fake = _preparar(banco, vesper_id)
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET telefone = '1133334444'"))
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "telefone_invalido", None)]
    assert relatorio.houve_falha is True
    assert _consultas_desde(fake, antes) == []
    assert _envios(banco) == []


@pytest.mark.parametrize(
    "invoice_url, detalhe",
    [
        (None, "ausente"),
        (123, "ausente"),
        ("https://www.asaas.com/i/x", "fora_do_permitido"),
        ("http://sandbox.asaas.com/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com@evil.com/i/x", "fora_do_permitido"),
        ("https://sandbox.asaas.com.evil.com/i/x", "fora_do_permitido"),
    ],
)
def test_link_ausente_ou_fora_do_dominio_nao_envia(banco, vesper_id, invoice_url, detalhe):
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", invoiceUrl=invoice_url)
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "link_invalido", detalhe)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


def test_nome_com_quebra_de_linha_nao_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id, nome="Ana\nSouza")
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "parametro_invalido", "{{1}} contém quebra de linha")]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


# ---- CA6 e CA4 sequencial: falha do enviador, reexecução, reserva ---------------------------


def test_falha_do_enviador_marca_falhou_e_os_outros_seguem(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    fake.alterar_cobranca("pay_1", invoiceUrl="https://sandbox.asaas.com/i/pay_1")
    enviador = EnviadorFalso(falhar_quando=lambda m: m.parametros[3].endswith("/pay_1"))

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert len(enviador.chamadas) == 2
    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_2"]
    assert _motivos(relatorio) == [("pay_1", "falha_no_envio", "falha_simulada")]
    assert relatorio.houve_falha is True
    assert _envios(banco) == [
        ("pay_1", vesper_id, "whatsapp", "vesper_vencimento_hoje", "falhou", "falha_simulada", None),
        ("pay_2", vesper_id, "whatsapp", "vesper_vencimento_hoje", "enviado", None, "falso-1"),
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


class _EnviadorQueExplode(EnviadorFalso):
    """Na 1ª chamada, levanta uma exceção qualquer com o telefone na mensagem."""

    def enviar(self, mensagem: MensagemWhatsApp) -> str:
        if not self.chamadas:
            self.chamadas.append(mensagem)
            raise RuntimeError(f"recusado para {mensagem.telefone_e164}")
        return super().enviar(mensagem)


def test_erro_inesperado_do_enviador_marca_falhou_sem_vazar_telefone(banco, vesper_id, caplog):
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
    assert TELEFONE not in caplog.text
    assert TELEFONE not in repr(relatorio)


def test_reexecucao_nao_reenvia(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    enviador = EnviadorFalso()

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
                "VALUES (:e, :l, 'whatsapp', 'vesper_vencimento_hoje', 'pendente', :t, :t)"
            ),
            {"e": vesper_id, "l": _lembrete_id(banco, "pay_1"), "t": AGORA},
        )
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "pendente_sem_confirmacao", None)]
    assert relatorio.houve_falha is True
    assert _consultas_desde(fake, antes) == []
    assert [linha[4] for linha in _envios(banco)] == ["pendente"]


def test_lembrete_cancelado_entre_selecao_e_reserva_nao_e_enviado(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    lembrete = _lembrete_id(banco, "pay_1")

    def planejar_concorrente_cancela(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(
                sa.text("UPDATE lembretes_planejados SET status = 'cancelado' WHERE id = :l"), {"l": lembrete}
            )

    fake.ao_consultar_cobranca = planejar_concorrente_cancela
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "lembrete_mudou_antes_da_reserva", None)]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_revogado_durante_a_execucao_nao_recebe(banco, vesper_id):
    """A revogação gravada depois da leitura do início, mas antes da reserva, vale."""
    fake = _preparar(banco, vesper_id)
    fake.ao_consultar_cobranca = lambda _alvo: revogar_whatsapp(banco, vesper_id, "cus_1")
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "nao_autorizado")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_optout_durante_a_execucao_nao_recebe(banco, vesper_id):
    fake = _preparar(banco, vesper_id)

    def cliente_pede_para_sair(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(sa.text("UPDATE clientes SET optout_whatsapp = true"))

    fake.ao_consultar_cobranca = cliente_pede_para_sair
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "optout_whatsapp")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


# ---- Incremento 2.1: a autorização vale só para o número que autorizou ----------------------

OUTRO_TELEFONE = "11988887777"
FORMAS_DOS_NUMEROS = (
    "11999990000",
    "+5511999990000",
    "99999-0000",
    "11988887777",
    "+5511988887777",
    "98888-7777",
)


def _trocar_telefone(banco, telefone: str) -> None:
    """O que a sincronização faz quando o celular muda no Asaas."""
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET telefone = :t"), {"t": telefone})


def _destinos(enviador: EnviadorFalso) -> list[str]:
    """Os números para onde as mensagens saíram (o repr da mensagem esconde o telefone)."""
    return [mensagem.telefone_e164 for mensagem in enviador.chamadas]


def test_telefone_mudou_depois_da_autorizacao_nao_envia(banco, vesper_id):
    """CA1: o celular mudou no Asaas depois da autorização; o número novo nunca autorizou."""
    fake = _preparar(banco, vesper_id)
    _trocar_telefone(banco, OUTRO_TELEFONE)
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == []
    assert _motivos(relatorio) == [("pay_1", "telefone_mudou_desde_autorizacao", "cliente=cus_1")]
    assert relatorio.houve_falha is True  # alguém precisa reautorizar ou revogar
    assert _consultas_desde(fake, antes) == []  # barrado antes de consultar o Asaas
    assert _envios(banco) == []  # portão não grava em envios


def test_reautorizado_com_o_numero_novo_volta_a_receber(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    _trocar_telefone(banco, OUTRO_TELEFONE)
    barrado = _enviar(banco, fake, EnviadorFalso(), vesper_id)
    assert _motivos(barrado) == [("pay_1", "telefone_mudou_desde_autorizacao", "cliente=cus_1")]
    autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, AGORA)
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == ["+5511988887777"]
    assert relatorio.nao_enviados == ()
    assert relatorio.houve_falha is False


def test_telefone_so_mudou_a_formatacao_continua_autorizado(banco, vesper_id):
    """A comparação é feita depois de normalizar: o mesmo número com outra formatação vale."""
    fake = _preparar(banco, vesper_id)
    _trocar_telefone(banco, "(11) 99999-0000")
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == ["+5511999990000"]
    assert relatorio.nao_enviados == ()


def test_reautorizado_com_outro_numero_durante_a_execucao_nao_envia(banco, vesper_id):
    """CA6, forma 1: entre os portões e a reserva, o celular muda e o cliente é reautorizado com ele."""
    fake = _preparar(banco, vesper_id)

    def reautoriza_com_o_numero_novo(_alvo: str) -> None:
        _trocar_telefone(banco, OUTRO_TELEFONE)
        autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, AGORA)

    fake.ao_consultar_cobranca = reautoriza_com_o_numero_novo
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == []
    assert _motivos(relatorio) == [
        ("pay_1", "autorizacao_mudou_antes_da_reserva", "numero_autorizado_mudou")
    ]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_numero_autorizado_muda_e_o_telefone_volta_durante_a_execucao_nao_envia(banco, vesper_id):
    """CA6, forma 1: o telefone muda, o cliente é reautorizado com o número novo e o telefone volta
    ao texto antigo. O telefone é o mesmo do início, mas o número autorizado não é mais o destino:
    só a conferência do número na reserva pega este caso."""
    fake = _preparar(banco, vesper_id)

    def reautoriza_e_o_telefone_volta(_alvo: str) -> None:
        _trocar_telefone(banco, OUTRO_TELEFONE)
        autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, AGORA)
        _trocar_telefone(banco, TELEFONE)

    fake.ao_consultar_cobranca = reautoriza_e_o_telefone_volta
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == []
    assert _motivos(relatorio) == [
        ("pay_1", "autorizacao_mudou_antes_da_reserva", "numero_autorizado_mudou")
    ]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []


def test_telefone_muda_durante_a_execucao_nao_envia(banco, vesper_id):
    """CA6, forma 2: uma sincronização muda o telefone durante a execução; a autorização continua
    a do número antigo, que talvez já não seja do cliente."""
    fake = _preparar(banco, vesper_id)
    fake.ao_consultar_cobranca = lambda _alvo: _trocar_telefone(banco, OUTRO_TELEFONE)
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert _destinos(enviador) == []
    assert _motivos(relatorio) == [("pay_1", "autorizacao_mudou_antes_da_reserva", "telefone_mudou")]
    assert relatorio.houve_falha is False
    assert _envios(banco) == []

    fake.ao_consultar_cobranca = None
    seguinte = _enviar(banco, fake, enviador, vesper_id)  # a execução seguinte vê o telefone novo

    assert _destinos(enviador) == []
    assert _motivos(seguinte) == [("pay_1", "telefone_mudou_desde_autorizacao", "cliente=cus_1")]
    assert seguinte.houve_falha is True


def test_telefone_mudou_nao_aparece_no_relatorio_nem_no_log(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id)
    _trocar_telefone(banco, OUTRO_TELEFONE)

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, EnviadorFalso(), vesper_id)

    pay_1 = _lembrete_id(banco, "pay_1")
    assert (
        f"envio_nao_realizado lembrete={pay_1} cobranca=pay_1 "
        "motivo=telefone_mudou_desde_autorizacao detalhe=cliente=cus_1"
    ) in [registro.getMessage() for registro in caplog.records]
    for forma in FORMAS_DOS_NUMEROS:
        assert forma not in caplog.text
        assert forma not in repr(relatorio)


def test_cobranca_de_outro_cliente_no_asaas_nao_envia(banco, vesper_id):
    """Se a cobrança consultada é de outro cliente, o link dela não vai para o telefone deste."""
    fake = _preparar(banco, vesper_id)
    fake.alterar_cobranca("pay_1", customer="cus_2")
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "cliente_divergente", None)]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


def test_reservado_por_outra_execucao_entre_selecao_e_reserva(banco, vesper_id):
    fake = _preparar(banco, vesper_id)
    lembrete = _lembrete_id(banco, "pay_1")

    def outra_execucao_reserva(_alvo: str) -> None:
        with banco.begin() as conexao:
            conexao.execute(
                sa.text(
                    "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, id_provedor, "
                    "criado_em, atualizado_em) "
                    "VALUES (:e, :l, 'whatsapp', 'vesper_vencimento_hoje', 'enviado', 'outra-1', :t, :t)"
                ),
                {"e": vesper_id, "l": lembrete, "t": AGORA},
            )

    fake.ao_consultar_cobranca = outra_execucao_reserva
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "reservado_por_outra_execucao", None)]
    assert relatorio.houve_falha is False
    assert [linha[6] for linha in _envios(banco)] == ["outra-1"]


# ---- CA2: janela --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "instante, hora_sp",
    [
        (datetime(2026, 3, 10, 10, 59, tzinfo=timezone.utc), "07:59"),
        (datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc), "20:00"),
    ],
)
def test_fora_da_janela_no_inicio_nao_consulta_nem_envia(banco, vesper_id, instante, hora_sp):
    fake = _preparar(banco, vesper_id)
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    with pytest.raises(ForaDaJanela) as erro:
        _enviar(banco, fake, enviador, vesper_id, RelogioFixo(instante))

    assert erro.value.agora_sp == instante
    assert erro.value.agora_sp.tzinfo == FUSO_SP
    assert f"{erro.value.agora_sp:%H:%M}" == hora_sp
    assert fake.requisicoes[antes:] == []
    assert enviador.chamadas == []
    assert _envios(banco) == []


def test_janela_que_fecha_no_meio(banco, vesper_id):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    enviador = EnviadorFalso()
    quase = datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc)  # 19:59 em SP
    fechou = datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc)  # 20:00 em SP
    relogio = RelogioDeFuncao(lambda: quase if not enviador.chamadas else fechou)

    relatorio = _enviar(banco, fake, enviador, vesper_id, relogio)

    assert [e.cobranca_asaas_id for e in relatorio.enviados] == ["pay_1"]
    assert _motivos(relatorio) == [("pay_2", "fora_da_janela", None)]
    assert relatorio.houve_falha is True
    assert len(enviador.chamadas) == 1
    assert [linha[0] for linha in _envios(banco)] == ["pay_1"]


# ---- Log e relatório sem contato ------------------------------------------------------------


def test_relatorio_e_log_sem_telefone(banco, vesper_id, caplog):
    fake = _preparar(banco, vesper_id, ("pay_1", HOJE), ("pay_2", HOJE))
    fake.alterar_cobranca("pay_2", status="RECEIVED")
    enviador = EnviadorFalso()

    with caplog.at_level(logging.DEBUG):
        relatorio = _enviar(banco, fake, enviador, vesper_id)

    pay_1, pay_2 = _lembrete_id(banco, "pay_1"), _lembrete_id(banco, "pay_2")
    linhas = [
        r.getMessage()
        for r in caplog.records
        if r.getMessage().startswith(("envio_registrado", "envio_nao_realizado"))
    ]
    assert linhas == [
        f"envio_registrado lembrete={pay_1} modelo=vesper_vencimento_hoje id_provedor=falso-1",
        f"envio_nao_realizado lembrete={pay_2} cobranca=pay_2 motivo=paga_na_checagem detalhe=RECEIVED",
    ]
    assert TELEFONE not in caplog.text
    assert "+55" not in caplog.text
    assert "sandbox.asaas.com/i/" not in caplog.text  # o link nunca vai para o log
    assert TELEFONE not in repr(relatorio)
    assert "+55" not in repr(relatorio)


# ---- Segurança, PR A (CA3, CA4): caractere proibido e corpo acima de 1024 não enviam -----------


def _nome_para_corpo(unidades: int, emoji: bool = False) -> str:
    """Nome que leva o corpo do D0 (R$ 100,00, hoje, o link do modelo) a `unidades` em UTF-16."""
    base = unidades_utf16(
        renderizar(MODELO_POR_ETAPA[Etapa.D0], ("", "R$ 100,00", f"{HOJE:%d/%m/%Y}", LINK_DO_MODELO))
    )
    falta = unidades - base
    return "A" * (falta - 2) + "🙂" if emoji else "A" * falta


_PROIBIDOS = [("achado", "U+001B"), ("rlo", "U+202E"), ("largura_zero", "U+200B"), ("nao_atribuido", "U+1FAE9")]


@pytest.mark.parametrize(("caso", "codigo"), _PROIBIDOS, ids=[caso for caso, _ in _PROIBIDOS])
def test_nome_com_caractere_proibido_nao_envia_nem_reserva(banco, vesper_id, caso, codigo):
    fake = _preparar(banco, vesper_id, nome=MALICIOSOS[caso][0])
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "parametro_invalido", f"{{{{1}}}} contém caractere proibido {codigo}")]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


@pytest.mark.parametrize("emoji", [False, True], ids=["acima", "emoji_passa_do_limite"])
def test_corpo_acima_do_limite_nao_envia_nem_reserva(banco, vesper_id, emoji):
    fake = _preparar(banco, vesper_id, nome=_nome_para_corpo(1025, emoji))
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert enviador.chamadas == []
    assert _motivos(relatorio) == [("pay_1", "corpo_acima_do_limite", "1025 de 1024")]
    assert relatorio.houve_falha is True
    assert _envios(banco) == []


def test_corpo_no_limite_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id, nome=_nome_para_corpo(1024))
    enviador = EnviadorFalso()

    relatorio = _enviar(banco, fake, enviador, vesper_id)

    assert len(enviador.chamadas) == 1
    assert unidades_utf16(renderizar(MODELO_POR_ETAPA[Etapa.D0], enviador.chamadas[0].parametros)) == 1024
    assert _motivos(relatorio) == []


@pytest.mark.parametrize("nome", LEGITIMOS)
def test_texto_legitimo_vai_igual_no_parametro(banco, vesper_id, nome):
    fake = _preparar(banco, vesper_id, nome=nome)
    enviador = EnviadorFalso()

    _enviar(banco, fake, enviador, vesper_id)

    assert [mensagem.parametros[0] for mensagem in enviador.chamadas] == [nome]


def test_nome_com_espaco_nao_separavel_envia(banco, vesper_id):
    fake = _preparar(banco, vesper_id, nome="Ana\u00a0Maria")
    enviador = EnviadorFalso()

    _enviar(banco, fake, enviador, vesper_id)

    assert [mensagem.parametros[0] for mensagem in enviador.chamadas] == ["Ana\u00a0Maria"]
