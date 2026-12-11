"""`autorizar-whatsapp` e `revogar-whatsapp` pelo comando: a entrada do celular e o que nunca aparece.

O celular é perguntado (nunca vem na linha de comando), lido sem eco e só num terminal. O leitor
injetável existe só como parâmetro de `main()`; o ponto de entrada real (`executar`) lê sempre do
terminal. Nenhum erro de uso repete o que foi digitado. Nenhum telefone na saída nem no log.
"""

import getpass
import io
import logging
import sys
from datetime import date, datetime, timezone

import pytest
import sqlalchemy as sa

from tests.fakes.asaas_fake import FakeAsaas
from tests.fakes.relogio import RelogioFixo
from tests.textos_externos import MALICIOSOS
from tests.fakes.ambiente import ambiente_de_teste, chave_falsa
from vesper_cobranca import cli
from vesper_cobranca.cli import CODIGO_OK, CODIGO_USO, PERGUNTA_CELULAR, main

HOJE = date(2026, 3, 10)
AGORA = datetime(2026, 3, 10, 15, 0, tzinfo=timezone.utc)  # 12:00 em São Paulo
TELEFONE = "11999990000"
OUTRO_TELEFONE = "11988887777"
FIXO = "1133334444"
FORMAS_DOS_NUMEROS = (
    "11999990000",
    "+5511999990000",
    "99999-0000",
    "99999 0000",
    "11988887777",
    "+5511988887777",
    "98888-7777",
)
NAO_AUTORIZADO = (False, None, None)
SEM_TERMINAL = (
    "autorizar-whatsapp pergunta o celular e só roda num terminal interativo; o número não é "
    "aceito por argumento nem por entrada redirecionada. Nada mudou"
)
CANCELADA = "Autorização cancelada. Nada mudou"
USO = "usage: vesper-cobranca [-h] comando ..."


class _Leitor:
    """O que o operador digitaria; guarda quantas vezes o comando perguntou."""

    def __init__(self, resposta: str | BaseException = TELEFONE, antes=None) -> None:
        self.resposta = resposta
        self.antes = antes
        self.chamadas = 0

    def __call__(self) -> str:
        self.chamadas += 1
        if self.antes is not None:
            self.antes()
        if isinstance(self.resposta, BaseException):
            raise self.resposta
        return self.resposta


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _cliente(banco, empresa_id, telefone: str | None = TELEFONE) -> None:
    with banco.begin() as conexao:
        conexao.execute(
            sa.text(
                "INSERT INTO clientes (empresa_id, asaas_id, nome, telefone, email, atualizado_em) "
                "VALUES (:e, 'cus_1', 'Ana', :tel, 'ana@example.com', :t)"
            ),
            {"e": empresa_id, "tel": telefone, "t": AGORA},
        )


def _trocar_telefone(banco, telefone: str) -> None:
    with banco.begin() as conexao:
        conexao.execute(sa.text("UPDATE clientes SET telefone = :t"), {"t": telefone})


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


def _rodar(url_banco, *argv, leitor=None, instante=AGORA):
    saida = io.StringIO()
    codigo = main(
        list(argv),
        ambiente=ambiente_de_teste(url_banco),
        relogio=RelogioFixo(instante),
        transporte=FakeAsaas().transporte(),
        saida=saida,
        ler_celular=leitor,
    )
    return codigo, saida.getvalue().splitlines()


def _sem_numero(*textos: str) -> bool:
    return not any(forma in texto for texto in textos for forma in FORMAS_DOS_NUMEROS)


def test_cliente_sem_celular_nao_pergunta_o_numero(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id, telefone=FIXO)
    leitor = _Leitor()

    assert _rodar(url_banco, "autorizar-whatsapp", "cus_1", leitor=leitor) == (
        CODIGO_USO,
        [
            "Cliente cus_1 não tem celular válido no Asaas: corrija o telefone no Asaas e rode "
            "`vesper-cobranca planejar` antes de autorizar. Nada mudou"
        ],
    )
    assert leitor.chamadas == 0
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_cliente_inexistente_nao_pergunta_o_numero(banco, vesper_id, url_banco):
    _cliente(banco, vesper_id)
    leitor = _Leitor()

    assert _rodar(url_banco, "autorizar-whatsapp", "cus_nao_existe", leitor=leitor) == (
        CODIGO_USO,
        ["Cliente cus_nao_existe não encontrado no banco: rode `vesper-cobranca planejar` antes"],
    )
    assert leitor.chamadas == 0
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_sem_terminal_recusa(banco, vesper_id, url_banco, monkeypatch, capsys):
    """`echo <número> | vesper-cobranca autorizar-whatsapp cus_1` é recusado: nada de pipe."""
    _cliente(banco, vesper_id)
    monkeypatch.setattr(sys, "stdin", io.StringIO(TELEFONE + "\n"))

    codigo, linhas = _rodar(url_banco, "autorizar-whatsapp", "cus_1")

    assert (codigo, linhas) == (CODIGO_USO, [SEM_TERMINAL])
    assert _autorizacao(banco) == NAO_AUTORIZADO
    capturado = capsys.readouterr()
    assert _sem_numero("\n".join(linhas), capturado.out, capturado.err)


@pytest.mark.parametrize(
    "resposta, mensagem",
    [
        (EOFError(), CANCELADA),
        (KeyboardInterrupt(), CANCELADA),
        ("", "O número digitado não é um celular brasileiro válido. Nada mudou"),
    ],
    ids=["fim_da_entrada", "ctrl_c", "enter_sem_nada"],
)
def test_entrada_cancelada_ou_vazia_nao_muda_nada(banco, vesper_id, url_banco, resposta, mensagem):
    _cliente(banco, vesper_id)
    leitor = _Leitor(resposta)

    assert _rodar(url_banco, "autorizar-whatsapp", "cus_1", leitor=leitor) == (CODIGO_USO, [mensagem])
    assert leitor.chamadas == 1
    assert _autorizacao(banco) == NAO_AUTORIZADO


def test_telefone_mudou_enquanto_o_operador_digitava(banco, vesper_id, url_banco):
    """Uma sincronização troca o telefone entre a pergunta e a resposta: vale o telefone novo."""
    _cliente(banco, vesper_id)
    leitor = _Leitor(TELEFONE, antes=lambda: _trocar_telefone(banco, OUTRO_TELEFONE))

    assert _rodar(url_banco, "autorizar-whatsapp", "cus_1", leitor=leitor) == (
        CODIGO_USO,
        [
            "O número digitado não é o celular do cliente cus_1 no Asaas. Se o Asaas estiver errado, "
            "corrija lá e rode `vesper-cobranca planejar` antes de autorizar. Nada mudou"
        ],
    )
    assert _autorizacao(banco) == NAO_AUTORIZADO


_ARGUMENTOS_A_MAIS = "argumentos a mais"
_COMANDO_DESCONHECIDO = "comando desconhecido"
_FALTAM_ARGUMENTOS = "faltam argumentos"
_ID_FORA_DO_FORMATO = "id do cliente fora do formato do Asaas (cus_...)"
_POSICOES = [
    (["{n}"], _COMANDO_DESCONHECIDO),
    (["{n}", "planejar"], _COMANDO_DESCONHECIDO),
    (["{n}", "autorizar-whatsapp", "cus_1"], _COMANDO_DESCONHECIDO),
    (["planejar", "{n}"], _ARGUMENTOS_A_MAIS),
    (["enviar", "{n}"], _ARGUMENTOS_A_MAIS),
    (["autorizar-whatsapp", "cus_1", "{n}"], _ARGUMENTOS_A_MAIS),
    (["revogar-whatsapp", "cus_1", "{n}"], _ARGUMENTOS_A_MAIS),
    (["autorizar-whatsapp", "{n}"], _ID_FORA_DO_FORMATO),
    (["revogar-whatsapp", "{n}"], _ID_FORA_DO_FORMATO),
    (["autorizar-whatsapp", "--", "{n}"], _ID_FORA_DO_FORMATO),
    (["autorizar-whatsapp", "{n}", "cus_1"], _ARGUMENTOS_A_MAIS),
]


@pytest.mark.parametrize("numero", ["11999990000", "+5511999990000", "(11) 99999-0000"])
@pytest.mark.parametrize("posicao, tipo", _POSICOES, ids=[" ".join(p) for p, _ in _POSICOES])
def test_numero_em_qualquer_posicao_nao_aparece(
    banco, vesper_id, url_banco, capsys, caplog, numero, posicao, tipo
):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)
    leitor = _Leitor()

    codigo, linhas = _rodar(url_banco, *[p.format(n=numero) for p in posicao], leitor=leitor)

    assert codigo == CODIGO_USO
    assert linhas == [f"Uso inválido: {tipo}", USO]
    capturado = capsys.readouterr()
    assert _sem_numero("\n".join(linhas), capturado.out, capturado.err, caplog.text)
    assert leitor.chamadas == 0
    assert _autorizacao(banco) == NAO_AUTORIZADO


@pytest.mark.parametrize("argv", [[], ["autorizar-whatsapp"], ["revogar-whatsapp"]])
def test_faltam_argumentos(banco, vesper_id, url_banco, argv):
    _cliente(banco, vesper_id)

    assert _rodar(url_banco, *argv, leitor=_Leitor()) == (CODIGO_USO, [f"Uso inválido: {_FALTAM_ARGUMENTOS}", USO])


def test_leitor_do_terminal_usa_getpass(monkeypatch):
    perguntas: list[str] = []
    monkeypatch.setattr(sys, "stdin", _Terminal())
    monkeypatch.setattr(getpass, "getpass", lambda prompt: perguntas.append(prompt) or "digitado")

    assert cli._ler_celular_do_terminal() == "digitado"
    assert perguntas == [PERGUNTA_CELULAR]
    assert not any(caractere.isdigit() for caractere in PERGUNTA_CELULAR)


def _executar_sem_dotenv(monkeypatch) -> None:
    """O .env real nunca é lido nos testes; o logging fica com o pytest."""
    monkeypatch.setattr(cli, "find_dotenv", lambda **_: "")
    monkeypatch.setattr(cli, "load_dotenv", lambda *_, **__: False)
    monkeypatch.setattr(cli, "configurar_log", lambda **_: None)


def test_executar_chama_main_sem_leitor(monkeypatch):
    chamadas: list[tuple] = []
    _executar_sem_dotenv(monkeypatch)
    monkeypatch.setattr(cli, "main", lambda *args, **kwargs: chamadas.append((args, kwargs)) or 0)

    with pytest.raises(SystemExit) as fim:
        cli.executar()

    assert fim.value.code == 0
    assert chamadas == [((), {})]  # nenhum argumento: nem ler_celular


def test_executar_le_o_celular_pelo_terminal(banco, vesper_id, url_banco, monkeypatch, capsys):
    _cliente(banco, vesper_id)
    _executar_sem_dotenv(monkeypatch)
    monkeypatch.setenv("VESPER_DATABASE_URL", url_banco)
    monkeypatch.setenv("VESPER_AMBIENTE", "sandbox")
    monkeypatch.setenv("ASAAS_API_KEY", chave_falsa("sandbox"))
    monkeypatch.delenv("ASAAS_BASE_URL", raising=False)
    # Nenhuma variável troca o leitor: estas são ignoradas.
    monkeypatch.setenv("VESPER_CELULAR", TELEFONE)
    monkeypatch.setenv("CELULAR", TELEFONE)
    monkeypatch.setattr(sys, "argv", ["vesper-cobranca", "autorizar-whatsapp", "cus_1"])

    # Sem terminal: recusa, mesmo com o número na entrada redirecionada.
    monkeypatch.setattr(sys, "stdin", io.StringIO(TELEFONE + "\n"))
    with pytest.raises(SystemExit) as fim:
        cli.executar()
    assert fim.value.code == CODIGO_USO
    assert capsys.readouterr().out.splitlines() == [SEM_TERMINAL]
    assert _autorizacao(banco) == NAO_AUTORIZADO

    # Com terminal: pergunta pelo getpass (sem eco) e autoriza o número digitado.
    perguntas: list[str] = []
    monkeypatch.setattr(sys, "stdin", _Terminal())
    monkeypatch.setattr(getpass, "getpass", lambda prompt: perguntas.append(prompt) or TELEFONE)
    with pytest.raises(SystemExit) as fim:
        cli.executar()
    assert fim.value.code == CODIGO_OK
    assert perguntas == [PERGUNTA_CELULAR]
    assert _autorizacao(banco)[:2] == (True, "+5511999990000")
    assert _sem_numero(capsys.readouterr().out)


def test_saida_e_log_sem_telefone_em_todos_os_ramos(banco, vesper_id, url_banco, monkeypatch, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    _cliente(banco, vesper_id)
    depois = datetime(2026, 3, 11, 15, 0, tzinfo=timezone.utc)
    saidas: list[str] = []

    def rodar(*argv, leitor=None, instante=AGORA, esperado=CODIGO_OK):
        codigo, linhas = _rodar(url_banco, *argv, leitor=leitor, instante=instante)
        assert codigo == esperado, linhas
        saidas.extend(linhas)

    rodar("autorizar-whatsapp", "cus_1", leitor=_Leitor(TELEFONE))  # nova
    rodar("autorizar-whatsapp", "cus_1", leitor=_Leitor("(11) 99999-0000"), instante=depois)  # mesmo
    for resposta in (FIXO, OUTRO_TELEFONE, "", EOFError(), KeyboardInterrupt()):
        rodar("autorizar-whatsapp", "cus_1", leitor=_Leitor(resposta), esperado=CODIGO_USO)
    _trocar_telefone(banco, OUTRO_TELEFONE)
    rodar("autorizar-whatsapp", "cus_1", leitor=_Leitor(OUTRO_TELEFONE), instante=depois)  # outro número
    monkeypatch.setattr(sys, "stdin", io.StringIO(OUTRO_TELEFONE + "\n"))
    rodar("autorizar-whatsapp", "cus_1", esperado=CODIGO_USO)  # sem terminal
    rodar("revogar-whatsapp", "cus_1")
    rodar("revogar-whatsapp", "cus_1")
    _trocar_telefone(banco, FIXO)
    rodar("autorizar-whatsapp", "cus_1", leitor=_Leitor(OUTRO_TELEFONE), esperado=CODIGO_USO)  # sem celular

    assert len(saidas) == 12
    capturado = capsys.readouterr()
    assert _sem_numero("\n".join(saidas), capturado.out, capturado.err, caplog.text)
    assert "ana@example.com" not in caplog.text


# Segurança, PR A (CA1): id com caractere barrado é erro de uso, sem eco do que foi digitado.
@pytest.mark.parametrize("comando", ["autorizar-whatsapp", "revogar-whatsapp"])
@pytest.mark.parametrize("cru", [cru for cru, _, _ in MALICIOSOS.values()], ids=list(MALICIOSOS))
def test_id_com_caractere_barrado_e_erro_de_uso_sem_eco(banco, vesper_id, url_banco, comando, cru):
    _cliente(banco, vesper_id)
    leitor = _Leitor()

    codigo, linhas = _rodar(url_banco, comando, "cus_1" + cru, leitor=leitor)

    assert (codigo, linhas) == (CODIGO_USO, [f"Uso inválido: {_ID_FORA_DO_FORMATO}", USO])
    assert leitor.chamadas == 0
