"""Leitor HTTP do Asaas: só GET, paginação completa, falhas tipadas (CA7 na camada de rede)."""

from datetime import date, timedelta

import httpx
import pytest

from tests.fakes.asaas_fake import FakeAsaas
from tests.ids_externos import (
    CASOS,
    COBRANCAS_ACEITAS,
    MARCADOR,
    NAO_TEXTO,
    NAO_TEXTO_IDS,
    SEGMENTOS,
    fora_do_formato,
)
from vesper_cobranca.asaas.api import ApiAsaas, segmento_de_caminho
from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas, IdForaDoFormato
from vesper_cobranca.asaas.modelos import ClienteAsaas, CobrancaAsaas, Rejeitado
from vesper_cobranca.config import URL_SANDBOX, ConfiguracaoInvalida, Segredo

CANARIO = "CANARIO-chave-asaas-7f3e"
HOJE = date(2026, 3, 10)
DE, ATE = HOJE - timedelta(days=3), HOJE + timedelta(days=3)


def _api(fake: FakeAsaas, **opcoes) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=fake.transporte(), **opcoes)


def _fake_com_cobrancas(quantidade: int) -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    for i in range(quantidade):
        fake.adicionar_cobranca(f"pay_{i:04d}", "cus_1", HOJE)
    return fake


def _listagens(fake: FakeAsaas, caminho: str):
    return [r for r in fake.requisicoes if r.url.path == caminho]


def test_paginacao_completa_de_cobrancas():
    fake = _fake_com_cobrancas(250)
    fake.adicionar_cobranca("pay_fora_antes", "cus_1", DE - timedelta(days=1))
    fake.adicionar_cobranca("pay_fora_depois", "cus_1", ATE + timedelta(days=1))

    listagem = _api(fake).listar_cobrancas(DE, ATE)

    assert [c.asaas_id for c in listagem.itens] == [f"pay_{i:04d}" for i in range(250)]
    assert listagem.rejeitados == ()
    pedidos = _listagens(fake, "/v3/payments")
    assert [r.url.params["offset"] for r in pedidos] == ["0", "100", "200"]
    assert {r.url.params["limit"] for r in pedidos} == {"100"}
    assert {r.url.params["dueDate[ge]"] for r in pedidos} == {"2026-03-07"}
    assert {r.url.params["dueDate[le]"] for r in pedidos} == {"2026-03-13"}


def test_paginacao_completa_de_clientes():
    fake = FakeAsaas()
    for i in range(101):
        fake.adicionar_cliente(f"cus_{i:04d}", nome=f"Cliente {i}")

    listagem = _api(fake).listar_clientes()

    assert len(listagem.itens) == 101
    assert listagem.itens[0] == ClienteAsaas("cus_0000", "Cliente 0", "11999990000", "cliente@example.com")
    assert [r.url.params["offset"] for r in _listagens(fake, "/v3/customers")] == ["0", "100"]


def test_tamanho_de_pagina_configuravel():
    fake = _fake_com_cobrancas(5)
    listagem = _api(fake, tamanho_pagina=2).listar_cobrancas(DE, ATE)
    assert len(listagem.itens) == 5
    assert [r.url.params["offset"] for r in _listagens(fake, "/v3/payments")] == ["0", "2", "4"]


def test_registro_invalido_vira_rejeitado_e_o_resto_segue():
    fake = _fake_com_cobrancas(3)
    fake.alterar_cobranca("pay_0001", value="10.00")

    listagem = _api(fake).listar_cobrancas(DE, ATE)

    assert [c.asaas_id for c in listagem.itens] == ["pay_0000", "pay_0002"]
    assert len(listagem.rejeitados) == 1
    assert listagem.rejeitados[0].asaas_id == "pay_0001"
    assert "value" in listagem.rejeitados[0].motivo


def test_registro_repetido_entre_paginas_nao_duplica():
    # Uma cobrança nova entra antes da 2ª página: o deslocamento faz o último item da
    # 1ª página reaparecer no início da 2ª.
    fake = _fake_com_cobrancas(4)

    def inserir_antes_da_segunda_pagina(rota, chamada):
        if rota == "cobrancas" and chamada == 2:
            fake.adicionar_cobranca("pay_000", "cus_1", HOJE)  # ordena antes de pay_0000

    fake.ao_listar = inserir_antes_da_segunda_pagina
    listagem = _api(fake, tamanho_pagina=2).listar_cobrancas(DE, ATE)

    ids = [c.asaas_id for c in listagem.itens]
    assert len(ids) == len(set(ids))
    assert ids == ["pay_0000", "pay_0001", "pay_0002", "pay_0003"]


@pytest.mark.parametrize("rota", ["cobrancas", "clientes"])
def test_hasmore_sem_dados_e_paginacao_inconsistente(rota):
    fake = _fake_com_cobrancas(1)
    fake.falhar(rota, "hasmore_sem_dados")
    api = _api(fake)
    with pytest.raises(FalhaAsaas) as erro:
        api.listar_cobrancas(DE, ATE) if rota == "cobrancas" else api.listar_clientes()
    assert erro.value.motivo == "paginacao_inconsistente"


def test_envelope_sem_data_e_resposta_invalida():
    fake = _fake_com_cobrancas(1)
    fake.falhar("cobrancas", "envelope_invalido")
    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).listar_cobrancas(DE, ATE)
    assert erro.value.motivo == "resposta_invalida"


@pytest.mark.parametrize("pagina", [1, 2])
@pytest.mark.parametrize("tipo", ["timeout", "http_500", "json_malformado", "erro_de_rede"])
def test_falha_em_qualquer_pagina_interrompe_a_listagem(tipo, pagina):
    fake = _fake_com_cobrancas(150)
    fake.falhar("cobrancas", tipo, na_chamada=pagina)
    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).listar_cobrancas(DE, ATE)
    assert erro.value.motivo == tipo


def test_falha_na_listagem_de_clientes():
    fake = FakeAsaas()
    for i in range(150):
        fake.adicionar_cliente(f"cus_{i:04d}")
    fake.falhar("clientes", "http_500", na_chamada=2)
    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).listar_clientes()
    assert erro.value.motivo == "http_500"


def test_obter_cobranca_valida():
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", date(2026, 3, 13), status="OVERDUE", valor="129.90")
    assert _api(fake).obter_cobranca("pay_1") == CobrancaAsaas(
        asaas_id="pay_1",
        cliente_asaas_id="cus_1",
        valor_centavos=12990,
        vencimento=date(2026, 3, 13),
        status_asaas="OVERDUE",
        apagada=False,
        link_fatura="https://sandbox.asaas.com/i/exemplo",  # invoiceUrl do modelo cobranca.json
    )
    assert [r.url.path for r in fake.requisicoes] == ["/v3/payments/pay_1"]


@pytest.mark.parametrize(
    "tipo", ["timeout", "erro_de_rede", "http_500", "http_401", "http_429", "json_malformado"]
)
def test_obter_cobranca_falhas(tipo):
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.falhar("cobranca", tipo, cobranca_id="pay_1")
    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).obter_cobranca("pay_1")
    assert erro.value.motivo == tipo
    assert not isinstance(erro.value, CobrancaNaoEncontrada)


def test_obter_cobranca_404_levanta_nao_encontrada():
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.remover_cobranca("pay_1")
    with pytest.raises(CobrancaNaoEncontrada) as erro:
        _api(fake).obter_cobranca("pay_1")
    assert erro.value.motivo == "http_404"


def test_obter_cobranca_apagada_vem_com_apagada_true():
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, apagada=True)
    assert _api(fake).obter_cobranca("pay_1").apagada is True


def test_obter_cobranca_com_registro_invalido_e_resposta_invalida():
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.alterar_cobranca("pay_1", dueDate="13/03/2026")
    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).obter_cobranca("pay_1")
    assert erro.value.motivo == "resposta_invalida"


def test_so_faz_get_com_headers_certos():
    fake = _fake_com_cobrancas(2)
    api = _api(fake)
    api.listar_clientes()
    api.listar_cobrancas(DE, ATE)
    api.obter_cobranca("pay_0000")

    assert len(fake.requisicoes) == 3
    for requisicao in fake.requisicoes:
        assert requisicao.method == "GET"
        assert requisicao.url.host == "api-sandbox.asaas.com"
        assert requisicao.headers["access_token"] == CANARIO
        assert requisicao.headers["User-Agent"] == "vesper-cobranca/0.1"
        assert CANARIO not in str(requisicao.url)


@pytest.mark.parametrize(
    "url",
    [
        "https://api-sandbox.asaas.com/v2",
        "http://api-sandbox.asaas.com/v3",
        "https://api.asaas.com/v2",
        "http://api.asaas.com/v3",
        "https://www.asaas.com/api/v3",
        "https://api.asaas.com.evil.example/v3",
    ],
)
def test_api_recusa_url_que_nao_e_do_asaas(url):
    with pytest.raises(ConfiguracaoInvalida):
        ApiAsaas(url, Segredo(CANARIO), transporte=FakeAsaas().transporte())


def test_api_aceita_a_url_de_producao_e_fala_com_o_host_dela():
    # A URL vem da constante do ambiente (config.URL_DO_ASAAS); só as duas são aceitas.
    fake = _fake_com_cobrancas(1)
    ApiAsaas("https://api.asaas.com/v3", Segredo(CANARIO), transporte=fake.transporte()).listar_clientes()
    assert [(r.url.host, r.url.path) for r in fake.requisicoes] == [("api.asaas.com", "/v3/customers")]


@pytest.mark.parametrize("tamanho", [0, 101])
def test_tamanho_de_pagina_fora_do_limite_do_asaas(tamanho):
    with pytest.raises(ValueError):
        ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=FakeAsaas().transporte(), tamanho_pagina=tamanho)


def test_servidor_que_ignora_offset_nao_vira_laco_infinito():
    # Revisão final I3: hasMore=true repetindo a mesma página para sempre.
    import httpx

    chamadas: list[str] = []

    def mesma_pagina(request: httpx.Request) -> httpx.Response:
        chamadas.append(request.url.params.get("offset"))
        if len(chamadas) > 20:
            raise AssertionError("laço infinito na paginação")
        corpo = {
            "object": "list", "hasMore": True, "totalCount": 999, "limit": 2, "offset": 0,
            "data": [{"object": "customer", "id": "cus_1", "name": "Ana"},
                     {"object": "customer", "id": "cus_2", "name": "Bia"}],
        }
        return httpx.Response(200, json=corpo)

    api = ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=httpx.MockTransport(mesma_pagina), tamanho_pagina=2)
    with pytest.raises(FalhaAsaas) as erro:
        api.listar_clientes()
    assert erro.value.motivo == "paginacao_inconsistente"
    assert chamadas == ["0", "2"]


# Segurança, PR dos ids: o `Rejeitado` só leva um id que está no formato. O valor recusado não
# aparece em lugar nenhum da listagem.
def _mensagem_do_formato(campo: str, caso: str) -> str:
    return f"{campo} contém caractere nulo" if caso == "nulo" else f"{campo} fora do formato"


@pytest.mark.parametrize("tipo", ["cobranca", "cliente"])
@pytest.mark.parametrize("caso", CASOS)
def test_id_fora_do_formato_vira_rejeitado_sem_o_id(tipo, caso):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    if tipo == "cobranca":
        fake.adicionar_cobranca(fora_do_formato("pay_")[caso], "cus_1", HOJE)
        listagem = _api(fake).listar_cobrancas(DE, ATE)
        bons = ["pay_1"]
    else:
        fake.adicionar_cliente(fora_do_formato("cus_")[caso])
        listagem = _api(fake).listar_clientes()
        bons = ["cus_1"]

    assert listagem.rejeitados == (Rejeitado(None, _mensagem_do_formato("id", caso)),)
    assert [item.asaas_id for item in listagem.itens] == bons
    assert MARCADOR not in repr(listagem)


@pytest.mark.parametrize("caso", CASOS)
def test_customer_fora_do_formato_rejeita_a_cobranca_com_o_id_dela(caso):
    fake = FakeAsaas()
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.adicionar_cobranca("pay_2", fora_do_formato("cus_")[caso], HOJE)

    listagem = _api(fake).listar_cobrancas(DE, ATE)

    assert listagem.rejeitados == (Rejeitado("pay_2", _mensagem_do_formato("customer", caso)),)
    assert [item.asaas_id for item in listagem.itens] == ["pay_1"]
    assert MARCADOR not in repr(listagem)


def _api_com_uma_pagina(*registros) -> ApiAsaas:
    """Uma página fixa, sem o fake: ele não guarda um registro cujo `id` não é texto."""
    corpo = {"object": "list", "hasMore": False, "totalCount": len(registros), "limit": 100, "offset": 0,
             "data": list(registros)}
    transporte = httpx.MockTransport(lambda _requisicao: httpx.Response(200, json=corpo))
    return ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=transporte)


@pytest.mark.parametrize("valor", NAO_TEXTO, ids=NAO_TEXTO_IDS)
def test_id_que_nao_e_texto_continua_rejeitado_sem_id(valor):
    cobranca = {"id": valor, "customer": "cus_1", "value": 100, "dueDate": HOJE.isoformat(), "status": "PENDING"}
    cliente = {"id": valor, "name": "Ana"}

    assert _api_com_uma_pagina(cobranca).listar_cobrancas(DE, ATE).rejeitados == (
        Rejeitado(None, "id ausente ou inválido"),
    )
    assert _api_com_uma_pagina(cliente).listar_clientes().rejeitados == (
        Rejeitado(None, "id ausente ou inválido"),
    )


def test_registro_invalido_por_outro_campo_continua_com_o_id():
    cobranca = {"id": "pay_1", "customer": "cus_1", "value": "abc", "dueDate": HOJE.isoformat()}

    [rejeitado] = _api_com_uma_pagina(cobranca).listar_cobrancas(DE, ATE).rejeitados

    assert rejeitado.asaas_id == "pay_1"


# Review Focus 4: uma página inteira de ids ruins com hasMore=true não é "paginação que não avança".
def test_pagina_so_de_ids_ruins_nao_interrompe_a_paginacao():
    fake = FakeAsaas()
    ruins = fora_do_formato("pay_")
    fake.adicionar_cobranca(ruins["barra"], "cus_1", HOJE)
    fake.adicionar_cobranca(ruins["hifen"], "cus_1", HOJE)
    fake.adicionar_cobranca("pay_zz", "cus_1", HOJE)  # o fake ordena pelo id: fica na segunda página

    listagem = _api(fake, tamanho_pagina=2).listar_cobrancas(DE, ATE)

    assert [r.url.params["offset"] for r in _listagens(fake, "/v3/payments")] == ["0", "2"]
    assert [c.asaas_id for c in listagem.itens] == ["pay_zz"]
    assert listagem.rejeitados == (Rejeitado(None, "id fora do formato"),) * 2


# Segurança, PR dos ids (CA2): a reconsulta confere o id antes de montar a URL.
def _api_que_anota() -> tuple[ApiAsaas, list[httpx.Request]]:
    """Uma `ApiAsaas` sobre um transporte que guarda TODA requisição e responde 404.

    O `FakeAsaas` não serve para contar zero requisições por `requisicoes`: ele só guarda ali as
    de rota conhecida, e um id com `/` cairia fora dela.
    """
    vistas: list[httpx.Request] = []

    def responder(requisicao: httpx.Request) -> httpx.Response:
        vistas.append(requisicao)
        return httpx.Response(404, json={"errors": [{"code": "not_found", "description": "simulado"}]})

    return ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=httpx.MockTransport(responder)), vistas


_IDS_RECUSADOS = [
    *(pytest.param(valor, id=caso) for caso, valor in fora_do_formato("pay_").items()),
    pytest.param("pay_", id="so_o_prefixo"),
    pytest.param("", id="vazio"),
    pytest.param(".", id="um_ponto"),
    pytest.param("..", id="dois_pontos"),
    *(pytest.param(valor, id=nome) for valor, nome in zip(NAO_TEXTO, NAO_TEXTO_IDS, strict=True)),
]


@pytest.mark.parametrize("valor", _IDS_RECUSADOS)
def test_obter_cobranca_com_id_fora_do_formato_nao_faz_requisicao(valor):
    api, vistas = _api_que_anota()

    with pytest.raises(FalhaAsaas) as erro:
        api.obter_cobranca(valor)

    # Primeiro as requisições: se alguma saiu, o vermelho mostra o caminho dela.
    assert [r.url.raw_path for r in vistas] == []
    assert erro.value.motivo == "id_fora_do_formato"
    assert isinstance(erro.value, IdForaDoFormato)
    assert MARCADOR not in str(erro.value) + repr(erro.value) + repr(erro.value.args)


@pytest.mark.parametrize("valor", COBRANCAS_ACEITAS)
def test_obter_cobranca_com_id_conhecido_pede_o_caminho_exato(valor):
    api, vistas = _api_que_anota()

    with pytest.raises(CobrancaNaoEncontrada):
        api.obter_cobranca(valor)

    assert [r.url.raw_path for r in vistas] == [b"/v3/payments/" + valor.encode("ascii")]


# Review Focus 2: a resposta da reconsulta também passa pelo formato.
@pytest.mark.parametrize("campo, prefixo", [("id", "pay_"), ("customer", "cus_")], ids=["id", "customer"])
def test_resposta_com_id_ou_customer_fora_do_formato_e_resposta_invalida(campo, prefixo):
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.alterar_cobranca("pay_1", **{campo: fora_do_formato(prefixo)["barra"]})

    with pytest.raises(FalhaAsaas) as erro:
        _api(fake).obter_cobranca("pay_1")

    assert erro.value.motivo == "resposta_invalida"
    assert MARCADOR not in str(erro.value) + repr(erro.value) + repr(erro.value.args)


# Segurança, PR dos ids (CA3): a segunda camada. O id entra na URL codificado como segmento de
# caminho, mesmo já validado.
def test_os_segmentos_medidos_cobrem_os_mesmos_casos():
    assert tuple(SEGMENTOS) == CASOS


@pytest.mark.parametrize("caso", CASOS)
def test_segmento_de_caminho(caso):
    assert segmento_de_caminho(fora_do_formato("pay_")[caso]) == SEGMENTOS[caso]


# O `quote` não mexe em ponto, e o httpx resolve o segmento: vazio, `.` e `..` sairiam como
# `/v3/payments/`, `/v3/payments` e `/v3`. E um surrogate isolado não tem UTF-8.
@pytest.mark.parametrize(
    "valor", ["", ".", "..", "pay_\ud800"], ids=["vazio", "um_ponto", "dois_pontos", "surrogate_isolado"]
)
def test_segmento_de_caminho_recusa_o_que_a_codificacao_nao_segura(valor):
    with pytest.raises(IdForaDoFormato) as erro:
        segmento_de_caminho(valor)

    assert erro.value.motivo == "id_fora_do_formato"
    # Nenhuma exceção encadeada à vista: o UnicodeEncodeError carrega o valor recusado.
    assert erro.value.__cause__ is None
    assert erro.value.__context__ is None or erro.value.__suppress_context__ is True


def _sem_a_validacao(monkeypatch) -> None:
    """Desliga SÓ a primeira camada: todo id válido só tem caracteres que o `quote` não muda, então
    pela API pública a codificação não teria prova própria."""
    monkeypatch.setattr("vesper_cobranca.asaas.api.id_de_cobranca_valido", lambda valor: True)


@pytest.mark.parametrize("caso", CASOS)
def test_codificacao_segura_o_id_mesmo_sem_a_validacao(monkeypatch, caso):
    _sem_a_validacao(monkeypatch)
    api, vistas = _api_que_anota()

    with pytest.raises(FalhaAsaas):
        api.obter_cobranca(fora_do_formato("pay_")[caso])

    # raw_path, e não path: o path vem decodificado.
    assert [r.url.raw_path for r in vistas] == [b"/v3/payments/" + SEGMENTOS[caso].encode("ascii")]


@pytest.mark.parametrize("valor", ["", ".", ".."], ids=["vazio", "um_ponto", "dois_pontos"])
def test_sem_a_validacao_vazio_e_ponto_nao_saem(monkeypatch, valor):
    _sem_a_validacao(monkeypatch)
    api, vistas = _api_que_anota()

    with pytest.raises(FalhaAsaas) as erro:
        api.obter_cobranca(valor)

    assert [r.url.raw_path for r in vistas] == []
    assert erro.value.motivo == "id_fora_do_formato"


# P2 (mutmut): `asaas/api.py` entrou na mutação neste PR. Os testes abaixo seguram o que os
# sobreviventes da segunda rodada mostraram sem teste, todos em código antigo. A primeira
# rodada parou na coleta e não testou nenhum mutante.
_LISTA_VAZIA = {"object": "list", "hasMore": False, "totalCount": 0, "limit": 100, "offset": 0, "data": []}


def _api_que_responde(responder, **opcoes) -> ApiAsaas:
    return ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=httpx.MockTransport(responder), **opcoes)


@pytest.mark.parametrize("sobra", ["/", "//"], ids=["uma_barra", "duas_barras"])
def test_url_do_sandbox_com_barra_no_fim_e_aceita(sobra):
    fake = _fake_com_cobrancas(1)
    ApiAsaas(URL_SANDBOX + sobra, Segredo(CANARIO), transporte=fake.transporte()).listar_clientes()
    assert [(r.url.host, r.url.path) for r in fake.requisicoes] == [("api-sandbox.asaas.com", "/v3/customers")]


@pytest.mark.parametrize(
    "sobra", [" ", "\n", "X", "/x", "?x=1"], ids=["espaco", "quebra_de_linha", "letra", "caminho", "query"]
)
def test_api_recusa_url_do_sandbox_com_sobra_no_fim(sobra):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        ApiAsaas(URL_SANDBOX + sobra, Segredo(CANARIO), transporte=FakeAsaas().transporte())
    assert str(erro.value) == "só as URLs do Asaas de sandbox e de produção são permitidas"


@pytest.mark.parametrize(
    "sobra", [" ", "\n", "X", "/x", "?x=1"], ids=["espaco", "quebra_de_linha", "letra", "caminho", "query"]
)
def test_api_recusa_url_de_producao_com_sobra_no_fim(sobra):
    with pytest.raises(ConfiguracaoInvalida):
        ApiAsaas("https://api.asaas.com/v3" + sobra, Segredo(CANARIO), transporte=FakeAsaas().transporte())


@pytest.mark.parametrize("tamanho", [1, 100])
def test_tamanho_de_pagina_nos_limites_do_asaas_e_aceito(tamanho):
    fake = _fake_com_cobrancas(1)
    _api(fake, tamanho_pagina=tamanho).listar_cobrancas(DE, ATE)
    assert [r.url.params["limit"] for r in _listagens(fake, "/v3/payments")] == [str(tamanho)]


@pytest.mark.parametrize("tamanho", [0, 101])
def test_tamanho_de_pagina_fora_do_limite_diz_o_limite(tamanho):
    with pytest.raises(ValueError) as erro:
        ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=FakeAsaas().transporte(), tamanho_pagina=tamanho)
    assert str(erro.value) == "tamanho_pagina deve estar entre 1 e 100"


@pytest.mark.parametrize("opcoes, segundos", [({}, 10), ({"timeout_s": 3}, 3)], ids=["padrao", "escolhido"])
def test_tempo_limite_de_cada_requisicao(opcoes, segundos):
    vistas: list[httpx.Request] = []

    def anotar(requisicao: httpx.Request) -> httpx.Response:
        vistas.append(requisicao)
        return httpx.Response(200, json=_LISTA_VAZIA)

    _api_que_responde(anotar, **opcoes).listar_clientes()

    assert [r.extensions["timeout"] for r in vistas] == [
        {"connect": segundos, "read": segundos, "write": segundos, "pool": segundos}
    ]


def test_redirecionamento_nao_e_seguido():
    # Seguir o redirecionamento repetiria o header `access_token` para outro host (medido com o
    # httpx 0.29 e `follow_redirects=True`).
    vistas: list[httpx.Request] = []

    def redirecionar(requisicao: httpx.Request) -> httpx.Response:
        vistas.append(requisicao)
        if requisicao.url.host == "api-sandbox.asaas.com":
            return httpx.Response(302, headers={"Location": "https://outro.example/v3/customers"})
        return httpx.Response(200, json=_LISTA_VAZIA)

    api = _api_que_responde(redirecionar)
    with pytest.raises(FalhaAsaas) as erro:
        api.listar_clientes()

    assert erro.value.motivo == "http_302"
    assert [r.url.host for r in vistas] == ["api-sandbox.asaas.com"]


def test_headers_saem_com_o_nome_e_o_valor_exatos():
    fake = _fake_com_cobrancas(1)
    _api(fake).listar_clientes()

    [requisicao] = fake.requisicoes
    nossos = (b"access_token", b"user-agent", b"accept")
    assert {nome: valor for nome, valor in requisicao.headers.raw if nome.lower() in nossos} == {
        b"access_token": CANARIO.encode(),
        b"User-Agent": b"vesper-cobranca/0.1",
        b"Accept": b"application/json",
    }


@pytest.mark.parametrize(
    "corpo",
    [
        b"[]",
        b'"texto"',
        b"null",
        b'{"data": {}, "hasMore": false}',
        b'{"hasMore": false}',
        b'{"data": [], "hasMore": "false"}',
        b'{"data": [], "hasMore": 1}',
        b'{"data": [], "hasMore": null}',
        b'{"data": []}',
    ],
    ids=[
        "lista", "texto", "nulo", "data_objeto", "sem_data",
        "hasmore_texto", "hasmore_numero", "hasmore_nulo", "sem_hasmore",
    ],
)
def test_envelope_fora_do_esperado_e_resposta_invalida(corpo):
    api = _api_que_responde(lambda _requisicao: httpx.Response(200, content=corpo))
    with pytest.raises(FalhaAsaas) as erro:
        api.listar_clientes()
    assert erro.value.motivo == "resposta_invalida"


def test_servidor_que_alterna_duas_paginas_nao_vira_laco_infinito():
    # hasMore=true alternando A, B, A...: a terceira página não traz registro novo. O progresso
    # da paginação conta todo id já visto, não só os da página anterior.
    paginas = [
        [{"object": "customer", "id": "cus_1", "name": "Ana"}, {"object": "customer", "id": "cus_2", "name": "Bia"}],
        [{"object": "customer", "id": "cus_3", "name": "Caio"}, {"object": "customer", "id": "cus_4", "name": "Duda"}],
    ]
    chamadas: list[str] = []

    def alternar(requisicao: httpx.Request) -> httpx.Response:
        chamadas.append(requisicao.url.params.get("offset"))
        if len(chamadas) > 20:
            raise AssertionError("laço infinito na paginação")
        corpo = {"object": "list", "hasMore": True, "totalCount": 999, "limit": 2, "offset": 0,
                 "data": paginas[(len(chamadas) - 1) % 2]}
        return httpx.Response(200, json=corpo)

    api = _api_que_responde(alternar, tamanho_pagina=2)
    with pytest.raises(FalhaAsaas) as erro:
        api.listar_clientes()

    assert erro.value.motivo == "paginacao_inconsistente"
    assert chamadas == ["0", "2", "4"]
