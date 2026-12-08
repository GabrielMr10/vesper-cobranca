"""Leitor HTTP do Asaas: só GET, paginação completa, falhas tipadas (CA7 na camada de rede)."""

from datetime import date, timedelta

import pytest

from tests.fakes.asaas_fake import FakeAsaas
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas
from vesper_cobranca.asaas.modelos import ClienteAsaas, CobrancaAsaas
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
    "url", ["https://api.asaas.com/v3", "https://api-sandbox.asaas.com/v2", "http://api-sandbox.asaas.com/v3"]
)
def test_api_recusa_url_que_nao_e_sandbox(url):
    with pytest.raises(ConfiguracaoInvalida):
        ApiAsaas(url, Segredo(CANARIO), transporte=FakeAsaas().transporte())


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
