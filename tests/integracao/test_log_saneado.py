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

from tests.enderecos_externos import REMETENTE
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.ids_externos import CASOS, MARCADOR, NAO_VAI_AO_BANCO, fora_do_formato
from tests.integracao.id_no_banco import (
    consultas_de_cobranca,
    lembrete_de_email_da_mesma_cobranca,
    lembrete_de_whatsapp,
    trocar_id_da_cobranca,
)
from tests.textos_externos import IDS_FORA_DO_ASCII, LEGITIMOS, MALICIOSOS, linhas_com_barrado
from tests.fakes.ambiente import ambiente_de_teste
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_FALHA_PARCIAL, CODIGO_OK, configurar_log, main
from vesper_cobranca.saneamento import FormatoDeLogSaneado, escape

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
TELEFONE = "11911112222"
EMAIL_ANA = "ana@example.com"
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


def _rodar(url_banco: str, fake: FakeAsaas, *argv: str, remetente: str | None = None) -> int:
    ambiente = ambiente_de_teste(url_banco)
    if remetente is not None:
        ambiente["VESPER_EMAIL_REMETENTE"] = remetente
    return main(
        list(argv),
        ambiente=ambiente,
        relogio=RelogioFixo(AGORA),
        transporte=fake.transporte(),
        saida=io.StringIO(),
        ler_celular=lambda: TELEFONE,  # o que o operador digitaria no autorizar-whatsapp
        ler_email=lambda: EMAIL_ANA,  # e no autorizar-email
    )


def _linha_antiga(
    banco, url_banco: str, novo_id: str, *, autorizar: bool = False, autorizar_email: bool = False
) -> tuple[FakeAsaas, int, int]:
    """Planeja com `pay_1` e troca o id direto no banco; devolve o fake, o lembrete de WhatsApp e
    quantas requisições o fake já tinha recebido."""
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone=TELEFONE, email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="1234.50")
    assert _rodar(url_banco, fake, "planejar") == CODIGO_OK
    if autorizar:
        assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1") == CODIGO_OK
    if autorizar_email:
        assert _rodar(url_banco, fake, "autorizar-email", "cus_1") == CODIGO_OK
    lembrete = lembrete_de_whatsapp(banco, "pay_1")
    trocar_id_da_cobranca(banco, "pay_1", novo_id)
    return fake, lembrete, len(fake.recebidas)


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


# PR dos ids: o veículo do texto malicioso é uma linha antiga (o id gravado direto no banco). O
# cliente não está autorizado, e esse portão vem antes da reconsulta: o id chega ao log.
@pytest.mark.parametrize(("cru", "terminal", "log"), list(MALICIOSOS.values()), ids=list(MALICIOSOS))
def test_linhas_de_log_saem_escapadas(banco, url_banco, log_real, cru, terminal, log):
    fluxo, _ = log_real
    fake, lembrete, antes = _linha_antiga(banco, url_banco, "pay_" + cru)

    assert _rodar(url_banco, fake, "enviar") == CODIGO_OK  # não autorizado: bloqueio legítimo

    [linha] = _com_evento(fluxo, "envio_nao_realizado")
    assert _mensagem(linha) == (
        f"envio_nao_realizado lembrete={lembrete} cobranca=pay_{log} motivo=nao_autorizado detalhe=None"
    )
    _linhas_fisicas(fluxo)
    assert consultas_de_cobranca(fake, antes) == []


# PR dos ids: o id malicioso vindo do Asaas é rejeitado pelo formato e não chega ao log. A
# cobrança maliciosa é a única do teste, então qualquer `pay_` no log seria eco.
@pytest.mark.parametrize(("cru", "terminal", "log"), list(MALICIOSOS.values()), ids=list(MALICIOSOS))
def test_id_fora_do_formato_do_asaas_nao_chega_ao_log(banco, url_banco, log_real, cru, terminal, log):
    fluxo, _ = log_real
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_" + cru, "cus_1", HOJE)

    codigo = _rodar(url_banco, fake, "planejar")  # fora do assert: a URL leva a senha
    assert codigo == CODIGO_FALHA_PARCIAL

    [linha] = _com_evento(fluxo, "registro_rejeitado")
    assert _mensagem(linha) == "registro_rejeitado asaas_id=None motivo=id fora do formato"
    assert "pay_" not in fluxo.getvalue()
    _linhas_fisicas(fluxo)


# CA5 no handler real: o marcador do id recusado não aparece em linha nenhuma do log.
@pytest.mark.parametrize("caso", CASOS)
def test_id_com_marcador_do_asaas_nao_chega_ao_log(banco, url_banco, log_real, caso):
    fluxo, _ = log_real
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE)
    fake.adicionar_cobranca(fora_do_formato("pay_")[caso], "cus_1", HOJE)
    motivo = "id contém caractere nulo" if caso == "nulo" else "id fora do formato"

    codigo = _rodar(url_banco, fake, "planejar")  # fora do assert: a URL leva a senha
    assert codigo == CODIGO_FALHA_PARCIAL

    [linha] = _com_evento(fluxo, "registro_rejeitado")
    assert _mensagem(linha) == f"registro_rejeitado asaas_id=None motivo={motivo}"
    assert MARCADOR not in fluxo.getvalue()
    _linhas_fisicas(fluxo)


@pytest.mark.parametrize("caractere", IDS_FORA_DO_ASCII, ids=lambda c: f"U+{ord(c):04X}")
def test_id_fora_do_ascii_sai_escapado_no_log(banco, url_banco, log_real, caractere):
    fluxo, _ = log_real
    fake, _lembrete, antes = _linha_antiga(banco, url_banco, "pay_1" + caractere)

    assert _rodar(url_banco, fake, "enviar") == CODIGO_OK  # não autorizado: bloqueio legítimo

    [linha] = _com_evento(fluxo, "envio_nao_realizado")
    assert _mensagem(linha).endswith(
        f" cobranca=pay_1{escape(caractere)} motivo=nao_autorizado detalhe=None"
    )
    _linhas_fisicas(fluxo)
    assert consultas_de_cobranca(fake, antes) == []


@pytest.mark.parametrize("texto", LEGITIMOS)
def test_texto_legitimo_sai_igual_no_log(banco, url_banco, log_real, texto):
    fluxo, _ = log_real
    fake, lembrete, antes = _linha_antiga(banco, url_banco, "pay_" + texto)

    assert _rodar(url_banco, fake, "enviar") == CODIGO_OK  # não autorizado: bloqueio legítimo

    [linha] = _com_evento(fluxo, "envio_nao_realizado")
    assert _mensagem(linha) == (
        f"envio_nao_realizado lembrete={lembrete} cobranca=pay_{texto} motivo=nao_autorizado detalhe=None"
    )
    _linhas_fisicas(fluxo)
    assert consultas_de_cobranca(fake, antes) == []


def test_status_desconhecido_sai_escapado_uma_vez_so(banco, url_banco, log_real):
    fluxo, _ = log_real
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="11911112222", email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, status="PEND\u202eING")

    codigo = _rodar(url_banco, fake, "planejar")  # fora do assert: a URL leva a senha
    assert codigo == CODIGO_FALHA_PARCIAL

    # O U+202E de verdade sai com uma barra só (N2); duas barras seriam o texto literal.
    linhas = _com_evento(fluxo, "status_desconhecido")
    assert linhas
    assert {_mensagem(linha) for linha in linhas} == {
        r"status_desconhecido cobranca=pay_1 status='PEND\u202eING'"
    }
    _linhas_fisicas(fluxo)


# Segurança, PR dos ids (CA5): o id fora do formato lido do banco é recusado pela reconsulta e não
# chega a linha nenhuma do log, nem do `enviar` nem da checagem.
@pytest.mark.parametrize("caso", [caso for caso in CASOS if caso not in NAO_VAI_AO_BANCO])
def test_id_fora_do_formato_no_banco_nao_chega_ao_log(banco, url_banco, log_real, caso):
    fluxo, _ = log_real
    # E12: autorizado também para e-mail, com o remetente: os dois canais chegam à reconsulta.
    fake, lembrete, antes = _linha_antiga(
        banco, url_banco, fora_do_formato("pay_")[caso], autorizar=True, autorizar_email=True
    )
    lembrete_email = lembrete_de_email_da_mesma_cobranca(banco, lembrete)

    assert _rodar(url_banco, fake, "enviar", remetente=REMETENTE) == CODIGO_FALHA

    assert [_mensagem(linha) for linha in _com_evento(fluxo, "envio_nao_realizado")] == [
        f"envio_nao_realizado lembrete={lembrete} cobranca=None motivo=id_fora_do_formato detalhe=None"
    ]
    assert [_mensagem(linha) for linha in _com_evento(fluxo, "envio_email_nao_realizado")] == [
        f"envio_email_nao_realizado lembrete={lembrete_email} cobranca=None motivo=id_fora_do_formato detalhe=None"
    ]
    assert [_mensagem(linha) for linha in _com_evento(fluxo, "cobranca_nao_planejada")] == [
        "cobranca_nao_planejada cobranca=None motivo=id_fora_do_formato detalhe=None",
        "cobranca_nao_planejada cobranca=None motivo=id_fora_do_formato detalhe=None",
    ]
    assert MARCADOR not in fluxo.getvalue()
    _linhas_fisicas(fluxo)
    assert consultas_de_cobranca(fake, antes) == []
