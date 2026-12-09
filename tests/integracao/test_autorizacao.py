"""Autorização de WhatsApp presa ao número.

Autorizar recebe o celular digitado, normaliza e compara com o telefone do cliente no banco
(também normalizado); recusa sem mudar nada. Revogar limpa flag, número e data. Isolamento por
empresa, a trava contra uma sincronização simultânea e log sem telefone.
"""

import logging
import threading
import time
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from vesper_cobranca.autorizacao import (
    CelularRecusado,
    ClienteNaoEncontrado,
    MotivoRecusa,
    ResultadoAutorizacao,
    ResultadoRevogacao,
    Situacao,
    autorizar_whatsapp,
    conferir_cliente_para_autorizar,
    revogar_whatsapp,
)

AGORA = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
DEPOIS = datetime(2026, 3, 12, 9, 30, tzinfo=UTC)
TELEFONE = "11999990000"
OUTRO_TELEFONE = "11988887777"
FIXO = "1133334444"
FORMAS_DOS_NUMEROS = (
    "11999990000",
    "+5511999990000",
    "99999-0000",
    "11988887777",
    "+5511988887777",
    "98888-7777",
    "1133334444",
    "3333-4444",
)
NAO_AUTORIZADO = (False, None, None)


def _cliente(engine, empresa_id, asaas_id="cus_1", telefone: str | None = TELEFONE) -> None:
    with engine.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, :a, 'Ana', :tel, 'ana@exemplo.com', :t)"
            ),
            {"e": empresa_id, "a": asaas_id, "tel": telefone, "t": AGORA},
        )


def _trocar_telefone(engine, empresa_id, telefone: str, asaas_id="cus_1") -> None:
    """O que a sincronização faz quando o celular muda no Asaas."""
    with engine.begin() as conexao:
        conexao.execute(
            sa.text("UPDATE clientes SET telefone = :tel WHERE empresa_id = :e AND asaas_id = :a"),
            {"tel": telefone, "e": empresa_id, "a": asaas_id},
        )


def _autorizacao(engine, empresa_id, asaas_id="cus_1") -> tuple:
    with engine.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text(
                    "SELECT autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em "
                    "FROM clientes WHERE empresa_id = :e AND asaas_id = :a"
                ),
                {"e": empresa_id, "a": asaas_id},
            ).one()
        )


def _sem_numero(texto: str) -> bool:
    return not any(forma in texto for forma in FORMAS_DOS_NUMEROS)


def test_autorizar_grava_numero_normalizado_e_instante(banco, vesper_id):
    _cliente(banco, vesper_id)

    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", "(11) 99999-0000", AGORA)

    assert resultado == ResultadoAutorizacao("cus_1", Situacao.NOVA, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, "+5511999990000", AGORA)


def test_reautorizar_com_o_mesmo_numero_mantem_a_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)

    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", "+55 11 99999-0000", DEPOIS)

    assert resultado == ResultadoAutorizacao("cus_1", Situacao.MESMO_NUMERO, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, "+5511999990000", AGORA)


def test_reautorizar_com_outra_formatacao_mantem_a_data(banco, vesper_id):
    """O Asaas passou a guardar o mesmo número com outra formatação: continua o mesmo número."""
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    _trocar_telefone(banco, vesper_id, "(11) 99999-0000")

    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, DEPOIS)

    assert resultado == ResultadoAutorizacao("cus_1", Situacao.MESMO_NUMERO, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, "+5511999990000", AGORA)


def test_reautorizar_com_outro_numero_grava_numero_e_data_novos(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    _trocar_telefone(banco, vesper_id, OUTRO_TELEFONE)

    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, DEPOIS)

    assert resultado == ResultadoAutorizacao("cus_1", Situacao.OUTRO_NUMERO, DEPOIS)
    assert _autorizacao(banco, vesper_id) == (True, "+5511988887777", DEPOIS)


@pytest.mark.parametrize(
    "telefone_no_banco, digitado, motivo",
    [
        (None, TELEFONE, MotivoRecusa.CLIENTE_SEM_CELULAR),
        (FIXO, FIXO, MotivoRecusa.CLIENTE_SEM_CELULAR),
        (TELEFONE, FIXO, MotivoRecusa.DIGITADO_INVALIDO),
        (TELEFONE, "", MotivoRecusa.DIGITADO_INVALIDO),
        (TELEFONE, OUTRO_TELEFONE, MotivoRecusa.NUMERO_DIFERENTE),
    ],
)
def test_recusa_nao_muda_nada(banco, vesper_id, telefone_no_banco, digitado, motivo):
    _cliente(banco, vesper_id, telefone=telefone_no_banco)

    with pytest.raises(CelularRecusado) as recusa:
        autorizar_whatsapp(banco, vesper_id, "cus_1", digitado, AGORA)

    assert (recusa.value.asaas_id, recusa.value.motivo) == ("cus_1", motivo)
    assert _sem_numero(str(recusa.value))
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_recusa_com_autorizacao_existente_nao_muda_nada(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)

    with pytest.raises(CelularRecusado) as recusa:
        autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, DEPOIS)

    assert recusa.value.motivo is MotivoRecusa.NUMERO_DIFERENTE
    assert _autorizacao(banco, vesper_id) == (True, "+5511999990000", AGORA)


def test_conferir_cliente_para_autorizar(banco, vesper_id):
    _cliente(banco, vesper_id)
    _cliente(banco, vesper_id, "cus_fixo", telefone=FIXO)

    assert conferir_cliente_para_autorizar(banco, vesper_id, "cus_1") is None
    with pytest.raises(CelularRecusado) as recusa:
        conferir_cliente_para_autorizar(banco, vesper_id, "cus_fixo")
    assert recusa.value.motivo is MotivoRecusa.CLIENTE_SEM_CELULAR
    with pytest.raises(ClienteNaoEncontrado):
        conferir_cliente_para_autorizar(banco, vesper_id, "cus_nao_existe")
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_revogar_limpa_flag_numero_e_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)

    assert revogar_whatsapp(banco, vesper_id, "cus_1") == ResultadoRevogacao("cus_1", True)
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_revogar_quem_nao_esta_autorizado_nao_muda_nada(banco, vesper_id):
    _cliente(banco, vesper_id)

    assert revogar_whatsapp(banco, vesper_id, "cus_1") == ResultadoRevogacao("cus_1", False)
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_autorizar_de_novo_depois_de_revogar_grava_a_nova_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    revogar_whatsapp(banco, vesper_id, "cus_1")

    resultado = autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, DEPOIS)

    assert resultado == ResultadoAutorizacao("cus_1", Situacao.NOVA, DEPOIS)
    assert _autorizacao(banco, vesper_id) == (True, "+5511999990000", DEPOIS)


@pytest.mark.parametrize("acao", ["autorizar", "revogar", "conferir"])
def test_cliente_inexistente(banco, vesper_id, acao):
    _cliente(banco, vesper_id)
    with pytest.raises(ClienteNaoEncontrado) as erro:
        if acao == "autorizar":
            autorizar_whatsapp(banco, vesper_id, "cus_nao_existe", TELEFONE, AGORA)
        elif acao == "revogar":
            revogar_whatsapp(banco, vesper_id, "cus_nao_existe")
        else:
            conferir_cliente_para_autorizar(banco, vesper_id, "cus_nao_existe")
    assert erro.value.asaas_id == "cus_nao_existe"
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_isolamento_por_empresa(banco, vesper_id, outra_empresa_id):
    """O mesmo asaas_id e o mesmo telefone em outra empresa não são afetados."""
    _cliente(banco, vesper_id)
    _cliente(banco, outra_empresa_id)

    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    assert _autorizacao(banco, outra_empresa_id) == NAO_AUTORIZADO

    autorizar_whatsapp(banco, outra_empresa_id, "cus_1", TELEFONE, DEPOIS)
    revogar_whatsapp(banco, vesper_id, "cus_1")
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
    assert _autorizacao(banco, outra_empresa_id) == (True, "+5511999990000", DEPOIS)


def test_cliente_so_de_outra_empresa_nao_e_encontrado(banco, vesper_id, outra_empresa_id):
    _cliente(banco, outra_empresa_id)
    with pytest.raises(ClienteNaoEncontrado):
        autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    assert _autorizacao(banco, outra_empresa_id) == NAO_AUTORIZADO


def test_log_sem_telefone(banco, vesper_id, caplog):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)

    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
    autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, DEPOIS)
    _trocar_telefone(banco, vesper_id, OUTRO_TELEFONE)
    autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, DEPOIS)
    for digitado in (FIXO, TELEFONE):
        with pytest.raises(CelularRecusado):
            autorizar_whatsapp(banco, vesper_id, "cus_1", digitado, DEPOIS)
    _trocar_telefone(banco, vesper_id, FIXO)
    with pytest.raises(CelularRecusado):
        autorizar_whatsapp(banco, vesper_id, "cus_1", OUTRO_TELEFONE, DEPOIS)
    revogar_whatsapp(banco, vesper_id, "cus_1")

    assert [r.getMessage() for r in caplog.records if r.name == "vesper_cobranca.autorizacao"] == [
        "autorizacao_whatsapp acao=autorizar cliente=cus_1 situacao=nova",
        "autorizacao_whatsapp acao=autorizar cliente=cus_1 situacao=mesmo_numero",
        "autorizacao_whatsapp acao=autorizar cliente=cus_1 situacao=outro_numero",
        "autorizacao_whatsapp_recusada cliente=cus_1 motivo=numero_digitado_invalido",
        "autorizacao_whatsapp_recusada cliente=cus_1 motivo=numero_diferente_do_asaas",
        "autorizacao_whatsapp_recusada cliente=cus_1 motivo=cliente_sem_celular_valido",
        "autorizacao_whatsapp acao=revogar cliente=cus_1 mudou=True",
    ]
    assert _sem_numero(caplog.text)
    assert "ana@exemplo.com" not in caplog.text


def _esperar_sessao_travada(banco, limite_s: float = 10.0) -> None:
    """Espera alguma sessão do banco de teste ficar parada esperando uma trava de linha."""
    fim = time.monotonic() + limite_s
    while time.monotonic() < fim:
        with banco.connect() as conexao:
            travadas = conexao.execute(
                sa.text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar_one()
        if travadas:
            return
        time.sleep(0.02)
    pytest.fail(f"nenhuma sessão esperou a trava em {limite_s} s")


def test_telefone_trocado_por_transacao_simultanea_e_respeitado(banco, vesper_id):
    """Uma sincronização em andamento troca o telefone: o autorizar espera e compara com o novo.

    Sem o FOR UPDATE, o autorizar leria o telefone antigo, compararia e gravaria o número antigo
    depois que a sincronização terminasse.
    """
    _cliente(banco, vesper_id)
    resultado: dict[str, object] = {}

    def autorizar() -> None:
        try:
            resultado["ok"] = autorizar_whatsapp(banco, vesper_id, "cus_1", TELEFONE, AGORA)
        except Exception as erro:  # noqa: BLE001 — o teste confere o tipo
            resultado["erro"] = erro

    with banco.connect() as sincronizacao:
        transacao = sincronizacao.begin()
        sincronizacao.execute(sa.text("UPDATE clientes SET telefone = :t"), {"t": OUTRO_TELEFONE})
        thread = threading.Thread(target=autorizar)
        thread.start()
        try:
            _esperar_sessao_travada(banco)
        finally:
            transacao.commit()
        thread.join(10)

    erro = resultado.get("erro")
    assert isinstance(erro, CelularRecusado), resultado
    assert erro.motivo is MotivoRecusa.NUMERO_DIFERENTE
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
