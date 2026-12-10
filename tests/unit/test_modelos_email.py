r"""Textos do lembrete por e-mail e a regra do nome.

O nome passa pela validação do WhatsApp (`validar_parametro`); acima de 100 caracteres, ou com
cara de link, vira a saudação genérica. Todo caractere invisível ou parecido com outro é escrito
como escape. Os textos são os aprovados pelo dono em 2026-12-09.
"""

import re
from datetime import date
from pathlib import Path

import pytest

from tests.textos_externos import LEGITIMOS, MALICIOSOS
from vesper_cobranca.envio.link import HOSTS_DE_FATURA
from vesper_cobranca.envio.modelos import ParametroInvalido
from vesper_cobranca.envio.modelos_email import (
    ASSINATURA,
    LIMITE_DO_NOME,
    MODELO_EMAIL_POR_ETAPA,
    RODAPE,
    NomeGenerico,
    escolher_nome,
    montar_assunto,
    montar_corpo,
    renderizar_assunto,
    renderizar_corpo,
)
from vesper_cobranca.regra import Etapa

DOCUMENTO = Path(__file__).resolve().parents[2] / "docs" / "modelos-email.md"
VENCIMENTO = date(2026, 3, 13)
LINK = "https://sandbox.asaas.com/i/exemplo"
RODAPE_APROVADO = (
    "Se já pagou, desconsidere esta mensagem.\n"
    "Nosso link de pagamento é sempre do Asaas. Desconfie de qualquer outro.\n"
    "Se tiver dúvidas ou não quiser mais receber estes lembretes por e-mail, responda a esta mensagem."
)
FIM = "\n\n" + RODAPE_APROVADO + "\n\nVesper\n"

TEXTOS = {
    Etapa.D_MENOS_3: (
        "email_lembrete_vencimento",
        "Lembrete: fatura da Vesper de R$ 1.234,56 vence em 13/03/2026",
        "Olá, Ana!\n\n"
        "Passando para lembrar que a fatura da Vesper no valor de R$ 1.234,56 vence em 13/03/2026.\n\n"
        "Você pode pagar por este link:\n" + LINK + FIM,
        "Olá!",
    ),
    Etapa.D0: (
        "email_vencimento_hoje",
        "Sua fatura da Vesper de R$ 1.234,56 vence hoje, 13/03/2026",
        "Olá, Ana!\n\n"
        "A fatura da Vesper no valor de R$ 1.234,56 vence hoje, 13/03/2026.\n\n"
        "Link para pagamento:\n" + LINK + FIM,
        "Olá!",
    ),
    Etapa.D_MAIS_3: (
        "email_fatura_em_aberto",
        "Fatura da Vesper de R$ 1.234,56 vencida em 13/03/2026",
        "Olá, Ana.\n\n"
        "Ainda não identificamos o pagamento da fatura da Vesper no valor de R$ 1.234,56, que venceu "
        "em 13/03/2026.\n\n"
        "Para pagar, use este link:\n" + LINK + FIM,
        "Olá.",
    ),
}
ETAPAS = list(TEXTOS)
IDS_ETAPAS = [etapa.value for etapa in ETAPAS]


def test_modelo_por_etapa():
    assert {etapa: modelo.nome for etapa, modelo in MODELO_EMAIL_POR_ETAPA.items()} == {
        etapa: texto[0] for etapa, texto in TEXTOS.items()
    }


@pytest.mark.parametrize("etapa", ETAPAS, ids=IDS_ETAPAS)
def test_textos_exatos(etapa):
    modelo = MODELO_EMAIL_POR_ETAPA[etapa]
    _, assunto, corpo, _ = TEXTOS[etapa]
    assert montar_assunto(modelo, 123456, VENCIMENTO) == assunto
    assert montar_corpo(modelo, "Ana", 123456, VENCIMENTO, LINK) == corpo


@pytest.mark.parametrize("etapa", ETAPAS, ids=IDS_ETAPAS)
@pytest.mark.parametrize("motivo", list(NomeGenerico), ids=[m.value for m in NomeGenerico])
def test_saudacao_generica(etapa, motivo):
    modelo = MODELO_EMAIL_POR_ETAPA[etapa]
    _, _, corpo, generica = TEXTOS[etapa]
    com_generica = montar_corpo(modelo, motivo, 123456, VENCIMENTO, LINK)
    assert com_generica == generica + corpo[corpo.index("\n\n") :]
    assert com_generica.startswith(generica + "\n\n")


def test_rodape_exato():
    assert RODAPE == RODAPE_APROVADO
    assert ASSINATURA == "Vesper"


def test_rodape_so_promete_o_que_o_portao_do_link_garante():
    # "Nosso link de pagamento é sempre do Asaas": só é verdade enquanto o portão do link aceitar
    # apenas hosts do Asaas. Um host de fora aqui exige mudar o rodapé junto.
    hosts = [host for valores in HOSTS_DE_FATURA.values() for host in valores]
    assert hosts
    assert [host for host in hosts if host != "asaas.com" and not host.endswith(".asaas.com")] == []


def _secoes_do_documento() -> tuple[str, dict[str, str]]:
    texto = DOCUMENTO.read_text(encoding="utf-8")
    preambulo, *secoes = re.split(r"^## ", texto, flags=re.MULTILINE)
    return preambulo, {secao.split("\n", 1)[0].strip(): secao for secao in secoes}


def _blocos(texto: str) -> list[str]:
    return re.findall(r"^```text\n(.*?)\n```$", texto, flags=re.MULTILINE | re.DOTALL)


def test_documento_igual_ao_codigo():
    preambulo, secoes = _secoes_do_documento()
    assert _blocos(preambulo) == [RODAPE + "\n\n" + ASSINATURA]
    assert set(secoes) == {modelo.nome for modelo in MODELO_EMAIL_POR_ETAPA.values()}
    for modelo in MODELO_EMAIL_POR_ETAPA.values():
        secao = secoes[modelo.nome]
        linhas = secao.splitlines()
        assert "Assunto: " + renderizar_assunto(modelo, "{valor}", "{vencimento}") in linhas, modelo.nome
        corpo = renderizar_corpo(modelo, "{nome}", "{valor}", "{vencimento}", "{link}")
        assert _blocos(secao) == [corpo.removesuffix("\n")], modelo.nome
        assert "Saudação genérica: " + modelo.saudacao_generica in linhas, modelo.nome


@pytest.mark.parametrize("valor", [0, 1, 123456789012], ids=["zero", "um", "grande"])
@pytest.mark.parametrize("etapa", ETAPAS, ids=IDS_ETAPAS)
def test_assunto_e_ascii_imprimivel(etapa, valor):
    assunto = montar_assunto(MODELO_EMAIL_POR_ETAPA[etapa], valor, VENCIMENTO)
    assert assunto.isascii()
    assert assunto.isprintable()


PARECE_LINK = {
    "https": "https://exemplo.com",
    "http_no_meio": "Ana http://x.example",
    "www": "www.exemplo.com",
    "www_maiusculo": "WWW.EXEMPLO.COM",
    "dominio": "exemplo.com",
    "dominio_com_br": "Ana exemplo.com.br",
    "arroba": "ana@example.com",
    "nome_com_ponto": "Ana.Paula",  # o custo declarado da regra
    "largura_total": "\uff57\uff57\uff57\uff0e\uff45\uff58\uff0e\uff43\uff4f\uff4d",
    "ponto_ideografico": "exemplo\u3002com",
    "cirilico": "\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444",
    "bcc": "Ana Bcc: x@example.com",
    # Cada marca sozinha, sem um ponto seguido de duas letras que a regra do ponto pegaria.
    "protocolo_sem_ponto": "Ana https://123",
    "www_sem_letras_depois": "Ana Www.123",
    "arroba_sem_ponto": "Ana@empresa",
    "ponto_no_indice_1": "x.co",
    "rotulo_de_uma_letra": "Ana x.co",
}


@pytest.mark.parametrize("caso", PARECE_LINK)
def test_nome_que_parece_link_vira_generico(caso):
    escolhido = escolher_nome(PARECE_LINK[caso])
    virou_generico = escolhido is NomeGenerico.PARECE_LINK
    assert virou_generico is True, f"nome com cara de link na saudação, caso {caso}"  # sem o valor


# O id é o padrão do pytest, que já escapa o que não é ASCII. Um `ids=` que escapa antes faz o
# pytest escapar a barra de novo, e o id com duas barras não volta a ser achado num segundo
# pytest.main no mesmo processo, que é como o mutmut roda.
# `.Net Consultoria`: o ponto no começo não tem caractere antes, então não é a marca do ponto.
@pytest.mark.parametrize("nome", [*LEGITIMOS, "J. Silva", "Maria Ltda.", "São Paulo Comércio", "Ana", ".Net Consultoria"])
def test_nome_legitimo_passa_igual(nome):
    assert escolher_nome(nome) == nome


BARRADOS = {
    **{caso: MALICIOSOS[caso][0] for caso in ("rlo", "achado", "largura_zero", "tab_quebra", "separadores")},
    "crlf_bcc": "Ana\r\nBcc: x@example.com",
    "cinco_espacos": "Ana     Souza",
}


@pytest.mark.parametrize("caso", BARRADOS)
def test_nome_barrado_pela_validacao_do_whatsapp(caso):
    with pytest.raises(ParametroInvalido) as erro:
        escolher_nome(BARRADOS[caso])
    assert erro.value.posicao == 1
    assert BARRADOS[caso] not in str(erro.value)
    assert "Ana" not in str(erro.value) and "Guto" not in str(erro.value)


def test_limite_do_nome():
    assert LIMITE_DO_NOME == 100
    assert escolher_nome("a" * 100) == "a" * 100
    assert escolher_nome("a" * 101) is NomeGenerico.LONGO
    assert escolher_nome("a" * 10_000) is NomeGenerico.LONGO
    emojis = "\U0001f600" * 50  # 50 pontos de código, 100 unidades UTF-16
    assert escolher_nome(emojis) == emojis


def test_validacao_vem_antes_do_tamanho():
    with pytest.raises(ParametroInvalido):
        escolher_nome("a" * 100 + "\u202e")


def test_nome_com_marcador_de_substituicao_fica_literal():
    modelo = MODELO_EMAIL_POR_ETAPA[Etapa.D0]
    corpo = montar_corpo(modelo, "{{4}} {{2}} {{3}}", 123456, VENCIMENTO, LINK)
    _, _, esperado, _ = TEXTOS[Etapa.D0]
    assert corpo == esperado.replace("Olá, Ana!", "Olá, {{4}} {{2}} {{3}}!", 1)
