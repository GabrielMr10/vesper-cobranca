"""Comandos `enviar`, `autorizar-whatsapp` e `revogar-whatsapp` de ponta a ponta: saída exata,
códigos de saída, janela (CA2), só o enviador falso (CA8) e nada de telefone, link ou chave no log.

O `enviar` roda o WhatsApp e depois o e-mail, cada canal com a própria proteção. O cliente falso
tem e-mail; sem `autorizar-email`, os lembretes de e-mail saem como `nao_autorizado`."""

import io
import json
import logging
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import OperationalError

from tests.fakes.asaas_fake import FakeAsaas
from tests.enderecos_externos import REMETENTE
from tests.fakes.relogio import RelogioDeFuncao, RelogioFixo
from tests.ids_externos import CASOS, MARCADOR, NAO_VAI_AO_BANCO, fora_do_formato
from tests.integracao.id_no_banco import (
    consultas_de_cobranca,
    lembrete_de_email_da_mesma_cobranca,
    lembrete_de_whatsapp,
    trocar_id_da_cobranca,
)
from tests.textos_externos import IDS_FORA_DO_ASCII, MALICIOSOS, linhas_com_barrado
from tests.fakes.ambiente import ambiente_de_teste, chave_falsa
from vesper_cobranca import cli
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_OK, CODIGO_USO, main
from vesper_cobranca.config import URL_DO_ASAAS, Ambiente
from vesper_cobranca.envio.enviador import EnviadorFalso, MensagemWhatsApp
from vesper_cobranca.envio.enviador_email import EnviadorEmailFalso, MensagemEmail
from vesper_cobranca.envio.modelos import MODELO_POR_ETAPA, renderizar, unidades_utf16
from vesper_cobranca.regra import Etapa

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
CABECALHO = "ENVIO FALSO — nenhuma mensagem saiu"
TELEFONE = "11911112222"
EMAIL_ANA = "ana@example.com"
OUTRO_TELEFONE = "11988887777"
CHAVE = chave_falsa("sandbox")
CANARIO = chave_falsa("sandbox")  # o mesmo valor: o nome diz o papel no teste
RODAPE = (
    "    Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, "
    "fale com a Vesper pelo [contato]."
)


def _ambiente(url_banco: str, chave: str = CHAVE, remetente: str | None = None) -> dict[str, str]:
    ambiente = ambiente_de_teste(url_banco, ASAAS_API_KEY=chave)
    if remetente is not None:
        ambiente["VESPER_EMAIL_REMETENTE"] = remetente
    return ambiente


def _rodar(url_banco, fake, *argv, **opcoes):
    codigo, saida = _rodar_cru(url_banco, fake, *argv, **opcoes)
    return codigo, saida.splitlines()


def _rodar_cru(
    url_banco,
    fake,
    *argv,
    instante=AGORA,
    relogio=None,
    enviador=None,
    enviador_email=None,
    chave=CHAVE,
    celular=TELEFONE,
    email=EMAIL_ANA,
    remetente=None,
):
    saida = io.StringIO()
    codigo = main(
        list(argv),
        ambiente=_ambiente(url_banco, chave, remetente),
        relogio=relogio or RelogioFixo(instante),
        transporte=fake.transporte(),
        saida=saida,
        enviador=enviador,
        enviador_email=enviador_email,
        ler_celular=lambda: celular,  # o que o operador digitaria
        ler_email=lambda: email,
    )
    return codigo, saida.getvalue()


def _fake(*cobrancas: str) -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone=TELEFONE, email="ana@example.com")
    for asaas_id in cobrancas or ("pay_1",):
        fake.adicionar_cobranca(asaas_id, "cus_1", HOJE, valor="1234.50")
    return fake


def _preparar(url_banco, *cobrancas, autorizar=True, autorizar_email=False, chave=CHAVE) -> FakeAsaas:
    fake = _fake(*cobrancas)
    assert _rodar(url_banco, fake, "planejar", chave=chave)[0] == CODIGO_OK
    if autorizar:
        assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1", chave=chave)[0] == CODIGO_OK
    if autorizar_email:
        assert _rodar(url_banco, fake, "autorizar-email", "cus_1", chave=chave)[0] == CODIGO_OK
    return fake


def _lembrete_id(banco, asaas_id: str, canal: str = "whatsapp") -> int:
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT l.id FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE c.asaas_id = :a AND l.canal = :c"
            ),
            {"a": asaas_id, "c": canal},
        ).scalar_one()


def _secoes(linhas: list[str]) -> tuple[list[str], list[str]]:
    """O cabeçalho, a seção do WhatsApp, uma linha em branco e a seção do e-mail: devolve as duas
    seções, conferindo o cabeçalho e a linha em branco entre elas."""
    assert linhas[0] == CABECALHO
    inicios = [i for i, linha in enumerate(linhas) if linha.startswith("Lembretes de e-mail de ")]
    assert len(inicios) == 1, f"a saída não tem uma seção do e-mail: {linhas}"
    inicio = inicios[0]
    assert linhas[inicio - 1] == ""
    return linhas[1 : inicio - 1], linhas[inicio:]


def _secao_email(enviados: list[str], nao_enviados: list[str]) -> list[str]:
    return [
        "Lembretes de e-mail de 2026-03-10 (America/Sao_Paulo)",
        "",
        "Enviados",
        *(enviados or ["(nenhum)"]),
        "",
        "Não enviados",
        *(nao_enviados or ["(nenhum)"]),
        "",
        f"Resumo: {len(enviados)} enviados, {len(nao_enviados)} não enviados",
    ]


def _envios(banco) -> list[str]:
    with banco.connect() as conexao:
        return list(conexao.execute(sa.text("SELECT status FROM envios ORDER BY id")).scalars())


def _autorizacao(banco) -> tuple:
    with banco.connect() as conexao:
        return tuple(
            conexao.execute(
                sa.text(
                    "SELECT autorizado_whatsapp, autorizado_whatsapp_telefone, autorizado_whatsapp_em "
                    "FROM clientes"
                )
            ).one()
        )


@pytest.mark.parametrize(
    "instante, codigo_esperado, chamadas, hora_sp",
    [
        (datetime(2026, 3, 10, 10, 59, tzinfo=timezone.utc), CODIGO_USO, 0, "07:59"),
        (datetime(2026, 3, 10, 11, 0, tzinfo=timezone.utc), CODIGO_OK, 1, "08:00"),
        (datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc), CODIGO_OK, 1, "19:59"),
        (datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc), CODIGO_USO, 0, "20:00"),
    ],
)
def test_janela_de_ponta_a_ponta(banco, url_banco, instante, codigo_esperado, chamadas, hora_sp):
    fake = _preparar(url_banco)
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    codigo, linhas = _rodar(url_banco, fake, "enviar", instante=instante, enviador=enviador)

    assert codigo == codigo_esperado
    assert linhas[0] == CABECALHO
    assert len(enviador.chamadas) == chamadas
    if codigo_esperado == CODIGO_USO:
        assert linhas == [
            CABECALHO,
            f"Fora da janela de envio (08:00–20:00, America/Sao_Paulo): agora são {hora_sp}. "
            "Nada foi enviado.",
        ]
        assert fake.requisicoes[antes:] == []
        assert _envios(banco) == []
    else:
        assert _envios(banco) == ["enviado"]


def test_saida_lista_enviados_e_nao_enviados_sem_telefone(banco, url_banco, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    fake = _preparar(url_banco, "pay_1", "pay_2")
    fake.alterar_cobranca("pay_2", status="RECEIVED")

    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert linhas == [
        CABECALHO,
        "Lembretes de WhatsApp de 2026-03-10 (America/Sao_Paulo)",
        "",
        "Enviados",
        f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | vesper_vencimento_hoje | falso-1",
        "    Olá, Ana! A fatura da Vesper no valor de R$ 1.234,50 vence hoje, 10/03/2026.",
        "    Link para pagamento: https://sandbox.asaas.com/i/exemplo",
        RODAPE,
        "",
        "Não enviados",
        f"{_lembrete_id(banco, 'pay_2')} | pay_2 | D0 | paga_na_checagem | RECEIVED",
        "",
        "Resumo: 1 enviados, 1 não enviados",
        "",
        *_secao_email(
            [],
            [
                f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | nao_autorizado | -",
                f"{_lembrete_id(banco, 'pay_2', 'email')} | pay_2 | D0 | nao_autorizado | -",
            ],
        ),
    ]
    capturado = capsys.readouterr()
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        assert TELEFONE not in texto
        assert "911112222" not in texto
        assert "+55" not in texto
    assert "sandbox.asaas.com/i/" not in caplog.text  # o link só aparece na prévia do modo falso


def test_saida_sem_lembretes(banco, url_banco):
    fake = _fake()
    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert linhas == [
        CABECALHO,
        "Lembretes de WhatsApp de 2026-03-10 (America/Sao_Paulo)",
        "",
        "Enviados",
        "(nenhum)",
        "",
        "Não enviados",
        "(nenhum)",
        "",
        "Resumo: 0 enviados, 0 não enviados",
        "",
        *_secao_email([], []),
    ]
    assert fake.requisicoes == []


def test_codigo_1_quando_o_enviador_falha(banco, url_banco):
    fake = _preparar(url_banco)
    enviador = EnviadorFalso(falhar_quando=lambda _m: True)

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador=enviador)

    assert codigo == CODIGO_FALHA
    whatsapp, email = _secoes(linhas)
    assert f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | falha_no_envio | falha_simulada" in whatsapp
    assert whatsapp[-1] == "Resumo: 0 enviados, 1 não enviados"
    assert email == _secao_email([], [f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | nao_autorizado | -"])
    assert _envios(banco) == ["falhou"]


def test_codigo_0_com_bloqueios_legitimos(banco, url_banco):
    fake = _preparar(url_banco, "pay_1", "pay_2", autorizar=False)

    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    whatsapp, email = _secoes(linhas)
    assert whatsapp == [
        "Lembretes de WhatsApp de 2026-03-10 (America/Sao_Paulo)",
        "",
        "Enviados",
        "(nenhum)",
        "",
        "Não enviados",
        f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | nao_autorizado | -",
        f"{_lembrete_id(banco, 'pay_2')} | pay_2 | D0 | nao_autorizado | -",
        "",
        "Resumo: 0 enviados, 2 não enviados",
    ]
    assert email == _secao_email(
        [],
        [
            f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | nao_autorizado | -",
            f"{_lembrete_id(banco, 'pay_2', 'email')} | pay_2 | D0 | nao_autorizado | -",
        ],
    )
    assert _envios(banco) == []


class _OutroEnviador:
    """Tem a mesma interface, mas não é o falso: o comando não pode aceitá-lo."""

    def __init__(self) -> None:
        self.chamadas: list[MensagemWhatsApp] = []

    def enviar(self, mensagem: MensagemWhatsApp) -> str:
        self.chamadas.append(mensagem)
        return "real-1"


class _FalsoDisfarcado(EnviadorFalso):
    pass


@pytest.mark.parametrize("enviador", [_OutroEnviador(), _FalsoDisfarcado()], ids=["outro", "subclasse"])
def test_comando_so_aceita_o_enviador_falso(banco, url_banco, enviador):
    fake = _preparar(url_banco)
    antes = len(fake.requisicoes)

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador=enviador)

    assert codigo == CODIGO_USO
    assert linhas == [CABECALHO, "Só o enviador falso é aceito neste incremento"]
    assert enviador.chamadas == []
    assert fake.requisicoes[antes:] == []
    assert _envios(banco) == []


@pytest.mark.parametrize(
    "argv",
    [["enviar", "extra"], ["enviar", "--data", "2026-03-10"], ["enviar", "--real"]],
)
def test_enviar_nao_aceita_argumentos(banco, url_banco, argv):
    fake = _preparar(url_banco)
    enviador = EnviadorFalso()
    antes = len(fake.requisicoes)

    codigo, linhas = _rodar(url_banco, fake, *argv, enviador=enviador)

    assert codigo == CODIGO_USO
    assert linhas[0].startswith("Uso inválido:")
    assert enviador.chamadas == []
    assert fake.requisicoes[antes:] == []


def test_autorizar_e_revogar_pelo_comando(banco, url_banco, caplog):
    caplog.set_level(logging.INFO)
    fake = _preparar(url_banco, autorizar=False)
    antes = len(fake.requisicoes)

    assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1") == (
        CODIGO_OK,
        ["Cliente cus_1 autorizado para WhatsApp em 2026-03-10 12:00 (America/Sao_Paulo)"],
    )
    assert _autorizacao(banco) == (True, "+5511911112222", AGORA)
    assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1", instante=AGORA + timedelta(days=1)) == (
        CODIGO_OK,
        [
            "Cliente cus_1 já estava autorizado com este número desde 2026-03-10 12:00 "
            "(America/Sao_Paulo); nada mudou"
        ],
    )
    _trocar_telefone(banco, OUTRO_TELEFONE)
    assert _rodar(
        url_banco, fake, "autorizar-whatsapp", "cus_1", instante=AGORA + timedelta(days=1), celular=OUTRO_TELEFONE
    ) == (
        CODIGO_OK,
        [
            "Cliente cus_1 autorizado para WhatsApp em 2026-03-11 12:00 (America/Sao_Paulo). "
            "Atenção: a autorização anterior era de outro número e foi substituída"
        ],
    )
    assert _autorizacao(banco) == (True, "+5511988887777", AGORA + timedelta(days=1))
    assert _rodar(url_banco, fake, "revogar-whatsapp", "cus_1") == (
        CODIGO_OK,
        ["Autorização de WhatsApp do cliente cus_1 revogada"],
    )
    assert _autorizacao(banco) == (False, None, None)
    assert _rodar(url_banco, fake, "revogar-whatsapp", "cus_1") == (
        CODIGO_OK,
        ["Cliente cus_1 não estava autorizado; nada mudou"],
    )
    assert fake.requisicoes[antes:] == []  # autorizar e revogar não falam com o Asaas
    for forma in (TELEFONE, "+5511911112222", OUTRO_TELEFONE, "+5511988887777", "ana@example.com"):
        assert forma not in caplog.text


def test_telefone_mudou_no_asaas_sai_com_1_ate_reautorizar(banco, url_banco, capsys, caplog):
    """CA1 de ponta a ponta: a sincronização traz o celular novo; o enviar sai com 1 até alguém
    reautorizar (ou revogar). Nenhum dos dois números aparece na saída nem no log."""
    caplog.set_level(logging.DEBUG)
    fake = _preparar(url_banco)  # autorizado com TELEFONE
    fake.adicionar_cliente("cus_1", nome="Ana", telefone=OUTRO_TELEFONE, email="ana@example.com")
    assert _rodar(url_banco, fake, "planejar")[0] == CODIGO_OK

    codigo, barrado = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_FALHA
    pay_1 = _lembrete_id(banco, "pay_1")
    assert f"{pay_1} | pay_1 | D0 | telefone_mudou_desde_autorizacao | cliente=cus_1" in barrado
    assert _envios(banco) == []

    assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1", celular=OUTRO_TELEFONE)[0] == CODIGO_OK
    codigo, enviado = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert _envios(banco) == ["enviado"]
    texto = "\n".join(barrado + enviado) + capsys.readouterr().out + caplog.text
    for forma in (TELEFONE, "+5511911112222", "91111-2222", OUTRO_TELEFONE, "+5511988887777", "98888-7777"):
        assert forma not in texto


def _trocar_telefone(banco, telefone: str) -> None:
    """O que a sincronização faz quando o celular muda no Asaas."""
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET telefone = :t"), {"t": telefone})


@pytest.mark.parametrize(
    "telefone_no_banco, digitado, mensagem",
    [
        (
            "1133334444",
            TELEFONE,
            "Cliente cus_1 não tem celular válido no Asaas: corrija o telefone no Asaas e rode "
            "`vesper-cobranca planejar` antes de autorizar. Nada mudou",
        ),
        (TELEFONE, "1133334444", "O número digitado não é um celular brasileiro válido. Nada mudou"),
        (
            TELEFONE,
            OUTRO_TELEFONE,
            "O número digitado não é o celular do cliente cus_1 no Asaas. Se o Asaas estiver errado, "
            "corrija lá e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou",
        ),
    ],
)
def test_recusas_pelo_comando_saem_com_2(banco, url_banco, telefone_no_banco, digitado, mensagem):
    fake = _preparar(url_banco, autorizar=False)
    _trocar_telefone(banco, telefone_no_banco)

    assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1", celular=digitado) == (CODIGO_USO, [mensagem])
    assert _autorizacao(banco) == (False, None, None)


@pytest.mark.parametrize("comando", ["autorizar-whatsapp", "revogar-whatsapp"])
def test_cliente_inexistente_sai_com_2(banco, url_banco, comando):
    fake = _preparar(url_banco, autorizar=False)

    codigo, linhas = _rodar(url_banco, fake, comando, "cus_nao_existe")

    assert codigo == CODIGO_USO
    assert linhas == [
        "Cliente cus_nao_existe não encontrado no banco: rode `vesper-cobranca planejar` antes"
    ]
    assert _autorizacao(banco) == (False, None, None)


@pytest.mark.parametrize(
    "argv", [["autorizar-whatsapp"], ["revogar-whatsapp"], ["autorizar-whatsapp", "cus_1", "cus_2"]]
)
def test_autorizacao_exige_um_id(banco, url_banco, argv):
    fake = _preparar(url_banco, autorizar=False)

    codigo, linhas = _rodar(url_banco, fake, *argv)

    assert codigo == CODIGO_USO
    assert linhas[0].startswith("Uso inválido:")
    assert _autorizacao(banco) == (False, None, None)


def test_chave_nao_aparece_na_saida_do_enviar(banco, url_banco, capsys, caplog):
    caplog.set_level(logging.DEBUG)  # raiz em DEBUG: inclui httpx e httpcore
    fake = _preparar(url_banco, "pay_1", "pay_2", chave=CANARIO)
    fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_2")

    codigo, linhas = _rodar(url_banco, fake, "enviar", chave=CANARIO)

    assert codigo == CODIGO_FALHA
    capturado = capsys.readouterr()
    vazou = any(CANARIO in texto for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text))
    assert not vazou, "a chave apareceu na saída, no stderr ou no log"


def _linha_antiga(
    banco, url_banco, novo_id: str, *, autorizar: bool = False, autorizar_email: bool = False
) -> tuple[FakeAsaas, int, int]:
    """Planeja com `pay_1` e troca o id direto no banco; devolve o fake, o lembrete de WhatsApp e
    quantas requisições o fake já tinha recebido."""
    fake = _preparar(url_banco, "pay_1", autorizar=autorizar, autorizar_email=autorizar_email)
    lembrete = lembrete_de_whatsapp(banco, "pay_1")
    trocar_id_da_cobranca(banco, "pay_1", novo_id)
    return fake, lembrete, len(fake.recebidas)


# Segurança, PR A (M9): o id da cobrança lido do banco sai marcado na linha de não enviado.
# PR dos ids: o veículo é uma linha antiga (o id gravado direto no banco), porque do Asaas um id
# assim não passa mais. O portão `nao_autorizado` vem antes da reconsulta.
@pytest.mark.parametrize("caractere", IDS_FORA_DO_ASCII, ids=lambda c: f"U+{ord(c):04X}")
def test_id_da_cobranca_sai_marcado_no_enviar(banco, url_banco, caractere):
    fake, lembrete, antes = _linha_antiga(banco, url_banco, "pay_1" + caractere)

    codigo, saida = _rodar_cru(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert f"{lembrete} | pay_1? | D0 | nao_autorizado | -" in saida.split("\n")
    assert linhas_com_barrado(saida) == []
    assert consultas_de_cobranca(fake, antes) == []


@pytest.mark.parametrize(("cru", "terminal", "log"), list(MALICIOSOS.values()), ids=list(MALICIOSOS))
def test_id_do_banco_sai_marcado_no_enviar(banco, url_banco, cru, terminal, log):
    fake, lembrete, antes = _linha_antiga(banco, url_banco, "pay_" + cru)

    codigo, saida = _rodar_cru(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert f"{lembrete} | pay_{terminal} | D0 | nao_autorizado | -" in saida.split("\n")
    assert linhas_com_barrado(saida) == []
    assert consultas_de_cobranca(fake, antes) == []



# Segurança, PR A (CA3): caractere proibido ou corpo longo: não envia, motivo na saída e no log, saída 1.
def _nome_com_corpo(unidades: int) -> str:
    link = "https://sandbox.asaas.com/i/exemplo"  # invoiceUrl de tests/fakes/respostas/cobranca.json
    base = unidades_utf16(renderizar(MODELO_POR_ETAPA[Etapa.D0], ("", "R$ 1.234,50", f"{HOJE:%d/%m/%Y}", link)))
    return "A" * (unidades - base)


@pytest.mark.parametrize(
    ("caso", "motivo", "detalhe"),
    [
        ("caractere", "parametro_invalido", "{{1}} contém caractere proibido U+202E"),
        ("corpo", "corpo_acima_do_limite", "1025 de 1024"),
    ],
    ids=["caractere", "corpo"],
)
def test_texto_externo_proibido_ou_longo_sai_com_1(banco, url_banco, caplog, caso, motivo, detalhe):
    caplog.set_level(logging.INFO)
    fake = FakeAsaas()
    nome = "Ana \u202eLTDA" if caso == "caractere" else _nome_com_corpo(1025)
    fake.adicionar_cliente("cus_1", nome=nome, telefone=TELEFONE, email="ana@example.com")
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor="1234.50")
    assert _rodar(url_banco, fake, "planejar")[0] == CODIGO_OK
    assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1")[0] == CODIGO_OK
    enviador = EnviadorFalso()

    codigo, saida = _rodar_cru(url_banco, fake, "enviar", enviador=enviador)

    assert codigo == CODIGO_FALHA
    assert enviador.chamadas == []
    assert f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | {motivo} | {detalhe}" in saida.split("\n")
    assert linhas_com_barrado(saida) == []
    assert f"motivo={motivo}" in caplog.text
    assert _envios(banco) == []


# Segurança, PR dos ids (CA2 e CA5): o id fora do formato lido do banco chega à reconsulta, que o
# recusa. Nenhuma requisição, nenhum envio, falha visível, e o valor não é repetido.
ID_RUIM = fora_do_formato("pay_")["barra"]
_GUARDADOS_NO_BANCO = [caso for caso in CASOS if caso not in NAO_VAI_AO_BANCO]


@pytest.mark.parametrize("caso", _GUARDADOS_NO_BANCO)
def test_id_fora_do_formato_no_banco_nao_consulta_nem_envia(banco, url_banco, caso):
    # E12: o cliente é autorizado também para e-mail, com o remetente configurado, para os dois
    # canais chegarem à reconsulta (o portão `nao_autorizado` do e-mail viria antes dela).
    fake, lembrete, antes = _linha_antiga(
        banco, url_banco, fora_do_formato("pay_")[caso], autorizar=True, autorizar_email=True
    )
    lembrete_email = lembrete_de_email_da_mesma_cobranca(banco, lembrete)
    enviador = EnviadorFalso()
    enviador_email = EnviadorEmailFalso()

    codigo, saida = _rodar_cru(
        url_banco, fake, "enviar", enviador=enviador, enviador_email=enviador_email, remetente=REMETENTE
    )

    assert codigo == CODIGO_FALHA
    # A linha do lembrete, e só ela: se o id for repetido, o vermelho mostra a linha como saiu.
    assert [linha for linha in saida.split("\n") if linha.startswith(f"{lembrete} | ")] == [
        f"{lembrete} | - | D0 | id_fora_do_formato | -"
    ]
    # O mesmo para o lembrete de e-mail, numa asserção separada: a de cima continua a primeira.
    assert [linha for linha in saida.split("\n") if linha.startswith(f"{lembrete_email} | ")] == [
        f"{lembrete_email} | - | D0 | id_fora_do_formato | -"
    ]
    assert MARCADOR not in saida
    assert consultas_de_cobranca(fake, antes) == []
    assert _envios(banco) == []
    assert enviador.chamadas == []
    assert enviador_email.chamadas == []


# O par (condição do dono): o `-` é só para o id fora do formato. Um id válido continua aparecendo.
def test_id_valido_continua_aparecendo_quando_a_consulta_falha(banco, url_banco):
    fake = _preparar(url_banco, "pay_1")
    lembrete = lembrete_de_whatsapp(banco, "pay_1")
    fake.falhar("cobranca", "timeout", na_chamada=2, cobranca_id="pay_1")  # a 1ª consulta foi a do planejar

    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_FALHA
    assert f"{lembrete} | pay_1 | D0 | falha_na_consulta | timeout" in linhas


# Review Focus 3: um id ruim entre bons não para os outros lembretes.
def test_um_id_fora_do_formato_nao_para_os_outros(banco, url_banco):
    fake = _preparar(url_banco, "pay_1", "pay_2")
    ruim, bom = lembrete_de_whatsapp(banco, "pay_1"), lembrete_de_whatsapp(banco, "pay_2")
    trocar_id_da_cobranca(banco, "pay_1", ID_RUIM)

    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_FALHA
    assert f"{ruim} | - | D0 | id_fora_do_formato | -" in linhas
    assert f"{bom} | pay_2 | D0 | vesper_vencimento_hoje | falso-1" in linhas
    assert _envios(banco) == ["enviado"]


# ---- Os dois canais: e-mail depois do WhatsApp, cada um com a própria proteção ----------------

LINHA_ERRO_WHATSAPP = (
    "Erro inesperado no canal WhatsApp (RuntimeError): canal interrompido; o que já foi enviado "
    "está registrado na tabela envios"
)
LINHA_ERRO_EMAIL = (
    "Erro inesperado no canal e-mail (RuntimeError): canal interrompido; o que já foi enviado "
    "está registrado na tabela envios"
)


def _envios_por_canal(banco) -> list[tuple[str, str]]:
    with banco.connect() as conexao:
        return [tuple(linha) for linha in conexao.execute(sa.text("SELECT canal, status FROM envios ORDER BY id"))]


def _linha_email_enviado(banco, asaas_id: str = "pay_1", id_provedor: str = "falso-email-1") -> str:
    return f"{_lembrete_id(banco, asaas_id, 'email')} | {asaas_id} | D0 | email_vencimento_hoje | {id_provedor}"


def _destinos_de_email(enviador: EnviadorEmailFalso) -> list[str]:
    return [mensagem.destinatario for mensagem in enviador.chamadas]


def test_saida_do_email_lista_enviados_sem_endereco_nem_nome(banco, url_banco, capsys, caplog):
    fake = _preparar(url_banco, "pay_1", "pay_2", autorizar=False, autorizar_email=True)
    fake.alterar_cobranca("pay_2", status="RECEIVED")
    enviador_email = EnviadorEmailFalso()
    caplog.clear()
    caplog.set_level(logging.DEBUG)

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador_email=enviador_email, remetente=REMETENTE)

    assert codigo == CODIGO_OK
    _, email = _secoes(linhas)
    assert email == _secao_email(
        [_linha_email_enviado(banco)],
        [f"{_lembrete_id(banco, 'pay_2', 'email')} | pay_2 | D0 | paga_na_checagem | RECEIVED"],
    )
    assert _destinos_de_email(enviador_email) == [EMAIL_ANA]
    capturado = capsys.readouterr()
    for texto in ("\n".join(email), capturado.out, capturado.err, caplog.text):
        for valor in (EMAIL_ANA, "example.com", REMETENTE, "vesper.example", "Ana"):
            assert valor not in texto


def test_falha_do_whatsapp_nao_impede_o_email(banco, url_banco):
    fake = _preparar(url_banco, autorizar_email=True)
    enviador = EnviadorFalso(falhar_quando=lambda _m: True)
    enviador_email = EnviadorEmailFalso()

    codigo, linhas = _rodar(
        url_banco, fake, "enviar", enviador=enviador, enviador_email=enviador_email, remetente=REMETENTE
    )

    assert codigo == CODIGO_FALHA
    whatsapp, email = _secoes(linhas)
    assert f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | falha_no_envio | falha_simulada" in whatsapp
    assert email == _secao_email([_linha_email_enviado(banco)], [])
    assert _envios_por_canal(banco) == [("whatsapp", "falhou"), ("email", "enviado")]


def test_bloqueio_no_whatsapp_nao_impede_o_email(banco, url_banco):
    """O telefone virou fixo no Asaas depois da autorização: o WhatsApp barra, o e-mail sai."""
    fake = _preparar(url_banco, autorizar_email=True)
    fake.adicionar_cliente("cus_1", nome="Ana", telefone="1133334444", email=EMAIL_ANA)
    assert _rodar(url_banco, fake, "planejar")[0] == CODIGO_OK
    enviador_email = EnviadorEmailFalso()

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador_email=enviador_email, remetente=REMETENTE)

    assert codigo == CODIGO_FALHA  # telefone ruim de cliente autorizado é falha
    whatsapp, email = _secoes(linhas)
    assert f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | telefone_invalido | -" in whatsapp
    assert email == _secao_email([_linha_email_enviado(banco)], [])
    assert _envios_por_canal(banco) == [("email", "enviado")]


def _explode(*_args, **_kwargs):
    raise RuntimeError(MARCADOR)


def test_erro_inesperado_no_whatsapp_nao_impede_o_email(banco, url_banco, monkeypatch, capsys, caplog):
    fake = _preparar(url_banco, autorizar_email=True)
    monkeypatch.setattr(cli, "enviar_lembretes", _explode)
    enviador_email = EnviadorEmailFalso()
    caplog.set_level(logging.DEBUG)

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador_email=enviador_email, remetente=REMETENTE)

    assert codigo == CODIGO_FALHA
    whatsapp, email = _secoes(linhas)
    assert whatsapp == [LINHA_ERRO_WHATSAPP]
    assert email == _secao_email([_linha_email_enviado(banco)], [])
    erros = [r.getMessage() for r in caplog.records if r.getMessage().startswith("erro_inesperado ")]
    assert len(erros) == 1
    assert erros[0].startswith("erro_inesperado canal=whatsapp tipo=RuntimeError arquivo=vesper_cobranca/cli.py linha=")
    assert " funcao=" in erros[0]
    capturado = capsys.readouterr()
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        assert MARCADOR not in texto
    assert _envios_por_canal(banco) == [("email", "enviado")]


def test_erro_inesperado_no_email_mantem_o_whatsapp(banco, url_banco, monkeypatch, capsys, caplog):
    fake = _preparar(url_banco, autorizar_email=True)
    monkeypatch.setattr(cli, "enviar_lembretes_email", _explode)
    caplog.set_level(logging.DEBUG)

    codigo, linhas = _rodar(url_banco, fake, "enviar", remetente=REMETENTE)

    assert codigo == CODIGO_FALHA
    assert linhas == [
        CABECALHO,
        "Lembretes de WhatsApp de 2026-03-10 (America/Sao_Paulo)",
        "",
        "Enviados",
        f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | vesper_vencimento_hoje | falso-1",
        "    Olá, Ana! A fatura da Vesper no valor de R$ 1.234,50 vence hoje, 10/03/2026.",
        "    Link para pagamento: https://sandbox.asaas.com/i/exemplo",
        RODAPE,
        "",
        "Não enviados",
        "(nenhum)",
        "",
        "Resumo: 1 enviados, 0 não enviados",
        "",
        LINHA_ERRO_EMAIL,
    ]
    erros = [r.getMessage() for r in caplog.records if r.getMessage().startswith("erro_inesperado ")]
    assert len(erros) == 1
    assert erros[0].startswith("erro_inesperado canal=email tipo=RuntimeError arquivo=vesper_cobranca/cli.py linha=")
    capturado = capsys.readouterr()
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        assert MARCADOR not in texto
    assert _envios_por_canal(banco) == [("whatsapp", "enviado")]


class _ForaDoAr(Exception):
    """O erro do driver: a mensagem carrega o marcador, que não pode sair."""


def _banco_cai(*_args, **_kwargs):
    raise OperationalError("SELECT 1 WHERE x = %(p)s", {"p": MARCADOR}, _ForaDoAr(MARCADOR))


@pytest.mark.parametrize(
    "canal, funcao, linha_do_canal, log_esperado",
    [
        (
            "whatsapp",
            "enviar_lembretes",
            "Banco de dados indisponível no canal WhatsApp: confira VESPER_DATABASE_URL e se o Postgres está no ar",
            "banco_indisponivel canal=whatsapp erro=_ForaDoAr",
        ),
        (
            "email",
            "enviar_lembretes_email",
            "Banco de dados indisponível no canal e-mail: confira VESPER_DATABASE_URL e se o Postgres está no ar",
            "banco_indisponivel canal=email erro=_ForaDoAr",
        ),
    ],
    ids=["whatsapp", "email"],
)
def test_banco_indisponivel_num_canal_nao_impede_o_outro(
    banco, url_banco, monkeypatch, capsys, caplog, canal, funcao, linha_do_canal, log_esperado
):
    fake = _preparar(url_banco, autorizar_email=True)
    monkeypatch.setattr(cli, funcao, _banco_cai)
    caplog.set_level(logging.DEBUG)

    codigo, linhas = _rodar(url_banco, fake, "enviar", remetente=REMETENTE)

    assert codigo == CODIGO_FALHA
    if canal == "whatsapp":
        whatsapp, email = _secoes(linhas)
        assert whatsapp == [linha_do_canal]
        assert email == _secao_email([_linha_email_enviado(banco)], [])
        assert _envios_por_canal(banco) == [("email", "enviado")]
    else:
        assert linhas[-2:] == ["", linha_do_canal]
        assert "Resumo: 1 enviados, 0 não enviados" in linhas
        assert _envios_por_canal(banco) == [("whatsapp", "enviado")]
    assert log_esperado in [r.getMessage() for r in caplog.records]
    capturado = capsys.readouterr()
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        assert MARCADOR not in texto


def test_falha_e_bloqueio_do_email_nao_impedem_o_whatsapp(banco, url_banco):
    """No e-mail, pay_1 falha no enviador e pay_2 já tinha saído (bloqueio legítimo); os dois
    WhatsApps saem."""
    fake = _preparar(url_banco, "pay_1", "pay_2", autorizar_email=True)
    fake.alterar_cobranca("pay_1", invoiceUrl="https://sandbox.asaas.com/i/pay_1")
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO envios (empresa_id, lembrete_id, canal, modelo, status, id_provedor, criado_em, "
                "atualizado_em) SELECT empresa_id, id, 'email', 'email_vencimento_hoje', 'enviado', 'antes-1', "
                ":t, :t FROM lembretes_planejados WHERE id = :l"
            ),
            {"l": _lembrete_id(banco, "pay_2", "email"), "t": AGORA},
        )
    enviador = EnviadorFalso()
    enviador_email = EnviadorEmailFalso(falhar_quando=lambda _m: True)

    codigo, linhas = _rodar(
        url_banco, fake, "enviar", enviador=enviador, enviador_email=enviador_email, remetente=REMETENTE
    )

    assert codigo == CODIGO_FALHA
    whatsapp, email = _secoes(linhas)
    assert whatsapp[-1] == "Resumo: 2 enviados, 0 não enviados"
    assert len(enviador.chamadas) == 2
    assert email == _secao_email(
        [],
        [
            f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | falha_no_envio | falha_simulada",
            f"{_lembrete_id(banco, 'pay_2', 'email')} | pay_2 | D0 | ja_enviado | -",
        ],
    )
    assert len(enviador_email.chamadas) == 1


def test_janela_fecha_entre_os_canais(banco, url_banco):
    """Review Focus 2: o WhatsApp roda às 19:59 e o e-mail começa às 20:00."""
    fake = _preparar(url_banco, autorizar_email=True)
    enviador = EnviadorFalso()
    enviador_email = EnviadorEmailFalso()
    quase = datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc)  # 19:59 em SP
    fechou = datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc)  # 20:00 em SP
    relogio = RelogioDeFuncao(lambda: quase if not enviador.chamadas else fechou)
    antes = len(fake.recebidas)

    codigo, linhas = _rodar(
        url_banco,
        fake,
        "enviar",
        relogio=relogio,
        enviador=enviador,
        enviador_email=enviador_email,
        remetente=REMETENTE,
    )

    assert codigo == CODIGO_FALHA
    assert linhas[-2:] == [
        "",
        "Fora da janela de envio (08:00–20:00, America/Sao_Paulo): agora são 20:00. Nenhum e-mail foi enviado.",
    ]
    assert "Resumo: 1 enviados, 0 não enviados" in linhas
    assert consultas_de_cobranca(fake, antes) == [b"/v3/payments/pay_1"]  # só a do WhatsApp
    assert enviador_email.chamadas == []
    assert _envios_por_canal(banco) == [("whatsapp", "enviado")]


@pytest.mark.parametrize(
    "autorizar_email, codigo_esperado, motivo",
    [(True, CODIGO_FALHA, "remetente_nao_configurado"), (False, CODIGO_OK, "nao_autorizado")],
    ids=["autorizado", "nao_autorizado"],
)
def test_sem_remetente_autorizado_sai_1_e_nao_autorizado_sai_0(
    banco, url_banco, autorizar_email, codigo_esperado, motivo
):
    fake = _preparar(url_banco, autorizar=False, autorizar_email=autorizar_email)
    antes = len(fake.recebidas)

    codigo, linhas = _rodar(url_banco, fake, "enviar")  # sem VESPER_EMAIL_REMETENTE

    assert codigo == codigo_esperado
    _, email = _secoes(linhas)
    assert email == _secao_email([], [f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | {motivo} | -"])
    assert consultas_de_cobranca(fake, antes) == []
    assert _envios(banco) == []


class _OutroEnviadorEmail:
    """Tem a mesma interface, mas não é o falso: o comando não pode aceitá-lo."""

    def __init__(self) -> None:
        self.chamadas: list[MensagemEmail] = []

    def enviar(self, mensagem: MensagemEmail) -> str:
        self.chamadas.append(mensagem)
        return "real-1"


class _EmailFalsoDisfarcado(EnviadorEmailFalso):
    pass


@pytest.mark.parametrize(
    "enviador_email", [_OutroEnviadorEmail(), _EmailFalsoDisfarcado()], ids=["outro", "subclasse"]
)
def test_comando_so_aceita_o_enviador_de_email_falso(banco, url_banco, enviador_email):
    fake = _preparar(url_banco, autorizar_email=True)
    enviador = EnviadorFalso()
    antes = len(fake.recebidas)

    codigo, linhas = _rodar(
        url_banco, fake, "enviar", enviador=enviador, enviador_email=enviador_email, remetente=REMETENTE
    )

    assert codigo == CODIGO_USO
    assert linhas == [CABECALHO, "Só o enviador falso é aceito neste incremento"]
    assert enviador.chamadas == []
    assert enviador_email.chamadas == []
    assert fake.recebidas[antes:] == []
    assert _envios(banco) == []


@pytest.mark.parametrize(
    "remetente, motivo_email",
    [(REMETENTE, None), ("Bcc: " + MARCADOR + "@vesper.example", "remetente_invalido")],
    ids=["valido", "invalido"],
)
def test_remetente_nunca_aparece_na_saida_nem_no_log(banco, url_banco, capsys, caplog, remetente, motivo_email):
    fake = _preparar(url_banco, autorizar_email=True)
    caplog.set_level(logging.DEBUG)

    codigo, linhas = _rodar(url_banco, fake, "enviar", remetente=remetente)

    whatsapp, email = _secoes(linhas)
    # Válido ou não, o remetente nunca para o WhatsApp (CA5): ele sai e fica registrado.
    assert whatsapp[-1] == "Resumo: 1 enviados, 0 não enviados"
    if motivo_email is None:
        assert codigo == CODIGO_OK
        assert email == _secao_email([_linha_email_enviado(banco)], [])
        assert _envios_por_canal(banco) == [("whatsapp", "enviado"), ("email", "enviado")]
    else:
        assert codigo == CODIGO_FALHA
        assert email == _secao_email([], [f"{_lembrete_id(banco, 'pay_1', 'email')} | pay_1 | D0 | {motivo_email} | -"])
        assert _envios_por_canal(banco) == [("whatsapp", "enviado")]
    capturado = capsys.readouterr()
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        for valor in (remetente, "vesper.example", MARCADOR):
            assert valor not in texto


# ---- Produção: o enviar recusa antes de tudo enquanto os enviadores forem falsos ---------------


def _estado_do_envio(banco) -> tuple[int, set[str]]:
    with banco.connect() as conexao:
        envios = conexao.execute(sa.text("SELECT count(*) FROM envios")).scalar_one()
        status = set(conexao.execute(sa.text("SELECT status FROM lembretes_planejados")).scalars())
    return envios, status


def test_enviar_em_producao_recusa_sem_reservar(banco, url_banco, monkeypatch):
    fake = _preparar(url_banco, autorizar=True, autorizar_email=True)
    assert _estado_do_envio(banco) == (0, {"planejado"})
    # A tabela de hosts da fatura não tem produção: é outra barreira, de propósito (o enviar real
    # é da parte 3). Aqui ela ganha a entrada, para o teste medir só a trava do ambiente.
    monkeypatch.setattr(cli, "HOSTS_DE_FATURA", {**cli.HOSTS_DE_FATURA, URL_DO_ASAAS[Ambiente.PRODUCAO]: frozenset({"sandbox.asaas.com"})})
    antes = len(fake.recebidas)
    saida = io.StringIO()
    codigo = main(
        ["enviar"],
        ambiente=ambiente_de_teste(url_banco, ambiente="producao", VESPER_EMAIL_REMETENTE=REMETENTE),
        relogio=RelogioFixo(AGORA),
        transporte=fake.transporte(),
        saida=saida,
    )
    envios, status = _estado_do_envio(banco)
    assert envios == 0, "linhas em envios"
    assert status == {"planejado"}
    assert len(fake.recebidas) == antes
    assert codigo == CODIGO_USO
    eventos = [json.loads(linha) for linha in saida.getvalue().splitlines()]
    assert [evento["mensagem"] for evento in eventos] == [
        "ENVIO FALSO — nenhuma mensagem saiu",
        "enviar recusado em producao: os enviadores deste incremento são falsos. Nada foi reservado",
    ]
