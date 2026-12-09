"""Planejamento de ponta a ponta (banco real + Asaas falso): CA1, CA2, CA3, CA4 sequencial, CA6, CA7."""

import logging
from datetime import date, datetime, timedelta, timezone

import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.ids_externos import MARCADOR, fora_do_formato
from tests.integracao.id_no_banco import consultas_de_cobranca, trocar_id_da_cobranca
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.planejamento import NaoPlanejada, planejar
from vesper_cobranca.regra import Canal, Etapa

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
MAIS_TARDE = AGORA + timedelta(hours=3)


def _planejar(banco, fake: FakeAsaas, empresa_id: int, instante: datetime = AGORA):
    api = ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())
    return planejar(banco, api, RelogioFixo(instante), empresa_id)


def _fake(*cobrancas: tuple[str, date, str]) -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    for asaas_id, vencimento, status in cobrancas:
        fake.adicionar_cobranca(asaas_id, "cus_1", vencimento, status=status, valor="129.90")
    return fake


def _lembretes(banco, empresa_id: int | None = None) -> list[tuple]:
    filtro = "" if empresa_id is None else "WHERE l.empresa_id = :e"
    with banco.connect() as conexao:
        return [
            tuple(linha)
            for linha in conexao.execute(
                sa.text(
                    "SELECT c.asaas_id, l.etapa, l.canal, l.data_planejada, l.status FROM lembretes_planejados l "
                    f"JOIN cobrancas c ON c.id = l.cobranca_id {filtro} ORDER BY 1, 2, 3"
                ),
                {"e": empresa_id},
            )
        ]


def _consultas(fake: FakeAsaas) -> list[str]:
    return [r.url.path.rsplit("/", 1)[1] for r in fake.requisicoes if r.url.path.startswith("/v3/payments/")]


def _lista(relatorio) -> list[tuple]:
    return [(l.cobranca_asaas_id, l.etapa, l.canal, l.novo) for l in relatorio.lista_do_dia]


def test_planeja_d0_d_menos_3_d_mais_3_do_dia(banco, vesper_id):
    fake = _fake(
        ("pay_dm3", HOJE + timedelta(days=3), "PENDING"),
        ("pay_d0", HOJE, "PENDING"),
        ("pay_dp3", HOJE - timedelta(days=3), "OVERDUE"),
        ("pay_d1", HOJE + timedelta(days=1), "PENDING"),  # D-1: nada hoje
    )

    relatorio = _planejar(banco, fake, vesper_id)

    assert relatorio.hoje == HOJE
    assert _lista(relatorio) == [
        ("pay_d0", Etapa.D0, Canal.EMAIL, True),
        ("pay_d0", Etapa.D0, Canal.WHATSAPP, True),
        ("pay_dm3", Etapa.D_MENOS_3, Canal.EMAIL, True),
        ("pay_dm3", Etapa.D_MENOS_3, Canal.WHATSAPP, True),
        ("pay_dp3", Etapa.D_MAIS_3, Canal.EMAIL, True),
        ("pay_dp3", Etapa.D_MAIS_3, Canal.WHATSAPP, True),
    ]
    linha = relatorio.lista_do_dia[0]
    assert (linha.cliente_nome, linha.valor_centavos, linha.vencimento) == ("Ana", 12990, HOJE)
    assert relatorio.cancelados == 0
    assert relatorio.houve_falha is False
    assert {l[3] for l in _lembretes(banco)} == {HOJE}
    assert {l[4] for l in _lembretes(banco)} == {"planejado"}
    assert sorted(_consultas(fake)) == ["pay_d0", "pay_dm3", "pay_dp3"]  # pay_d1 nem é consultada


def test_pagou_entre_sincronizacao_e_checagem_nao_entra_na_lista(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"), ("pay_2", HOJE, "PENDING"))

    def pagar_durante_a_checagem(asaas_id: str) -> None:
        if asaas_id == "pay_1":
            fake.alterar_cobranca("pay_1", status="RECEIVED")

    fake.ao_consultar_cobranca = pagar_durante_a_checagem
    relatorio = _planejar(banco, fake, vesper_id)

    assert [l[0] for l in _lista(relatorio)] == ["pay_2", "pay_2"]
    assert [l for l in _lembretes(banco) if l[0] == "pay_1"] == []
    assert NaoPlanejada("pay_1", "paga_na_checagem", "RECEIVED") in relatorio.nao_planejadas
    assert relatorio.houve_falha is False
    with banco.connect() as conexao:
        status = conexao.execute(
            sa.text("SELECT status_interno FROM cobrancas WHERE asaas_id = 'pay_1'")
        ).scalar_one()
    assert status == "paga"  # a consulta é a fonte da verdade e atualiza o banco


def test_pagou_antes_da_sincronizacao_nao_e_consultado(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "RECEIVED"))
    relatorio = _planejar(banco, fake, vesper_id)
    assert relatorio.lista_do_dia == ()
    assert _consultas(fake) == []
    assert _lembretes(banco) == []


def test_segunda_execucao_cancela_quem_pagou_depois_da_primeira(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    primeira = _planejar(banco, fake, vesper_id)
    assert len(primeira.lista_do_dia) == 2

    fake.alterar_cobranca("pay_1", status="RECEIVED")
    segunda = _planejar(banco, fake, vesper_id, MAIS_TARDE)

    assert segunda.lista_do_dia == ()
    assert segunda.cancelados == 2
    assert {l[4] for l in _lembretes(banco)} == {"cancelado"}


def test_cancelado_e_terminal_no_mesmo_dia(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)
    fake.alterar_cobranca("pay_1", status="RECEIVED")
    _planejar(banco, fake, vesper_id, MAIS_TARDE)
    fake.alterar_cobranca("pay_1", status="PENDING")  # ex.: pagamento estornado

    terceira = _planejar(banco, fake, vesper_id, MAIS_TARDE + timedelta(hours=1))

    assert terceira.lista_do_dia == ()
    assert {l[4] for l in _lembretes(banco)} == {"cancelado"}
    assert len(_lembretes(banco)) == 2


def test_optout_respeitado_por_canal_de_ponta_a_ponta(banco, vesper_id):
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, optout_whatsapp, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Ana', true, :t)"
            ),
            {"e": vesper_id, "t": AGORA - timedelta(days=1)},
        )
    fake = _fake(("pay_1", HOJE, "PENDING"))

    relatorio = _planejar(banco, fake, vesper_id)

    assert _lista(relatorio) == [("pay_1", Etapa.D0, Canal.EMAIL, True)]
    assert [l[2] for l in _lembretes(banco)] == ["email"]


def test_d_menos_3_perdido_nao_e_planejado_no_dia_seguinte(banco, vesper_id):
    # Vence 13/03; o D-3 era 10/03. O sistema ficou desligado e só roda em 11/03 (D-2).
    fake = _fake(("pay_1", date(2026, 3, 13), "PENDING"))
    relatorio = _planejar(banco, fake, vesper_id, AGORA + timedelta(days=1))
    assert relatorio.hoje == date(2026, 3, 11)
    assert relatorio.lista_do_dia == ()
    assert _lembretes(banco) == []
    assert _consultas(fake) == []


def test_falha_na_checagem_nao_planeja_aquela_e_planeja_as_outras(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"), ("pay_2", HOJE, "PENDING"))
    fake.falhar("cobranca", "timeout", cobranca_id="pay_2")

    relatorio = _planejar(banco, fake, vesper_id)

    assert [l[0] for l in _lista(relatorio)] == ["pay_1", "pay_1"]
    assert NaoPlanejada("pay_2", "falha_na_consulta", "timeout") in relatorio.nao_planejadas
    assert relatorio.houve_falha is True
    assert [l for l in _lembretes(banco) if l[0] == "pay_2"] == []


def test_falha_na_checagem_em_reexecucao_cancela_o_planejado_do_dia(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)
    fake.falhar("cobranca", "http_500", na_chamada=2, cobranca_id="pay_1")

    segunda = _planejar(banco, fake, vesper_id, MAIS_TARDE)

    assert segunda.lista_do_dia == ()
    assert segunda.cancelados == 2
    assert segunda.houve_falha is True
    assert {l[4] for l in _lembretes(banco)} == {"cancelado"}


def test_vencimento_remarcado_entre_sincronizacao_e_checagem(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))

    def remarcar(asaas_id: str) -> None:
        fake.alterar_cobranca(asaas_id, dueDate=(HOJE + timedelta(days=1)).isoformat())

    fake.ao_consultar_cobranca = remarcar
    relatorio = _planejar(banco, fake, vesper_id)

    assert relatorio.lista_do_dia == ()
    assert NaoPlanejada("pay_1", "sem_etapa_apos_checagem", "vencimento=2026-03-11") in relatorio.nao_planejadas
    with banco.connect() as conexao:
        vencimento = conexao.execute(
            sa.text("SELECT vencimento FROM cobrancas WHERE asaas_id = 'pay_1'")
        ).scalar_one()
    assert vencimento == date(2026, 3, 11)


def test_status_desconhecido_na_sincronizacao_nao_planeja_e_marca_falha(banco, vesper_id):
    fake = _fake(("pay_x", HOJE, "STATUS_NOVO"), ("pay_ok", HOJE, "PENDING"))

    relatorio = _planejar(banco, fake, vesper_id)

    assert [l[0] for l in _lista(relatorio)] == ["pay_ok", "pay_ok"]
    assert relatorio.houve_falha is True
    assert NaoPlanejada("pay_x", "status_desconhecido", "STATUS_NOVO") in relatorio.nao_planejadas
    assert "pay_x" not in _consultas(fake)


def test_registro_rejeitado_marca_falha_e_aparece_no_relatorio(banco, vesper_id):
    fake = _fake(("pay_ok", HOJE, "PENDING"))
    fake.adicionar_cobranca("pay_ruim", "cus_1", HOJE, valor="1.005")

    relatorio = _planejar(banco, fake, vesper_id)

    assert relatorio.houve_falha is True
    rejeitadas = [n for n in relatorio.nao_planejadas if n.cobranca_asaas_id == "pay_ruim"]
    assert [n.motivo for n in rejeitadas] == ["registro_rejeitado"]


def test_rodar_duas_vezes_nao_duplica(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"), ("pay_2", HOJE + timedelta(days=3), "PENDING"))

    primeira = _planejar(banco, fake, vesper_id)
    lembretes_depois_da_primeira = _lembretes(banco)
    segunda = _planejar(banco, fake, vesper_id, MAIS_TARDE)

    assert len(lembretes_depois_da_primeira) == 4
    assert _lembretes(banco) == lembretes_depois_da_primeira
    assert [l[:3] for l in _lista(segunda)] == [l[:3] for l in _lista(primeira)]
    assert {l[3] for l in _lista(primeira)} == {True}
    assert {l[3] for l in _lista(segunda)} == {False}
    assert segunda.cancelados == 0


def test_planejamento_isola_empresas(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        cliente = conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Cliente da Outra', '1100000000', 'o@example.com', :t) RETURNING id"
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
                "status, criado_em) VALUES (:e, :c, 'D0', 'email', :d, 'planejado', :t)"
            ),
            {"e": outra_empresa_id, "c": cobranca, "d": HOJE, "t": AGORA},
        )
    # Na Vesper, pay_1 (mesmo id do Asaas) está paga; pay_2 vence hoje.
    fake = _fake(("pay_1", HOJE, "RECEIVED"), ("pay_2", HOJE, "PENDING"))

    relatorio = _planejar(banco, fake, vesper_id)

    assert [l[0] for l in _lista(relatorio)] == ["pay_2", "pay_2"]
    assert relatorio.cancelados == 0
    assert _lembretes(banco, outra_empresa_id) == [("pay_1", "D0", "email", HOJE, "planejado")]
    assert [l[0] for l in _lembretes(banco, vesper_id)] == ["pay_2", "pay_2"]


def test_cliente_que_sumiu_da_listagem_nao_e_planejado_com_contato_antigo(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)
    fake.remover_cliente("cus_1")

    segunda = _planejar(banco, fake, vesper_id, MAIS_TARDE)

    assert segunda.lista_do_dia == ()
    assert segunda.cancelados == 2
    assert segunda.houve_falha is True
    assert NaoPlanejada("pay_1", "registro_rejeitado", "cliente_ausente") in segunda.nao_planejadas


def test_etapa_ja_usada_em_outro_dia_aparece_em_nao_planejadas(banco, vesper_id):
    # Revisão final I4: a pendência aceita (unicidade sem data) não pode sumir em silêncio.
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)  # D0 em 10/03
    fake.alterar_cobranca("pay_1", dueDate="2026-03-12")

    relatorio = _planejar(banco, fake, vesper_id, AGORA + timedelta(days=2))

    assert relatorio.lista_do_dia == ()
    assert relatorio.houve_falha is False
    assert [n for n in relatorio.nao_planejadas if n.cobranca_asaas_id == "pay_1"] == [
        NaoPlanejada("pay_1", "etapa_ja_usada", "D0/email em 2026-03-10 (planejado)"),
        NaoPlanejada("pay_1", "etapa_ja_usada", "D0/whatsapp em 2026-03-10 (planejado)"),
    ]


def test_cancelado_hoje_aparece_em_nao_planejadas_na_reexecucao(banco, vesper_id):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)
    fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_1")
    _planejar(banco, fake, vesper_id, MAIS_TARDE)  # falha transitória: cancela

    terceira = _planejar(banco, fake, vesper_id, MAIS_TARDE + timedelta(hours=1))

    assert terceira.lista_do_dia == ()
    assert terceira.nao_planejadas == (
        NaoPlanejada("pay_1", "cancelado_hoje", "D0/email"),
        NaoPlanejada("pay_1", "cancelado_hoje", "D0/whatsapp"),
    )


# Segurança, PR dos ids: o `planejar` só reconsulta ids que a sincronização acabou de validar.
ID_RUIM = fora_do_formato("pay_")["barra"]


def _id_interno(banco, asaas_id: str) -> int:
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text("SELECT id FROM cobrancas WHERE asaas_id = :a"), {"a": asaas_id}
        ).scalar_one()


def test_segunda_barreira_no_planejar(banco, vesper_id, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    # Desliga SÓ a validação da sincronização, como se ela falhasse: a reconsulta é a segunda barreira.
    monkeypatch.setattr("vesper_cobranca.asaas.modelos.id_de_cobranca_valido", lambda valor: True)
    fake = _fake(("pay_1", HOJE, "PENDING"), (ID_RUIM, HOJE, "PENDING"))

    relatorio = _planejar(banco, fake, vesper_id)

    interno = _id_interno(banco, ID_RUIM)
    assert relatorio.nao_planejadas == (
        NaoPlanejada(None, "id_fora_do_formato", f"cobranca_interna={interno}"),
    )
    assert {linha[0] for linha in _lista(relatorio)} == {"pay_1"}
    assert {linha[0] for linha in _lembretes(banco)} == {"pay_1"}
    assert relatorio.houve_falha is True
    assert consultas_de_cobranca(fake) == [b"/v3/payments/pay_1"]
    assert MARCADOR not in repr(relatorio)
    assert MARCADOR not in caplog.text and all(MARCADOR not in str(r.args) for r in caplog.records)


# Review Focus 1: uma linha antiga com id fora do formato e lembrete planejado para hoje. No
# `planejar` seguinte ela não entra no plano, o lembrete dela é cancelado e o id não é repetido.
def test_planejar_seguinte_cancela_o_lembrete_da_linha_antiga(banco, vesper_id, caplog):
    fake = _fake(("pay_1", HOJE, "PENDING"))
    _planejar(banco, fake, vesper_id)
    trocar_id_da_cobranca(banco, "pay_1", ID_RUIM)
    caplog.set_level(logging.DEBUG)

    relatorio = _planejar(banco, fake, vesper_id, MAIS_TARDE)

    assert [(linha[0], linha[4]) for linha in _lembretes(banco)] == [
        ("pay_1", "planejado"),
        ("pay_1", "planejado"),
        (ID_RUIM, "cancelado"),
        (ID_RUIM, "cancelado"),
    ]
    assert relatorio.cancelados == 2
    assert MARCADOR not in repr(relatorio)
    assert MARCADOR not in caplog.text and all(MARCADOR not in str(r.args) for r in caplog.records)
