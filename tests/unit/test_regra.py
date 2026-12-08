"""Regra pura dos lembretes: CA2 (opt-out por canal), CA5 (fuso), CA6 (D-3 perdido)."""

from datetime import date, datetime, timedelta, timezone

import pytest

from vesper_cobranca.regra import (
    Canal,
    ClienteParaRegra,
    CobrancaParaRegra,
    Etapa,
    LembreteDoDia,
    etapas_de_hoje,
)
from vesper_cobranca.relogio import hoje_em_sao_paulo
from vesper_cobranca.status import StatusInterno

V = date(2026, 3, 13)
CLIENTE = ClienteParaRegra(
    telefone="11999990000", email="cliente@example.com", optout_whatsapp=False, optout_email=False
)
EM_ABERTO = CobrancaParaRegra(vencimento=V, status=StatusInterno.EM_ABERTO)


def _dois_canais(etapa: Etapa) -> tuple[LembreteDoDia, ...]:
    return (LembreteDoDia(etapa, Canal.EMAIL), LembreteDoDia(etapa, Canal.WHATSAPP))


@pytest.mark.parametrize(
    "deslocamento, esperado",
    [
        (-4, ()),
        (-3, _dois_canais(Etapa.D_MENOS_3)),
        (-2, ()),
        (-1, ()),
        (0, _dois_canais(Etapa.D0)),
        (1, ()),
        (2, ()),
        (3, _dois_canais(Etapa.D_MAIS_3)),
        (4, ()),
    ],
)
def test_etapa_vem_so_da_data(deslocamento, esperado):
    assert etapas_de_hoje(EM_ABERTO, CLIENTE, V + timedelta(days=deslocamento)) == esperado


def test_d_menos_3_e_d_mais_3_em_dias_corridos_atravessando_o_mes():
    cobranca = CobrancaParaRegra(vencimento=date(2026, 3, 2), status=StatusInterno.EM_ABERTO)
    assert etapas_de_hoje(cobranca, CLIENTE, date(2026, 2, 27)) == _dois_canais(Etapa.D_MENOS_3)
    assert etapas_de_hoje(cobranca, CLIENTE, date(2026, 3, 5)) == _dois_canais(Etapa.D_MAIS_3)


@pytest.mark.parametrize("hoje", [V - timedelta(days=2), V - timedelta(days=1)])
def test_d_menos_3_perdido_nao_e_planejado_atrasado(hoje):
    assert etapas_de_hoje(EM_ABERTO, CLIENTE, hoje) == ()


@pytest.mark.parametrize("status", [StatusInterno.EM_ABERTO, StatusInterno.VENCIDA])
def test_em_aberto_e_vencida_sao_cobraveis(status):
    cobranca = CobrancaParaRegra(vencimento=V, status=status)
    assert etapas_de_hoje(cobranca, CLIENTE, V + timedelta(days=3)) == _dois_canais(Etapa.D_MAIS_3)


def test_vencida_antes_do_vencimento_ainda_segue_a_data():
    cobranca = CobrancaParaRegra(vencimento=V, status=StatusInterno.VENCIDA)
    assert etapas_de_hoje(cobranca, CLIENTE, V - timedelta(days=3)) == _dois_canais(Etapa.D_MENOS_3)


@pytest.mark.parametrize(
    "status", [StatusInterno.PAGA, StatusInterno.CANCELADA, StatusInterno.BLOQUEADA]
)
@pytest.mark.parametrize("deslocamento", [-3, 0, 3])
def test_paga_cancelada_bloqueada_nao_geram_etapa(status, deslocamento):
    cobranca = CobrancaParaRegra(vencimento=V, status=status)
    assert etapas_de_hoje(cobranca, CLIENTE, V + timedelta(days=deslocamento)) == ()


@pytest.mark.parametrize(
    "optout_whatsapp, optout_email, esperado",
    [
        (True, False, (LembreteDoDia(Etapa.D0, Canal.EMAIL),)),
        (False, True, (LembreteDoDia(Etapa.D0, Canal.WHATSAPP),)),
        (True, True, ()),
    ],
    ids=["optout-whatsapp", "optout-email", "optout-ambos"],
)
def test_optout_por_canal(optout_whatsapp, optout_email, esperado):
    cliente = ClienteParaRegra(
        telefone="11999990000",
        email="cliente@example.com",
        optout_whatsapp=optout_whatsapp,
        optout_email=optout_email,
    )
    assert etapas_de_hoje(EM_ABERTO, cliente, V) == esperado


@pytest.mark.parametrize("vazio", [None, "", "   "], ids=["none", "vazio", "espacos"])
def test_sem_telefone_sem_whatsapp(vazio):
    cliente = ClienteParaRegra(
        telefone=vazio, email="cliente@example.com", optout_whatsapp=False, optout_email=False
    )
    assert etapas_de_hoje(EM_ABERTO, cliente, V) == (LembreteDoDia(Etapa.D0, Canal.EMAIL),)


@pytest.mark.parametrize("vazio", [None, "", "   "], ids=["none", "vazio", "espacos"])
def test_sem_email_sem_canal_email(vazio):
    cliente = ClienteParaRegra(
        telefone="11999990000", email=vazio, optout_whatsapp=False, optout_email=False
    )
    assert etapas_de_hoje(EM_ABERTO, cliente, V) == (LembreteDoDia(Etapa.D0, Canal.WHATSAPP),)


UTC = timezone.utc


@pytest.mark.parametrize(
    "instante, esperado",
    [
        (datetime(2026, 3, 10, 23, 59, tzinfo=UTC), _dois_canais(Etapa.D0)),  # 20:59 SP
        (datetime(2026, 3, 11, 0, 0, tzinfo=UTC), _dois_canais(Etapa.D0)),  # 21:00 SP
        (datetime(2026, 3, 11, 2, 59, tzinfo=UTC), _dois_canais(Etapa.D0)),  # 23:59 SP
        (datetime(2026, 3, 11, 3, 0, tzinfo=UTC), ()),  # 00:00 SP do dia seguinte
    ],
    ids=["20h59-SP", "21h00-SP-meia-noite-UTC", "23h59-SP", "00h00-SP"],
)
def test_fronteira_do_fuso_d0(instante, esperado):
    cobranca = CobrancaParaRegra(vencimento=date(2026, 3, 10), status=StatusInterno.EM_ABERTO)
    assert etapas_de_hoje(cobranca, CLIENTE, hoje_em_sao_paulo(instante)) == esperado
