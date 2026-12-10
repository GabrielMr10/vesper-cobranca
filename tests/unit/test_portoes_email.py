"""Portões do envio de e-mail (puros): cada um passa (None ou o valor normalizado) ou barra."""

from datetime import date

import pytest

from tests.enderecos_externos import EMAIL, INJECAO, MARCADOR, OUTRO_EMAIL, RECUSADOS, REMETENTE
from tests.textos_externos import MALICIOSOS
from vesper_cobranca.asaas.modelos import CobrancaAsaas
from vesper_cobranca.checagem import Decisao, Motivo
from vesper_cobranca.envio.modelos_email import NomeGenerico
from vesper_cobranca.envio.portoes import Barrado
from vesper_cobranca.envio.portoes_email import (
    REMETENTE_INVALIDO,
    REMETENTE_NAO_CONFIGURADO,
    portao_autorizacao_email,
    portao_checagem_email,
    portao_endereco,
    portao_endereco_autorizado,
    portao_nome,
    portao_remetente,
)
from vesper_cobranca.regra import Canal, Etapa, LembreteDoDia
from vesper_cobranca.status import StatusInterno, StatusMapeado

VENCIMENTO = date(2026, 3, 10)
LINK = "https://sandbox.asaas.com/i/abc"


@pytest.mark.parametrize(
    "autorizado, optout, esperado",
    [
        (True, False, None),
        (False, False, Barrado("nao_autorizado", None, False)),
        (False, True, Barrado("nao_autorizado", None, False)),  # não autorizado tem precedência
        (True, True, Barrado("optout_email", None, False)),
    ],
    ids=["autorizado", "nao_autorizado", "nao_autorizado_com_optout", "optout"],
)
def test_portao_autorizacao_email(autorizado, optout, esperado):
    assert portao_autorizacao_email(autorizado, optout) == esperado


def test_portao_endereco_aceito_devolve_o_normalizado():
    assert portao_endereco(EMAIL) == EMAIL
    assert portao_endereco("Cliente@EXAMPLE.com") == "Cliente@example.com"


@pytest.mark.parametrize(
    "email", [None, "", *(RECUSADOS[caso] for caso in INJECAO)], ids=["none", "vazio", *INJECAO]
)
def test_portao_endereco_invalido(email):
    assert portao_endereco(email) == Barrado("email_invalido", None, True)


def test_portao_endereco_autorizado():
    assert portao_endereco_autorizado(EMAIL, EMAIL, "cus_1") is None
    mudou = Barrado("email_mudou_desde_autorizacao", "cliente=cus_1", True)
    assert portao_endereco_autorizado(OUTRO_EMAIL, EMAIL, "cus_1") == mudou
    assert portao_endereco_autorizado(EMAIL, None, "cus_1") == mudou


@pytest.mark.parametrize("remetente", [None, ""], ids=["none", "vazio"])
def test_portao_remetente_nao_configurado(remetente):
    assert portao_remetente(remetente) is REMETENTE_NAO_CONFIGURADO
    assert REMETENTE_NAO_CONFIGURADO == Barrado("remetente_nao_configurado", None, True)


_REMETENTES_RUINS = {
    **{caso: RECUSADOS[caso] for caso in (*INJECAO, "lista_virgula", "nome_de_exibicao", "sem_ponto_no_dominio")},
    "lf_depois_do_valido": REMETENTE + "\n",
}


@pytest.mark.parametrize("caso", _REMETENTES_RUINS)
def test_portao_remetente_invalido(caso):
    resultado = portao_remetente(_REMETENTES_RUINS[caso])
    assert resultado is REMETENTE_INVALIDO
    assert REMETENTE_INVALIDO == Barrado("remetente_invalido", None, True)


def test_portao_remetente_normaliza_o_dominio():
    assert portao_remetente(REMETENTE) == REMETENTE
    assert portao_remetente("Cobranca@Vesper.Example") == "Cobranca@vesper.example"


def _atual(vencimento: date = VENCIMENTO) -> CobrancaAsaas:
    return CobrancaAsaas("pay_1", "cus_1", 12990, vencimento, "PENDING", False, LINK)


def _decisao(motivo, detalhe=None, falha=False, lembretes=(), atual=None) -> Decisao:
    status = StatusMapeado(StatusInterno.EM_ABERTO, desconhecido=False)
    return Decisao("pay_1", tuple(lembretes), motivo, detalhe, falha, atual, status)


@pytest.mark.parametrize(
    "decisao, etapa, esperado",
    [
        (_decisao(Motivo.PAGA, "RECEIVED", atual=_atual()), Etapa.D0, Barrado("paga_na_checagem", "RECEIVED", False)),
        (_decisao(Motivo.FALHA_CONSULTA, "timeout", falha=True), Etapa.D0, Barrado("falha_na_consulta", "timeout", True)),
        (_decisao(Motivo.ID_FORA_DO_FORMATO, falha=True), Etapa.D0, Barrado("id_fora_do_formato", None, True)),
        (
            _decisao(Motivo.SEM_ETAPA_APOS_CHECAGEM, "vencimento=2026-03-13", atual=_atual(date(2026, 3, 13))),
            Etapa.D0,
            Barrado("etapa_mudou", "vencimento=2026-03-13", False),
        ),
        (
            _decisao(None, lembretes=[LembreteDoDia(Etapa.D0, Canal.WHATSAPP)], atual=_atual()),
            Etapa.D0,
            Barrado("etapa_mudou", "vencimento=2026-03-10", False),
        ),
        (
            _decisao(None, lembretes=[LembreteDoDia(Etapa.D0, Canal.EMAIL)], atual=_atual()),
            Etapa.D_MENOS_3,
            Barrado("etapa_mudou", "vencimento=2026-03-10", False),
        ),
        (_decisao(None, lembretes=[LembreteDoDia(Etapa.D0, Canal.EMAIL)], atual=_atual()), Etapa.D0, None),
    ],
    ids=["paga", "falha_na_consulta", "id_fora_do_formato", "sem_etapa", "so_whatsapp", "outra_etapa", "passa"],
)
def test_portao_checagem_email(decisao, etapa, esperado):
    assert portao_checagem_email(decisao, etapa) == esperado


def test_portao_nome():
    assert portao_nome("Ana Souza") == "Ana Souza"
    assert portao_nome("exemplo.com") is NomeGenerico.PARECE_LINK
    assert portao_nome("a" * 101) is NomeGenerico.LONGO


@pytest.mark.parametrize("caso", ["rlo", "achado", "largura_zero", "tab_quebra"])
def test_portao_nome_barrado(caso):
    cru = MALICIOSOS[caso][0]
    barrado = portao_nome(cru)
    assert isinstance(barrado, Barrado)
    assert (barrado.motivo, barrado.falha) == ("parametro_invalido", True)
    assert barrado.detalhe is not None and barrado.detalhe.startswith("{{1}} ")
    assert cru not in barrado.detalhe and "Guto" not in barrado.detalhe and MARCADOR not in barrado.detalhe
