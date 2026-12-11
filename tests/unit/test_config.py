import pytest

from tests.fakes.ambiente import chave_falsa, corpo_da_chave
from vesper_cobranca.config import (
    URL_SANDBOX,
    Ambiente,
    ConfiguracaoInvalida,
    Segredo,
    ler_configuracao,
    ler_configuracao_do_banco,
)

# A chave falsa casa com a regra do Asaas do gitleaks: só entra em `assert` como booleano.
CANARIO = chave_falsa("sandbox")
BANCO = "postgresql+psycopg://usuario:senha-do-banco@localhost:5434/vesper"
MARCADOR = "MARCADOR-7c2d9e"
URL_PRODUCAO = "https://api.asaas.com/v3"


def _ambiente(**variaveis: str) -> dict[str, str]:
    return {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": CANARIO, **variaveis}


def _recusa(ambiente: dict[str, str]) -> ConfiguracaoInvalida:
    with pytest.raises(ConfiguracaoInvalida) as erro:
        ler_configuracao(ambiente)
    return erro.value


# ---- VESPER_AMBIENTE ---------------------------------------------------------------------------


def test_ambiente_ausente_falha():
    ambiente = _ambiente()
    del ambiente["VESPER_AMBIENTE"]
    # A mensagem sai numa variável: dentro do assert, o pytest mostraria o ambiente com a chave.
    mensagem = str(_recusa(ambiente))
    assert "VESPER_AMBIENTE não definida" in mensagem


def test_ambiente_e_conferido_antes_de_tudo():
    assert "VESPER_AMBIENTE não definida" in str(_recusa({}))


@pytest.mark.parametrize(
    "valor",
    ["", " producao", "producao ", "PRODUCAO", "Sandbox", "prod", "sandbox\n", "producao\t"],
    ids=["vazio", "espaco-antes", "espaco-depois", "maiusculas", "inicial-maiuscula", "abreviado", "quebra", "tab"],
)
def test_ambiente_torto_falha(valor):
    mensagem = str(_recusa(_ambiente(VESPER_AMBIENTE=valor)))
    assert "VESPER_AMBIENTE inválida" in mensagem


def test_ambiente_invalido_nao_e_ecoado():
    erro = _recusa(_ambiente(VESPER_AMBIENTE="producao-" + MARCADOR))
    assert MARCADOR not in str(erro)
    assert MARCADOR not in repr(erro)


@pytest.mark.parametrize(
    "ambiente, url",
    [("sandbox", "https://api-sandbox.asaas.com/v3"), ("producao", URL_PRODUCAO)],
    ids=["sandbox", "producao"],
)
def test_url_vem_do_ambiente(ambiente, url):
    cfg = ler_configuracao(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY=chave_falsa(ambiente)))
    assert cfg.asaas_url == url
    assert cfg.ambiente is Ambiente(ambiente)


def test_le_configuracao_valida_do_sandbox():
    cfg = ler_configuracao(_ambiente())
    assert cfg.url_banco == BANCO
    assert cfg.asaas_url == URL_SANDBOX
    mesma_chave = cfg.asaas_chave.revelar() == CANARIO
    assert mesma_chave, "a configuração não guardou a chave recebida"


def test_chave_com_espaco_em_volta_ainda_e_aceita():
    cfg = ler_configuracao(_ambiente(ASAAS_API_KEY="  " + CANARIO + "\n"))
    mesma_chave = cfg.asaas_chave.revelar() == CANARIO
    assert mesma_chave, "o strip da chave mudou"


# ---- ASAAS_BASE_URL: recusada sempre que definida ----------------------------------------------


@pytest.mark.parametrize(
    "valor",
    [URL_SANDBOX, URL_PRODUCAO, "", "https://api-sandbox.asaas.com/v3?x=" + MARCADOR],
    ids=["sandbox", "producao", "vazia", "com-marcador"],
)
def test_asaas_base_url_definida_e_recusada(valor):
    erro = _recusa(_ambiente(ASAAS_BASE_URL=valor))
    assert "ASAAS_BASE_URL não é aceita" in str(erro)
    assert MARCADOR not in str(erro)
    assert MARCADOR not in repr(erro)


def test_asaas_base_url_e_recusada_tambem_em_producao():
    erro = _recusa(_ambiente(VESPER_AMBIENTE="producao", ASAAS_API_KEY=chave_falsa("producao"), ASAAS_BASE_URL=URL_PRODUCAO))
    assert "ASAAS_BASE_URL não é aceita" in str(erro)


# ---- ASAAS_API_KEY: o prefixo do ambiente --------------------------------------------------------


@pytest.mark.parametrize(
    "ambiente, chave, mensagem",
    [
        ("producao", "sandbox", "ASAAS_API_KEY é de sandbox, e VESPER_AMBIENTE é producao"),
        ("sandbox", "producao", "ASAAS_API_KEY é de producao, e VESPER_AMBIENTE é sandbox"),
    ],
    ids=["producao-com-sandbox", "sandbox-com-producao"],
)
def test_chave_do_outro_ambiente_e_recusada(ambiente, chave, mensagem):
    erro = _recusa(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY=chave_falsa(chave)))
    assert mensagem in str(erro)


@pytest.mark.parametrize("ambiente", ["sandbox", "producao"])
def test_chave_no_formato_antigo_e_recusada(ambiente):
    erro = _recusa(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY=chave_falsa("formato_antigo")))
    assert "ASAAS_API_KEY no formato antigo" in str(erro)


@pytest.mark.parametrize(
    "chave",
    [
        "$" + "aact_" + "hmlg_",
        chave_falsa("sandbox_sem_cifrao"),
        chave_falsa("formato_antigo_sem_cifrao"),
        "chave-de-teste",
        "$" + "aact_",
    ],
    ids=["so-o-prefixo", "sem-cifrao", "antiga-sem-cifrao", "texto-qualquer", "so-aact"],
)
def test_texto_que_nao_e_chave_do_asaas(chave):
    mensagem = str(_recusa(_ambiente(ASAAS_API_KEY=chave)))
    assert "ASAAS_API_KEY não é uma chave do Asaas" in mensagem
    assert "aspas simples" in mensagem


@pytest.mark.parametrize(
    "ambiente, forma",
    [
        ("producao", "sandbox"),
        ("sandbox", "producao"),
        ("sandbox", "formato_antigo"),
        ("producao", "formato_antigo"),
        ("sandbox", "sandbox_sem_cifrao"),
        ("producao", "producao_sem_cifrao"),
    ],
    ids=["outro-ambiente-p", "outro-ambiente-s", "antiga-s", "antiga-p", "sem-cifrao-s", "sem-cifrao-p"],
)
def test_nenhuma_recusa_traz_a_chave(ambiente, forma):
    chave = chave_falsa(forma)
    erro = _recusa(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY=chave))
    corpo = corpo_da_chave(chave)
    textos = (str(erro), repr(erro), str(erro.args))
    vazou = any(corpo in texto or corpo[:8] in texto or corpo[-8:] in texto for texto in textos)
    assert not vazou, "a chave apareceu na mensagem"


# ---- Mensagens exatas: cada recusa é a frase inteira, sem nada a mais ---------------------------


@pytest.mark.parametrize(
    "ambiente, mensagem",
    [
        ({}, "VESPER_AMBIENTE não definida: use sandbox ou producao"),
        (
            {"VESPER_AMBIENTE": "Producao"},
            "VESPER_AMBIENTE inválida: use exatamente sandbox ou producao, em minúsculas e sem espaços",
        ),
        ({"VESPER_AMBIENTE": "sandbox"}, "VESPER_DATABASE_URL não definida"),
        (
            {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO},
            "ASAAS_API_KEY não definida ou vazia (no painel, ponha o valor entre aspas simples)",
        ),
        (
            {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": "chave-de-teste"},
            "ASAAS_API_KEY não é uma chave do Asaas (no painel, ponha o valor entre aspas simples)",
        ),
        (
            {"VESPER_AMBIENTE": "sandbox", "VESPER_DATABASE_URL": BANCO, "ASAAS_BASE_URL": URL_SANDBOX},
            "ASAAS_BASE_URL não é aceita: a URL do Asaas vem de VESPER_AMBIENTE; tire a variável",
        ),
    ],
    ids=["ambiente-ausente", "ambiente-torto", "sem-banco", "sem-chave", "texto-qualquer", "base-url"],
)
def test_mensagem_exata_de_cada_recusa(ambiente, mensagem):
    recebida = str(_recusa(ambiente))
    assert recebida == mensagem


@pytest.mark.parametrize("ambiente", ["sandbox", "producao"])
def test_mensagem_exata_da_chave_no_formato_antigo(ambiente):
    recebida = str(_recusa(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY=chave_falsa("formato_antigo"))))
    assert recebida == "ASAAS_API_KEY no formato antigo: gere uma chave nova no Asaas"


@pytest.mark.parametrize("ambiente, prefixo_do_outro", [("producao", "hmlg_"), ("sandbox", "prod_")], ids=["producao", "sandbox"])
def test_so_o_prefixo_do_outro_ambiente_nao_e_chave_do_outro_ambiente(ambiente, prefixo_do_outro):
    """O prefixo sozinho não é chave de ambiente nenhum: a recusa é a do texto que não é chave."""
    recebida = str(_recusa(_ambiente(VESPER_AMBIENTE=ambiente, ASAAS_API_KEY="$" + "aact_" + prefixo_do_outro)))
    assert recebida == "ASAAS_API_KEY não é uma chave do Asaas (no painel, ponha o valor entre aspas simples)"


def test_repr_do_segredo_e_exato():
    texto = repr(Segredo(CANARIO))  # fora do assert: o pytest mostraria o argumento
    assert texto == "Segredo(***)"


# ---- Configuração só do banco (para o migrar) -----------------------------------------------------


def test_configuracao_do_banco_le_ambiente_e_url():
    cfg = ler_configuracao_do_banco({"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": BANCO})
    assert cfg.ambiente is Ambiente.PRODUCAO
    assert cfg.url_banco == BANCO
    assert "senha-do-banco" not in repr(cfg)


def test_configuracao_do_banco_falha_sem_ambiente():
    with pytest.raises(ConfiguracaoInvalida, match="VESPER_AMBIENTE não definida"):
        ler_configuracao_do_banco({"VESPER_DATABASE_URL": BANCO})


def test_configuracao_do_banco_falha_sem_url():
    with pytest.raises(ConfiguracaoInvalida, match="VESPER_DATABASE_URL não definida"):
        ler_configuracao_do_banco({"VESPER_AMBIENTE": "sandbox"})


# ---- Banco e chave obrigatórios --------------------------------------------------------------------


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


@pytest.mark.parametrize("valor", ["", "   "], ids=["vazia", "so-espacos"])
def test_chave_vazia_lembra_as_aspas_simples(valor):
    """Sem aspas simples no painel, o Compose lê `$aact_...` como variável; quando o corpo todo
    parece nome de variável, a chave chega vazia (Review Focus 1). A recusa lembra as aspas."""
    with pytest.raises(ConfiguracaoInvalida) as recusa:
        ler_configuracao({"VESPER_AMBIENTE": "producao", "VESPER_DATABASE_URL": BANCO, "ASAAS_API_KEY": valor})
    mensagem = str(recusa.value)
    assert "ASAAS_API_KEY" in mensagem
    assert "aspas simples" in mensagem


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
