"""Portões do envio (puros): cada um devolve None (passa) ou um Barrado com motivo e se é falha."""

from datetime import date

import pytest

from vesper_cobranca.asaas.modelos import CobrancaAsaas
from vesper_cobranca.checagem import Decisao, Motivo
from vesper_cobranca.envio.portoes import (
    FORA_DA_JANELA,
    LEMBRETE_MUDOU,
    RESERVADO_POR_OUTRA,
    Barrado,
    barrado_por_envio_anterior,
    portao_autorizacao,
    portao_checagem,
    portao_cliente,
    portao_corpo,
    portao_link,
    portao_numero_autorizado,
    portao_parametros,
    portao_telefone,
)
from vesper_cobranca.envio.modelos import MODELO_POR_ETAPA, renderizar, unidades_utf16
from vesper_cobranca.regra import Canal, Etapa, LembreteDoDia
from vesper_cobranca.status import StatusInterno, StatusMapeado

HOSTS = frozenset({"sandbox.asaas.com"})
LINK = "https://sandbox.asaas.com/i/abc"
VENCIMENTO = date(2026, 3, 10)


@pytest.mark.parametrize(
    "autorizado, optout, esperado",
    [
        (True, False, None),
        (False, False, Barrado("nao_autorizado", None, False)),
        (False, True, Barrado("nao_autorizado", None, False)),  # não autorizado tem precedência
        (True, True, Barrado("optout_whatsapp", None, False)),
    ],
)
def test_portao_autorizacao(autorizado, optout, esperado):
    assert portao_autorizacao(autorizado, optout) == esperado


def test_portao_telefone():
    assert portao_telefone("(11) 99999-0000") == "+5511999990000"
    for invalido in (None, "", "1133334444", "abc"):
        assert portao_telefone(invalido) == Barrado("telefone_invalido", None, True)


def _atual(vencimento: date = VENCIMENTO, status: str = "PENDING") -> CobrancaAsaas:
    return CobrancaAsaas("pay_1", "cus_1", 12990, vencimento, status, False, LINK)


def _decisao(motivo, detalhe=None, falha=False, lembretes=(), atual=None) -> Decisao:
    status = StatusMapeado(StatusInterno.EM_ABERTO, desconhecido=False)
    return Decisao("pay_1", tuple(lembretes), motivo, detalhe, falha, atual, status)


@pytest.mark.parametrize(
    "decisao, etapa, esperado",
    [
        (
            _decisao(Motivo.PAGA, "RECEIVED", atual=_atual(status="RECEIVED")),
            Etapa.D0,
            Barrado("paga_na_checagem", "RECEIVED", False),
        ),
        (
            _decisao(Motivo.FALHA_CONSULTA, "timeout", falha=True),
            Etapa.D0,
            Barrado("falha_na_consulta", "timeout", True),
        ),
        (
            _decisao(Motivo.NAO_ENCONTRADA, "http_404", falha=True),
            Etapa.D0,
            Barrado("nao_encontrada_no_asaas", "http_404", True),
        ),
        (
            _decisao(Motivo.BLOQUEADA, "STATUS_NOVO", falha=True),
            Etapa.D0,
            Barrado("bloqueada_na_checagem", "STATUS_NOVO", True),
        ),
        (
            _decisao(Motivo.BLOQUEADA, "CHARGEBACK_REQUESTED", falha=False),
            Etapa.D0,
            Barrado("bloqueada_na_checagem", "CHARGEBACK_REQUESTED", False),
        ),
        (
            _decisao(Motivo.CANCELADA, "REFUNDED"),
            Etapa.D0,
            Barrado("cancelada_na_checagem", "REFUNDED", False),
        ),
        (
            _decisao(Motivo.APAGADA),
            Etapa.D0,
            Barrado("apagada_no_asaas", None, False),
        ),
        (
            _decisao(Motivo.SEM_ETAPA_APOS_CHECAGEM, "vencimento=2026-03-13", atual=_atual(date(2026, 3, 13))),
            Etapa.D0,
            Barrado("etapa_mudou", "vencimento=2026-03-13", False),
        ),
        (
            _decisao(
                None,
                lembretes=[LembreteDoDia(Etapa.D0, Canal.WHATSAPP)],
                atual=_atual(date(2026, 3, 10)),
            ),
            Etapa.D_MENOS_3,
            Barrado("etapa_mudou", "vencimento=2026-03-10", False),
        ),
        (
            _decisao(None, lembretes=[LembreteDoDia(Etapa.D0, Canal.EMAIL)], atual=_atual()),
            Etapa.D0,
            Barrado("etapa_mudou", "vencimento=2026-03-10", False),
        ),
        (
            _decisao(None, lembretes=[LembreteDoDia(Etapa.D0, Canal.WHATSAPP)], atual=_atual()),
            Etapa.D0,
            None,
        ),
    ],
)
def test_portao_checagem(decisao, etapa, esperado):
    assert portao_checagem(decisao, etapa) == esperado


def test_portao_link():
    assert portao_link(LINK, HOSTS) is None
    assert portao_link(None, HOSTS) == Barrado("link_invalido", "ausente", True)
    assert portao_link("https://evil.com/i/x", HOSTS) == Barrado("link_invalido", "fora_do_permitido", True)


def test_portao_parametros():
    assert portao_parametros("Ana", 12990, VENCIMENTO, LINK) == ("Ana", "R$ 129,90", "10/03/2026", LINK)
    assert portao_parametros("Ana\nSouza", 12990, VENCIMENTO, LINK) == Barrado(
        "parametro_invalido", "{{1}} contém quebra de linha", True
    )


@pytest.mark.parametrize(
    "status, motivo, esperado",
    [
        ("enviado", None, Barrado("ja_enviado", None, False)),
        ("falhou", "falha_simulada", Barrado("falhou_antes", "falha_simulada", False)),
        ("pendente", None, Barrado("pendente_sem_confirmacao", None, True)),
    ],
)
def test_envio_anterior(status, motivo, esperado):
    assert barrado_por_envio_anterior(status, motivo) == esperado


def test_envio_anterior_com_status_desconhecido_e_recusado():
    with pytest.raises(ValueError) as erro:
        barrado_por_envio_anterior("outro", None)
    assert str(erro.value) == "status de envio desconhecido: 'outro'"


def test_constantes():
    assert FORA_DA_JANELA == Barrado("fora_da_janela", None, True)
    assert RESERVADO_POR_OUTRA == Barrado("reservado_por_outra_execucao", None, False)
    assert LEMBRETE_MUDOU == Barrado("lembrete_mudou_antes_da_reserva", None, False)


@pytest.mark.parametrize(
    "do_lembrete, consultado, esperado",
    [
        ("cus_1", "cus_1", None),
        ("cus_1", "cus_2", Barrado("cliente_divergente", None, True)),
        ("cus_1", "CUS_1", Barrado("cliente_divergente", None, True)),  # id exato, sem normalizar
    ],
)
def test_portao_cliente(do_lembrete, consultado, esperado):
    assert portao_cliente(do_lembrete, consultado) == esperado


@pytest.mark.parametrize(
    "destino, autorizado, esperado",
    [
        ("+5511999990000", "+5511999990000", None),
        (
            "+5511988887777",
            "+5511999990000",
            Barrado("telefone_mudou_desde_autorizacao", "cliente=cus_1", True),
        ),
        ("+5511999990000", None, Barrado("telefone_mudou_desde_autorizacao", "cliente=cus_1", True)),
    ],
)
def test_portao_numero_autorizado(destino, autorizado, esperado):
    # Os dois lados já chegam normalizados (E.164): a comparação é de texto exato.
    assert portao_numero_autorizado(destino, autorizado, "cus_1") == esperado


# ---- Segurança, PR A (CA3): corpo montado acima de 1024 unidades UTF-16 ------------------------

_MODELO_D0 = MODELO_POR_ETAPA[Etapa.D0]
_VALOR, _DATA = "R$ 100,00", "10/03/2026"


def _parametros_com_corpo(unidades: int, emoji: bool) -> tuple[str, str, str, str]:
    base = unidades_utf16(renderizar(_MODELO_D0, ("", _VALOR, _DATA, LINK)))
    falta = unidades - base
    nome = "A" * (falta - 2) + "🙂" if emoji else "A" * falta
    return (nome, _VALOR, _DATA, LINK)


_ACIMA = Barrado("corpo_acima_do_limite", "1025 de 1024", True)


@pytest.mark.parametrize(
    ("unidades", "emoji", "esperado"),
    [(1024, False, None), (1025, False, _ACIMA), (1025, True, _ACIMA)],
    ids=["no_limite", "acima", "emoji_passa_do_limite"],
)
def test_portao_corpo(unidades, emoji, esperado):
    parametros = _parametros_com_corpo(unidades, emoji)
    corpo = renderizar(_MODELO_D0, parametros)
    assert unidades_utf16(corpo) == unidades
    if emoji:
        assert len(corpo) == 1024  # 1024 caracteres, mas o emoji conta 2 em UTF-16
    assert portao_corpo(_MODELO_D0, parametros) == esperado
