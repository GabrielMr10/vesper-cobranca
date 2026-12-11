"""Comando `vesper-cobranca planejar` de ponta a ponta: saída, códigos de saída, CA3, CA5, CA7."""

import io
import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

import vesper_cobranca
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.ids_externos import CASOS, MARCADOR, fora_do_formato
from tests.integracao.id_no_banco import consultas_de_cobranca
from tests.textos_externos import LEGITIMOS, MALICIOSOS, linhas_com_barrado
from tests.fakes.ambiente import ambiente_de_teste, chave_falsa
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_FALHA_PARCIAL, CODIGO_OK, CODIGO_USO, main

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo


def _ambiente(url_banco: str, **extras: str) -> dict[str, str]:
    return ambiente_de_teste(url_banco, **extras)


def _rodar(url_banco: str, fake: FakeAsaas, argv=("planejar",), instante=AGORA, **ambiente):
    saida = io.StringIO()
    codigo = main(
        list(argv),
        ambiente=_ambiente(url_banco, **ambiente),
        relogio=RelogioFixo(instante),
        transporte=fake.transporte(),
        saida=saida,
    )
    return codigo, saida.getvalue()


def _fake(*cobrancas: tuple[str, date]) -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    for asaas_id, vencimento in cobrancas:
        fake.adicionar_cobranca(asaas_id, "cus_1", vencimento, valor="1234.50")
    return fake


def _lembretes(banco) -> list[tuple]:
    with banco.connect() as conexao:
        return [
            tuple(linha)
            for linha in conexao.execute(
                sa.text(
                    "SELECT c.asaas_id, l.etapa, l.canal, l.data_planejada, l.status "
                    "FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id ORDER BY 1, 2, 3"
                )
            )
        ]


def test_planejar_imprime_resumo_e_grava(banco, url_banco):
    fake = _fake(("pay_1", HOJE), ("pay_2", HOJE))

    def pagar_pay_2(asaas_id: str) -> None:
        if asaas_id == "pay_2":
            fake.alterar_cobranca("pay_2", status="RECEIVED")

    fake.ao_consultar_cobranca = pagar_pay_2
    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_OK
    assert saida.splitlines() == [
        "Lembretes planejados para 2026-03-10 (America/Sao_Paulo) — nada foi enviado",
        "pay_1 | Ana | R$ 1.234,50 | 2026-03-10 | D0 | email | novo",
        "pay_1 | Ana | R$ 1.234,50 | 2026-03-10 | D0 | whatsapp | novo",
        "",
        "Não planejadas",
        "pay_2 | paga_na_checagem | RECEIVED",
        "",
        "Resumo: 2 na lista, 2 novos, 0 cancelados, 1 não planejadas",
    ]
    assert _lembretes(banco) == [
        ("pay_1", "D0", "email", HOJE, "planejado"),
        ("pay_1", "D0", "whatsapp", HOJE, "planejado"),
    ]

    codigo, saida = _rodar(url_banco, fake)  # 2ª execução no mesmo dia
    assert codigo == CODIGO_OK
    assert "pay_1 | Ana | R$ 1.234,50 | 2026-03-10 | D0 | email | já existia" in saida.splitlines()
    assert saida.splitlines()[-1] == "Resumo: 2 na lista, 0 novos, 0 cancelados, 0 não planejadas"


def test_planejar_sem_nada_para_hoje(banco, url_banco):
    codigo, saida = _rodar(url_banco, _fake(("pay_1", date(2026, 3, 20))))
    assert codigo == CODIGO_OK
    assert saida.splitlines() == [
        "Lembretes planejados para 2026-03-10 (America/Sao_Paulo) — nada foi enviado",
        "(nenhum lembrete para hoje)",
        "",
        "Não planejadas",
        "(nenhuma)",
        "",
        "Resumo: 0 na lista, 0 novos, 0 cancelados, 0 não planejadas",
    ]


@pytest.mark.parametrize("argv", [["planejar", "--data", "2026-03-10"], ["planejar", "--dry-run"]])
def test_planejar_nao_aceita_data_nem_dry_run(banco, url_banco, argv):
    fake = _fake(("pay_1", HOJE))
    codigo, _ = _rodar(url_banco, fake, argv=argv)
    assert codigo == CODIGO_USO
    assert fake.requisicoes == []
    assert _lembretes(banco) == []


@pytest.mark.parametrize("argv", [[], ["outro"], ["planejar", "extra"]])
def test_sem_subcomando_da_uso(banco, url_banco, argv):
    fake = _fake(("pay_1", HOJE))
    codigo, _ = _rodar(url_banco, fake, argv=argv)
    assert codigo == CODIGO_USO
    assert fake.requisicoes == []


@pytest.mark.parametrize(
    ("instante", "planeja_d0"),
    [
        (datetime(2026, 3, 10, 23, 59, tzinfo=timezone.utc), True),  # 20:59 SP, dia 10
        (datetime(2026, 3, 11, 0, 0, tzinfo=timezone.utc), True),  # 21:00 SP, dia 10
        (datetime(2026, 3, 11, 2, 59, tzinfo=timezone.utc), True),  # 23:59 SP, dia 10
        (datetime(2026, 3, 11, 3, 0, tzinfo=timezone.utc), False),  # 00:00 SP, dia 11
    ],
)
def test_fronteira_do_fuso_de_ponta_a_ponta(banco, url_banco, instante, planeja_d0):
    codigo, saida = _rodar(url_banco, _fake(("pay_1", HOJE)), instante=instante)

    assert codigo == CODIGO_OK
    if planeja_d0:
        assert _lembretes(banco) == [
            ("pay_1", "D0", "email", date(2026, 3, 10), "planejado"),
            ("pay_1", "D0", "whatsapp", date(2026, 3, 10), "planejado"),
        ]
        assert saida.startswith("Lembretes planejados para 2026-03-10 ")
    else:
        assert _lembretes(banco) == []
        assert saida.startswith("Lembretes planejados para 2026-03-11 ")


@pytest.mark.parametrize("tipo", ["timeout", "http_500", "json_malformado", "http_401", "http_429"])
def test_falha_do_asaas_na_checagem_sai_com_3_e_registra_motivo(banco, url_banco, caplog, tipo):
    caplog.set_level(logging.INFO)
    fake = _fake(("pay_1", HOJE), ("pay_2", HOJE))
    fake.falhar("cobranca", tipo, cobranca_id="pay_2")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA_PARCIAL
    assert f"pay_2 | falha_na_consulta | {tipo}" in saida.splitlines()
    assert f"cobranca=pay_2 motivo=falha_na_consulta detalhe={tipo}" in caplog.text
    assert [l[0] for l in _lembretes(banco)] == ["pay_1", "pay_1"]


@pytest.mark.parametrize("tipo", ["timeout", "http_500", "json_malformado"])
def test_paginacao_parando_na_segunda_pagina_sai_com_1_e_nao_planeja_nada(
    banco, url_banco, caplog, tipo
):
    caplog.set_level(logging.INFO)
    fake = _fake(*[(f"pay_{i:03d}", HOJE) for i in range(101)])  # 2 páginas de 100
    fake.falhar("cobrancas", tipo, na_chamada=2)

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA
    assert saida.splitlines() == [f"Sincronização falhou (motivo={tipo}): nada foi planejado"]
    assert f"sincronizacao_falhou motivo={tipo}" in caplog.text
    assert _lembretes(banco) == []
    with banco.connect() as conexao:
        assert conexao.execute(sa.text("SELECT count(*) FROM cobrancas")).scalar_one() == 0


def test_status_desconhecido_sai_com_3(banco, url_banco):
    fake = _fake(("pay_ok", HOJE))
    fake.adicionar_cobranca("pay_x", "cus_1", HOJE, status="STATUS_NOVO")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA_PARCIAL
    assert "pay_x | status_desconhecido | STATUS_NOVO" in saida.splitlines()
    assert [l[0] for l in _lembretes(banco)] == ["pay_ok", "pay_ok"]


# Um banco que não existe: se o engine fosse criado e usado, o código seria 1, não 2.
BANCO_INEXISTENTE = "postgresql+psycopg://x:y@127.0.0.1:9/x"


def _evento_json(linha: str) -> dict | None:
    try:
        evento = json.loads(linha)
    except ValueError:
        return None
    return evento if isinstance(evento, dict) else None


def _mensagens_em_json(saida: str) -> list[str] | None:
    """Fora do sandbox a saída é JSON: as mensagens decodificadas, ou None se alguma linha não é."""
    eventos = [_evento_json(linha) for linha in saida.splitlines()]
    if not eventos or None in eventos:
        return None
    return [evento["mensagem"] for evento in eventos if evento["evento"] == "saida"]


@pytest.mark.parametrize(
    "extras, mensagem",
    [
        ({"VESPER_AMBIENTE": "PRODUCAO"}, "VESPER_AMBIENTE inválida"),
        ({"VESPER_AMBIENTE": ""}, "VESPER_AMBIENTE inválida"),
        ({"ASAAS_BASE_URL": "https://api-sandbox.asaas.com/v3"}, "ASAAS_BASE_URL não é aceita"),
        ({"ASAAS_BASE_URL": "https://api.asaas.com/v3"}, "ASAAS_BASE_URL não é aceita"),
        ({"VESPER_AMBIENTE": "producao"}, "ASAAS_API_KEY é de sandbox"),
        ({"ASAAS_API_KEY": chave_falsa("producao")}, "ASAAS_API_KEY é de producao"),
        ({"ASAAS_API_KEY": chave_falsa("formato_antigo")}, "formato antigo"),
    ],
    ids=["maiusculas", "vazio", "url-sandbox", "url-producao", "chave-de-sandbox-em-producao",
         "chave-de-producao-em-sandbox", "formato-antigo"],
)
def test_configuracao_invalida_nao_abre_rede_nem_banco(extras, mensagem):
    fake = _fake(("pay_1", HOJE))
    codigo, saida = _rodar(BANCO_INEXISTENTE, fake, **extras)
    assert codigo == CODIGO_USO
    if extras.get("VESPER_AMBIENTE", "sandbox") == "sandbox":
        assert mensagem in saida
    else:
        # Ambiente que não é o sandbox exato: a recusa também sai em JSON (falha fechada no formato).
        mensagens = _mensagens_em_json(saida)
        assert mensagens is not None, "a recusa fora do sandbox não saiu em JSON"
        assert any(mensagem in linha for linha in mensagens)
    assert fake.recebidas == []


def test_ambiente_ausente_sai_com_2():
    fake = _fake(("pay_1", HOJE))
    ambiente = _ambiente(BANCO_INEXISTENTE)
    del ambiente["VESPER_AMBIENTE"]
    saida = io.StringIO()
    codigo = main(["planejar"], ambiente=ambiente, transporte=fake.transporte(), saida=saida)
    assert codigo == CODIGO_USO
    mensagens = _mensagens_em_json(saida.getvalue())
    assert mensagens is not None, "a recusa sem ambiente não saiu em JSON"
    assert any("VESPER_AMBIENTE não definida" in linha for linha in mensagens)
    assert fake.recebidas == []


@pytest.mark.parametrize("variavel", ["VESPER_DATABASE_URL", "ASAAS_API_KEY"])
def test_configuracao_ausente_sai_com_2(banco, url_banco, variavel):
    fake = _fake(("pay_1", HOJE))
    ambiente = _ambiente(url_banco)
    del ambiente[variavel]
    saida = io.StringIO()
    codigo = main(["planejar"], ambiente=ambiente, transporte=fake.transporte(), saida=saida)
    assert codigo == CODIGO_USO
    assert variavel in saida.getvalue()
    assert fake.requisicoes == []


def test_sem_empresa_vesper_sai_com_2(sem_empresa_vesper, url_banco):
    fake = _fake(("pay_1", HOJE))
    codigo, saida = _rodar(url_banco, fake)
    assert codigo == CODIGO_USO
    assert "vesper" in saida
    assert fake.requisicoes == []


def test_banco_sem_migracao_sai_com_2(engine, url_banco):
    with engine.begin() as conexao:
        conexao.execute(sa.text("DROP SCHEMA IF EXISTS vazio_teste CASCADE"))
        conexao.execute(sa.text("CREATE SCHEMA vazio_teste"))
    try:
        url_vazia = f"{url_banco}?options=-csearch_path%3Dvazio_teste"
        fake = _fake(("pay_1", HOJE))
        codigo, saida = _rodar(url_vazia, fake)
        assert codigo == CODIGO_USO
        assert "migra" in saida
        assert fake.requisicoes == []
    finally:
        with engine.begin() as conexao:
            conexao.execute(sa.text("DROP SCHEMA vazio_teste CASCADE"))


def test_banco_indisponivel_sai_com_1_sem_vazar_a_senha(banco, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    fake = _fake(("pay_1", HOJE))
    url = "postgresql+psycopg://vesper:SENHA-CANARIO-9b1@127.0.0.1:9/vesper_teste"

    codigo, saida = _rodar(url, fake)

    assert codigo == CODIGO_FALHA
    assert "banco de dados indisponível" in saida.lower()
    capturado = capsys.readouterr()
    for texto in (saida, capturado.out, capturado.err, caplog.text):
        assert "SENHA-CANARIO-9b1" not in texto


@pytest.mark.parametrize("url", ["isto-nao-e-url", "mysql+naoexiste://u:SENHA-CANARIO@h/x"])
def test_url_do_banco_invalida_sai_com_2_sem_ecoar(banco, url):
    fake = _fake(("pay_1", HOJE))
    codigo, saida = _rodar(url, fake)
    assert codigo == CODIGO_USO
    assert "VESPER_DATABASE_URL" in saida
    assert "SENHA-CANARIO" not in saida
    assert fake.requisicoes == []


def test_registro_sujo_nao_derruba_a_execucao_nem_vaza_contato(banco, url_banco, capsys, caplog):
    # Revisão final I2: um cliente com NUL no nome e uma cobrança com valor absurdo.
    caplog.set_level(logging.DEBUG)
    fake = _fake(("pay_1", HOJE))
    fake.adicionar_cliente("cus_2", nome="Bia\x00 Souza", telefone="11955556666", email="bia@example.com")
    fake.adicionar_cobranca("pay_2", "cus_2", HOJE)
    fake.adicionar_cobranca("pay_3", "cus_1", HOJE, valor="1E+20")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA_PARCIAL
    assert [l[0] for l in _lembretes(banco)] == ["pay_1", "pay_1"]
    linhas = saida.splitlines()
    assert "cus_2 | registro_rejeitado | name contém caractere nulo" in linhas
    assert "pay_2 | registro_rejeitado | cliente_ausente" in linhas
    assert any(l.startswith("pay_3 | registro_rejeitado | value inválido") for l in linhas)
    capturado = capsys.readouterr()
    for texto in (saida, capturado.out, capturado.err, caplog.text):
        for contato in ("11955556666", "bia@example.com", "11911112222", "ana@example.com"):
            assert contato not in texto


def test_erro_inesperado_sai_com_1_sem_vazar_dados(banco, url_banco, capsys, caplog):
    caplog.set_level(logging.DEBUG)

    def explodir(request):
        raise RuntimeError("falha interna com ana@example.com")

    saida = io.StringIO()
    codigo = main(
        ["planejar"],
        ambiente=_ambiente(url_banco),
        relogio=RelogioFixo(AGORA),
        transporte=httpx.MockTransport(explodir),
        saida=saida,
    )

    assert codigo == CODIGO_FALHA
    assert saida.getvalue().splitlines() == ["Erro inesperado (RuntimeError): execução interrompida; nada foi enviado"]
    capturado = capsys.readouterr()
    for texto in (saida.getvalue(), capturado.out, capturado.err, caplog.text):
        assert "ana@example.com" not in texto
    # Onde (arquivo, linha, função do projeto), sem a mensagem da exceção.
    api_py = Path(vesper_cobranca.__file__).resolve().parent / "asaas" / "api.py"
    [linha] = [
        i
        for i, texto in enumerate(api_py.read_text(encoding="utf-8").splitlines(), start=1)
        if "resposta = self._http.get(caminho, params=parametros)" in texto
    ]
    assert [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.cli"] == [
        f"erro_inesperado tipo=RuntimeError arquivo=vesper_cobranca/asaas/api.py linha={linha} "
        "funcao=ApiAsaas._get"
    ]


# Segurança, PR A (CA1, CA4, M9): texto vindo de fora sai marcado com "?", nunca cru.
_MALICIOSOS = list(MALICIOSOS.values())


@pytest.mark.parametrize(("cru", "terminal", "log"), _MALICIOSOS, ids=list(MALICIOSOS))
def test_nome_externo_sai_marcado(banco, url_banco, cru, terminal, log):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome=cru, telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="1234.50")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_OK
    assert f"pay_1 | {terminal} | R$ 1.234,50 | {HOJE.isoformat()} | D0 | whatsapp | novo" in saida.split("\n")
    assert linhas_com_barrado(saida) == []


def test_espacos_de_fora_saem_como_um_espaco_comum(banco, url_banco):
    # A camada do valor (`_texto`) junta os espaços: o não separável, o duplo e o ideográfico
    # saem como um espaço comum, sem marcador.
    fake = FakeAsaas()
    fake.adicionar_cliente(
        "cus_1", nome="Ana\u00a0 Maria\u3000Souza", telefone="11911112222", email="ana@example.com"
    )
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="1234.50")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_OK
    linha = f"pay_1 | Ana Maria Souza | R$ 1.234,50 | {HOJE.isoformat()} | D0 | whatsapp | novo"
    assert linha in saida.split("\n")


# PR dos ids: o id malicioso vindo do Asaas é rejeitado pelo formato e não é repetido. A
# cobrança maliciosa é a única do teste, então qualquer `pay_` na saída seria eco. O saneamento
# do id que ainda chega ao terminal (linha antiga no banco) está em test_cli_envio.py.
@pytest.mark.parametrize(("cru", "terminal", "log"), _MALICIOSOS, ids=list(MALICIOSOS))
def test_id_fora_do_formato_do_asaas_nao_chega_ao_terminal(banco, url_banco, cru, terminal, log):
    fake = _fake(("pay_" + cru, HOJE))

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA_PARCIAL
    assert "- | registro_rejeitado | id fora do formato" in saida.split("\n")
    assert "pay_" not in saida
    assert linhas_com_barrado(saida) == []
    assert consultas_de_cobranca(fake) == []


# CA5 no terminal do `planejar`: o marcador do id recusado não aparece, nos três campos.
@pytest.mark.parametrize("campo", ["id_do_cliente", "id_da_cobranca", "customer"])
@pytest.mark.parametrize("caso", CASOS)
def test_id_com_marcador_nao_aparece_no_planejar(banco, url_banco, campo, caso):
    fake = _fake(("pay_1", HOJE))
    motivo = "contém caractere nulo" if caso == "nulo" else "fora do formato"
    if campo == "id_do_cliente":
        fake.adicionar_cliente(fora_do_formato("cus_")[caso])
        linha = f"- | registro_rejeitado | id {motivo}"
    elif campo == "id_da_cobranca":
        fake.adicionar_cobranca(fora_do_formato("pay_")[caso], "cus_1", HOJE)
        linha = f"- | registro_rejeitado | id {motivo}"
    else:
        fake.adicionar_cobranca("pay_2", fora_do_formato("cus_")[caso], HOJE)
        linha = f"pay_2 | registro_rejeitado | customer {motivo}"

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_FALHA_PARCIAL
    assert linha in saida.split("\n")
    assert MARCADOR not in saida
    assert consultas_de_cobranca(fake) == [b"/v3/payments/pay_1"]


@pytest.mark.parametrize("nome", LEGITIMOS)
def test_texto_legitimo_sai_igual(banco, url_banco, nome):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome=nome, telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="1234.50")

    codigo, saida = _rodar(url_banco, fake)

    assert codigo == CODIGO_OK
    assert f"pay_1 | {nome} | R$ 1.234,50 | {HOJE.isoformat()} | D0 | whatsapp | novo" in saida.split("\n")


# Segurança, PR dos ids: a segunda barreira no terminal do `planejar`. Com a validação da
# sincronização desligada, a reconsulta recusa o id, e a linha sai com o número interno.
def test_segunda_barreira_no_planejar_sai_sem_o_id(banco, url_banco, monkeypatch):
    monkeypatch.setattr("vesper_cobranca.asaas.modelos.id_de_cobranca_valido", lambda valor: True)
    id_ruim = fora_do_formato("pay_")["barra"]
    fake = _fake(("pay_1", HOJE), (id_ruim, HOJE))

    codigo, saida = _rodar(url_banco, fake)

    with banco.connect() as conexao:
        interno = conexao.execute(
            sa.text("SELECT id FROM cobrancas WHERE asaas_id = :a"), {"a": id_ruim}
        ).scalar_one()
    assert codigo == CODIGO_FALHA_PARCIAL
    assert f"- | id_fora_do_formato | cobranca_interna={interno}" in saida.split("\n")
    assert MARCADOR not in saida
    assert consultas_de_cobranca(fake) == [b"/v3/payments/pay_1"]
