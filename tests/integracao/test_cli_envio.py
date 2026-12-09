"""Comandos `enviar`, `autorizar-whatsapp` e `revogar-whatsapp` de ponta a ponta: saída exata,
códigos de saída, janela (CA2), só o enviador falso (CA8) e nada de telefone, link ou chave no log."""

import io
import logging
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.ids_externos import CASOS, MARCADOR, NAO_VAI_AO_BANCO, fora_do_formato
from tests.integracao.id_no_banco import consultas_de_cobranca, lembrete_de_whatsapp, trocar_id_da_cobranca
from tests.textos_externos import IDS_FORA_DO_ASCII, MALICIOSOS, linhas_com_barrado
from vesper_cobranca.cli import CODIGO_FALHA, CODIGO_OK, CODIGO_USO, main
from vesper_cobranca.envio.enviador import EnviadorFalso, MensagemWhatsApp
from vesper_cobranca.envio.modelos import MODELO_POR_ETAPA, renderizar, unidades_utf16
from vesper_cobranca.regra import Etapa

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
CABECALHO = "ENVIO FALSO — nenhuma mensagem saiu"
TELEFONE = "11911112222"
OUTRO_TELEFONE = "11988887777"
CANARIO = "CANARIO-chave-asaas-7f3e"
RODAPE = (
    "    Se já pagou, desconsidere esta mensagem. Dúvidas ou para não receber estes lembretes, "
    "fale com a Vesper pelo [contato]."
)


def _ambiente(url_banco: str, chave: str = "chave-de-teste") -> dict[str, str]:
    return {"VESPER_DATABASE_URL": url_banco, "ASAAS_API_KEY": chave}


def _rodar(url_banco, fake, *argv, instante=AGORA, enviador=None, chave="chave-de-teste", celular=TELEFONE):
    codigo, saida = _rodar_cru(
        url_banco, fake, *argv, instante=instante, enviador=enviador, chave=chave, celular=celular
    )
    return codigo, saida.splitlines()


def _rodar_cru(url_banco, fake, *argv, instante=AGORA, enviador=None, chave="chave-de-teste", celular=TELEFONE):
    saida = io.StringIO()
    codigo = main(
        list(argv),
        ambiente=_ambiente(url_banco, chave),
        relogio=RelogioFixo(instante),
        transporte=fake.transporte(),
        saida=saida,
        enviador=enviador,
        ler_celular=lambda: celular,  # o que o operador digitaria
    )
    return codigo, saida.getvalue()


def _fake(*cobrancas: str) -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome="Ana", telefone=TELEFONE, email="ana@example.com")
    for asaas_id in cobrancas or ("pay_1",):
        fake.adicionar_cobranca(asaas_id, "cus_1", HOJE, valor="1234.50")
    return fake


def _preparar(url_banco, *cobrancas, autorizar=True, chave="chave-de-teste") -> FakeAsaas:
    fake = _fake(*cobrancas)
    assert _rodar(url_banco, fake, "planejar", chave=chave)[0] == CODIGO_OK
    if autorizar:
        assert _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1", chave=chave)[0] == CODIGO_OK
    return fake


def _lembrete_id(banco, asaas_id: str) -> int:
    with banco.connect() as conexao:
        return conexao.execute(
            sa.text(
                "SELECT l.id FROM lembretes_planejados l JOIN cobrancas c ON c.id = l.cobranca_id "
                "WHERE c.asaas_id = :a AND l.canal = 'whatsapp'"
            ),
            {"a": asaas_id},
        ).scalar_one()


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
    ]
    assert fake.requisicoes == []


def test_codigo_1_quando_o_enviador_falha(banco, url_banco):
    fake = _preparar(url_banco)
    enviador = EnviadorFalso(falhar_quando=lambda _m: True)

    codigo, linhas = _rodar(url_banco, fake, "enviar", enviador=enviador)

    assert codigo == CODIGO_FALHA
    assert f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | falha_no_envio | falha_simulada" in linhas
    assert linhas[-1] == "Resumo: 0 enviados, 1 não enviados"
    assert _envios(banco) == ["falhou"]


def test_codigo_0_com_bloqueios_legitimos(banco, url_banco):
    fake = _preparar(url_banco, "pay_1", "pay_2", autorizar=False)

    codigo, linhas = _rodar(url_banco, fake, "enviar")

    assert codigo == CODIGO_OK
    assert linhas[-4:] == [
        f"{_lembrete_id(banco, 'pay_1')} | pay_1 | D0 | nao_autorizado | -",
        f"{_lembrete_id(banco, 'pay_2')} | pay_2 | D0 | nao_autorizado | -",
        "",
        "Resumo: 0 enviados, 2 não enviados",
    ]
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
    for texto in ("\n".join(linhas), capturado.out, capturado.err, caplog.text):
        assert CANARIO not in texto


def _linha_antiga(banco, url_banco, novo_id: str, *, autorizar: bool = False) -> tuple[FakeAsaas, int, int]:
    """Planeja com `pay_1` e troca o id direto no banco; devolve o fake, o lembrete e quantas
    requisições o fake já tinha recebido."""
    fake = _preparar(url_banco, "pay_1", autorizar=autorizar)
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
    fake, lembrete, antes = _linha_antiga(banco, url_banco, fora_do_formato("pay_")[caso], autorizar=True)
    enviador = EnviadorFalso()

    codigo, saida = _rodar_cru(url_banco, fake, "enviar", enviador=enviador)

    assert codigo == CODIGO_FALHA
    # A linha do lembrete, e só ela: se o id for repetido, o vermelho mostra a linha como saiu.
    assert [linha for linha in saida.split("\n") if linha.startswith(f"{lembrete} | ")] == [
        f"{lembrete} | - | D0 | id_fora_do_formato | -"
    ]
    assert MARCADOR not in saida
    assert consultas_de_cobranca(fake, antes) == []
    assert _envios(banco) == []
    assert enviador.chamadas == []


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
