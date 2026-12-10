"""Autorização de e-mail presa ao endereço.

Autorizar recebe o e-mail digitado, normaliza com a regra do envio (`endereco_email`) e compara
com o e-mail do cliente no banco, também normalizado; recusa sem mudar nada. A parte local é
comparada exatamente, e só o domínio vai para minúsculas. Revogar limpa flag, endereço e data.
Isolamento por empresa, a trava contra uma sincronização simultânea, e nenhum endereço em log,
exceção ou banco.
"""

import logging
import threading
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa

from tests.enderecos_externos import EMAIL, MARCADOR, OUTRO_EMAIL, RECUSADOS
from tests.integracao.test_autorizacao import _esperar_sessao_travada
from vesper_cobranca.autorizacao import ClienteNaoEncontrado, ResultadoRevogacao
from vesper_cobranca.autorizacao_email import (
    EmailRecusado,
    MotivoRecusaEmail,
    ResultadoAutorizacaoEmail,
    SituacaoEmail,
    autorizar_email,
    conferir_cliente_para_autorizar_email,
    revogar_email,
)

AGORA = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
DEPOIS = datetime(2026, 3, 12, 9, 30, tzinfo=UTC)
NAO_AUTORIZADO = (False, None, None)
LOGGER = "vesper_cobranca.autorizacao_email"


def _cliente(engine, empresa_id, asaas_id="cus_1", email: str | None = EMAIL) -> None:
    with engine.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, :a, 'Ana', '11999990000', :email, :t)"
            ),
            {"e": empresa_id, "a": asaas_id, "email": email, "t": AGORA},
        )


def _trocar_email(engine, empresa_id, email: str, asaas_id="cus_1") -> None:
    """O que a sincronização faz quando o e-mail muda no Asaas."""
    with engine.begin() as conexao:
        conexao.execute(
            sa.text("UPDATE clientes SET email = :email WHERE empresa_id = :e AND asaas_id = :a"),
            {"email": email, "e": empresa_id, "a": asaas_id},
        )


def _autorizacao(engine, empresa_id, asaas_id="cus_1") -> tuple:
    with engine.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text(
                    "SELECT autorizado_email, autorizado_email_endereco, autorizado_email_em "
                    "FROM clientes WHERE empresa_id = :e AND asaas_id = :a"
                ),
                {"e": empresa_id, "a": asaas_id},
            ).one()
        )


def _tabela_clientes(engine) -> str:
    with engine.connect() as conexao:
        return repr(conexao.execute(sa.text("SELECT * FROM clientes")).all())


def test_autoriza_com_o_email_do_asaas(banco, vesper_id):
    _cliente(banco, vesper_id)

    resultado = autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    assert resultado == ResultadoAutorizacaoEmail("cus_1", SituacaoEmail.NOVA, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, EMAIL, AGORA)


def test_mesmo_endereco_mantem_a_data(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    resultado = autorizar_email(banco, vesper_id, "cus_1", EMAIL, DEPOIS)

    assert resultado == ResultadoAutorizacaoEmail("cus_1", SituacaoEmail.MESMO_ENDERECO, AGORA)
    assert _autorizacao(banco, vesper_id) == (True, EMAIL, AGORA)


def test_dominio_com_outra_caixa_e_o_mesmo_endereco(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)
    _trocar_email(banco, vesper_id, "cliente@EXAMPLE.com")

    resultado = autorizar_email(banco, vesper_id, "cus_1", "cliente@Example.Com", DEPOIS)

    assert resultado.situacao is SituacaoEmail.MESMO_ENDERECO
    assert _autorizacao(banco, vesper_id) == (True, EMAIL, AGORA)


def test_reautorizar_com_outro_endereco_e_consentimento_novo(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)
    _trocar_email(banco, vesper_id, OUTRO_EMAIL)

    resultado = autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, DEPOIS)

    assert resultado == ResultadoAutorizacaoEmail("cus_1", SituacaoEmail.OUTRO_ENDERECO, DEPOIS)
    assert _autorizacao(banco, vesper_id) == (True, OUTRO_EMAIL, DEPOIS)


def test_email_diferente_e_recusado(banco, vesper_id):
    _cliente(banco, vesper_id)

    with pytest.raises(EmailRecusado) as erro:
        autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, AGORA)

    assert erro.value.motivo is MotivoRecusaEmail.EMAIL_DIFERENTE
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_recusa_com_autorizacao_existente_nao_muda_nada(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    with pytest.raises(EmailRecusado):
        autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, DEPOIS)

    assert _autorizacao(banco, vesper_id) == (True, EMAIL, AGORA)


def test_parte_local_com_outra_caixa_e_recusada(banco, vesper_id):
    _cliente(banco, vesper_id, email="Cliente@example.com")

    with pytest.raises(EmailRecusado) as erro:
        autorizar_email(banco, vesper_id, "cus_1", "cliente@example.com", AGORA)

    assert erro.value.motivo is MotivoRecusaEmail.EMAIL_DIFERENTE
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_dominio_em_maiusculas_autoriza_normalizado(banco, vesper_id):
    _cliente(banco, vesper_id, email="cliente@EXAMPLE.com")

    resultado = autorizar_email(banco, vesper_id, "cus_1", "cliente@example.COM", AGORA)

    assert resultado.situacao is SituacaoEmail.NOVA
    assert _autorizacao(banco, vesper_id) == (True, EMAIL, AGORA)


@pytest.mark.parametrize("caso", RECUSADOS)
def test_digitado_invalido_e_recusado_sem_eco(banco, vesper_id, caplog, caso):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)

    with pytest.raises(EmailRecusado) as erro:
        autorizar_email(banco, vesper_id, "cus_1", RECUSADOS[caso], AGORA)

    assert erro.value.motivo is MotivoRecusaEmail.DIGITADO_INVALIDO
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
    textos = (str(erro.value), repr(erro.value), repr(erro.value.args), caplog.text, _tabela_clientes(banco))
    com_o_valor = [i for i, texto in enumerate(textos) if MARCADOR in texto]
    assert com_o_valor == []


@pytest.mark.parametrize(
    "email_no_banco",
    [RECUSADOS["apostrofo"], None, "", RECUSADOS["lista_virgula"]],
    ids=["apostrofo", "sem_email", "vazio", "lista_virgula"],
)
def test_cliente_sem_email_aceito_e_recusado(banco, vesper_id, caplog, email_no_banco):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id, email=email_no_banco)

    with pytest.raises(EmailRecusado) as antes_de_perguntar:
        conferir_cliente_para_autorizar_email(banco, vesper_id, "cus_1")
    with pytest.raises(EmailRecusado) as ao_autorizar:
        autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    assert antes_de_perguntar.value.motivo is MotivoRecusaEmail.CLIENTE_SEM_EMAIL
    assert ao_autorizar.value.motivo is MotivoRecusaEmail.CLIENTE_SEM_EMAIL
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
    assert MARCADOR not in caplog.text


def test_conferir_cliente_com_email_aceito_passa(banco, vesper_id):
    _cliente(banco, vesper_id)
    assert conferir_cliente_para_autorizar_email(banco, vesper_id, "cus_1") is None
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


@pytest.mark.parametrize("acao", ["autorizar", "revogar", "conferir"])
def test_cliente_inexistente(banco, vesper_id, acao):
    _cliente(banco, vesper_id)
    with pytest.raises(ClienteNaoEncontrado) as erro:
        if acao == "autorizar":
            autorizar_email(banco, vesper_id, "cus_nao_existe", EMAIL, AGORA)
        elif acao == "revogar":
            revogar_email(banco, vesper_id, "cus_nao_existe")
        else:
            conferir_cliente_para_autorizar_email(banco, vesper_id, "cus_nao_existe")
    assert erro.value.asaas_id == "cus_nao_existe"
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_revogar_limpa_os_tres_campos(banco, vesper_id):
    _cliente(banco, vesper_id)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)

    assert revogar_email(banco, vesper_id, "cus_1") == ResultadoRevogacao("cus_1", True)
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_revogar_sem_autorizacao_nao_muda(banco, vesper_id):
    _cliente(banco, vesper_id)
    assert revogar_email(banco, vesper_id, "cus_1") == ResultadoRevogacao("cus_1", False)
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO


def test_isolamento_por_empresa(banco, vesper_id, outra_empresa_id):
    """O mesmo asaas_id e o mesmo e-mail em outra empresa não são afetados."""
    _cliente(banco, vesper_id)
    _cliente(banco, outra_empresa_id)

    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)
    assert _autorizacao(banco, outra_empresa_id) == NAO_AUTORIZADO

    autorizar_email(banco, outra_empresa_id, "cus_1", EMAIL, DEPOIS)
    revogar_email(banco, vesper_id, "cus_1")
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
    assert _autorizacao(banco, outra_empresa_id) == (True, EMAIL, DEPOIS)


def test_autorizacao_de_email_nao_toca_no_whatsapp(banco, vesper_id):
    _cliente(banco, vesper_id)
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "UPDATE clientes SET autorizado_whatsapp = true, "
                "autorizado_whatsapp_telefone = '+5511999990000', autorizado_whatsapp_em = :t"
            ),
            {"t": AGORA},
        )

    def whatsapp() -> tuple:
        with banco.connect() as conexao:
            return tuple(
                conexao.execute(
                    sa.text(
                        "SELECT autorizado_whatsapp, autorizado_whatsapp_telefone, "
                        "autorizado_whatsapp_em, optout_whatsapp FROM clientes"
                    )
                ).one()
            )

    antes = whatsapp()
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, DEPOIS)
    assert whatsapp() == antes
    revogar_email(banco, vesper_id, "cus_1")
    assert whatsapp() == antes == (True, "+5511999990000", AGORA, False)


def test_log_so_com_id(banco, vesper_id, caplog):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)

    autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)
    autorizar_email(banco, vesper_id, "cus_1", EMAIL, DEPOIS)
    _trocar_email(banco, vesper_id, OUTRO_EMAIL)
    autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, DEPOIS)
    for digitado in ("nao-e-email", EMAIL):
        with pytest.raises(EmailRecusado):
            autorizar_email(banco, vesper_id, "cus_1", digitado, DEPOIS)
    _trocar_email(banco, vesper_id, "sem-arroba")
    with pytest.raises(EmailRecusado):
        autorizar_email(banco, vesper_id, "cus_1", OUTRO_EMAIL, DEPOIS)
    revogar_email(banco, vesper_id, "cus_1")

    assert [r.getMessage() for r in caplog.records if r.name == LOGGER] == [
        "autorizacao_email acao=autorizar cliente=cus_1 situacao=nova",
        "autorizacao_email acao=autorizar cliente=cus_1 situacao=mesmo_endereco",
        "autorizacao_email acao=autorizar cliente=cus_1 situacao=outro_endereco",
        "autorizacao_email_recusada cliente=cus_1 motivo=email_digitado_invalido",
        "autorizacao_email_recusada cliente=cus_1 motivo=email_diferente_do_asaas",
        "autorizacao_email_recusada cliente=cus_1 motivo=cliente_sem_email_valido",
        "autorizacao_email acao=revogar cliente=cus_1 mudou=True",
    ]
    for valor in (EMAIL, OUTRO_EMAIL, "example.com", "nao-e-email", "sem-arroba"):
        assert valor not in caplog.text


def test_email_trocado_por_transacao_simultanea_e_respeitado(banco, vesper_id):
    """Uma sincronização em andamento troca o e-mail: o autorizar espera e compara com o novo.

    Sem o FOR UPDATE, o autorizar leria o e-mail antigo, compararia e gravaria o endereço antigo
    depois que a sincronização terminasse.
    """
    _cliente(banco, vesper_id)
    resultado: dict[str, object] = {}

    def autorizar() -> None:
        try:
            resultado["ok"] = autorizar_email(banco, vesper_id, "cus_1", EMAIL, AGORA)
        except Exception as erro:  # noqa: BLE001 — o teste confere o tipo
            resultado["erro"] = erro

    with banco.connect() as sincronizacao:
        transacao = sincronizacao.begin()
        sincronizacao.execute(sa.text("UPDATE clientes SET email = :e"), {"e": OUTRO_EMAIL})
        thread = threading.Thread(target=autorizar)
        thread.start()
        try:
            _esperar_sessao_travada(banco)
        finally:
            transacao.commit()
        thread.join(10)

    erro = resultado.get("erro")
    assert isinstance(erro, EmailRecusado), resultado
    assert erro.motivo is MotivoRecusaEmail.EMAIL_DIFERENTE
    assert _autorizacao(banco, vesper_id) == NAO_AUTORIZADO
