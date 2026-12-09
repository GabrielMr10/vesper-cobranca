"""Checagem no Asaas antes de planejar: CA1 (pagou), CA7 (falha fechada), adendo do vencimento."""

import logging
from datetime import date, timedelta

import httpx
import pytest

from tests.ids_externos import MARCADOR, fora_do_formato
from vesper_cobranca.asaas.api import ApiAsaas
from vesper_cobranca.asaas.erros import CobrancaNaoEncontrada, FalhaAsaas, IdForaDoFormato
from vesper_cobranca.asaas.modelos import CobrancaAsaas
from vesper_cobranca.checagem import Decisao, Motivo, decidir_com_checagem
from vesper_cobranca.config import URL_SANDBOX, Segredo
from vesper_cobranca.regra import Canal, ClienteParaRegra, Etapa, LembreteDoDia
from vesper_cobranca.status import StatusInterno, StatusMapeado

V = date(2026, 3, 13)
HOJE = V
CLIENTE = ClienteParaRegra(
    telefone="11999990000", email="cliente@example.com", optout_whatsapp=False, optout_email=False
)
D0_DOIS_CANAIS = (LembreteDoDia(Etapa.D0, Canal.EMAIL), LembreteDoDia(Etapa.D0, Canal.WHATSAPP))


class LeitorStub:
    """Só obter_cobranca importa aqui; listar não pode ser chamado pela checagem."""

    def __init__(self, resposta: CobrancaAsaas | None = None, erro: Exception | None = None):
        self.resposta = resposta
        self.erro = erro
        self.consultas: list[str] = []

    def obter_cobranca(self, asaas_id: str) -> CobrancaAsaas:
        self.consultas.append(asaas_id)
        if self.erro is not None:
            raise self.erro
        assert self.resposta is not None
        return self.resposta

    def listar_clientes(self):
        raise AssertionError("a checagem não lista clientes")

    def listar_cobrancas(self, vencimento_de, vencimento_ate):
        raise AssertionError("a checagem não lista cobranças")


def _atual(status: str | None = "PENDING", vencimento: date = V, apagada: bool = False, asaas_id="pay_1"):
    return CobrancaAsaas(
        asaas_id=asaas_id,
        cliente_asaas_id="cus_1",
        valor_centavos=10000,
        vencimento=vencimento,
        status_asaas=status,
        apagada=apagada,
    )


def test_em_aberto_confirmado_planeja():
    leitor = LeitorStub(_atual("PENDING"))
    decisao = decidir_com_checagem(leitor, "pay_1", CLIENTE, HOJE)
    assert leitor.consultas == ["pay_1"]
    assert decisao.asaas_id == "pay_1"
    assert decisao.lembretes == D0_DOIS_CANAIS
    assert decisao.motivo is None
    assert decisao.falha is False
    assert decisao.atual == _atual("PENDING")
    assert decisao.status_atual == StatusMapeado(StatusInterno.EM_ABERTO, desconhecido=False)


def test_vencida_confirmada_planeja_d_mais_3():
    decisao = decidir_com_checagem(LeitorStub(_atual("OVERDUE")), "pay_1", CLIENTE, V + timedelta(days=3))
    assert decisao.lembretes == (
        LembreteDoDia(Etapa.D_MAIS_3, Canal.EMAIL),
        LembreteDoDia(Etapa.D_MAIS_3, Canal.WHATSAPP),
    )
    assert decisao.motivo is None


@pytest.mark.parametrize("status", ["RECEIVED", "CONFIRMED", "RECEIVED_IN_CASH", "DUNNING_RECEIVED"])
def test_paga_na_checagem_nao_planeja(status):
    decisao = decidir_com_checagem(LeitorStub(_atual(status)), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.PAGA
    assert decisao.detalhe == status
    assert decisao.falha is False
    assert decisao.status_atual.interno is StatusInterno.PAGA


def test_cancelada_na_checagem_nao_planeja():
    decisao = decidir_com_checagem(LeitorStub(_atual("REFUNDED")), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.CANCELADA
    assert decisao.falha is False


def test_apagada_no_asaas_nao_planeja_e_nao_e_falha():
    decisao = decidir_com_checagem(LeitorStub(_atual("PENDING", apagada=True)), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.APAGADA
    assert decisao.falha is False
    assert decisao.status_atual.interno is StatusInterno.CANCELADA


def test_nao_encontrada_nao_planeja_e_e_falha():
    decisao = decidir_com_checagem(LeitorStub(erro=CobrancaNaoEncontrada()), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.NAO_ENCONTRADA
    assert decisao.falha is True
    assert decisao.atual is None
    assert decisao.status_atual is None


@pytest.mark.parametrize(
    "motivo", ["timeout", "erro_de_rede", "http_500", "json_malformado", "http_401", "http_429"]
)
def test_falha_na_consulta_nao_planeja(motivo, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    decisao = decidir_com_checagem(LeitorStub(erro=FalhaAsaas(motivo)), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.FALHA_CONSULTA
    assert decisao.detalhe == motivo
    assert decisao.falha is True
    assert decisao.atual is None
    registro = [r for r in caplog.records if "cobranca_nao_planejada" in r.getMessage()]
    assert len(registro) == 1
    assert registro[0].levelname == "WARNING"
    assert "cobranca=pay_1" in registro[0].getMessage()
    assert "motivo=falha_na_consulta" in registro[0].getMessage()
    assert f"detalhe={motivo}" in registro[0].getMessage()


def test_status_desconhecido_na_checagem_bloqueia_e_conta_como_falha():
    decisao = decidir_com_checagem(LeitorStub(_atual("STATUS_NOVO_DO_ASAAS")), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.BLOQUEADA
    assert decisao.falha is True
    assert decisao.status_atual == StatusMapeado(StatusInterno.BLOQUEADA, desconhecido=True)


def test_status_ausente_na_checagem_bloqueia_e_conta_como_falha():
    decisao = decidir_com_checagem(LeitorStub(_atual(None)), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.BLOQUEADA
    assert decisao.falha is True


def test_status_bloqueado_conhecido_nao_e_falha():
    decisao = decidir_com_checagem(LeitorStub(_atual("CHARGEBACK_DISPUTE")), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.BLOQUEADA
    assert decisao.detalhe == "CHARGEBACK_DISPUTE"
    assert decisao.falha is False


def test_vencimento_novo_sem_etapa_hoje_nao_planeja():
    # O banco dizia vencimento V (D0 hoje); o Asaas diz V+1: hoje passa a ser D-1 -> nada.
    decisao = decidir_com_checagem(
        LeitorStub(_atual("PENDING", vencimento=V + timedelta(days=1))), "pay_1", CLIENTE, HOJE
    )
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.SEM_ETAPA_APOS_CHECAGEM
    assert decisao.falha is False
    assert decisao.atual.vencimento == V + timedelta(days=1)


def test_vencimento_novo_e_fonte_da_verdade_para_a_etapa():
    # O Asaas remarcou para hoje+3: hoje passa a ser D-3 dessa nova data.
    decisao = decidir_com_checagem(
        LeitorStub(_atual("PENDING", vencimento=HOJE + timedelta(days=3))), "pay_1", CLIENTE, HOJE
    )
    assert decisao.lembretes == (
        LembreteDoDia(Etapa.D_MENOS_3, Canal.EMAIL),
        LembreteDoDia(Etapa.D_MENOS_3, Canal.WHATSAPP),
    )
    assert decisao.motivo is None


def test_id_divergente_e_falha():
    decisao = decidir_com_checagem(LeitorStub(_atual(asaas_id="pay_OUTRA")), "pay_1", CLIENTE, HOJE)
    assert decisao.lembretes == ()
    assert decisao.motivo is Motivo.FALHA_CONSULTA
    assert decisao.detalhe == "id_divergente"
    assert decisao.falha is True
    assert decisao.atual is None


def test_optout_continua_valendo_depois_da_checagem():
    cliente = ClienteParaRegra(
        telefone="11999990000", email="cliente@example.com", optout_whatsapp=True, optout_email=False
    )
    decisao = decidir_com_checagem(LeitorStub(_atual("PENDING")), "pay_1", cliente, HOJE)
    assert decisao.lembretes == (LembreteDoDia(Etapa.D0, Canal.EMAIL),)


def test_erro_inesperado_nao_e_engolido():
    with pytest.raises(ZeroDivisionError):
        decidir_com_checagem(LeitorStub(erro=ZeroDivisionError()), "pay_1", CLIENTE, HOJE)


# ---- Decisão completa em cada caminho que não planeja (P2: mutmut) --------------------------
# O planejamento usa asaas_id (relatório), atual/status_atual (atualiza a cobrança no banco) e
# detalhe (relatório); por isso a Decisao inteira é conferida, e também a linha de log.

def _caso(resposta=None, erro=None, hoje=HOJE):
    return LeitorStub(resposta, erro), hoje


CASOS_SEM_PLANO = {
    "nao_encontrada": (
        _caso(erro=CobrancaNaoEncontrada()),
        Decisao("pay_1", (), Motivo.NAO_ENCONTRADA, "http_404", True, None, None),
    ),
    "falha_na_consulta": (
        _caso(erro=FalhaAsaas("timeout")),
        Decisao("pay_1", (), Motivo.FALHA_CONSULTA, "timeout", True, None, None),
    ),
    "id_divergente": (
        _caso(_atual(asaas_id="pay_2")),
        Decisao("pay_1", (), Motivo.FALHA_CONSULTA, "id_divergente", True, None, None),
    ),
    "apagada": (
        _caso(_atual(apagada=True)),
        Decisao(
            "pay_1", (), Motivo.APAGADA, None, False, _atual(apagada=True),
            StatusMapeado(StatusInterno.CANCELADA, desconhecido=False),
        ),
    ),
    "paga": (
        _caso(_atual("RECEIVED")),
        Decisao(
            "pay_1", (), Motivo.PAGA, "RECEIVED", False, _atual("RECEIVED"),
            StatusMapeado(StatusInterno.PAGA, desconhecido=False),
        ),
    ),
    "cancelada": (
        _caso(_atual("REFUNDED")),
        Decisao(
            "pay_1", (), Motivo.CANCELADA, "REFUNDED", False, _atual("REFUNDED"),
            StatusMapeado(StatusInterno.CANCELADA, desconhecido=False),
        ),
    ),
    "bloqueada_conhecida": (
        _caso(_atual("CHARGEBACK_REQUESTED")),
        Decisao(
            "pay_1", (), Motivo.BLOQUEADA, "CHARGEBACK_REQUESTED", False, _atual("CHARGEBACK_REQUESTED"),
            StatusMapeado(StatusInterno.BLOQUEADA, desconhecido=False),
        ),
    ),
    "bloqueada_desconhecida": (
        _caso(_atual("STATUS_NOVO")),
        Decisao(
            "pay_1", (), Motivo.BLOQUEADA, "STATUS_NOVO", True, _atual("STATUS_NOVO"),
            StatusMapeado(StatusInterno.BLOQUEADA, desconhecido=True),
        ),
    ),
    "sem_etapa": (
        _caso(_atual("PENDING", vencimento=V + timedelta(days=1))),
        Decisao(
            "pay_1", (), Motivo.SEM_ETAPA_APOS_CHECAGEM, "vencimento=2026-03-14", False,
            _atual("PENDING", vencimento=V + timedelta(days=1)),
            StatusMapeado(StatusInterno.EM_ABERTO, desconhecido=False),
        ),
    ),
}


@pytest.mark.parametrize("caso", sorted(CASOS_SEM_PLANO))
def test_decisao_completa_e_log_de_cada_caminho_sem_plano(caso, caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    (leitor, hoje), esperada = CASOS_SEM_PLANO[caso]

    decisao = decidir_com_checagem(leitor, "pay_1", CLIENTE, hoje)

    assert decisao == esperada
    avisos = [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.checagem"]
    assert avisos == [
        f"cobranca_nao_planejada cobranca=pay_1 motivo={esperada.motivo.value} detalhe={esperada.detalhe}"
    ]


def test_status_desconhecido_na_checagem_loga_o_id_da_cobranca(caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")
    decidir_com_checagem(LeitorStub(_atual("STATUS_NOVO")), "pay_1", CLIENTE, HOJE)
    erros = [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.status"]
    assert erros == ["status_desconhecido cobranca=pay_1 status='STATUS_NOVO'"]


# Segurança, PR dos ids: quando a reconsulta recusa o id, nem a decisão nem o log o repetem.
ID_RUIM = fora_do_formato("pay_")["barra"]


def test_id_fora_do_formato_nao_planeja_e_nao_repete_o_id(caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")

    decisao = decidir_com_checagem(LeitorStub(erro=IdForaDoFormato()), ID_RUIM, CLIENTE, HOJE)

    assert decisao == Decisao(None, (), Motivo.ID_FORA_DO_FORMATO, None, True, None, None)
    assert [r.getMessage() for r in caplog.records] == [
        "cobranca_nao_planejada cobranca=None motivo=id_fora_do_formato detalhe=None"
    ]
    assert MARCADOR not in caplog.text
    assert all(MARCADOR not in str(r.args) for r in caplog.records)


# O par: o `None` no lugar do id é só para o id fora do formato. Um id válido continua na decisão.
def test_id_valido_continua_na_decisao_quando_a_consulta_falha(caplog):
    caplog.set_level(logging.DEBUG, logger="vesper_cobranca")

    decisao = decidir_com_checagem(LeitorStub(erro=FalhaAsaas("timeout")), "pay_1", CLIENTE, HOJE)

    assert (decisao.asaas_id, decisao.motivo, decisao.detalhe) == ("pay_1", Motivo.FALHA_CONSULTA, "timeout")
    assert [r.getMessage() for r in caplog.records] == [
        "cobranca_nao_planejada cobranca=pay_1 motivo=falha_na_consulta detalhe=timeout"
    ]


def test_checagem_com_a_api_de_verdade_nao_faz_requisicao():
    vistas: list[httpx.Request] = []

    def responder(requisicao: httpx.Request) -> httpx.Response:
        vistas.append(requisicao)
        return httpx.Response(404)

    api = ApiAsaas(URL_SANDBOX, Segredo("chave-de-teste"), transporte=httpx.MockTransport(responder))

    decisao = decidir_com_checagem(api, ID_RUIM, CLIENTE, HOJE)

    assert decisao == Decisao(None, (), Motivo.ID_FORA_DO_FORMATO, None, True, None, None)
    assert vistas == []
