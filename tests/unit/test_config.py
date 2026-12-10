import pytest

from tests.fakes.ambiente import chave_falsa
from vesper_cobranca.config import (
    URL_SANDBOX,
    ConfiguracaoInvalida,
    Segredo,
    ler_configuracao,
)

# A chave falsa casa com a regra do Asaas do gitleaks: só entra em `assert` como booleano.
CANARIO = chave_falsa("sandbox")
BANCO = "postgresql+psycopg://usuario:senha-do-banco@localhost:5434/vesper"


def _ambiente(**variaveis: str) -> dict[str, str]:
    return {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, **variaveis}


def test_le_configuracao_valida_com_url_padrao_do_sandbox():
    cfg = ler_configuracao(_ambiente())
    assert cfg.url_banco == BANCO
    assert cfg.asaas_url == "https://api-sandbox.asaas.com/v3"
    mesma_chave = cfg.asaas_chave.revelar() == CANARIO
    assert mesma_chave, "a configuração não guardou a chave recebida"


def test_aceita_url_do_sandbox_com_barra_final():
    cfg = ler_configuracao(_ambiente(ASAAS_BASE_URL=URL_SANDBOX + "/"))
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
        ler_configuracao(_ambiente(ASAAS_BASE_URL=url))
    ecoou = CANARIO in str(erro.value)
    assert not ecoou, "a mensagem trouxe a chave"
    assert "sandbox" in str(erro.value)


@pytest.mark.parametrize(
    "ambiente, falta",
    [
        ({"VESPER_AMBIENTE": "sandbox", "ASAAS_API_KEY": CANARIO}, "VESPER_DATABASE_URL"),
        ({"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO}, "ASAAS_API_KEY"),
        ({"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": "   "}, "ASAAS_API_KEY"),
        ({"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": "", "ASAAS_API_KEY": CANARIO}, "VESPER_DATABASE_URL"),
    ],
    ids=["sem-banco", "sem-chave", "chave-em-branco", "banco-vazio"],
)
def test_exige_chave_e_banco(ambiente, falta):
    with pytest.raises(ConfiguracaoInvalida, match=falta):
        ler_configuracao(ambiente)


def test_segredo_nao_aparece_em_repr_str_nem_na_configuracao():
    cfg = ler_configuracao(_ambiente())
    textos = (repr(cfg), str(cfg), repr(cfg.asaas_chave), str(cfg.asaas_chave), f"{cfg.asaas_chave}")
    vazou = any(CANARIO in texto for texto in textos)
    assert not vazou, "a chave apareceu no repr ou no str"
    # A URL do banco carrega senha: também fica fora do repr.
    assert "senha-do-banco" not in repr(cfg)


def test_segredo_revela_so_quando_pedido():
    revelou = Segredo(CANARIO).revelar() == CANARIO
    assert revelou, "o segredo não devolveu o valor guardado"


# ---- Remetente do e-mail (opcional; sem ele, o canal e-mail barra antes da reserva) -----------


@pytest.mark.parametrize("ambiente_extra", [{}, {"VESPER_EMAIL_REMETENTE": ""}], ids=["ausente", "vazio"])
def test_remetente_e_opcional(ambiente_extra):
    cfg = ler_configuracao(_ambiente(**ambiente_extra))
    assert cfg.email_remetente is None


def test_remetente_sem_strip():
    """Quem valida é o portão do remetente, que recusa o LF; a leitura não conserta nada."""
    cfg = ler_configuracao(_ambiente(VESPER_EMAIL_REMETENTE="a@b.example\n"))
    assert cfg.email_remetente == "a@b.example\n"


def test_repr_nao_mostra_o_remetente():
    cfg = ler_configuracao(_ambiente(VESPER_EMAIL_REMETENTE="cobranca@vesper.example"))
    assert cfg.email_remetente == "cobranca@vesper.example"
    for texto in (repr(cfg), str(cfg)):
        assert "cobranca@vesper.example" not in texto
        assert "vesper.example" not in texto
