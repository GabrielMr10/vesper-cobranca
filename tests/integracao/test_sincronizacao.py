"""Sincronização só-leitura com o Asaas: tudo ou nada, sem tocar opt-out nem outra empresa."""

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.ids_externos import CASOS, MARCADOR, fora_do_formato
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.sincronizacao import FalhaSincronizacao, sincronizar

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)
DEPOIS = AGORA + timedelta(hours=1)


def _api(fake: FakeAsaas) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=fake.transporte())


def _linhas(banco, sql: str, **parametros):
    with banco.connect() as conexao:
        return [dict(linha._mapping) for linha in conexao.execute(sa.text(sql), parametros)]


def _contar(banco, tabela: str) -> int:
    with banco.connect() as conexao:
        return conexao.execute(sa.text(f"SELECT count(*) FROM {tabela}")).scalar_one()


def _fake_basico() -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    return fake


def test_sincroniza_clientes_e_cobrancas_da_janela(banco, vesper_id):
    fake = _fake_basico()
    for deslocamento in range(-4, 5):  # 06/03 .. 14/03
        dia = HOJE + timedelta(days=deslocamento)
        fake.adicionar_cobranca(f"pay_{dia.day:02d}", "cus_1", dia, valor="129.90")

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    esperados = tuple(f"pay_{d:02d}" for d in range(7, 14))  # 07/03 .. 13/03
    assert resultado.ids_cobrancas == esperados
    assert resultado.rejeitados == ()
    assert resultado.desconhecidos == ()
    cobrancas = _linhas(banco, "SELECT * FROM cobrancas ORDER BY asaas_id")
    assert tuple(c["asaas_id"] for c in cobrancas) == esperados
    clientes = _linhas(banco, "SELECT * FROM clientes")
    assert len(clientes) == 1
    cliente = clientes[0]
    assert (cliente["empresa_id"], cliente["asaas_id"], cliente["nome"]) == (vesper_id, "cus_1", "Ana")
    assert (cliente["telefone"], cliente["email"]) == ("11911112222", "ana@example.com")
    assert (cliente["optout_whatsapp"], cliente["optout_email"]) == (False, False)
    primeira = cobrancas[0]
    assert primeira["empresa_id"] == vesper_id
    assert primeira["cliente_id"] == cliente["id"]
    assert primeira["valor_centavos"] == 12990
    assert primeira["vencimento"] == date(2026, 3, 7)
    assert primeira["status_asaas"] == "PENDING"
    assert primeira["status_interno"] == "em_aberto"
    assert primeira["atualizado_em"] == AGORA


def test_resync_atualiza_sem_duplicar(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    fake.alterar_cobranca("pay_1", status="RECEIVED", value=Decimal("150.00"))
    fake.adicionar_cliente("cus_1", nome="Ana Souza", telefone=None, email="ana.souza@example.com")
    sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    assert _contar(banco, "clientes") == 1
    assert _contar(banco, "cobrancas") == 1
    [cobranca] = _linhas(banco, "SELECT * FROM cobrancas")
    assert (cobranca["status_asaas"], cobranca["status_interno"]) == ("RECEIVED", "paga")
    assert cobranca["valor_centavos"] == 15000
    assert cobranca["atualizado_em"] == DEPOIS
    [cliente] = _linhas(banco, "SELECT * FROM clientes")
    assert (cliente["nome"], cliente["telefone"], cliente["email"]) == (
        "Ana Souza",
        None,
        "ana.souza@example.com",
    )
    assert cliente["atualizado_em"] == DEPOIS


def test_resync_nao_sobrescreve_optout(banco, vesper_id):
    fake = _fake_basico()
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET optout_whatsapp = true, optout_email = true"))

    sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    [cliente] = _linhas(banco, "SELECT optout_whatsapp, optout_email FROM clientes")
    assert (cliente["optout_whatsapp"], cliente["optout_email"]) == (True, True)


def test_resync_nao_sobrescreve_autorizacao_whatsapp(banco, vesper_id):
    # CA1 do incremento 2 e CA7 do 2.1: a autorização (flag, número e data) só muda pelos comandos
    # autorizar/revogar, nem quando a sincronização muda o telefone.
    fake = _fake_basico()
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "UPDATE clientes SET autorizado_whatsapp = true, "
                "autorizado_whatsapp_telefone = '+5511999990000', autorizado_whatsapp_em = :t"
            ),
            {"t": AGORA},
        )
    fake.adicionar_cliente("cus_1", nome="Ana Maria", telefone="11933334444", email="ana@example.com")

    sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    [cliente] = _linhas(
        banco,
        "SELECT nome, telefone, autorizado_whatsapp, autorizado_whatsapp_telefone, "
        "autorizado_whatsapp_em FROM clientes",
    )
    assert (cliente["nome"], cliente["telefone"]) == ("Ana Maria", "11933334444")
    assert (
        cliente["autorizado_whatsapp"],
        cliente["autorizado_whatsapp_telefone"],
        cliente["autorizado_whatsapp_em"],
    ) == (True, "+5511999990000", AGORA)


def test_cliente_novo_nasce_nao_autorizado(banco, vesper_id):
    sincronizar(banco, _api(_fake_basico()), vesper_id, HOJE, AGORA)
    [cliente] = _linhas(
        banco,
        "SELECT autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em FROM clientes",
    )
    assert tuple(cliente.values()) == (False, None, None)



def test_resync_nao_sobrescreve_autorizacao_de_email(banco, vesper_id):
    # E-mail falso, item 2: a autorização de e-mail (flag, endereço e data) só muda pelos comandos
    # autorizar-email/revogar-email, nem quando a sincronização muda o e-mail.
    fake = _fake_basico()
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "UPDATE clientes SET autorizado_email = true, "
                "autorizado_email_endereco = 'ana@example.com', autorizado_email_em = :t"
            ),
            {"t": AGORA},
        )
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="outro@example.com")

    sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    [cliente] = _linhas(
        banco,
        "SELECT email, autorizado_email, autorizado_email_endereco, autorizado_email_em FROM clientes",
    )
    assert tuple(cliente.values()) == ("outro@example.com", True, "ana@example.com", AGORA)


def test_cliente_novo_nasce_sem_autorizacao_de_email(banco, vesper_id):
    sincronizar(banco, _api(_fake_basico()), vesper_id, HOJE, AGORA)
    [cliente] = _linhas(
        banco, "SELECT autorizado_email, autorizado_email_endereco, autorizado_email_em FROM clientes"
    )
    assert tuple(cliente.values()) == (False, None, None)


@pytest.mark.parametrize("tipo", ["timeout", "http_500", "json_malformado"])
def test_falha_no_meio_da_paginacao_nao_grava_nada(banco, vesper_id, tipo):
    fake = _fake_basico()
    for i in range(150):
        fake.adicionar_cobranca(f"pay_{i:03d}", "cus_1", HOJE)
    fake.falhar("cobrancas", tipo, na_chamada=2)

    with pytest.raises(FalhaSincronizacao) as erro:
        sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    assert erro.value.motivo == tipo
    assert _contar(banco, "clientes") == 0
    assert _contar(banco, "cobrancas") == 0


def test_falha_na_listagem_de_clientes_nao_grava_nada(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.falhar("clientes", "http_500")
    with pytest.raises(FalhaSincronizacao):
        sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    assert _contar(banco, "clientes") == 0
    assert _contar(banco, "cobrancas") == 0


def test_falha_numa_resync_preserva_o_conteudo_anterior(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    antes = _linhas(banco, "SELECT * FROM cobrancas")

    fake.alterar_cobranca("pay_1", status="RECEIVED")
    fake.falhar("cobrancas", "timeout", na_chamada=2)  # 2ª listagem de cobranças = 2ª sync
    with pytest.raises(FalhaSincronizacao):
        sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    assert _linhas(banco, "SELECT * FROM cobrancas") == antes


def test_status_desconhecido_grava_bloqueada_e_reporta(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_ok", "cus_1", HOJE)
    fake.adicionar_cobranca("pay_x", "cus_1", HOJE, status="STATUS_NOVO")
    fake.adicionar_cobranca("pay_sem", "cus_1", HOJE, status=None)

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    assert resultado.desconhecidos == ("pay_sem", "pay_x")
    status = {c["asaas_id"]: c["status_interno"] for c in _linhas(banco, "SELECT * FROM cobrancas")}
    assert status == {"pay_ok": "em_aberto", "pay_x": "bloqueada", "pay_sem": "bloqueada"}


def test_cobranca_de_cliente_ausente_e_rejeitada(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_ok", "cus_1", HOJE)
    fake.adicionar_cobranca("pay_orfa", "cus_fantasma", HOJE)

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    assert resultado.ids_cobrancas == ("pay_ok",)
    assert [(r.asaas_id, r.motivo) for r in resultado.rejeitados] == [("pay_orfa", "cliente_ausente")]
    assert [c["asaas_id"] for c in _linhas(banco, "SELECT asaas_id FROM cobrancas")] == ["pay_ok"]


def test_registro_invalido_e_rejeitado_e_o_resto_e_gravado(banco, vesper_id):
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_ok", "cus_1", HOJE)
    fake.adicionar_cobranca("pay_ruim", "cus_1", HOJE, valor="1.005")

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    assert resultado.ids_cobrancas == ("pay_ok",)
    assert [r.asaas_id for r in resultado.rejeitados] == ["pay_ruim"]
    assert _contar(banco, "cobrancas") == 1


def test_sincronizacao_nao_toca_dados_de_outra_empresa(banco, vesper_id, outra_empresa_id):
    with banco.begin() as conexao:
        cliente_outra = conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, optout_email, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Cliente da Outra', true, :t) RETURNING id"
            ),
            {"e": outra_empresa_id, "t": AGORA - timedelta(days=30)},
        ).scalar_one()
        conexao.execute(
            sa.text(
                "INSERT INTO cobrancas (empresa_id, asaas_id, cliente_id, valor_centavos, vencimento, "
                "status_asaas, status_interno, atualizado_em) "
                "VALUES (:e, 'pay_1', :c, 777, :v, 'OVERDUE', 'vencida', :t)"
            ),
            {"e": outra_empresa_id, "c": cliente_outra, "v": date(2026, 1, 1), "t": AGORA - timedelta(days=30)},
        )
    da_outra_antes = _linhas(
        banco,
        "SELECT * FROM clientes c JOIN cobrancas b ON b.cliente_id = c.id WHERE c.empresa_id = :e",
        e=outra_empresa_id,
    )

    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="100.00")
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    da_outra_depois = _linhas(
        banco,
        "SELECT * FROM clientes c JOIN cobrancas b ON b.cliente_id = c.id WHERE c.empresa_id = :e",
        e=outra_empresa_id,
    )
    assert da_outra_depois == da_outra_antes
    [da_vesper] = _linhas(
        banco,
        "SELECT b.valor_centavos, c.nome, c.empresa_id AS empresa_cliente FROM cobrancas b "
        "JOIN clientes c ON c.id = b.cliente_id WHERE b.empresa_id = :e",
        e=vesper_id,
    )
    assert da_vesper == {"valor_centavos": 10000, "nome": "Ana", "empresa_cliente": vesper_id}


def test_cliente_ja_sincronizado_que_sumiu_da_listagem_rejeita_a_cobranca(banco, vesper_id):
    # Revisão final I1: o cliente é resolvido pela listagem de AGORA, não pelo que ficou no banco.
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)
    fake.remover_cliente("cus_1")

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, DEPOIS)

    assert resultado.ids_cobrancas == ()
    assert [(r.asaas_id, r.motivo) for r in resultado.rejeitados] == [("pay_1", "cliente_ausente")]


# Segurança, PR dos ids (CA1): id fora do formato não entra no banco, e o valor não é repetido.
def _ids_da_tabela(banco, tabela: str) -> list[str]:
    return [linha["asaas_id"] for linha in _linhas(banco, f"SELECT asaas_id FROM {tabela} ORDER BY asaas_id")]


def _sem_o_marcador_no_log(caplog) -> bool:
    return MARCADOR not in caplog.text and all(MARCADOR not in str(r.args) for r in caplog.records)


@pytest.mark.parametrize("tipo", ["cobranca", "cliente"])
@pytest.mark.parametrize("caso", CASOS)
def test_id_fora_do_formato_nao_entra_no_banco(banco, vesper_id, caplog, tipo, caso):
    caplog.set_level(logging.DEBUG)
    fake = _fake_basico()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    if tipo == "cobranca":
        fake.adicionar_cobranca(fora_do_formato("pay_")[caso], "cus_1", HOJE)
        tabela = "cobrancas"
    else:
        fake.adicionar_cliente(fora_do_formato("cus_")[caso])
        tabela = "clientes"
    mensagem = "id contém caractere nulo" if caso == "nulo" else "id fora do formato"

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    # A lista, e não a contagem: no vermelho ela mostra o id que entrou.
    assert [i for i in _ids_da_tabela(banco, tabela) if MARCADOR in i] == []
    assert (_ids_da_tabela(banco, "clientes"), _ids_da_tabela(banco, "cobrancas")) == (["cus_1"], ["pay_1"])
    assert [(r.asaas_id, r.motivo) for r in resultado.rejeitados] == [(None, mensagem)]
    assert _sem_o_marcador_no_log(caplog)


# Review Focus 5: o cliente é rejeitado sem id, e a cobrança dele cai pelo `customer`, com o id dela.
def test_cliente_com_id_ruim_e_a_cobranca_dele(banco, vesper_id, caplog):
    caplog.set_level(logging.DEBUG)
    cliente_ruim = fora_do_formato("cus_")["barra"]
    fake = FakeAsaas()
    fake.adicionar_cliente(cliente_ruim)
    fake.adicionar_cobranca("pay_1", cliente_ruim, HOJE)

    resultado = sincronizar(banco, _api(fake), vesper_id, HOJE, AGORA)

    assert [(r.asaas_id, r.motivo) for r in resultado.rejeitados] == [
        (None, "id fora do formato"),
        ("pay_1", "customer fora do formato"),
    ]
    assert (_contar(banco, "clientes"), _contar(banco, "cobrancas")) == (0, 0)
    assert _sem_o_marcador_no_log(caplog)
