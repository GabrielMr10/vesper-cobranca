"""Produção: saída e log só em JSON no stdout, sem nome, telefone, e-mail, valor nem chave.

O handler real de `configurar_log` em modo JSON escreve no `sys.stdout` que o capsys captura, como
em produção: o `main` e o log dividem o mesmo fluxo. Cada um dos quatro campos pessoais do Asaas
falso leva um marcador, e a chave falsa também. Nenhum marcador pode aparecer no stdout, e toda
linha tem de ser um JSON. O stderr fica vazio. A comparação vira booleano antes do `assert`: a
chave falsa casa com a regra do Asaas do gitleaks e não pode parar nas saídas da P1.
"""

import json
import logging
from datetime import date, datetime, timezone

import pytest

from tests.fakes.ambiente import ambiente_de_teste, corpo_da_chave
from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
import vesper_cobranca.cli as cli
from vesper_cobranca.cli import CODIGO_OK, configurar_log, main
from vesper_cobranca.config import Modo

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
NOME = "Ana MARCADORNOME7c2d"
TELEFONE = "11987654321"
EMAIL = "marcador.email.7c2d@example.com"
VALOR = "4321.98"
# Cada forma em que um dos quatro campos poderia aparecer.
MARCADORES = {
    "nome": ("MARCADORNOME7c2d",),
    "telefone": (TELEFONE, "5511987654321", "987654321", "98765-4321"),
    "email": ("marcador.email.7c2d",),
    "valor": ("4321.98", "4.321,98", "4321,98", "432198"),
}


@pytest.fixture
def log_json():
    """Liga, dentro do teste, o handler de `configurar_log` em JSON no stdout padrão; no fim, sai e
    devolve os níveis.

    O handler guarda o `sys.stdout` do momento em que nasce, e o capsys fecha o da preparação ao
    começar o teste: por isso o teste chama `ligar()` antes de rodar o comando."""
    raiz = logging.getLogger()
    httpx_log = logging.getLogger("httpx")
    niveis = (raiz.level, httpx_log.level)
    ligados: list[logging.Handler] = []

    def ligar() -> None:
        ligados.append(configurar_log(modo=Modo.JSON))

    yield ligar
    for handler in ligados:
        raiz.removeHandler(handler)
    raiz.setLevel(niveis[0])
    httpx_log.setLevel(niveis[1])


def _fake() -> FakeAsaas:
    fake = FakeAsaas()
    fake.adicionar_cliente("cus_1", nome=NOME, telefone=TELEFONE, email=EMAIL)
    fake.adicionar_cobranca("pay_1", "cus_1", HOJE, valor=VALOR)
    return fake


def _rodar(url_banco: str, fake: FakeAsaas, *argv: str) -> int:
    # A URL leva a senha do papel de teste: o código vai para uma variável antes do assert.
    return main(
        list(argv),
        ambiente=ambiente_de_teste(url_banco, ambiente="producao"),
        relogio=RelogioFixo(AGORA),
        transporte=fake.transporte(),
        ler_celular=lambda: TELEFONE,
        ler_email=lambda: EMAIL,
    )


def _linhas_json(texto: str) -> list[dict]:
    linhas = texto.splitlines()
    nao_json = [numero for numero, linha in enumerate(linhas) if not _e_objeto_json(linha)]
    assert nao_json == [], "linha que não é JSON no stdout"
    return [json.loads(linha) for linha in linhas]


def _e_objeto_json(linha: str) -> bool:
    try:
        return isinstance(json.loads(linha), dict)
    except ValueError:
        return False


def _vazamentos(texto: str) -> list[str]:
    """Os campos cujo marcador apareceu; a chave aparece como 'chave', nunca o valor."""
    chave = corpo_da_chave(ambiente_de_teste("x", ambiente="producao")["ASAAS_API_KEY"])
    achados = [campo for campo, formas in MARCADORES.items() if any(forma in texto for forma in formas)]
    if chave in texto:
        achados.append("chave")
    return achados


def _conferir(capsys) -> list[dict]:
    capturado = capsys.readouterr()
    assert capturado.err == "", "o log saiu no stderr"
    # Só os nomes dos campos vazados vão à mensagem, nunca o valor; a chamada fica fora do assert
    # para o pytest não mostrar o stdout que ela recebeu.
    vazados = _vazamentos(capturado.out)
    assert vazados == [], "dado pessoal no stdout"
    return _linhas_json(capturado.out)


def test_planejar_em_json_sem_dado_pessoal(banco, url_banco, log_json, capsys):
    log_json()
    codigo = _rodar(url_banco, _fake(), "planejar")
    assert codigo == CODIGO_OK
    eventos = _conferir(capsys)

    lembretes = [e for e in eventos if e["evento"] == "lembrete_do_dia"]
    assert lembretes and {e["cobranca"] for e in lembretes} == {"pay_1"}
    for lembrete in lembretes:
        assert set(lembrete) == {"momento", "nivel", "origem", "evento", "cobranca", "vencimento", "etapa", "canal", "novo"}
        assert lembrete["vencimento"] == "2026-03-10"
        assert lembrete["novo"] is True
    [resumo] = [e for e in eventos if e["evento"] == "resumo_do_planejar"]
    assert resumo["data"] == "2026-03-10"
    assert (resumo["na_lista"], resumo["novos"], resumo["cancelados"], resumo["nao_planejadas"]) == (
        len(lembretes),
        len(lembretes),
        0,
        0,
    )
    assert resumo["falha"] is False
    # O log também saiu no stdout, em JSON.
    assert any(e["origem"] != "vesper_cobranca.cli" for e in eventos)


def test_nao_planejada_em_json(banco, url_banco, log_json, capsys):
    log_json()
    fake = _fake()
    fake.adicionar_cobranca("pay_2", "cus_1", HOJE, valor=VALOR, status="STATUS_NOVO")
    _rodar(url_banco, fake, "planejar")
    eventos = _conferir(capsys)
    [nao] = [e for e in eventos if e["evento"] == "nao_planejada"]
    assert (nao["cobranca"], nao["motivo"]) == ("pay_2", "status_desconhecido")


def test_autorizar_em_json_sem_numero_nem_email(banco, url_banco, log_json, capsys):
    log_json()
    fake = _fake()
    codigo = _rodar(url_banco, fake, "planejar")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "autorizar-email", "cus_1")
    assert codigo == CODIGO_OK
    eventos = _conferir(capsys)
    mensagens = [e["mensagem"] for e in eventos if e["evento"] == "saida"]
    assert any(m.startswith("Cliente cus_1 autorizado para WhatsApp em ") for m in mensagens)
    assert any(m.startswith("Cliente cus_1 autorizado para e-mail em ") for m in mensagens)


def test_revogar_em_json(banco, url_banco, log_json, capsys):
    log_json()
    fake = _fake()
    codigo = _rodar(url_banco, fake, "planejar")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "revogar-whatsapp", "cus_1")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "revogar-email", "cus_1")
    assert codigo == CODIGO_OK
    eventos = _conferir(capsys)
    mensagens = [e["mensagem"] for e in eventos if e["evento"] == "saida"]
    assert "Autorização de WhatsApp do cliente cus_1 revogada" in mensagens
    assert "Cliente cus_1 não estava autorizado para e-mail; nada mudou" in mensagens


def test_uso_invalido_em_json(log_json, capsys):
    log_json()
    codigo = main(["comando-que-nao-existe"], ambiente={"VESPER_AMBIENTE": "producao"})
    eventos = _conferir(capsys)
    assert codigo == 2
    assert eventos[0]["mensagem"] == "Uso inválido: comando desconhecido"


@pytest.mark.parametrize(
    "ambiente, esperado",
    [("producao", Modo.JSON), ("sandbox", Modo.TEXTO), (None, Modo.JSON)],
    ids=["producao", "sandbox", "ausente"],
)
def test_executar_escolhe_o_log_pelo_ambiente(monkeypatch, ambiente, esperado):
    modos: list[Modo] = []
    monkeypatch.setattr(cli, "find_dotenv", lambda **_: "")
    monkeypatch.setattr(cli, "load_dotenv", lambda *_, **__: False)
    if ambiente is None:
        monkeypatch.delenv("VESPER_AMBIENTE", raising=False)
    else:
        monkeypatch.setenv("VESPER_AMBIENTE", ambiente)
    monkeypatch.setattr(cli, "configurar_log", lambda **kwargs: modos.append(kwargs["modo"]))
    monkeypatch.setattr(cli, "main", lambda *args, **kwargs: 0)
    with pytest.raises(SystemExit):
        cli.executar()
    assert modos == [esperado]


def test_enviar_recusado_em_json(banco, url_banco, log_json, capsys):
    log_json()
    fake = _fake()
    codigo = _rodar(url_banco, fake, "planejar")
    assert codigo == CODIGO_OK
    codigo = _rodar(url_banco, fake, "autorizar-whatsapp", "cus_1")
    assert codigo == CODIGO_OK
    capsys.readouterr()
    codigo = _rodar(url_banco, fake, "enviar")
    assert codigo == 2
    eventos = _conferir(capsys)
    assert [e["mensagem"] for e in eventos if e["evento"] == "saida"] == [
        "ENVIO FALSO — nenhuma mensagem saiu",
        "enviar recusado em producao: os enviadores deste incremento são falsos. Nada foi reservado",
    ]
