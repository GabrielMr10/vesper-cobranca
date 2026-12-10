import pytest

from vesper_cobranca.config import (
    URL_SANDBOX,
    ConfiguracaoInvalida,
    Segredo,
    ler_configuracao,
)

CANARIO = "CANARIO-chave-asaas-7f3e"
BANCO = "postgresql+psycopg://usuario:senha-do-banco@localhost:5434/vesper"


def test_le_configuracao_valida_com_url_padrao_do_sandbox():
    cfg = ler_configuracao({"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO})
    assert cfg.url_banco == BANCO
    assert cfg.asaas_url == "https://api-sandbox.asaas.com/v3"
    assert cfg.asaas_chave.revelar() == CANARIO


def test_aceita_url_do_sandbox_com_barra_final():
    cfg = ler_configuracao(
        {"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, "ASAAS_BASE_URL": URL_SANDBOX + "/"}
    )
    assert cfg.asaas_url == URL_SANDBOX


@pytest.mark.parametrize(
    "url",
    [
        "https://api.asaas.com/v3",
        "https://www.asaas.com/api/v3",
        "http://api-sandbox.asaas.com/v3",
        "https://api-sandbox.asaas.com.evil.example/v3",
    ],
)
def test_recusa_url_que_nao_e_o_sandbox(url):
    with pytest.raises(ConfiguracaoInvalida) as erro:
        ler_configuracao({"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, "ASAAS_BASE_URL": url})
    assert CANARIO not in str(erro.value)
    assert "sandbox" in str(erro.value)


@pytest.mark.parametrize(
    "ambiente, falta",
    [
        ({"ASAAS_API_KEY": CANARIO}, "VESPER_DATABASE_URL"),
        ({"VESPER_DATABASE_URL": BANCO}, "ASAAS_API_KEY"),
        ({"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": "   "}, "ASAAS_API_KEY"),
        ({"VESPER_DATABASE_URL": "", "ASAAS_API_KEY": CANARIO}, "VESPER_DATABASE_URL"),
    ],
)
def test_exige_chave_e_banco(ambiente, falta):
    with pytest.raises(ConfiguracaoInvalida, match=falta):
        ler_configuracao(ambiente)


def test_segredo_nao_aparece_em_repr_str_nem_na_configuracao():
    cfg = ler_configuracao({"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO})
    for texto in (repr(cfg), str(cfg), repr(cfg.asaas_chave), str(cfg.asaas_chave), f"{cfg.asaas_chave}"):
        assert CANARIO not in texto
    # A URL do banco carrega senha: também fica fora do repr.
    assert "senha-do-banco" not in repr(cfg)


def test_segredo_revela_so_quando_pedido():
    assert Segredo(CANARIO).revelar() == CANARIO


# ---- Remetente do e-mail (opcional; sem ele, o canal e-mail barra antes da reserva) -----------


@pytest.mark.parametrize("ambiente_extra", [{}, {"VESPER_EMAIL_REMETENTE": ""}], ids=["ausente", "vazio"])
def test_remetente_e_opcional(ambiente_extra):
    cfg = ler_configuracao({"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, **ambiente_extra})
    assert cfg.email_remetente is None


def test_remetente_sem_strip():
    """Quem valida é o portão do remetente, que recusa o LF; a leitura não conserta nada."""
    cfg = ler_configuracao(
        {"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, "VESPER_EMAIL_REMETENTE": "a@b.example\n"}
    )
    assert cfg.email_remetente == "a@b.example\n"


def test_repr_nao_mostra_o_remetente():
    cfg = ler_configuracao(
        {"VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, "VESPER_EMAIL_REMETENTE": "cobranca@vesper.example"}
    )
    assert cfg.email_remetente == "cobranca@vesper.example"
    for texto in (repr(cfg), str(cfg)):
        assert "cobranca@vesper.example" not in texto
        assert "vesper.example" not in texto
