"""CA9: a chave do Asaas nunca aparece em saída, log (nem DEBUG de httpx/httpcore) ou exceção."""

import io
import logging
import traceback
from datetime import date, datetime, timezone

import pytest

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.asaas.erros import FalhaAsaas
from vesper_cobranca.cli import main
from vesper_cobranca.config import ConfiguracaoInvalida, Segredo, URL_SANDBOX, ler_configuracao

CANARIO = "CANARIO-chave-asaas-7f3e"
HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)


def _fake() -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1")
    for i in range(101):  # duas páginas de cobranças
        fake.adicionar_cobranca(f"pay_{i:03d}", "cus_1", HOJE)
    return fake


CENARIOS = {
    "sucesso": lambda fake: None,
    "http_401": lambda fake: fake.falhar("clientes", "http_401"),
    "http_500": lambda fake: fake.falhar("cobranca", "http_500", cobranca_id="pay_000"),
    "timeout": lambda fake: fake.falhar("cobranca", "timeout", cobranca_id="pay_001"),
    "json_malformado": lambda fake: fake.falhar("cobrancas", "json_malformado"),
    "paginacao_interrompida": lambda fake: fake.falhar("cobrancas", "timeout", na_chamada=2),
}


def _sem_canario(*textos: str) -> None:
    for texto in textos:
        assert CANARIO not in texto


@pytest.mark.parametrize("cenario", sorted(CENARIOS))
def test_chave_nunca_aparece_em_log_nem_saida(banco, url_banco, capsys, caplog, cenario):
    caplog.set_level(logging.DEBUG)  # raiz em DEBUG: inclui httpx e httpcore
    fake = _fake()
    CENARIOS[cenario](fake)
    saida = io.StringIO()

    main(
        ["planejar"],
        ambiente={"VESPER_DATABASE_URL": url_banco, "ASAAS_API_KEY": CANARIO},
        relogio=RelogioFixo(AGORA),
        transporte=fake.transporte(),
        saida=saida,
    )

    capturado = capsys.readouterr()
    _sem_canario(saida.getvalue(), capturado.out, capturado.err, caplog.text)
    _sem_canario(*(str(registro.args) for registro in caplog.records))
    # O teste não é vazio: a chave de fato foi enviada ao Asaas (no cabeçalho, nunca na URL).
    assert fake.requisicoes
    assert {r.headers["access_token"] for r in fake.requisicoes} == {CANARIO}
    _sem_canario(*(str(r.url) for r in fake.requisicoes))


@pytest.mark.parametrize("cenario", sorted(set(CENARIOS) - {"sucesso"}))
def test_excecoes_do_leitor_nao_carregam_a_chave(cenario):
    fake = _fake()
    CENARIOS[cenario](fake)
    api = ApiAsaas(URL_SANDBOX, Segredo(CANARIO), transporte=fake.transporte())
    erros: list[BaseException] = []
    for chamada in (
        api.listar_clientes,
        lambda: api.listar_cobrancas(HOJE, HOJE),
        lambda: api.obter_cobranca("pay_000"),
        lambda: api.obter_cobranca("pay_001"),
    ):
        try:
            chamada()
        except FalhaAsaas as erro:
            erros.append(erro)
    assert erros, "o cenário deveria produzir ao menos uma falha"
    for erro in erros:
        _sem_canario(str(erro), repr(erro), "".join(traceback.format_exception(erro)))
    _sem_canario(repr(api.__dict__))


@pytest.mark.parametrize(
    "url", ["https://api.asaas.com/v3", f"https://api.asaas.com/v3?access_token={CANARIO}"]
)
def test_url_de_producao_recusada_sem_ecoar_nada(banco, url_banco, capsys, caplog, url):
    caplog.set_level(logging.DEBUG)
    fake = _fake()
    ambiente = {"VESPER_DATABASE_URL": url_banco, "ASAAS_API_KEY": CANARIO, "ASAAS_BASE_URL": url}
    saida = io.StringIO()

    main(["planejar"], ambiente=ambiente, transporte=fake.transporte(), saida=saida)

    with pytest.raises(ConfiguracaoInvalida) as erro:
        ler_configuracao(ambiente)
    capturado = capsys.readouterr()
    _sem_canario(
        saida.getvalue(),
        capturado.out,
        capturado.err,
        caplog.text,
        str(erro.value),
        repr(erro.value),
        "".join(traceback.format_exception(erro.value)),
    )
    assert fake.requisicoes == []


def test_configuracao_nao_mostra_a_chave_nem_a_senha_do_banco():
    configuracao = ler_configuracao(
        {
            "VESPER_DATABASE_URL": "postgresql+psycopg://u:SENHA-CANARIO@127.0.0.1:5434/x",
            "ASAAS_API_KEY": CANARIO,
        }
    )
    for texto in (repr(configuracao), str(configuracao)):
        assert CANARIO not in texto
        assert "SENHA-CANARIO" not in texto
    assert configuracao.asaas_chave.revelar() == CANARIO
