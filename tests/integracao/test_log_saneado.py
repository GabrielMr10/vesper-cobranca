r"""Log saneado (CA2) no handler real de `configurar_log`:

- cada caractere barrado sai como escape (``\u202e``), e a barra invertida sai dobrada;
- cada linha física é um registro: começa com o carimbo de data e o nível.

O caplog dos testes vê o registro original, porque o formatador trabalha numa cópia (N6). Por
isso aqui o handler real escreve num ``StringIO``. Todo caractere invisível é escrito como escape.
"""

import io
import logging
import re
from datetime import date, datetime, timezone

import pytest

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.textos_externos import IDS_FORA_DO_ASCII, LEGITIMOS, MALICIOSOS, linhas_com_barrado
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_OK, configurar_log, main
from vesper_cobranca.saneamento import FormatoDeLogSaneado, escape

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
_INICIO = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} (INFO|WARNING|ERROR) ")


@pytest.fixture
def log_real():
    """O handler de `configurar_log` escrevendo num StringIO; no fim, sai e devolve os níveis."""
    raiz = logging.getLogger()
    httpx_log = logging.getLogger("httpx")
    niveis = (raiz.level, httpx_log.level)
    fluxo = io.StringIO()
    handler = configurar_log(fluxo)
    yield fluxo, handler
    raiz.removeHandler(handler)
    raiz.setLevel(niveis[0])
    httpx_log.setLevel(niveis[1])


def _rodar(url_banco: str, fake: FakeAsaas, *argv: str) -> int:
    return main(
        list(argv),
        ambiente={"VESPER_DATABASE_URL": url_banco, "ASAAS_API_KEY": "chave-de-teste"},
        relogio=RelogioFixo(AGORA),
        transporte=fake.transporte(),
        saida=io.StringIO(),
    )


def _fake_com_cobranca_orfa(asaas_id: str) -> FakeAsaas:
    """Cobrança de cliente inexistente: rejeitada na sincronização, sem reconsulta pela URL."""
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca(asaas_id, "cus_9", HOJE)
    return fake


def _linhas_fisicas(fluxo: io.StringIO) -> list[str]:
    """As linhas do log; cada uma começa com carimbo e nível e não tem caractere barrado."""
    linhas = fluxo.getvalue().split("\n")
    assert linhas[-1] == ""
    linhas = linhas[:-1]
    assert [linha for linha in linhas if not _INICIO.match(linha)] == []
    assert linhas_com_barrado(fluxo.getvalue()) == []
    # Quem quebra a linha também em U+2028, U+2029, \x85 e afins vê os mesmos registros.
    assert fluxo.getvalue().splitlines() == linhas
    return linhas


def _mensagem(linha: str) -> str:
    """Data, hora, nível, logger e mensagem: só a mensagem."""
    return linha.split(" ", 4)[4]


def _com_evento(fluxo: io.StringIO, evento: str) -> list[str]:
    return [linha for linha in fluxo.getvalue().split("\n") if f" {evento} " in linha]


def test_configurar_log_usa_o_formato_saneado(log_real):
    fluxo, handler = log_real

    assert isinstance(handler.formatter, FormatoDeLogSaneado)
    assert handler.stream is fluxo
    assert handler in logging.getLogger().handlers
    assert logging.getLogger().level == logging.INFO
    assert logging.getLogger("httpx").level == logging.WARNING


@pytest.mark.parametrize(("cru", "terminal", "log"), list(MALICIOSOS.values()), ids=list(MALICIOSOS))
def test_linhas_de_log_saem_escapadas(banco, url_banco, log_real, cru, terminal, log):
    fluxo, _ = log_real

    assert _rodar(url_banco, _fake_com_cobranca_orfa("pay_" + cru), "planejar") == CODIGO_FALHA

    [linha] = _com_evento(fluxo, "registro_rejeitado")
    assert _mensagem(linha) == f"registro_rejeitado asaas_id=pay_{log} motivo=cliente_ausente"
    _linhas_fisicas(fluxo)


@pytest.mark.parametrize("caractere", IDS_FORA_DO_ASCII, ids=lambda c: f"U+{ord(c):04X}")
def test_id_fora_do_ascii_sai_escapado_no_log(banco, url_banco, log_real, caractere):
    fluxo, _ = log_real
    cobranca = "pay_1" + caractere
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca(cobranca, "cus_1", HOJE, valor="1234.50")

    assert _rodar(url_banco, fake, "planejar") == CODIGO_OK
    assert _rodar(url_banco, fake, "enviar") == CODIGO_OK  # não autorizado: bloqueio legítimo

    [linha] = _com_evento(fluxo, "envio_nao_realizado")
    assert _mensagem(linha).endswith(
        f" cobranca=pay_1{escape(caractere)} motivo=nao_autorizado detalhe=None"
    )
    _linhas_fisicas(fluxo)


@pytest.mark.parametrize("texto", LEGITIMOS)
def test_texto_legitimo_sai_igual_no_log(banco, url_banco, log_real, texto):
    fluxo, _ = log_real

    assert _rodar(url_banco, _fake_com_cobranca_orfa("pay_" + texto), "planejar") == CODIGO_FALHA

    [linha] = _com_evento(fluxo, "registro_rejeitado")
    assert _mensagem(linha) == f"registro_rejeitado asaas_id=pay_{texto} motivo=cliente_ausente"
    _linhas_fisicas(fluxo)


def test_status_desconhecido_sai_escapado_uma_vez_so(banco, url_banco, log_real):
    fluxo, _ = log_real
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, status="PEND\u202eING")

    assert _rodar(url_banco, fake, "planejar") == CODIGO_FALHA

    # O U+202E de verdade sai com uma barra só (N2); duas barras seriam o texto literal.
    linhas = _com_evento(fluxo, "status_desconhecido")
    assert linhas
    assert {_mensagem(linha) for linha in linhas} == {
        r"status_desconhecido cobranca=pay_1 status='PEND\u202eING'"
    }
    _linhas_fisicas(fluxo)
